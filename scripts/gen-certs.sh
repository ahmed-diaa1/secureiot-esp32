#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# SecureIoT - Phase 1 : certificate authority and certificates
# This is the same openssl command set as scripts/gen-certs.ps1 (Windows).
# Use it on Linux/macOS/Git-Bash, or to check the commands by hand.
#
#   ./scripts/gen-certs.sh                        # CA + broker + dashboard + esp32-node-01
#   ./scripts/gen-certs.sh esp32-node-02          # one more device certificate
# ---------------------------------------------------------------------------
set -euo pipefail

DEVICE="${1:-esp32-node-01}"
BROKER_IP="${2:-192.168.137.1}"
OUT="certs"
mkdir -p "$OUT"

make_client() {
  local name="$1"
  openssl genrsa -out "$OUT/${name}.key" 2048 2>/dev/null
  openssl req -new -key "$OUT/${name}.key" -out "$OUT/${name}.csr" \
    -subj "/C=EG/O=SecureIoT Lab/CN=${name}"
  cat > "$OUT/${name}.ext" <<EXT
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=clientAuth
subjectAltName=DNS:${name}
EXT
  openssl x509 -req -in "$OUT/${name}.csr" -CA "$OUT/ca.crt" -CAkey "$OUT/ca.key" \
    -CAcreateserial -out "$OUT/${name}.crt" -days 825 -sha256 -extfile "$OUT/${name}.ext" 2>/dev/null
  rm -f "$OUT/${name}.csr" "$OUT/${name}.ext"
}

subj_ca="/C=EG/ST=Cairo/L=Cairo/O=SecureIoT Lab/CN=SecureIoT-Lab Root CA"

if [ ! -f "$OUT/ca.crt" ]; then
  echo "[1/4] root CA (ca.key must never leave this machine)"
  openssl genrsa -out "$OUT/ca.key" 2048 2>/dev/null
  openssl req -x509 -new -key "$OUT/ca.key" -sha256 -days 3650 -out "$OUT/ca.crt" \
    -subj "$subj_ca" \
    -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
    -addext "keyUsage=critical,keyCertSign,cRLSign" \
    -addext "subjectKeyIdentifier=hash"

  echo "[2/4] broker / OTA server certificate (serverAuth)"
  openssl genrsa -out "$OUT/server.key" 2048 2>/dev/null
  openssl req -new -key "$OUT/server.key" -out "$OUT/server.csr" \
    -subj "/C=EG/O=SecureIoT Lab/CN=secureiot-broker"
  cat > "$OUT/server.ext" <<EXT
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=IP:${BROKER_IP},IP:127.0.0.1,DNS:localhost,DNS:mosquitto.local,DNS:secureiot-broker
EXT
  openssl x509 -req -in "$OUT/server.csr" -CA "$OUT/ca.crt" -CAkey "$OUT/ca.key" \
    -CAcreateserial -out "$OUT/server.crt" -days 825 -sha256 -extfile "$OUT/server.ext" 2>/dev/null
  rm -f "$OUT/server.csr" "$OUT/server.ext"

  echo "[3/4] dashboard client certificate (clientAuth, CN=dashboard)"
  make_client dashboard
else
  echo "[1/4] CA already exists, reusing certs/ca.crt"
fi

echo "[4/4] device certificate (clientAuth, CN=${DEVICE})"
make_client "$DEVICE"

echo
echo "--- what was created ---"
for f in ca.crt server.crt dashboard.crt "${DEVICE}.crt"; do
  [ -f "$OUT/$f" ] && openssl x509 -in "$OUT/$f" -noout -subject -issuer -enddate \
    -fingerprint -sha256 | sed "s|^|$f: |"
done
echo
echo "Next: python scripts/embed_certs.py --device ${DEVICE}"
