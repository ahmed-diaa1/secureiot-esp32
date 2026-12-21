#!/usr/bin/env python3
"""
"Connect without a client certificate" test.

The broker is configured with require_certificate true, so the TLS handshake
must fail before any MQTT byte is exchanged.

    python tools\\no_cert_connect.py                 # CA checked, no client cert  -> refused
    python tools\\no_cert_connect.py --no-ca         # no CA check, no client cert -> still refused
"""
import argparse
import pathlib
import ssl
import sys
import threading
import time

import paho.mqtt.client as mqtt

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from mqtt_common import build_client  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="192.168.137.1")
    ap.add_argument("--port", type=int, default=8883)
    ap.add_argument("--certs", default="certs")
    ap.add_argument("--no-ca", action="store_true", help="skip server certificate verification")
    args = ap.parse_args()

    ca = None if args.no_ca else str(pathlib.Path(args.certs) / "ca.crt")
    client = build_client("intruder-without-cert", ca=ca)

    got_connack = threading.Event()
    error = {}

    def on_connect(_c, _u, _flags, reason_code, _props=None):
        got_connack.set()

    def on_disconnect(_c, _u, _flags=None, reason_code=None, _props=None):
        error["why"] = f"disconnected by broker: {reason_code}"
        got_connack.set()

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect

    try:
        client.connect(args.host, args.port, keepalive=15)
        client.loop_start()
    except (ssl.SSLError, OSError) as exc:
        print(f"REFUSED    <- {type(exc).__name__}: {exc}")
        print("This is the expected result: the handshake never completed.")
        return

    # with TLS 1.3 the client can finish its side before the server's alert
    # arrives, so wait for the CONNACK instead of trusting connect() alone
    ok = got_connack.wait(6.0) and not error
    if ok:
        print("CONNECTED  <- the broker accepted a client without a certificate (bad!)")
    else:
        print(f"REFUSED    <- {error.get('why', 'no CONNACK: the broker dropped the connection')}")
        print("This is the expected result: the handshake never completed.")
    client.loop_stop()
    client.disconnect()


if __name__ == "__main__":
    main()
