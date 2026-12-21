#!/usr/bin/env python3
"""
Send a command exactly the way the dashboard does: authenticated client
certificate, MQTT over TLS, and a fresh seq + ts so the node accepts it.

    python tools\\send_command.py --state on
    python tools\\send_command.py --state toggle
    python tools\\send_command.py --cmd ping
    python tools\\send_command.py --cmd status
"""
import argparse
import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from mqtt_common import Collector, build_client, command, connect  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="192.168.137.1")
    ap.add_argument("--port", type=int, default=8883)
    ap.add_argument("--certs", default="certs")
    ap.add_argument("--client-name", default="dashboard")
    ap.add_argument("--device", default="esp32-node-01")
    ap.add_argument("--cmd", default="relay", choices=["relay", "ping", "status", "ota"])
    ap.add_argument("--state", default="toggle", help="on | off | toggle | 1 | 0")
    ap.add_argument("--url")
    ap.add_argument("--version")
    ap.add_argument("--sha256")
    ap.add_argument("--seq", type=int)
    ap.add_argument("--ts", type=int)
    ap.add_argument("--wait", type=float, default=6.0)
    args = ap.parse_args()

    certs = pathlib.Path(args.certs)
    fields = {"cmd": args.cmd}
    if args.cmd == "relay":
        fields["state"] = args.state
    if args.cmd == "ota":
        if not (args.url and args.version and args.sha256):
            sys.exit("ota needs --url --version --sha256 (or use tools/send_ota.py)")
        fields.update(url=args.url, version=args.version, sha256=args.sha256)

    payload = command(seq=args.seq, ts=args.ts, **fields)
    body = json.dumps(payload)

    client = build_client(args.client_name,
                          ca=str(certs / "ca.crt"),
                          cert=str(certs / f"{args.client_name}.crt"),
                          key=str(certs / f"{args.client_name}.key"))
    err = connect(client, args.host, args.port)
    if err:
        sys.exit(f"connect failed: {err}")

    collector = Collector(client)
    client.subscribe(f"devices/{args.device}/state", qos=1)
    client.subscribe(f"devices/{args.device}/telemetry", qos=1)
    time.sleep(0.3)

    print(f"-> devices/{args.device}/cmd  {body}")
    client.publish(f"devices/{args.device}/cmd", body, qos=1)

    for topic, message in collector.wait(count=1, timeout=args.wait):
        print(f"<- {topic}\n   {message}")

    client.loop_stop()
    client.disconnect()


if __name__ == "__main__":
    main()
