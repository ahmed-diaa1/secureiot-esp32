#!/usr/bin/env python3
"""
Replay attack demo.

The script sends one valid command and then sends the *same bytes* again.
The first one is executed; the second one must be refused with reason
"replay" because the counter has already moved.

    python tools\\replay_command.py --state toggle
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
    ap.add_argument("--state", default="toggle")
    ap.add_argument("--seq", type=int, help="default: current unix time")
    ap.add_argument("--wait", type=float, default=6.0)
    args = ap.parse_args()

    certs = pathlib.Path(args.certs)
    payload = command(seq=args.seq, cmd="relay", state=args.state)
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
    time.sleep(0.3)

    print(f"1) first send   -> {body}")
    client.publish(f"devices/{args.device}/cmd", body, qos=1)
    first = collector.wait(count=1, timeout=args.wait)
    for topic, message in first:
        print(f"   <- {topic}  {message}")

    time.sleep(1.0)
    print(f"2) replay, identical bytes -> {body}")
    client.publish(f"devices/{args.device}/cmd", body, qos=1)
    second = collector.wait(count=2, timeout=args.wait)[len(first):]
    for topic, message in second:
        print(f"   <- {topic}  {message}")

    print()
    def verdict(messages):
        out = []
        for _topic, message in messages:
            try:
                out.append(json.loads(message))
            except json.JSONDecodeError:
                pass
        return out

    ok_first = any(m.get("ok") is True for m in verdict(first))
    replayed = any(m.get("reason") == "replay" for m in verdict(second))
    if ok_first and replayed:
        print("RESULT: replay protection works (first command ran, replay refused)")
    else:
        print("RESULT: unexpected - check the state messages above")

    client.loop_stop()
    client.disconnect()


if __name__ == "__main__":
    main()
