#!/usr/bin/env bash
# Membuat PKI SIMULASI untuk uji mTLS (REQ-05): CA, sertifikat server, sertifikat per perangkat
# (unik, ECDSA P-256, masa berlaku 90 hari), CA palsu untuk uji serangan, dan registri D6 (seed).
# Semua keluaran ada di pki/out/ (di-.gitignore; JANGAN di-commit, Gitleaks akan memblokir).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="${1:-$HERE/out}"
umask 077
rm -rf "$OUT"; mkdir -p "$OUT"/{ca,server,devices,rogue}
ORG="Baraya Travel (SIMULASI)"

issue() { # <dir> <name> <CN> <EKU> <SAN|""> <days> <ca-dir>
  local dir=$1 name=$2 cn=$3 eku=$4 san=$5 days=$6 ca=$7 ext
  openssl ecparam -name prime256v1 -genkey -noout -out "$dir/$name.key" 2>/dev/null
  openssl req -new -key "$dir/$name.key" -subj "/O=$ORG/CN=$cn" -out "$dir/$name.csr"
  ext="$(mktemp)"
  printf 'basicConstraints=CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=%s\n' "$eku" > "$ext"
  [ -n "$san" ] && printf 'subjectAltName=%s\n' "$san" >> "$ext"
  openssl x509 -req -in "$dir/$name.csr" -CA "$ca/ca.crt" -CAkey "$ca/ca.key" -CAcreateserial \
    -days "$days" -sha256 -extfile "$ext" -out "$dir/$name.crt" 2>/dev/null
  rm -f "$ext" "$dir/$name.csr"
}
make_ca() { # <dir> <CN>
  openssl ecparam -name prime256v1 -genkey -noout -out "$1/ca.key" 2>/dev/null
  openssl req -new -x509 -key "$1/ca.key" -sha256 -days 3650 -subj "/O=$ORG/CN=$2" \
    -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
    -addext "keyUsage=critical,keyCertSign,cRLSign" -out "$1/ca.crt"
}
fp() { openssl x509 -in "$1" -outform DER | openssl dgst -sha256 -hex | awk '{print $NF}'; }

make_ca "$OUT/ca" "Baraya Device CA"
make_ca "$OUT/rogue" "Rogue CA (penyerang)"
issue "$OUT/server" server baraya.local serverAuth "DNS:baraya.local,DNS:localhost,IP:127.0.0.1" 365 "$OUT/ca"

# Perangkat 0001/0002 aktif, 0003 akan dicabut di registri, 0004 bertanda tangan CA sah tapi TIDAK terdaftar.
for n in 0001 0002 0003 0004; do
  issue "$OUT/devices" "BRY-TRK-$n" "BRY-TRK-$n" clientAuth "" 90 "$OUT/ca"
done
# Sertifikat palsu: CN sama dengan perangkat sah, tetapi ditandatangani CA penyerang.
issue "$OUT/rogue" "BRY-TRK-0001" "BRY-TRK-0001" clientAuth "" 90 "$OUT/rogue"

# Registri D6 (seed): sidik jari SHA-256 sertifikat, status, dan pengikatan perangkat <-> kendaraan.
{
  printf '[\n'
  printf '  {"device_id":"BRY-TRK-0001","vehicle_id":"VHC-001","status":"active","fingerprint_sha256":"%s"},\n' "$(fp "$OUT/devices/BRY-TRK-0001.crt")"
  printf '  {"device_id":"BRY-TRK-0002","vehicle_id":"VHC-002","status":"active","fingerprint_sha256":"%s"},\n' "$(fp "$OUT/devices/BRY-TRK-0002.crt")"
  printf '  {"device_id":"BRY-TRK-0003","vehicle_id":"VHC-003","status":"revoked","fingerprint_sha256":"%s"}\n' "$(fp "$OUT/devices/BRY-TRK-0003.crt")"
  printf ']\n'
} > "$OUT/registry.json"

echo "PKI simulasi dibuat di: $OUT"
echo "  CA          : ca/ca.crt"
echo "  Server      : server/server.{crt,key}  (SAN: baraya.local, localhost, 127.0.0.1)"
echo "  Perangkat   : devices/BRY-TRK-000{1..4}.{crt,key}  (0003 = dicabut, 0004 = tidak terdaftar)"
echo "  Registri D6 : registry.json"
