#!/usr/bin/env bash
# Backup database Baraya (pg_dump format custom) ke luar repo.
#   ops/backup-db.sh [label]
# Hasil: $BARAYA_BACKUPS/baraya-<waktu>-<label>.dump ; menyimpan 10 backup terakhir.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
BACKUPS="${BARAYA_BACKUPS:-/opt/baraya/backups}"
KEEP="${BARAYA_BACKUP_KEEP:-10}"
label="${1:-manual}"
mkdir -p "$BACKUPS"; chmod 700 "$BACKUPS"
out="$BACKUPS/baraya-$(date +%Y%m%d-%H%M%S)-${label}.dump"
umask 077
docker compose exec -T db pg_dump -U app_owner -d baraya -Fc > "$out.tmp"
[ -s "$out.tmp" ] || { rm -f "$out.tmp"; echo "backup kosong, dibatalkan" >&2; exit 1; }
mv "$out.tmp" "$out"
# shellcheck disable=SC2012  # nama berkas dibuat skrip ini sendiri
ls -1t "$BACKUPS"/baraya-*.dump | tail -n +"$((KEEP + 1))" | xargs -r rm -f
echo "$out"
