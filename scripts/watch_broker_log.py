#!/usr/bin/env python3
"""
Watch the broker log and send a Telegram alert on a failed handshake or a
refused connection. This is the "intrusion alert" item on slide 9.

    python scripts/watch_broker_log.py --log logs\\broker.log --token 123:ABC --chat-id 123456789

Without --token/--chat-id it still prints the alerts, it just does not send
them, so you can test it before creating a bot.
"""
import argparse
import datetime
import pathlib
import re
import sys
import time
import urllib.parse
import urllib.request

PATTERNS = [
    (re.compile(r"not authoris|Not authoriz|not authorized", re.I), "اتصال مرفوض: شهادة غير مسموحة أو ACL"),
    (re.compile(r"Bad socket|OpenSSL Error|SSL routines|error:14", re.I), "فشل مصافحة TLS"),
    (re.compile(r"error:.*certificate|unknown ca|alert bad certificate", re.I), "شهادة مرفوضة"),
]

COOLDOWN_S = 60


def send_telegram(token: str, chat_id: str, text: str) -> None:
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        with urllib.request.urlopen(url, data=data, timeout=10) as resp:
            if resp.status != 200:
                print(f"[telegram] HTTP {resp.status}", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001 - we never want the watcher to die
        print(f"[telegram] failed: {exc}", file=sys.stderr)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", default="logs/broker.log")
    ap.add_argument("--token", default="")
    ap.add_argument("--chat-id", default="")
    args = ap.parse_args()

    path = pathlib.Path(args.log)
    while not path.is_file():
        print(f"waiting for {path} ...")
        time.sleep(2)

    last_alert: dict[str, float] = {}
    print(f"watching {path} for failed handshakes and refused connections")
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        fh.seek(0, 2)  # start at the end: old lines are not new attacks
        while True:
            line = fh.readline()
            if not line:
                time.sleep(0.5)
                continue
            for pattern, label in PATTERNS:
                if pattern.search(line):
                    now = time.time()
                    if now - last_alert.get(label, 0) < COOLDOWN_S:
                        break
                    last_alert[label] = now
                    stamp = datetime.datetime.now().strftime("%H:%M:%S")
                    message = f"[SecureIoT] {label} - {stamp}\n{line.strip()[:300]}"
                    print(message)
                    if args.token and args.chat_id:
                        send_telegram(args.token, args.chat_id, message)
                    break


if __name__ == "__main__":
    main()
