#!/usr/bin/env python3
"""
Software stand-in for the ESP32 node, for testing and for demoing without the
board. It applies exactly the rules in esp32-node01/replay.h:

  * the command must carry seq and ts
  * ts must be within CMD_MAX_SKEW_S of local time
  * seq must be greater than the last accepted seq (kept in a state file)

    python tests/device_sim.py --host 127.0.0.1 --certs certs
"""
import argparse
import json
import pathlib
import signal
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))
from mqtt_common import build_client, connect  # noqa: E402

MAX_SKEW_S = 120


class Node:
    def __init__(self, state_file: pathlib.Path, device: str):
        self.state_file = state_file
        self.device = device
        self.relay = False
        self.seq = 0
        if state_file.is_file():
            self.seq = int(json.loads(state_file.read_text()).get("seq", 0))

    def save(self):
        self.state_file.write_text(json.dumps({"seq": self.seq}))

    def check(self, seq: int, ts: int):
        if not seq:
            return "missing-seq"
        if abs(int(time.time()) - ts) > MAX_SKEW_S:
            return "stale-timestamp"
        if seq <= self.seq:
            return "replay"
        self.seq = seq
        self.save()
        return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="192.168.137.1")
    ap.add_argument("--port", type=int, default=8883)
    ap.add_argument("--certs", default="certs")
    ap.add_argument("--device", default="esp32-node-01")
    ap.add_argument("--state-file", default=".device_sim_state.json")
    ap.add_argument("--telemetry", type=float, default=0.0, help="seconds between telemetry messages (0 = off)")
    args = ap.parse_args()

    certs = pathlib.Path(args.certs)
    node = Node(pathlib.Path(args.state_file), args.device)

    client = build_client(args.device,
                          ca=str(certs / "ca.crt"),
                          cert=str(certs / f"{args.device}.crt"),
                          key=str(certs / f"{args.device}.key"))
    err = connect(client, args.host, args.port)
    if err:
        sys.exit(f"connect failed: {err}")

    cmd_topic = f"devices/{args.device}/cmd"
    state_topic = f"devices/{args.device}/state"
    tele_topic = f"sensors/{args.device}/telemetry"

    def on_message(_c, _u, msg):
        try:
            payload = json.loads(msg.payload.decode())
        except json.JSONDecodeError:
            client.publish(state_topic, json.dumps({"ok": False, "reason": "bad-json"}))
            return
        seq = payload.get("seq")
        ts = payload.get("ts")
        if not isinstance(seq, int) or not isinstance(ts, int):
            client.publish(state_topic, json.dumps({"ok": False, "reason": "missing-seq-ts"}))
            return
        why = node.check(seq, ts)
        if why:
            print(f"[sim] dropped seq={seq}: {why}")
            client.publish(state_topic, json.dumps({"ok": False, "reason": why, "seq": seq,
                                                    "last_seq": node.seq, "relay": int(node.relay)}))
            return
        cmd = payload.get("cmd", "")
        if cmd == "relay":
            state = payload.get("state")
            if state == "toggle":
                node.relay = not node.relay
            elif isinstance(state, bool):
                node.relay = state
            elif isinstance(state, int):
                node.relay = bool(state)
            else:
                node.relay = str(state).lower() in ("on", "1", "true")
            print(f"[sim] relay -> {'ON' if node.relay else 'OFF'} (seq={seq})")
        elif cmd == "ota":
            print(f"[sim] ota command accepted (simulator does not flash)")
        print(f"[sim] accepted seq={seq} cmd={cmd}")
        client.publish(state_topic, json.dumps({"ok": True, "reason": cmd, "seq": seq,
                                                "last_seq": node.seq, "relay": int(node.relay),
                                                "ver": "1.0.0-sim"}))

    client.on_message = on_message
    client.subscribe(cmd_topic, qos=1)
    client.publish(f"devices/{args.device}/status", "online", qos=1, retain=True)
    print(f"[sim] {args.device} online, waiting for commands on {cmd_topic} (last_seq={node.seq})")

    running = {"value": True}
    signal.signal(signal.SIGINT, lambda *_: running.update(value=False))
    last = 0.0
    while running["value"]:
        time.sleep(0.2)
        if args.telemetry and time.time() - last >= args.telemetry:
            last = time.time()
            client.publish(tele_topic, json.dumps({"device": args.device, "temp": 26.5, "hum": 48.0,
                                                   "relay": int(node.relay), "sensor": "SIM",
                                                   "ver": "1.0.0-sim", "ts": int(time.time())}))
    client.publish(f"devices/{args.device}/status", "offline", qos=1, retain=True)
    client.loop_stop()
    client.disconnect()
    print("[sim] stopped")


if __name__ == "__main__":
    main()
