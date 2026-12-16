#!/usr/bin/env bash
set -euo pipefail
OUT="${1:-/opt/baraya/certs}"
if [ -e "$OUT/tls.crt" ]; then
  echo "sudah ada: $OUT/tls.crt (hapus dulu kalau mau buat ulang)"; exit 1
fi
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes \
  -days 90 -subj "/CN=localhost" \
  -addext "subjectAltName=DNS:localhost,IP:127.0.0.1" \
  -keyout "$OUT/tls.key" -out "$OUT/tls.crt"
chmod 644 "$OUT/tls.crt" "$OUT/tls.key"
echo "OK: $OUT"
