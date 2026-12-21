#!/usr/bin/env python3
"""
Check the OTA HTTPS server the way the ESP32 will use it:

    python tests/test_ota_server.py

1. the server certificate must validate against certs/ca.crt
2. the image served must hash to the value in manifest.json
3. with --tamper one byte is flipped, so the hash no longer matches:
   this is exactly the case the device rejects with "sha-mismatch"
"""
import functools
import hashlib
import http.server
import json
import pathlib
import ssl
import sys
import threading
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ota_server  # noqa: E402


def serve(tamper: bool, port: int = 8443):
    ota_server.Handler.tamper = tamper
    handler = functools.partial(ota_server.Handler, directory=str(ROOT / "ota"))
    class Server(http.server.ThreadingHTTPServer):
        allow_reuse_address = True

    httpd = Server(("127.0.0.1", port), handler)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(str(ROOT / "certs/server.crt"), str(ROOT / "certs/server.key"))
    httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def client_ctx():
    ctx = ssl.create_default_context(cafile=str(ROOT / "certs/ca.crt"))
    return ctx


def main() -> int:
    manifest = json.loads((ROOT / "ota/manifest.json").read_text())
    httpd = serve(False)
    base = "https://127.0.0.1:8443"

    with urllib.request.urlopen(f"{base}/manifest.json", context=client_ctx(), timeout=10) as r:
        served = json.loads(r.read())
    print(f"manifest served over TLS: v{served['version']} {served['size']} bytes")
    ok_cert = served["sha256"] == manifest["sha256"]

    with urllib.request.urlopen(f"{base}/{served['file']}", context=client_ctx(), timeout=30) as r:
        image = r.read()
    digest = hashlib.sha256(image).hexdigest()
    print(f"image hash: {digest}")
    ok_hash = digest == manifest["sha256"]
    httpd.shutdown()
    httpd.server_close()

    httpd = serve(True)
    with urllib.request.urlopen(f"{base}/{served['file']}", context=client_ctx(), timeout=30) as r:
        tampered = r.read()
    bad = hashlib.sha256(tampered).hexdigest()
    print(f"tampered hash: {bad}")
    ok_tamper = bad != manifest["sha256"] and len(tampered) == len(image)
    httpd.shutdown()
    httpd.server_close()

    results = [
        ("HTTPS served with the certificate signed by our CA", ok_cert),
        ("served image matches the manifest SHA-256", ok_hash),
        ("a tampered image no longer matches (device would reject it)", ok_tamper),
    ]
    for name, ok in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    return 0 if all(ok for _, ok in results) else 1


if __name__ == "__main__":
    sys.exit(main())
