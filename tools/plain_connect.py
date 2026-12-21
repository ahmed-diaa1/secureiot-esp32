#!/usr/bin/env python3
"""
Plaintext demo client for the "before" Wireshark capture.

Talks MQTT on 1883 with a username and password, no TLS, no certificates.
Run it against broker/lab-insecure-1883.conf and you will see the password and
the sensor JSON in clear text. The same traffic on 8883 is only TLS records.

    python tools\\plain_connect.py --host 192.168.137.1 --user esp32 --password iot1234 --seconds 20
"""
import argparse
import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from mqtt_common import build_client, connect  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="192.168.137.1")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--user", default="esp32")
    ap.add_argument("--password", default="iot1234")
    ap.add_argument("--device", default="esp32-node-01")
    ap.add_argument("--seconds", type=float, default=20.0)
    args = ap.parse_args()

    client = build_client("plaintext-demo", tls=False,
                          username=args.user, password=args.password)
    err = connect(client, args.host, args.port)
    if err:
        sys.exit(f"connect failed: {err}")

    topic = f"sensors/{args.device}/telemetry"
    print(f"publishing plaintext JSON to {topic} on port {args.port} for {args.seconds}s")
    end = time.time() + args.seconds
    while time.time() < end:
        body = json.dumps({"device": args.device, "temp": 27.4, "hum": 51.0,
                           "relay": 0, "note": "plaintext demo"})
        client.publish(topic, body, qos=0)
        print(f"  -> {body}")
        time.sleep(2)

    client.loop_stop()
    client.disconnect()


if __name__ == "__main__":
    main()
