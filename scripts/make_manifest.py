#!/usr/bin/env python3
"""
Build ota/manifest.json from a compiled firmware image and copy the image into
ota/firmware/ so the HTTPS server can hand it out.

    python scripts/make_manifest.py --bin build\\esp32.esp32.esp32\\esp32-node01.ino.bin --version 1.1.0

The SHA-256 printed here is the value the device compares against after the
download. If the file changes by one byte, the device refuses to install it.
"""
import argparse
import datetime
import hashlib
import json
import pathlib
import shutil


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True, help="the .bin exported by Arduino IDE")
    ap.add_argument("--version", required=True, help="firmware version inside that .bin, e.g. 1.1.0")
    ap.add_argument("--device", default="esp32-node-01")
    ap.add_argument("--host", default="192.168.137.1", help="laptop IP that serves HTTPS")
    ap.add_argument("--port", type=int, default=8443)
    ap.add_argument("--out-dir", default="ota")
    args = ap.parse_args()

    src = pathlib.Path(args.bin)
    if not src.is_file():
        raise SystemExit(f"no such file: {src}")
    data = src.read_bytes()
    digest = hashlib.sha256(data).hexdigest()

    out_dir = pathlib.Path(args.out_dir)
    fw_dir = out_dir / "firmware"
    fw_dir.mkdir(parents=True, exist_ok=True)
    name = f"{args.device}-{args.version}.bin"
    dst = fw_dir / name
    shutil.copyfile(src, dst)

    manifest = {
        "device": args.device,
        "version": args.version,
        "file": f"firmware/{name}",
        "url": f"https://{args.host}:{args.port}/firmware/{name}",
        "sha256": digest,
        "size": len(data),
        "built_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    print(f"image   : {dst} ({len(data)} bytes)")
    print(f"sha256  : {digest}")
    print(f"manifest: {out_dir / 'manifest.json'}")
    print()
    print("Now publish the OTA command with:  python tools\\send_ota.py")


if __name__ == "__main__":
    main()
