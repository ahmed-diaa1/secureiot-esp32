# SecureIoT — ESP32 node with MQTT over TLS, mutual authentication and secure OTA

A complete, working IoT node built around an ESP32 DevKit: temperature and
humidity telemetry, a relay you can switch from a dashboard, and firmware
updates that only install when their SHA-256 matches. Every connection is
mutually authenticated with X.509 certificates, every client is limited to its
own topics by an ACL, and every command carries a counter so it cannot be
replayed.

It runs on Windows with Mosquitto and Node-RED. No Docker, no paid services,
no cloud account.

> Phase 1 university project — Elsewedy University of Technology, Network &
> Cyber Security. Team: Mohamed Ahmed Goda, Amir Karem Elsayed, Ahmed Diaa,
> Abdullah Mohamed Hussain, Mohamed Essam Mohamed Hassnein.

---

## What it does

| Capability | How |
|---|---|
| Live telemetry | DHT22 on GPIO4, published every 5 s to `sensors/esp32-node-01/telemetry` |
| Remote relay | Command on `devices/esp32-node-01/cmd`, state echoed back on `.../state` |
| Encrypted transport | MQTT over TLS 1.2 on port 8883 only; 1883 has no listener at all |
| Mutual authentication | One X.509 certificate per device; the broker refuses any client without one |
| Least privilege | `broker/acl.conf`: each certificate may only touch its own topics |
| Secure OTA | HTTPS download, SHA-256 check, version check, self-test, automatic rollback |
| Replay protection | Monotonic counter persisted in NVS + ±120 s timestamp window |
| Intrusion alerts | Log watcher sends a Telegram message on a failed handshake |
| Threat model | STRIDE table in [`docs/STRIDE.md`](docs/STRIDE.md) |

---

## Hardware

| Part | Notes |
|---|---|
| ESP32 DevKit V1 (Type-C) | the node |
| DHT22 module **MD-400** | 3 pins, pull-up resistor already on the module — no external 10 kΩ |
| Relay module **MD-305** (5 V, 1 channel) | usually active-low; `RELAY_ACTIVE_LOW` in `config.h` flips it |
| Breadboard 400 points + jumper wires | |
| 2 × 5 mm LED + 220–330 Ω resistor | the test load, so nothing mains-voltage is involved |
| A laptop | runs the broker, the OTA server and the dashboard |

BME280 is supported as an alternative sensor (`SENSOR_TYPE SENSOR_BME280`), but
the project is built and tested for the DHT22 above.

## Wiring

![Wiring diagram](docs/wiring-diagram.png)

| Component pin | ESP32 pin | Note |
|---|---|---|
| DHT22 VCC | 3V3 | |
| DHT22 DATA | GPIO4 | module has the pull-up |
| DHT22 GND | GND | |
| Relay VCC | VIN (5 V) | |
| Relay IN | GPIO26 | active-low on MD-305 |
| Relay GND | GND | |
| Load | VIN → 330 Ω → LED → NO → COM → GND | LED lights when the relay closes |

**Checking the relay polarity in 30 seconds:** power the module, then touch the
IN wire to GND. A click means active-low, which is the default
(`RELAY_ACTIVE_LOW 1`). If your board is the opposite kind, set it to `0`.

---

## Repository layout

```
esp32-node01/     ESP32 firmware for the Arduino IDE (not ESP-IDF)
broker/           mosquitto.conf, acl.conf, and an insecure lab config for the demo
scripts/          certificates, cert embedding, OTA server, manifest, log watcher, .bat helpers
tools/            command-line clients: send commands, replay, connect without a cert, wrong topic
nodered/          Node-RED dashboard flow
tests/            hardware-free test suite: broker policy, device simulator, OTA server
docs/             English + Arabic guides, wiring diagram, threat model, attack lab, screenshots
ci/               GitHub Actions workflow (kept here, see ci/README.md)
```

## Quick start

**1. Certificates** (needs `openssl`; Git for Windows ships one)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\gen-certs.ps1 -BrokerIp 192.168.137.1
python scripts\embed_certs.py --device esp32-node-01
```

**2. Broker**

```powershell
scripts\run-broker.bat
```

**3. Firmware** — open `esp32-node01/esp32-node01.ino`, set the Wi-Fi name and
the laptop IP in `config.h`, then select *ESP32 Dev Module* with partition
scheme **Minimal SPIFFS (1.9MB APP with OTA)** and upload.

**4. Dashboard**

```bash
npm install -g --unsafe-perm node-red
cd %USERPROFILE%\.node-red && npm install node-red-dashboard
node-red
```

Import `nodered/secureiot-flow.json`, point the broker and TLS nodes at your
paths, deploy, open `http://localhost:1880/ui`.

**5. OTA**

```powershell
python scripts\make_manifest.py --bin esp32-node01\build\esp32.esp32.esp32\esp32-node01.ino.bin --version 1.1.0
scripts\run-ota-server.bat
python tools\send_ota.py
```

Full step-by-step guides: [`docs/README.md`](docs/README.md) (Arabic) and
[`docs/CODE_EXPLAINED.md`](docs/CODE_EXPLAINED.md) (code walkthrough, Arabic,
also as PDF).

---

## Security design

| Control | Where it lives | What it stops |
|---|---|---|
| TLS 1.2, port 8883 only | `broker/mosquitto.conf` | passive sniffing of credentials and sensor data |
| `require_certificate true` | `broker/mosquitto.conf` | any client that has no certificate signed by our CA |
| Device verifies the broker | `tls.setCACert(CA_CERT)` in `esp32-node01.ino` | man-in-the-middle / fake broker |
| `use_identity_as_username` + `acl.conf` | `broker/acl.conf` | a device reading or writing another device's topics |
| Command counter + timestamp | `esp32-node01/replay.h` | replayed or stale commands |
| SHA-256 + version check | `esp32-node01/ota.h` | tampered or downgraded firmware |
| Boot self-test + rollback | `esp32-node01.ino` | a bad image that cannot connect |
| Least-privilege OTA server | `scripts/ota_server.py` | nothing else is exposed on 8443 |

Threat model and residual risks: [`docs/STRIDE.md`](docs/STRIDE.md).
Attack walkthrough: [`docs/ATTACK-LAB.md`](docs/ATTACK-LAB.md).

---

## Verified results

Everything below was produced by running the code in this repository. The
images are captured terminal output from those runs.

### The test suite — 4/4 checks pass

```
python tests/run_tests.py
```

![End-to-end security tests](docs/screenshots/01-tests.png)

A client without a certificate never finishes the handshake, an authenticated
command is executed, the same command sent twice is refused as a replay, and a
publish outside the certificate's scope is denied by the ACL.

### A replayed command is refused

![Replay attack](docs/screenshots/02-replay.png)

The first frame runs (`"ok": true`); the identical bytes sent again are
answered with `"reason": "replay"` because `seq` did not advance.

### No client certificate, no connection

![TLS handshake refused](docs/screenshots/07-broker-tls.png)

`peer did not return a certificate` — the handshake dies before a single MQTT
byte is exchanged.

### Tampered firmware is rejected

![Tampered firmware](docs/screenshots/03-ota-tamper.png)

The OTA server flips one byte while the manifest keeps the original hash, so
the computed SHA-256 no longer matches and the image is never installed.

### OTA server over HTTPS

![OTA server](docs/screenshots/04-ota-server.png)

The manifest and the image are served with the certificate signed by our own
CA, and the downloaded bytes hash to the value in the manifest.

### Firmware compiles

![Firmware build](docs/screenshots/05-compile.png)

`arduino-cli` with ESP32 core 4.0.0, partition scheme `min_spiffs`:
1,135,865 bytes of flash (57%) and 52 KB of RAM (15%). The BME280 /
active-high variant builds too.

### Certificates and chain verification

![Certificates](docs/screenshots/06-certs.png)

`openssl verify` accepts the server, device and dashboard certificates, and the
device certificate carries `clientAuth` with `DNS:esp32-node-01`.

---

## What is verified, and what still needs the board

| Item | Status |
|---|---|
| Firmware compiles for ESP32 (DHT22 and BME280 variants) | **verified** |
| CA, broker, dashboard and device certificates + chain | **verified** |
| mTLS: no certificate → handshake refused | **verified** |
| ACL: publish outside the certificate scope → denied | **verified** |
| Replay protection: second identical command refused | **verified** |
| OTA: hash match, hash mismatch, TLS certificate check | **verified** |
| Real Mosquitto on Windows, real DHT22 readings, relay click | **needs the board / a Windows host** |
| Flashing a new image and watching the rollback | **needs the board** |
| Wireshark capture of plaintext vs TLS | **needs the network** |
| Node-RED flow import | **not screenshotted** — the JSON is validated, but no live Node-RED was available while preparing this repo |

The broker policy tests run against `tests/test_broker.py`, a small MQTT broker
that applies the same rules as `broker/mosquitto.conf` and `broker/acl.conf`
(client certificate required, certificate CN as username, identical ACL). The
Mosquitto configuration itself follows the official directive reference and is
used on the Windows host.

---

## Limitations and next steps

- **No signed images.** SHA-256 proves the image was not changed in transit; it
  does not stop a compromised OTA server from serving its own image with a
  matching hash. Phase 2: ECDSA signature verified with a public key inside the
  firmware.
- **Rollback is application level.** Arduino-ESP32 does not enable
  `CONFIG_APP_ROLLBACK_ENABLE`, so the firmware stores the previous partition in
  NVS and switches back when the self-test fails. An image that crashes before
  reaching that code will not roll back by itself.
- **No certificate lifecycle management** (CRL/OCSP). Revoking a device means
  removing its ACL block and issuing a new CA.
- **Secure Boot v2 and flash encryption** are deliberately out of scope: they
  burn eFuses irreversibly.

---

## License

MIT — see [LICENSE](LICENSE).
