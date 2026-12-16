# Baraya Travel

Dashboard pemantau pool. Tugas Besar DevSecOps, Telkom University.
Tim: Axel-newbie, FrostyCB.

## Aturan kerja
- Tidak push langsung ke main. Semua lewat pull request.
- Satu review dari teman sebelum merge.
- CI harus hijau sebelum merge.
- Jangan commit .env, secret, atau sertifikat.

## Keamanan & CI
Pipeline ada di `.github/workflows/ci.yml`: secret scan (Gitleaks) dan SAST (Semgrep) → policy compose →
build image + scan Trivy → uji simulator IoT → deploy `compose up`. Penjelasan lengkap: `docs/devsecops.md`.
DAST (OWASP ZAP baseline) terhadap aplikasi yang berjalan: `docs/dast.md`.

Sekali di laptop masing-masing (Linux/WSL2):
```bash
pip install pre-commit && pre-commit install   # blokir commit yang memuat secret
```

Variable repo (Settings > Secrets and variables > Actions > Variables):
- `REQUIRE_COMPOSE=true` setelah `docker-compose.yml` ada. Sebelum itu gerbang compose/image hanya memberi peringatan.
- `DEPLOY_ENABLED=true` setelah runner self-hosted `baraya-demo` terpasang.

## Operasional
- Respons insiden, rotasi secret, dan rollback: `docs/sop-insiden.md`.
- Deploy dengan rollback otomatis: `ops/release.sh <commit>`; kembali ke versi sebelumnya: `ops/release.sh --rollback`.
- Backup dan pemulihan database: `ops/backup-db.sh`, `ops/restore-db.sh`.
