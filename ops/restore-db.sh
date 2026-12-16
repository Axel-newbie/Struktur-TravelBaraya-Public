#!/usr/bin/env bash
# Pulihkan database dari backup. DESTRUKTIF: isi database sekarang diganti.
#   ops/restore-db.sh <file.dump>
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
f="${1:?pemakaian: ops/restore-db.sh <file.dump>}"
[ -s "$f" ] || { echo "berkas tidak ada atau kosong: $f" >&2; exit 1; }
read -r -p "Database 'baraya' akan DIGANTI dengan $f. Ketik PULIHKAN untuk lanjut: " ok
[ "$ok" = "PULIHKAN" ] || { echo "dibatalkan"; exit 1; }
ops/backup-db.sh sebelum-restore >/dev/null      # jaring pengaman
docker compose stop php grafana
docker compose exec -T db pg_restore -U app_owner -d baraya --clean --if-exists --no-owner --exit-on-error < "$f"
docker compose up -d --wait --wait-timeout 120 php grafana
echo "database dipulihkan dari $f"
