#!/usr/bin/env python3
"""
Publish the OTA command built from ota/manifest.json.

    python scripts\\make_manifest.py --bin ... --version 1.1.0
    python tools\\send_ota.py

The node then downloads the image over HTTPS, checks the SHA-256 and reboots
into it; progress arrives on devices/<device>/ota.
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
    ap.add_argument("--host", default=None, help="default: the host in the manifest")
    ap.add_argument("--port", type=int, default=8883)
    ap.add_argument("--certs", default="certs")
    ap.add_argument("--client-name", default="dashboard")
    ap.add_argument("--manifest", default="ota/manifest.json")
    ap.add_argument("--wait", type=float, default=120.0)
    args = ap.parse_args()

    manifest = json.loads(pathlib.Path(args.manifest).read_text(encoding="utf-8"))
    device = manifest["device"]
    host = args.host or "192.168.137.1"

    payload = command(cmd="ota", version=manifest["version"],
                      url=manifest["url"], sha256=manifest["sha256"])
    body = json.dumps(payload)
    print(f"manifest: v{manifest['version']}  {manifest['size']} bytes")
    print(f"sha256  : {manifest['sha256']}")
    print(f"url     : {manifest['url']}")

    certs = pathlib.Path(args.certs)
    client = build_client(args.client_name,
                          ca=str(certs / "ca.crt"),
                          cert=str(certs / f"{args.client_name}.crt"),
                          key=str(certs / f"{args.client_name}.key"))
    err = connect(client, host, args.port)
    if err:
        sys.exit(f"connect failed: {err}")

    collector = Collector(client)
    client.subscribe(f"devices/{device}/ota", qos=0)
    client.subscribe(f"devices/{device}/state", qos=1)
    time.sleep(0.3)

    print(f"-> devices/{device}/cmd  {body}")
    client.publish(f"devices/{device}/cmd", body, qos=1)

    deadline = time.time() + args.wait
    seen = 0
    while time.time() < deadline:
        messages = collector.wait(count=seen + 1, timeout=2.0)
        if len(messages) <= seen:
            continue
        for topic, message in messages[seen:]:
            print(f"<- {topic}  {message}")
            if '"ota-validated"' in message or '"rejected"' in message:
                deadline = 0
        seen = len(messages)

    client.loop_stop()
    client.disconnect()


if __name__ == "__main__":
    main()
