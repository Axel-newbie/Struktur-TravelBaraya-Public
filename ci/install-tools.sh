#!/usr/bin/env bash
# Pasang tool keamanan dengan versi + SHA-256 yang dipin (ci/tool-versions.env).
# Pemakaian: ci/install-tools.sh gitleaks [trivy] [semgrep]
# Tanpa action pihak ketiga: binary diunduh dari rilis resmi lalu diverifikasi hash-nya.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=ci/tool-versions.env
. "$HERE/tool-versions.env"

BIN_DIR="${TOOLS_BIN_DIR:-${RUNNER_TEMP:-$HOME/.local}/bin}"
mkdir -p "$BIN_DIR"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT

fetch_verify() { # url sha256 file
  curl -fsSL --retry 3 --retry-delay 2 -o "$3" "$1"
  echo "$2  $3" | sha256sum -c - >/dev/null \
    || { echo "GAGAL: SHA-256 tidak cocok untuk $1" >&2; exit 1; }
}

install_gitleaks() {
  local f="$WORK/gitleaks.tgz"
  fetch_verify "https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz" "$GITLEAKS_SHA256" "$f"
  tar -xzf "$f" -C "$BIN_DIR" gitleaks
}
install_trivy() {
  local f="$WORK/trivy.tgz"
  fetch_verify "https://github.com/aquasecurity/trivy/releases/download/v${TRIVY_VERSION}/trivy_${TRIVY_VERSION}_Linux-64bit.tar.gz" "$TRIVY_SHA256" "$f"
  tar -xzf "$f" -C "$BIN_DIR" trivy
}
install_semgrep() {
  python3 -m venv "$BIN_DIR/../semgrep-venv"
  "$BIN_DIR/../semgrep-venv/bin/pip" install --quiet --disable-pip-version-check "semgrep==${SEMGREP_VERSION}"
  ln -sf "$BIN_DIR/../semgrep-venv/bin/semgrep" "$BIN_DIR/semgrep"
}

[ $# -ge 1 ] || { echo "pemakaian: $0 gitleaks|trivy|semgrep ..." >&2; exit 2; }
for t in "$@"; do
  case "$t" in
    gitleaks) install_gitleaks ;;
    trivy)    install_trivy ;;
    semgrep)  install_semgrep ;;
    *) echo "tool tidak dikenal: $t" >&2; exit 2 ;;
  esac
  echo "terpasang: $t -> $BIN_DIR"
done
if [ -n "${GITHUB_PATH:-}" ]; then echo "$BIN_DIR" >> "$GITHUB_PATH"; fi
