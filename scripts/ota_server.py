#!/usr/bin/env python3
"""
Local HTTPS server for Secure OTA.

It serves the ota/ folder over TLS with the certificate signed by your own CA,
so the device can verify it with ca.crt:

    https://<laptop-ip>:8443/manifest.json
    https://<laptop-ip>:8443/firmware/<name>.bin

    python scripts/ota_server.py                       # normal
    python scripts/ota_server.py --tamper              # attack demo: flips one byte

--tamper keeps the manifest (and therefore the SHA-256) untouched but corrupts
the image on the way out, which is exactly the man-in-the-middle case the hash
check is there for. The device must answer "sha-mismatch" and stay on the old
firmware.
"""
import argparse
import functools
import http.server
import pathlib
import socket
import ssl
import sys


class Handler(http.server.SimpleHTTPRequestHandler):
    tamper = False

    def do_GET(self) -> None:  # noqa: N802 (http.server API)
        if self.tamper and self.path.endswith(".bin"):
            path = pathlib.Path(self.translate_path(self.path))
            if path.is_file():
                data = bytearray(path.read_bytes())
                if len(data) > 4096:
                    data[len(data) // 2] ^= 0xFF
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(bytes(data))
                print(f"[tamper] served {self.path} with one byte flipped", flush=True)
                return
        super().do_GET()


def lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="ota", help="folder to serve")
    ap.add_argument("--cert", default="certs/server.crt")
    ap.add_argument("--key", default="certs/server.key")
    ap.add_argument("--bind", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8443)
    ap.add_argument("--tamper", action="store_true")
    args = ap.parse_args()

    root = pathlib.Path(args.root).resolve()
    if not root.is_dir():
        sys.exit(f"no such folder: {root}")
    for f in (args.cert, args.key):
        if not pathlib.Path(f).is_file():
            sys.exit(f"missing {f} - run scripts/gen-certs.ps1 first")

    Handler.tamper = args.tamper
    handler = functools.partial(Handler, directory=str(root))
    httpd = http.server.ThreadingHTTPServer((args.bind, args.port), handler)

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(certfile=args.cert, keyfile=args.key)
    httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)

    print(f"OTA server on https://{lan_ip()}:{args.port}/  (root: {root})")
    if args.tamper:
        print("*** TAMPER MODE: .bin files are corrupted on purpose ***")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


if __name__ == "__main__":
    main()
