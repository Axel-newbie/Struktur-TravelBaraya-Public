# DAST dengan OWASP ZAP

SAST (Semgrep) dan SCA (Trivy) memeriksa kode dan dependency sebelum aplikasi berjalan. DAST memeriksa aplikasi yang sedang berjalan dari luar, seperti yang dilihat penyerang: header HTTP, cookie, pesan error, dan konfigurasi proxy. Job `dast` di `.github/workflows/ci.yml` menjalankan OWASP ZAP baseline pada setiap PR dan push ke `main`, dan job `deploy` menunggu job ini lulus.

## Alur job

| Langkah | Berkas | Isi |
|---|---|---|
| Build frontend | `apps/web` | `npm ci` dan `npm run build` menghasilkan `apps/web/out` yang disajikan proxy |
| Nyalakan aplikasi | `ci/dast-up.sh` | Membuat secret dan sertifikat sekali pakai di folder sementara runner, build image, migrasi, lalu `docker compose up --wait` untuk semua service |
| ZAP baseline | `ci/run-zap.sh` | Menjalankan `zap-baseline.py` terhadap `https://127.0.0.1/` dari container ZAP |
| Laporan | artefak `zap-report` | `zap-report.html`, `.json`, `.md`; ringkasannya juga tampil di halaman run (Summary) |
| Bersih-bersih | | `docker compose down -v` |

Secret uji dibuat ulang setiap run dan hilang bersama runner, jadi tidak ada secret yang disimpan di GitHub.

Baseline hanya melakukan spider dan analisis pasif atas respons. ZAP tidak mengirim payload serangan, sehingga aman dijalankan di setiap PR dan tidak terhalang rate limit login.

## Aturan gerbang

Aturan ada di `ci/zap-rules.tsv`. FAIL memblokir pipeline, WARN hanya dilaporkan, dan aturan yang tidak tercantum dianggap WARN.

| Kelompok | Aturan FAIL |
|---|---|
| Header keamanan | Anti-clickjacking (10020), X-Content-Type-Options (10021), HSTS (10035), CSP (10038), Permissions-Policy (10063) |
| Cookie | HttpOnly (10010), Secure (10011), SameSite (10054) |
| Kebocoran informasi | Versi server (10036), X-Powered-By (10037), pesan debug (10023), data sensitif di URL (10024), error aplikasi (90022), CORS longgar (10098), autentikasi lemah (10105) |

Temuan yang diterima sebagai WARN:

| Aturan | Alasan |
|---|---|
| CSP `unsafe-inline` (10055) | Static export Next.js memuat script inline dan atribut `style`. Rencana: hash atau nonce untuk script inline |
| Anti-CSRF token (10202) | Login memakai `fetch` JSON dan JWT di header `Authorization`, bukan form dengan cookie sesi, jadi CSRF tidak berlaku |
| Komentar mencurigakan (10027) | Komentar di bundle JavaScript pihak ketiga |
| Isolasi Spectre (90004) | COEP belum dipasang karena belum ada kebutuhan `SharedArrayBuffer` |

## Header yang dipasang

Header dipasang di `infra/proxy/default.conf` (listener staf, port 443):

| Header | Nilai | Fungsi |
|---|---|---|
| `Strict-Transport-Security` | `max-age=31536000` | Browser selalu memakai HTTPS |
| `Content-Security-Policy` | `default-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`, dan lainnya | Membatasi sumber script, style, gambar, dan koneksi ke origin sendiri |
| `X-Frame-Options` | `DENY` | Mencegah clickjacking pada browser lama |
| `X-Content-Type-Options` | `nosniff` | Mencegah MIME sniffing |
| `Referrer-Policy` | `no-referrer` | URL tidak bocor ke situs lain |
| `Permissions-Policy` | kamera, mikrofon, lokasi, pembayaran, USB dimatikan | Fitur browser yang tidak dipakai dimatikan |
| `Cross-Origin-Opener-Policy`, `Cross-Origin-Resource-Policy` | `same-origin` | Isolasi dari origin lain |

Lokasi `/grafana/` memakai CSP yang lebih longgar (`object-src`, `base-uri`, `frame-ancestors`) karena UI Grafana memuat script sendiri.

## Menjalankan di laptop (WSL)

```bash
docker compose stop                       # matikan stack demo dulu (port 443 dan 8443); datanya tetap ada
export COMPOSE_PROJECT_NAME=baraya-dast   # stack uji memakai volume sendiri, terpisah dari data demo
(cd apps/web && npm ci && npm run build)
ci/dast-up.sh                             # secret sekali pakai, bukan secret di $BARAYA_SECRETS
ci/run-zap.sh                             # laporan di reports/zap-report.html
docker compose down -v                    # hanya menghapus volume baraya-dast
unset COMPOSE_PROJECT_NAME
docker compose start                      # nyalakan lagi stack demo
```

## Keterbatasan

- Belum ada scan aktif (`zap-full-scan`) dan scan terautentikasi untuk endpoint `/api/v1/*` yang butuh JWT. Rencananya dijalankan manual terhadap stack uji karena scan aktif mengirim payload serangan dan lama.
- Image ZAP dipin ke digest di `ci/run-zap.sh`, jadi versi alat tidak berubah tanpa review. Pembaruan ZAP dilakukan lewat PR yang mengganti `ZAP_DIGEST`; aturan 10116 (*ZAP is Out of Date*) akan mengingatkan kalau versinya sudah terlalu lama.
