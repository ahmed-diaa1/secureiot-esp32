#!/usr/bin/env python3
"""
"Publish to another node's topic" test.

We connect with the dashboard certificate, which is allowed to write
devices/+/cmd but not sensors/#. Publishing to sensors/esp32-node-02/telemetry
must be refused by the ACL (Mosquitto disconnects the client).

    python tools\\wrong_topic.py
"""
import argparse
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from mqtt_common import build_client, connect  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="192.168.137.1")
    ap.add_argument("--port", type=int, default=8883)
    ap.add_argument("--certs", default="certs")
    ap.add_argument("--client-name", default="dashboard")
    ap.add_argument("--target", default="sensors/esp32-node-02/telemetry")
    args = ap.parse_args()

    certs = pathlib.Path(args.certs)
    dropped = {"value": False}

    client = build_client(args.client_name,
                          ca=str(certs / "ca.crt"),
                          cert=str(certs / f"{args.client_name}.crt"),
                          key=str(certs / f"{args.client_name}.key"))

    def on_disconnect(_c, _u, flags, reason_code, _props=None):
        dropped["value"] = True
        print(f"DISCONNECTED by broker: {reason_code}")

    client.on_disconnect = on_disconnect
    err = connect(client, args.host, args.port, start_loop=False)
    if err:
        sys.exit(f"connect failed: {err}")

    info = client.publish(args.target, '{"forged":true}', qos=1)
    # drive the network by hand: after the broker kicks us we must not reconnect
    end = time.time() + 4
    while time.time() < end and not dropped["value"]:
        client.loop(0.2)
    if client.is_connected():
        client.loop(0.2)

    if dropped["value"]:
        print(f"RESULT: the ACL blocked the publish to {args.target} (client was kicked)")
    else:
        print(f"RESULT: no disconnect seen - check broker/acl.conf and the broker log for {args.target}")

    client.loop_stop()


if __name__ == "__main__":
    main()
