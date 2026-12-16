#!/usr/bin/env bash
# Uji gerbang (TDD): pastikan aturan Gitleaks BENAR-BENAR menangkap secret dan tidak ribut
# untuk pola aman. Semua "secret" dibuat acak saat runtime di folder sementara, jadi skrip ini
# sendiri tidak membawa secret apa pun.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CFG="$ROOT/.gitleaks.toml"
command -v gitleaks >/dev/null || { echo "gitleaks belum terpasang" >&2; exit 2; }
command -v openssl  >/dev/null || { echo "openssl diperlukan" >&2; exit 2; }
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT

rand()  { head -c 256 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c "$1"; }
mkrepo(){ git init -q "$1"; git -C "$1" config user.email t@example.invalid; git -C "$1" config user.name selftest; }
commit(){ git -C "$1" add -A -f; git -C "$1" commit -qm "$2"; }

scan() { # <mode:git|dir> <target> <report>   -> echo exit code
  local rc=0
  gitleaks "$1" --config "$CFG" --no-banner --no-color --redact --exit-code 1 \
    --report-format json --report-path "$3" "$2" >/dev/null 2>&1 || rc=$?
  echo "$rc"
}
rules() { python3 - "$1" <<'PY'
import json,sys
try: d=json.load(open(sys.argv[1])) or []
except Exception: d=[]
print(" ".join(sorted({x["RuleID"] for x in d})))
PY
}

# ---------- kasus POSITIF: harus tertangkap ----------
POS="$TMP/pos"; mkrepo "$POS"
mkdir -p "$POS/src" "$POS/pki/out/devices"
printf 'JWT_SECRET=%s\n' "$(rand 40)" > "$POS/.env"
printf 'services:\n  db:\n    image: postgres:16\n    environment:\n      POSTGRES_PASSWORD: %s\n' "$(rand 20)" > "$POS/docker-compose.yml"
openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out "$POS/pki/out/devices/dev.key" 2>/dev/null
printf 'DATABASE_URL = "postgresql://baraya:%s@db:5432/baraya"\n' "$(rand 18)" > "$POS/src/db.py"
printf 'JWT_SECRET = "%s"\n' "$(rand 32)" > "$POS/src/auth.py"
printf 'TOKEN = "ghp_%s"\n' "$(rand 36)" > "$POS/src/ci.py"
commit "$POS" "positif"

EXPECT="baraya-env-file-committed baraya-compose-plaintext-secret baraya-key-material-file private-key baraya-db-url-password baraya-jwt-signing-secret github-pat"
fail=0
for mode in git dir; do
  rc="$(scan "$mode" "$POS" "$TMP/pos-$mode.json")"
  found="$(rules "$TMP/pos-$mode.json")"
  [ "$rc" = "1" ] || { echo "GAGAL [$mode]: exit code $rc (seharusnya 1 = kebocoran terdeteksi)"; fail=1; }
  for r in $EXPECT; do
    # mode dir tidak melihat riwayat git, tetapi path-rule & isi file tetap harus tertangkap
    case " $found " in *" $r "*) ;; *) echo "GAGAL [$mode]: aturan '$r' tidak menangkap apa pun"; fail=1;; esac
  done
  echo "positif [$mode] terdeteksi: $found"
done

# ---------- kasus NEGATIF: pola aman TIDAK boleh memicu ----------
NEG="$TMP/neg"; mkrepo "$NEG"; mkdir -p "$NEG/src"
printf 'JWT_SECRET=CHANGE_ME\nPOSTGRES_PASSWORD=CHANGE_ME\n' > "$NEG/.env.example"
cat > "$NEG/docker-compose.yml" <<'YML'
services:
  db:
    image: postgres:16
    environment:
      POSTGRES_PASSWORD_FILE: /run/secrets/db_password
  api:
    environment:
      JWT_KEY_FILE: /run/secrets/jwt_key
      DATABASE_URL: postgresql://baraya:${DB_PASSWORD}@db:5432/baraya
YML
cat > "$NEG/src/auth.py" <<'PY'
import os
JWT_SECRET = os.environ["JWT_SECRET"]
# JWT_SECRET = "CHANGE_ME_please"
PY
printf 'Dokumentasi biasa tanpa secret.\n' > "$NEG/README.md"
commit "$NEG" "negatif"
for mode in git dir; do
  rc="$(scan "$mode" "$NEG" "$TMP/neg-$mode.json")"
  found="$(rules "$TMP/neg-$mode.json")"
  if [ "$rc" != "0" ] || [ -n "$found" ]; then
    echo "GAGAL [$mode] false-positive pada pola aman: rc=$rc aturan=[$found]"; fail=1
  else
    echo "negatif [$mode] bersih"
  fi
done

[ "$fail" = 0 ] && echo "SELFTEST GITLEAKS: LULUS" || { echo "SELFTEST GITLEAKS: GAGAL"; exit 1; }
