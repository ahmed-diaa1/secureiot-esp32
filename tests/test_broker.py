#!/usr/bin/env python3
"""
A very small MQTT 3.1.1 broker used only by the automated tests.

Why it exists: the real project runs Mosquitto, but the tests need to prove the
certificate policy, the ACL and the replay protection on a laptop without
installing anything. This broker enforces the same rules as
broker/mosquitto.conf + broker/acl.conf:

  * TLS with a mandatory client certificate (a client without one never
    completes the handshake)
  * the certificate CN is the username
  * topic rules are copied from broker/acl.conf

It is not a replacement for Mosquitto and it only speaks what the tests need.
"""
import socket
import ssl
import struct
import threading

ACL = {
    "esp32-node-01": {
        "write": [("sensors", "esp32-node-01", "telemetry"),
                  ("devices", "esp32-node-01", "state"),
                  ("devices", "esp32-node-01", "status"),
                  ("devices", "esp32-node-01", "ota")],
        "read": [("devices", "esp32-node-01", "cmd")],
    },
    "dashboard": {
        "write": [("devices", "+", "cmd")],
        "read": [("sensors", "#"), ("devices", "+", "state"),
                 ("devices", "+", "status"), ("devices", "+", "ota")],
    },
}


def topic_matches(pattern, topic):
    p = pattern.split("/")
    t = topic.split("/")
    for i, part in enumerate(p):
        if part == "#":
            return True
        if i >= len(t):
            return False
        if part != "+" and part != t[i]:
            return False
    return len(p) == len(t)


def allowed(role, action, topic):
    rules = ACL.get(role, {}).get(action, [])
    return any(topic_matches("/".join(rule), topic) for rule in rules)


def _recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("eof")
        buf += chunk
    return buf


def _read_varint(sock):
    value, multiplier = 0, 1
    while True:
        byte = _recv_exact(sock, 1)[0]
        value += (byte & 127) * multiplier
        if not byte & 128:
            return value
        multiplier *= 128


def _pack_varint(n):
    out = bytearray()
    while True:
        byte = n % 128
        n //= 128
        if n:
            byte |= 0x80
        out.append(byte)
        if not n:
            return bytes(out)


class Conn(threading.Thread):
    def __init__(self, broker, sock, addr):
        super().__init__(daemon=True)
        self.broker = broker
        self.sock = sock
        self.addr = addr
        self.role = None
        self.subs = []
        self.lock = threading.Lock()

    # ---- wire helpers ----
    def send(self, data):
        with self.lock:
            self.sock.sendall(data)

    def send_publish(self, topic, payload):
        tb = topic.encode()
        body = struct.pack("!H", len(tb)) + tb + payload
        self.send(bytes([0x30]) + _pack_varint(len(body)) + body)

    # ---- main loop ----
    def run(self):
        try:
            self._loop()
        except Exception as exc:  # noqa: BLE001
            if self.broker.verbose:
                print(f"[broker] {self.role or self.addr} closed: {exc}")
        finally:
            self.broker.remove(self)
            try:
                self.sock.close()
            except OSError:
                pass

    def _loop(self):
        while True:
            header = _recv_exact(self.sock, 1)[0]
            ptype = header >> 4
            flags = header & 0x0F
            length = _read_varint(self.sock)
            body = _recv_exact(self.sock, length) if length else b""

            if ptype == 1:            # CONNECT
                self._connect(body)
            elif ptype == 3:          # PUBLISH
                self._publish(flags, body)
            elif ptype == 8:          # SUBSCRIBE
                self._subscribe(body)
            elif ptype == 12:         # PINGREQ
                self.send(b"\xd0\x00")
            elif ptype == 14:         # DISCONNECT
                return

    def _connect(self, body):
        cert = self.sock.getpeercert()
        cn = None
        for rdn in cert.get("subject", ()):
            for key, value in rdn:
                if key == "commonName":
                    cn = value
        if not cn:
            self.sock.close()
            raise ConnectionError("no client certificate")
        self.role = cn
        i = 2 + struct.unpack("!H", body[0:2])[0]
        i += 2                                    # protocol level + flags
        i += 2                                    # keepalive
        cid_len = struct.unpack("!H", body[i:i + 2])[0]
        i += 2
        self.client_id = body[i:i + cid_len].decode(errors="replace")
        self.send(b"\x20\x02\x00\x00")            # CONNACK, accepted
        self.broker.add(self)
        print(f"[broker] connect {self.role} ({self.client_id})")

    def _publish(self, flags, body):
        qos = (flags >> 1) & 0x03
        tlen = struct.unpack("!H", body[0:2])[0]
        topic = body[2:2 + tlen].decode()
        i = 2 + tlen
        pid = None
        if qos:
            pid = struct.unpack("!H", body[i:i + 2])[0]
            i += 2
        payload = body[i:]

        if not allowed(self.role, "write", topic):
            print(f"[broker] DENY publish {self.role} -> {topic} (closing connection)")
            raise ConnectionError("acl-denied")
        if self.broker.verbose:
            print(f"[broker] {self.role} -> {topic} ({len(payload)} bytes)")
        if qos == 1 and pid is not None:
            self.send(b"\x40\x02" + struct.pack("!H", pid))
        self.broker.route(topic, payload, self)

    def _subscribe(self, body):
        pid = struct.unpack("!H", body[0:2])[0]
        i = 2
        granted = []
        while i < len(body):
            tlen = struct.unpack("!H", body[i:i + 2])[0]
            i += 2
            topic = body[i:i + tlen].decode()
            i += tlen
            qos = body[i]
            i += 1
            if allowed(self.role, "read", topic):
                self.subs.append(topic)
                granted.append(min(qos, 1))
                print(f"[broker] {self.role} subscribes {topic}")
            else:
                granted.append(0x80)
                print(f"[broker] DENY subscribe {self.role} -> {topic}")
        self.send(bytes([0x90]) + _pack_varint(2 + len(granted)) + struct.pack("!H", pid) + bytes(granted))


class Broker:
    def __init__(self, certs_dir="certs", port=8883, verbose=True):
        self.port = port
        self.verbose = verbose
        self.conns = []
        self.lock = threading.Lock()
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(f"{certs_dir}/server.crt", f"{certs_dir}/server.key")
        ctx.load_verify_locations(f"{certs_dir}/ca.crt")
        ctx.verify_mode = ssl.CERT_REQUIRED          # <- require_certificate true
        self.ctx = ctx
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", port))
        self.srv.listen(8)

    def add(self, conn):
        with self.lock:
            self.conns.append(conn)

    def remove(self, conn):
        with self.lock:
            if conn in self.conns:
                self.conns.remove(conn)

    def route(self, topic, payload, sender):
        with self.lock:
            targets = [c for c in self.conns if any(topic_matches(s, topic) for s in c.subs)]
        for c in targets:
            try:
                c.send_publish(topic, payload)
            except OSError:
                pass

    def serve_forever(self):
        while True:
            try:
                raw, addr = self.srv.accept()
            except OSError:
                return
            try:
                sock = self.ctx.wrap_socket(raw, server_side=True)
            except ssl.SSLError as exc:
                print(f"[broker] tls handshake refused: {exc.reason or exc}")
                raw.close()
                continue
            Conn(self, sock, addr).start()

    def close(self):
        try:
            self.srv.close()
        except OSError:
            pass
