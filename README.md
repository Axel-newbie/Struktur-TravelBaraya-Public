# Baraya Travel

![ci](https://github.com/Axel-newbie/Struktur-TravelBaraya-Public/actions/workflows/ci.yml/badge.svg)

Dashboard pemantau pool dan armada travel, lengkap dengan pipeline keamanan di CI. Tugas Besar DevSecOps, Telkom University, oleh Axel-newbie dan FrostyCB. Repo ini dibuka sebagai contoh belajar untuk adik tingkat.

Isinya: frontend Next.js (`apps/web`), API Laravel (`apps/api`), PostgreSQL, Nginx sebagai proxy dan WAF, log terpusat (Alloy dan Loki), dashboard Grafana, simulator pelacak GPS (`iot-sim`), dan delapan gerbang keamanan di GitHub Actions.

## Prasyarat

Linux atau WSL2 (Ubuntu 24.04) dengan Docker dan Docker Compose, Git, Node.js LTS beserta npm, Python 3, OpenSSL, dan curl.

## Menyalakan stack di laptop

```bash
git clone https://github.com/Axel-newbie/Struktur-TravelBaraya-Public.git
cd Struktur-TravelBaraya-Public
export COMPOSE_PROJECT_NAME=baraya-lab
export DAST_DIR=$HOME/baraya-lab        # secret dan sertifikat uji disimpan di sini
(cd apps/web && npm ci && npm run build)
bash ci/dast-up.sh
```

Skrip membuat secret dan sertifikat baru, membangun image, menjalankan migrasi, lalu menunggu semua service sehat. Kalau berhasil, tampil `stack siap: https://127.0.0.1/`. Peramban akan memperingatkan sertifikat karena dibuat sendiri; untuk lab, lanjutkan saja.

- Sertifikat hanya berlaku sehari.
- Grafana ada di `https://127.0.0.1/grafana/`, pengguna `admin`, password di `$DAST_DIR/secrets/grafana_admin_password.txt`.
- Password akun aplikasi awal ada di `$DAST_DIR/secrets/seed_passwords.txt`. <!-- TODO-UJI: cek akun dan alur login -->
- Secret ini hanya untuk lab, jangan dipakai di server sungguhan. Rotasi dan penanganan secret: [docs/sop-insiden.md](docs/sop-insiden.md).

Mematikan dan mengulang:

```bash
docker compose stop        # data tetap ada
docker compose down -v     # hapus stack beserta datanya
```

Selalu `docker compose down -v` sebelum menjalankan `ci/dast-up.sh` lagi: secret dibuat baru tiap kali, sedangkan password database lama tetap tersimpan di volume. Jangan memakai `docker volume prune`.

## Uji

```bash
pip install pre-commit && pre-commit install   # blokir commit yang memuat secret
bash ci/run-zap.sh                              # DAST, laporan di reports/zap-report.html
```

<!-- TODO-UJI: bash ci/gitleaks-selftest.sh dan python3 ci/check_compose_policy.py --selftest -->

Aturan dan alur DAST: [docs/dast.md](docs/dast.md).

## Peta direktori

| Topik | Posisi |
|---|---|
| SAST (Semgrep) | [ci/semgrep_gate.py](ci/semgrep_gate.py), [ci/tool-versions.env](ci/tool-versions.env) |
| SCA (Trivy) | [apps/api/composer.lock](apps/api/composer.lock), [apps/web/package-lock.json](apps/web/package-lock.json) |
| Secrets | [.gitleaks.toml](.gitleaks.toml), [ci/run-gitleaks.sh](ci/run-gitleaks.sh), [ci/git-hooks/](ci/git-hooks/) |
| Image scanning | [.trivyignore.yaml](.trivyignore.yaml), [infra/](infra/) (Dockerfile tiap service) |
| Hardening dan policy | [ci/check_compose_policy.py](ci/check_compose_policy.py), [docker-compose.yml](docker-compose.yml) |
| Jaringan, WAF, role database | [infra/proxy/](infra/proxy/), [infra/db/init/](infra/db/init/) |
| Gerbang CI | [.github/workflows/ci.yml](.github/workflows/ci.yml), [.github/CODEOWNERS](.github/CODEOWNERS) |
| DAST (ZAP) | [ci/run-zap.sh](ci/run-zap.sh), [ci/zap-rules.tsv](ci/zap-rules.tsv), [ci/dast-up.sh](ci/dast-up.sh) |
| Log terpusat | [infra/alloy/](infra/alloy/), [infra/loki/](infra/loki/), [docs/monitoring.md](docs/monitoring.md) |
| Dashboard dan alert | [infra/grafana/](infra/grafana/) |
| Insiden, backup, rollback | [docs/sop-insiden.md](docs/sop-insiden.md), [ops/](ops/) |
| Simulator IoT | [iot-sim/](iot-sim/), [docs/iot-sim.md](docs/iot-sim.md), [docs/telemetry-contract.md](docs/telemetry-contract.md) |

## Membaca hasil CI

Delapan gerbang jalan paralel: Secret scan (Gitleaks), SAST (Semgrep), Policy desain (compose), IaC scan (Checkov), Build image + scan (Trivy), SCA (Trivy), Uji keamanan perangkat IoT, dan DAST (ZAP baseline). Satu merah berarti merah.

Job `deploy` selalu berstatus Skipped di repo ini: ia butuh variabel `DEPLOY_ENABLED` dan runner self-hosted `baraya-demo`. Itu disengaja, bukan galat.

Pengecualian kerentanan yang belum ada perbaikannya ditulis di [.trivyignore.yaml](.trivyignore.yaml), masing-masing dengan alasan dan tanggal kedaluwarsa (31 Des 2026). Setelah tanggal itu CI memerah sampai pengecualiannya ditinjau, biasanya dengan menaikkan versi image Grafana, Alloy, atau Loki.

## Batasan

- WAF Nginx hanya memeriksa URL dan User-Agent, bukan isi body, dan tidak ada IDS seperti Suricata atau Snort.
- DAST hanya baseline pasif tanpa login; scan aktif dan terautentikasi belum ada.
- Secret disimpan sebagai berkas (Docker secrets), belum memakai secret manager seperti Vault.
- Belum ada SBOM, penandatanganan image, atau provenance.
- Penerima syslog di Alloy tidak berautentikasi.

## Berkontribusi

Perubahan lewat pull request dan CI harus hijau sebelum merge. Jangan commit `.env`, secret, atau sertifikat. <!-- TODO: nyalakan branch protection supaya kalimat ini benar -->

## Lisensi

<!-- TODO: pilih lisensi dan tambahkan berkas LICENSE -->
