#!/usr/bin/env bash
# DAST: OWASP ZAP baseline terhadap stack yang sedang berjalan (ci/dast-up.sh).
# Baseline = spider + pemeriksaan pasif atas setiap respons (header, cookie, kebocoran informasi).
# Tidak mengirim payload serangan, jadi aman dijalankan di setiap PR.
# Aturan gerbang ada di ci/zap-rules.tsv: FAIL memblokir pipeline, WARN hanya dilaporkan.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

# Dipin ke digest (versi yang lulus di run #79). Cara update: lihat baris "image ZAP:" di log job dast
# setelah mencoba versi baru, lalu ganti digest di bawah dalam satu PR yang direview.
ZAP_DIGEST="sha256:9624669db72f54d86c4b46a7064518bd9bf79d8c61a4c31befa9923489f328af"
IMAGE="${ZAP_IMAGE:-ghcr.io/zaproxy/zaproxy:stable@${ZAP_DIGEST}}"
TARGET="${ZAP_TARGET:-https://127.0.0.1/}"

mkdir -p reports
cp ci/zap-rules.tsv reports/zap-rules.tsv
chmod 777 reports                      # ZAP di dalam container berjalan sebagai UID 1000

docker pull --quiet "$IMAGE"
echo "image ZAP: $(docker image inspect --format '{{index .RepoDigests 0}}' "$IMAGE")"

set +e
docker run --rm --network host -v "$PWD/reports:/zap/wrk:rw" "$IMAGE" \
  zap-baseline.py -t "$TARGET" -c zap-rules.tsv -I -m 2 \
  -r zap-report.html -J zap-report.json -w zap-report.md
rc=$?
set -e

if [ -n "${GITHUB_STEP_SUMMARY:-}" ] && [ -f reports/zap-report.md ]; then
  { echo "## DAST (OWASP ZAP baseline)"; echo; cat reports/zap-report.md; } >> "$GITHUB_STEP_SUMMARY"
fi

case "$rc" in
  0) echo "ZAP: tidak ada temuan FAIL" ;;
  1) echo "ZAP: ada temuan FAIL (lihat log di atas dan artefak zap-report)" >&2 ;;
  *) echo "ZAP: gagal dijalankan (kode $rc)" >&2 ;;
esac
exit "$rc"
