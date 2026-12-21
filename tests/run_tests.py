#!/usr/bin/env python3
"""
End-to-end check of the security policy, no hardware needed:

    python tests/run_tests.py

Starts the test broker (TLS + mandatory client certificate + ACL), runs the
same tools you would use against the real broker, and reports what happened.
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from test_broker import Broker  # noqa: E402

PY = sys.executable
CERTS = str(ROOT / "certs")
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if detail and not ok:
        for line in str(detail).strip().splitlines()[-6:]:
            print(f"      {line}")


def run(args, timeout=40):
    proc = subprocess.run([PY] + args, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    return proc.stdout + proc.stderr


def main():
    broker = Broker(CERTS, 8883)
    threading.Thread(target=broker.serve_forever, daemon=True).start()
    print("[test] broker up on 127.0.0.1:8883 (mTLS required)\n")

    out = run(["tools/no_cert_connect.py", "--host", "127.0.0.1", "--certs", CERTS])
    check("a client without a certificate is refused at the handshake", "REFUSED" in out, out)

    state = pathlib.Path(tempfile.gettempdir()) / "secureiot-sim-state.json"
    if state.exists():
        state.unlink()
    sim = subprocess.Popen([PY, "tests/device_sim.py", "--host", "127.0.0.1", "--certs", CERTS,
                            "--state-file", str(state)], cwd=ROOT,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    time.sleep(2.5)

    out = run(["tools/send_command.py", "--host", "127.0.0.1", "--certs", CERTS, "--cmd", "ping"])
    check("an authenticated command is executed",
          '"ok":true' in out.replace(" ", "") or '"ok": true' in out, out)

    out = run(["tools/replay_command.py", "--host", "127.0.0.1", "--certs", CERTS])
    check("the same command sent twice is refused as a replay",
          "replay protection works" in out, out)

    out = run(["tools/wrong_topic.py", "--host", "127.0.0.1", "--certs", CERTS])
    check("the ACL blocks a publish outside the certificate scope", "ACL blocked" in out, out)

    sim.terminate()
    try:
        sim.wait(3)
    except subprocess.TimeoutExpired:
        sim.kill()
    broker.close()

    passed = sum(1 for _, ok in RESULTS if ok)
    print(f"\n{passed}/{len(RESULTS)} checks passed")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
