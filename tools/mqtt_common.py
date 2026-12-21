"""
Shared helpers for the command-line tools.

Everything here uses paho-mqtt 2.x. The TLS context is built by hand so the
certificate behaviour is explicit and visible: a CA file, an optional client
certificate, and no way to silently fall back to plaintext.
"""
import ssl
import threading
import time

import paho.mqtt.client as mqtt


def build_client(client_id, ca=None, cert=None, key=None, tls=True,
                 username=None, password=None):
    api = getattr(mqtt, "CallbackAPIVersion", None)
    client = mqtt.Client(api.VERSION2, client_id=client_id) if api else mqtt.Client(client_id=client_id)

    if username is not None:
        client.username_pw_set(username, password)

    if tls:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        if ca:
            ctx.load_verify_locations(cafile=ca)
        else:
            # deliberately unverified: only used to show the difference
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        if cert and key:
            ctx.load_cert_chain(certfile=cert, keyfile=key)
        client.tls_set_context(ctx)

    client._connect_timeout = 8.0
    return client


def connect(client, host, port, keepalive=20, start_loop=True):
    """Return None on success, or a readable error string on failure."""
    try:
        client.connect(host, port, keepalive=keepalive)
        if start_loop:
            client.loop_start()
        return None
    except Exception as exc:  # ssl.SSLError, ConnectionRefusedError, OSError ...
        return f"{type(exc).__name__}: {exc}"


class Collector:
    """Collect incoming messages so a script can wait for the device's answer."""

    def __init__(self, client):
        self.messages = []
        self._event = threading.Event()
        client.on_message = self._on_message

    def _on_message(self, _client, _userdata, msg):
        self.messages.append((msg.topic, msg.payload.decode("utf-8", "replace")))
        self._event.set()

    def wait(self, count=1, timeout=6.0):
        deadline = time.time() + timeout
        while time.time() < deadline and len(self.messages) < count:
            self._event.wait(0.2)
            self._event.clear()
        return list(self.messages)


def now() -> int:
    return int(time.time())


def command(seq=None, ts=None, **fields):
    payload = {
        "seq": seq if seq is not None else now(),
        "ts": ts if ts is not None else now(),
    }
    payload.update(fields)
    return payload
