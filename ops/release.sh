#!/usr/bin/env bash
# Deploy satu versi (commit) dengan rollback otomatis.
#   ops/release.sh <git-ref>      deploy versi tertentu (dipakai job deploy di CI)
#   ops/release.sh --rollback     kembali ke versi sebelum versi yang sedang berjalan
#
# Alur: backup DB -> checkout -> build -> tag image dengan SHA -> migrasi -> compose up --wait
#       -> smoke test. Bila langkah setelah build gagal, aplikasi otomatis kembali ke versi
#       sebelumnya memakai image yang sudah ditag (tanpa build ulang).
# Migrasi database tidak dibalik otomatis; pulihkan dengan ops/restore-db.sh bila perlu.
set -euo pipefail
# Skrip ini melakukan git checkout ke versi lain; jalankan dari salinan agar isinya tidak berubah di tengah jalan.
if [ -z "${BARAYA_RELEASE_COPY:-}" ]; then
  tmp="$(mktemp)"; cp "$0" "$tmp"
  BARAYA_RELEASE_COPY=1 exec bash "$tmp" "$@"
fi
cd "$(git rev-parse --show-toplevel)"
STATE="${BARAYA_STATE:-/opt/baraya/state}"
HEALTH_URL="${BARAYA_HEALTH_URL:-https://127.0.0.1/api/health}"
mkdir -p "$STATE"
log() { printf '[release %s] %s\n' "$(date +%H:%M:%S)" "$*"; }

images() { docker compose config --images | sort -u | grep ':local$' || true; }
tag_images() { for img in $(images); do docker tag "$img" "${img%:local}:$1"; done; }
use_images() { # pakai image bertag SHA sebagai :local; gagal bila ada yang belum pernah dibuat
  for img in $(images); do docker image inspect "${img%:local}:$1" >/dev/null 2>&1 || return 1; done
  for img in $(images); do docker tag "${img%:local}:$1" "$img"; done
}
smoke() {
  docker compose up -d --remove-orphans --wait --wait-timeout 120 &&
  curl -fsk --max-time 10 "$HEALTH_URL" >/dev/null
}
activate() { # <sha> : jalankan versi yang image-nya sudah ada
  git checkout -q --detach "$1"
  use_images "$1" || { log "image $1 belum ada, build ulang"; docker compose build; tag_images "$1"; }
  smoke
}

[ -z "$(git status --porcelain --untracked-files=no)" ] || { log "working tree tidak bersih, dibatalkan"; exit 1; }
current="$(cat "$STATE/current" 2>/dev/null || true)"

if [ "${1:-}" = "--rollback" ]; then
  target="$(cat "$STATE/previous" 2>/dev/null || true)"
  [ -n "$target" ] || { log "tidak ada versi sebelumnya"; exit 1; }
  log "rollback manual: ${current:-?} -> $target"
  activate "$target" || { log "rollback GAGAL, periksa: docker compose ps / logs"; exit 1; }
  echo "$target" > "$STATE/current"; echo "${current:-}" > "$STATE/previous"
  log "berjalan: $target"; exit 0
fi

ref="${1:?pemakaian: ops/release.sh <git-ref> | --rollback}"
target="$(git rev-parse --verify "$ref^{commit}")"
log "deploy ${current:-<pertama>} -> $target"
[ -n "$current" ] && ops/backup-db.sh "pra-${target:0:7}"
git checkout -q --detach "$target"
docker compose build ${BARAYA_BUILD_FLAGS---pull --no-cache}
tag_images "$target"

if docker compose up -d --wait --wait-timeout 120 db &&
   docker compose run --rm migrate &&
   smoke; then
  [ -n "$current" ] && [ "$current" != "$target" ] && echo "$current" > "$STATE/previous"
  echo "$target" > "$STATE/current"
  log "berhasil: $target"
  exit 0
fi

log "deploy GAGAL (healthcheck/migrasi/smoke test)"
[ -n "$current" ] || { log "tidak ada versi sebelumnya untuk rollback"; exit 1; }
log "rollback otomatis ke $current"
if activate "$current"; then
  log "rollback berhasil; aplikasi kembali ke $current. Periksa apakah migrasi versi baru perlu dipulihkan (ops/restore-db.sh)."
else
  log "rollback GAGAL, tangani manual (lihat docs/sop-insiden.md)"
fi
exit 1
