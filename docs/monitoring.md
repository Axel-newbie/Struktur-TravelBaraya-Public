# Monitoring dengan Grafana

Grafana menampilkan dashboard keamanan dan armada dari tabel `audit_log`, `gps_positions`, `trackers`, `vehicles`, dan `pools`, lalu memicu alert ketika ada lonjakan event keamanan. Grafana dibuka lewat proxy di `https://localhost/grafana/`.

## Rancangan keamanan

| Keputusan | Alasan |
|---|---|
| Grafana tidak mempublikasikan port; diakses lewat proxy di `/grafana/` | Aturan compose-policy: hanya `proxy` yang boleh membuka port (REQ-02) |
| Grafana berada di network `frontend` dan `backend` | Proxy menjangkau Grafana lewat `frontend`; Grafana menjangkau database lewat `backend`. `db` tetap hanya di `backend` |
| Akun database `grafana_ro` baca-saja | `default_transaction_read_only = on`, `statement_timeout = 10s`, dan SELECT hanya pada lima tabel di atas. Tabel `users` (hash password, secret MFA) tidak diberikan |
| Password admin dan password database dari Docker secrets | Tidak ada password di compose atau di repositori |
| Pendaftaran pengguna dan akses anonim dimatikan | Hanya admin yang bisa masuk |
| Image turunan `infra/grafana/Dockerfile` (dipin digest) yang hanya menyisakan plugin datasource PostgreSQL; unduhan plugin saat start dimatikan (`GF_PLUGINS_PREINSTALL_DISABLED`) | Plugin bawaan yang tidak dipakai membawa library dengan kerentanan HIGH (Trivy). Menghapusnya mengecilkan attack surface; tidak ada kode yang diunduh tanpa dipindai |
| Container non-root (UID 472), read-only, `cap_drop: ALL`, dibatasi 0,5 CPU dan 384 MB | Sama dengan service lain; lolos compose-policy |
| Dashboard, datasource, dan alert diprovisioning dari berkas | Konfigurasi monitoring ikut direview lewat PR (*monitoring as code*) dan tidak bisa diubah dari UI |

## Berkas

| Berkas | Isi |
|---|---|
| `docker-compose.yml` | Service `grafana`, secret `grafana_admin_password` dan `grafana_db_password`, volume `grafana-data` |
| `infra/proxy/default.conf` | `location /grafana/` di listener HTTPS staf |
| `infra/db/init/02-grafana-ro.sh` | Membuat akun `grafana_ro` (idempoten) |
| `apps/api/database/migrations/2026_11_22_000001_grant_grafana_read.php` | Memberi SELECT pada lima tabel ke `grafana_ro` |
| `infra/grafana/provisioning/datasources/postgres.yaml` | Datasource PostgreSQL |
| `infra/grafana/provisioning/dashboards/baraya.yaml` | Pemuat dashboard dari `infra/grafana/dashboards/` |
| `infra/grafana/dashboards/baraya-keamanan.json` | Dashboard keamanan |
| `infra/grafana/dashboards/baraya-armada.json` | Dashboard armada |
| `infra/grafana/provisioning/alerting/baraya-rules.yaml` | Tiga aturan alert |

## Menyalakan

1. Buat dua secret baru (sekali saja):

```bash
openssl rand -base64 24 | tr -d '\r\n' > "$BARAYA_SECRETS/grafana_admin_password.txt"
openssl rand -base64 24 | tr -d '\r\n' > "$BARAYA_SECRETS/grafana_db_password.txt"
chmod 644 "$BARAYA_SECRETS"/grafana_*.txt
grep -lU $'\r' "$BARAYA_SECRETS"/grafana_*.txt   # harus kosong; kalau ada nama berkas, buat ulang
```

2. Buat akun database `grafana_ro`.
   - Database baru (volume `dbdata` belum ada): skrip init berjalan otomatis saat `db` pertama kali dibuat.
   - Database yang sudah ada: skrip init tidak berjalan lagi, jadi jalankan manual setelah `db` dibuat ulang dengan secret barunya:

```bash
docker compose up -d --force-recreate db
docker compose exec -T db bash /docker-entrypoint-initdb.d/02-grafana-ro.sh
```

3. Jalankan migrasi untuk memberi hak SELECT, lalu nyalakan Grafana dan muat ulang proxy:

```bash
docker compose run --rm migrate
docker compose up -d grafana
docker compose up -d --force-recreate proxy
```

4. Buka `https://localhost/grafana/`, login sebagai `admin` dengan password dari `grafana_admin_password.txt`, lalu buka folder Baraya.

## Dashboard

Baraya - Keamanan (diperbarui setiap 10 detik):

- Jumlah login gagal, akses lintas pool ditolak, perangkat ditolak, dan telemetri ditolak pada rentang waktu yang dipilih.
- Grafik event keamanan per menit.
- Daftar alert yang sedang aktif.
- Alasan penolakan (misalnya `dicabut`, `tidak_terdaftar`), IP dengan login gagal terbanyak, dan 50 event audit terakhir.

Baraya - Armada:

- Jumlah kendaraan, tracker aktif, paket diterima, dan paket yang dikirim ulang setelah sinyal putus.
- Peta posisi terakhir setiap kendaraan. Peta dasar diambil dari internet, jadi browser perlu terhubung ke internet.
- Status kendaraan (berjalan, berhenti, offline) dengan aturan yang sama seperti `/api/v1/fleet`.
- Paket telemetri per menit per tracker, dan registri perangkat.

## Alert

| Alert | Kondisi | Tingkat |
|---|---|---|
| Lonjakan perangkat ditolak | Lebih dari 5 `device_ditolak` dalam 5 menit | high |
| Lonjakan login gagal | Lebih dari 10 `login_gagal` dalam 5 menit | medium |
| Percobaan akses lintas pool | Ada `bola_ditolak` dalam 5 menit | high |

Alert dievaluasi setiap menit dan tampil di panel Alert aktif. Contact point (email, Telegram, dan lainnya) belum dipasang.

## Membuktikan alert bekerja

Login gagal berulang. Jeda 5 detik membuat request tetap di bawah rate limit login proxy (20 per menit), sehingga semuanya tercatat sebagai `login_gagal`:

```bash
for i in $(seq 1 12); do curl -sk -o /dev/null -w "%{http_code} " https://localhost/api/login -H 'Content-Type: application/json' -d '{"email":"x@baraya.local","password":"salah"}'; sleep 5; done; echo
```

Perangkat ditolak berulang (perlu langkah "Mengirim ke aplikasi Baraya" di `docs/iot-sim.md`):

```bash
for i in $(seq 1 6); do python3 iot-sim/tracker_sim.py --device BRY-TRK-0003 --duration 2 --interval-idle 2 --no-latency; done
```

Dalam satu sampai dua menit, alert berpindah ke status Firing di panel Alert aktif.

## Log terpusat (Loki)

Log keamanan dari proxy dan Laravel dikumpulkan di Loki dan dibuka di Grafana (dashboard Baraya - Log).

```
proxy (nginx) --syslog UDP 1514 (RFC 3164)--> alloy --HTTP--> loki <-- grafana
php (Laravel) --syslog UDP 1515 (RFC 5424)--> alloy
```

| Komponen | Berkas | Catatan |
|---|---|---|
| Loki 3.7.10 | `infra/loki/loki.yaml` | Satu proses, penyimpanan di volume `loki-data`, retensi 7 hari. Hanya di network `backend` |
| Grafana Alloy 1.22.0 | `infra/alloy/config.alloy` | Penerima syslog UDP; label `job` (nginx/laravel), `app` (proxy/laravel), `level` |
| nginx proxy | `infra/proxy/default.conf` | Log akses JSON (`baraya_json`) ke stdout dan ke Alloy, plus `error_log` level warn |
| Laravel | `apps/api/config/logging.php` | Channel `loki` (Monolog `SyslogUdpHandler`); `LOG_STACK=stderr,loki` di compose |
| Grafana | `provisioning/datasources/loki.yaml`, `dashboards/baraya-log.json`, `provisioning/alerting/baraya-log-rules.yaml` | Datasource `baraya-loki`, dashboard Baraya - Log, alert lonjakan blokir WAF |

Kenapa syslog dan bukan membaca log semua container: cara umum (Promtail/Alloy dengan `docker.sock`, atau membaca `/var/lib/docker/containers` sebagai root) melanggar compose-policy, dan logging driver Loki butuh plugin di Docker host serta port ke host. Dengan syslog, semua service tetap non-root, read-only, tanpa port ke host, dan tanpa akses ke Docker.

Contoh query di Grafana (Explore, datasource Baraya Loki):

```
{job="nginx"} | json | waf="1"                                  # request yang diblokir WAF
{job="nginx"} | json | status="429"                             # kena rate limit
sum by (ip) (count_over_time({job="nginx"} | json | status=~"4.." [15m]))
{job="laravel", level=~"warning|error"}                          # peringatan dan error aplikasi
```

Membuktikan alur log bekerja (setelah `docker compose up -d`):

```bash
for i in $(seq 1 25); do curl -sk -o /dev/null -A sqlmap https://localhost/; done
```

Dalam satu menit, panel "Request diblokir WAF" bertambah 25 dan alert "Lonjakan request diblokir WAF" (lebih dari 20 dalam 5 menit) berubah ke Firing.

## Keterbatasan

- Loki baru menerima log proxy dan Laravel. Log PostgreSQL dan Grafana masih hanya di `docker compose logs`.
- Penerima syslog di Alloy tidak berautentikasi; container lain di network `frontend`/`backend` bisa mengirim log palsu. Risiko ini diterima karena kedua network hanya berisi service Baraya.
- Image Loki dan Alloy masih dirujuk dengan tag; perlu dipin ke digest seperti image lain.
- Belum ada contact point notifikasi.
- CVE-2026-78661 (`golang.org/x/net/html`, DoS) masih ada di plugin PostgreSQL bawaan Grafana 13.3.1 dan dikecualikan di `.trivyignore.yaml` (dibatasi ke berkas plugin itu, kedaluwarsa 31 Desember 2026). Plugin ini tidak mem-parse HTML dari pengguna. Hapus pengecualian setelah image Grafana memuat `x/net` 0.62.0 atau lebih baru.
- Versi image Grafana perlu diperbarui berkala; gerbang Trivy akan menolak versi yang punya kerentanan HIGH/CRITICAL.
