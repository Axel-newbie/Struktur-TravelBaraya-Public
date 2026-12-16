#!/usr/bin/env bash
# Jalankan Gitleaks dengan konfigurasi repo.
#   ci/run-gitleaks.sh range <base> <head>   # commit baru (PR / push)
#   ci/run-gitleaks.sh full                  # seluruh riwayat git
#   ci/run-gitleaks.sh staged                # file staged (pre-commit)
#   ci/run-gitleaks.sh tree                  # working tree saat ini
# --redact: nilai secret TIDAK dicetak ke log CI. Laporan JSON ke reports/gitleaks.json
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
command -v gitleaks >/dev/null || { echo "gitleaks belum terpasang: jalankan ci/install-tools.sh gitleaks" >&2; exit 2; }
mkdir -p reports
common=(--config .gitleaks.toml --redact --no-banner --no-color --verbose --exit-code 1
        --report-format json --report-path reports/gitleaks.json)
mode="${1:-full}"
case "$mode" in
  range)
    base="${2:?base sha}"; head="${3:?head sha}"
    zero=0000000000000000000000000000000000000000
    if [ "$base" = "$zero" ] || ! git cat-file -e "${base}^{commit}" 2>/dev/null; then
      log_opts="--all"            # push pertama / force-push: pindai semua riwayat
    else
      log_opts="${base}..${head}"
    fi
    gitleaks git "${common[@]}" --log-opts="$log_opts" . ;;
  full)   gitleaks git "${common[@]}" --log-opts="--all" . ;;
  staged) gitleaks git "${common[@]}" --pre-commit --staged . ;;
  tree)   gitleaks dir "${common[@]}" . ;;
  *) echo "mode tidak dikenal: $mode" >&2; exit 2 ;;
esac
