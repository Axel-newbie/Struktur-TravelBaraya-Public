# Baraya Travel: Pengaman CI/CD (Gitleaks) dan Simulator Tracker IoT

Paket ini mengimplementasikan dua hal yang sudah tergambar di Bab 2.1 laporan:
**pipeline CI/CD** (Repo Git → CI scan secret + SAST → build image + scan Trivy → deploy `compose up`)
dan **tracker GPS** (ESP32 + modul GPS + modem 4G, mTLS port 8443).
Semua gerbang diuji sebelum dipakai (TDD): gerbang yang tidak bisa menangkap pelanggaran akan gagal sendiri.

## 1. Peta ke desain dan threat model

| Tahap pada PDF | Job / berkas | Tool (versi dipin) | Threat terkait (nomor di JSON final) |
|---|---|---|---|
| CI scan: secret | `secret-scan`, `.gitleaks.toml` | Gitleaks 8.30.1 | #168 signing key bocor, #43, #162 secret MFA bocor |
| CI scan: SAST | `sast`, `ci/semgrep_gate.py` | Semgrep 1.183.0 | #17 injeksi, #113 SQLi (Open), [ID-7] |
| (invarian desain) | `compose-policy`, `ci/check_compose_policy.py` | skrip Python | REQ-02 (db terisolasi), hardening 4 service |
| Build image: scan | `image-scan` | Trivy 0.76.1 | kerentanan image + secret di layer |
| Deploy: compose up | `deploy` (hanya push ke `main`) | Docker Compose | secret runtime di luar repo |
| Tracker GPS (mTLS) | `iot-sim/`, job `iot-sim` | stdlib Python + openssl | [ID-2], [ID-10], #227, #228, #233, #234, #237 |

## 2. Isi paket

```
.github/workflows/ci.yml      pipeline (5 gerbang paralel -> deploy)
.gitleaks.toml                aturan bawaan + 5 aturan khusus proyek
ci/                           install-tools.sh (SHA-256 dipin), run-gitleaks.sh, gitleaks-selftest.sh,
                              check_compose_policy.py, semgrep_gate.py, git-hooks/pre-commit
iot-sim/                      pki/gen_pki.sh, tracker_sim.py, mock_ingest.py, run_scenarios.py, routes/
```

## 3. Mulai cepat (Linux / WSL2)

```bash
ci/install-tools.sh gitleaks                 # ke ~/.local/bin (pastikan ada di PATH)
git config core.hooksPath ci/git-hooks       # blokir commit yang memuat secret
ci/gitleaks-selftest.sh                      # buktikan aturan benar-benar menangkap
python3 ci/check_compose_policy.py --selftest

bash iot-sim/pki/gen_pki.sh                  # PKI simulasi (jangan di-commit)
python3 iot-sim/run_scenarios.py             # 20 skenario normal + serangan
python3 iot-sim/mock_ingest.py &             # server uji di :8443
python3 iot-sim/tracker_sim.py --duration 60 --interval-moving 2 --no-latency
```

## 4. Gerbang CI: apa yang memblokir

| Job | Gagal bila |
|---|---|
| `secret-scan` | self-test aturan gagal, ada secret pada commit baru, atau di working tree. Riwayat penuh dipindai tiap Senin. |
| `sast` | ada temuan Semgrep severity **ERROR** (WARNING hanya dilaporkan) |
| `compose-policy` | compose melanggar invarian desain (non-root, read-only FS, `cap_drop: ALL`, batas CPU/RAM, `backend` internal, hanya `proxy` publish 443/8443, secret literal di env, file secret di dalam repo) |
| `image-scan` | misconfig Dockerfile/compose HIGH/CRITICAL, atau kerentanan HIGH/CRITICAL yang sudah ada perbaikannya, atau secret di layer image |
| `iot-sim` | salah satu dari 20 skenario perangkat gagal |
| `deploy` | hanya jalan di push ke `main` setelah semua gerbang lulus; butuh approval environment `demo`; menolak jalan bila file secret hilang atau izinnya bukan 600 |

Praktik yang dipakai: izin token `contents: read`; `persist-credentials: false`; nilai `github.*` masuk lewat
`env:` (bukan interpolasi di `run:`); `actions/checkout` dan `upload-artifact` dipin ke SHA commit; Gitleaks dan Trivy
**tidak** memakai action pihak ketiga, hanya binary rilis resmi dengan SHA-256 dipin; `--redact` agar nilai secret
tidak tercetak di log.

## 5. Gitleaks

Aturan khusus (`.gitleaks.toml`): `.env` ter-commit, file kunci (`*.key`, `*.p12`, `secrets/`, `pki/out/`),
secret literal di compose/Dockerfile, password di connection string PostgreSQL, secret JWT literal (REQ-03).
Pola aman tidak memicu: `*_FILE=/run/secrets/...`, `${VAR}`, `os.environ[...]`, `CHANGE_ME`.
Pengecualian satu baris: `# gitleaks:allow` (wajib disertai alasan saat review).

**Jika secret sempat ter-commit**, menghapus commit tidak cukup:
1. Anggap sudah bocor: **rotasi** secret-nya (kunci JWT, sandi DB; sertifikat perangkat: revoke di D6).
2. Setelah rotasi, bersihkan riwayat (`git filter-repo`) dan force-push hanya bila perlu.
3. Catat sidik jari temuan di `.gitleaksignore` hanya untuk false-positive, bukan untuk secret asli.

**Pengaturan repo (manual, tidak bisa lewat file):** branch protection pada `main` (wajib PR + review, wajib status check
`secret-scan`, `sast`, `compose-policy`, `image-scan`, `iot-sim`, larang force-push); environment `demo` dengan required
reviewer; aktifkan secret scanning/push protection bawaan GitHub bila tersedia untuk repo Anda.

**Runner self-hosted (laptop server demo):** hanya job `deploy` yang memakainya dan hanya pada push ke `main`.
Jangan pernah mengarahkan job `pull_request` ke runner ini; repo publik + fork + self-hosted runner = eksekusi kode orang asing di laptop Anda.

**Update tool:** ganti versi + SHA-256 di `ci/tool-versions.env` dalam satu commit yang direview.

## 6. Simulator tracker

Yang disimulasikan: kendaraan mengikuti rute (akselerasi, batas kecepatan, berhenti di rest area); modul GPS
menghasilkan kalimat **NMEA** (GGA + RMC, checksum, jitter, HDOP, kehilangan fix) yang di-parse firmware;
modem 4G bisa putus sehingga paket **tertahan lalu dikirim berurutan** (`buf=true`) dengan backoff + jitter dan
`Retry-After`; kirim lewat **mTLS TLS 1.3** dengan sertifikat unik per perangkat (90 hari). Titik rute adalah aproksimasi,
bukan geometri jalan asli.

### Kontrak telemetri (USULAN: belum tertulis di PDF, sepakati dengan yang membuat API)

`POST https://<host>:8443/api/v1/telemetry`, JSON ≤ 2 KB, bidang ketat (bidang tak dikenal ditolak):
`v, boot_id, seq, ts (UTC ISO ms), lat, lon, spd_kmh, hdg, sats, hdop, fix (0|1|2), batt_pct`, opsional `buf`, `device_id`.
**Identitas perangkat tidak dipercaya dari payload**: diambil dari sertifikat; bila `device_id` ada dan berbeda → 403.
Kode: 202 diterima, 400 skema/rentang, 401 sertifikat dicabut/tak terdaftar, 403 id tak cocok, 409 replay,
413 terlalu besar, 422 anomali (lompatan > 220 km/jam, timestamp di luar jendela, di luar wilayah, tanpa fix), 429 rate limit.
Jendela timestamp: ±120 dtk (live), 30 menit bila `buf=true`.

### Skenario uji dan threat yang diuji (`python3 iot-sim/run_scenarios.py --list`)

| Skenario | Yang diuji | Threat |
|---|---|---|
| `replay`, `old_seq`, `stale_ts`, `future_ts` | anti-replay dan jendela waktu | #57, #234, [ID-2] |
| `teleport`, `outside_area` | kewajaran lompatan dan wilayah | #234 (Open) |
| `no_client_cert`, `wrong_ca` | perangkat palsu ditolak di handshake | [ID-10], #56, #227 |
| `revoked_cert`, `unregistered_cert` | cek registri D6 | #228, #256, #245 |
| `tls12_downgrade` | TLS < 1.3 ditolak | #228 |
| `id_spoof` | ID dari sertifikat, bukan payload | #233, #259 |
| `bad_schema`, `out_of_range`, `oversized` | validasi skema dan ukuran | #116, #238, #237 |
| `flood` | rate limit per perangkat | #27, #60, #106, #255, [ID-5] |
| `buffered_ok`, `firmware_*` | store-and-forward dan integrasi firmware | (positif) |

Menguji server SUNGGUHAN (Nginx + api): `python3 iot-sim/run_scenarios.py --target <host>:8443 [--lenient]`.
Skenario yang butuh state server bersih dilewati; `--lenient` menerima kode 4xx apa pun sebagai "ditolak".

### Catatan integrasi dengan Nginx (desain: "teruskan sidik jari cert")

- Variabel `$ssl_client_fingerprint` pada Nginx adalah **SHA-1**. Registri D6 di mock memakai SHA-256; sepakati satu
  format. Opsi: teruskan `$ssl_client_escaped_cert` lalu hitung SHA-256 di api (verifikasi di versi Nginx Anda).
- Teruskan juga `$ssl_client_verify` (harus `SUCCESS`) dan timpa semua header identitas dengan `proxy_set_header`
  agar klien tidak bisa memalsukannya; api hanya boleh dijangkau dari `proxy` (sesuai diagram network).

## 7. Batasan (jujur)

- Tidak ada Docker di lingkungan pembuatan, jadi **`check_compose_policy.py` diuji dengan struktur JSON dari `docker compose config --format json`
  yang dibuat tangan** (selftest 15 pelanggaran terdeteksi), bukan dengan compose asli Anda. Jalankan sekali dan sesuaikan bila format berbeda.
- Gitleaks (selftest, pin SHA-256, installer), actionlint, simulator, dan 20 skenario **sudah dijalankan**. Job Semgrep, Trivy,
  dan deploy **belum bisa dijalankan** di sini (butuh registry/daemon Docker); versi dipin dan sintaks workflow lolos actionlint.
  Nama paket aturan Semgrep (`p/jwt`, `p/sql-injection`, `p/dockerfile`) perlu dikonfirmasi saat run pertama.
- Pin SHA-256 melindungi dari tarball yang diganti, bukan dari rilis yang memang berbahaya. Pin dibuat dari unduhan saat ini.
- PKI simulasi memakai ECDSA P-256 perangkat lunak; ini tidak menguji secure boot / flash encryption pada ESP32 asli.
- CI/CD sendiri belum ada di DFD threat model; bila dosen bertanya, pipeline (secret, runner, registry) adalah permukaan serangan tersendiri.
