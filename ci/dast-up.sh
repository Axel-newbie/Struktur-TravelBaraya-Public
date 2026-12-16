#!/usr/bin/env bash
# Menyalakan stack Baraya untuk DAST, di runner CI atau di laptop (Linux/WSL).
# Secret dan sertifikat dibuat baru setiap kali di folder sementara, tidak pernah dipakai di luar uji ini.
# Butuh: docker compose, openssl, dan apps/web/out (hasil `npm run build` di apps/web).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

[ -d apps/web/out ] || { echo "apps/web/out belum ada: jalankan 'npm ci && npm run build' di apps/web" >&2; exit 1; }

BASE="${DAST_DIR:-$(mktemp -d)}"
export BARAYA_SECRETS="$BASE/secrets" BARAYA_CERTS="$BASE/certs"
mkdir -p "$BARAYA_SECRETS" "$BARAYA_CERTS"
chmod 700 "$BARAYA_SECRETS" "$BARAYA_CERTS"
umask 022

acak() { openssl rand -base64 24 | tr -d '\r\n'; }
s="$BARAYA_SECRETS"
for f in db_password app_rw_password grafana_admin_password grafana_db_password; do
  acak > "$s/$f.txt"
done
printf 'base64:%s' "$(openssl rand -base64 32 | tr -d '\r\n')" > "$s/app_key.txt"
printf 'admin=%s\noperator=%s\nagen=%s\n' "$(acak)" "$(acak)" "$(acak)" > "$s/seed_passwords.txt"
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$s/jwt_private.pem" 2>/dev/null
openssl pkey -in "$s/jwt_private.pem" -pubout -out "$s/jwt_public.pem"

sertifikat() { # nama-berkas CN
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 1 \
    -subj "/CN=$2" -addext "subjectAltName=DNS:localhost,IP:127.0.0.1" \
    -keyout "$BARAYA_CERTS/$1.key" -out "$BARAYA_CERTS/$1.crt" 2>/dev/null
}
sertifikat tls localhost
sertifikat mtls_server localhost
sertifikat device_ca "Baraya DAST Device CA"
rm -f "$BARAYA_CERTS/device_ca.key"   # proxy hanya butuh sertifikat CA; tidak ada tracker di uji ini
chmod 644 "$s"/* "$BARAYA_CERTS"/*

# langkah CI berikutnya (log, docker compose down) butuh lokasi yang sama
if [ -n "${GITHUB_ENV:-}" ]; then
  { echo "BARAYA_SECRETS=$BARAYA_SECRETS"; echo "BARAYA_CERTS=$BARAYA_CERTS"; } >> "$GITHUB_ENV"
fi

docker compose build
docker compose up -d --wait --wait-timeout 180 db
docker compose run --rm migrate
docker compose up -d --wait --wait-timeout 240

for _ in $(seq 1 30); do
  if curl -fsk -o /dev/null https://127.0.0.1/api/health; then echo "stack siap: https://127.0.0.1/"; exit 0; fi
  sleep 2
done
echo "stack tidak merespons di https://127.0.0.1/api/health" >&2
docker compose ps
exit 1
