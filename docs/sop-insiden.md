# SOP Respons Insiden dan Rollback

Dokumen ini menjelaskan apa yang dilakukan tim ketika terjadi insiden keamanan atau deploy yang gagal pada sistem Baraya Travel. Alurnya mengikuti empat fase NIST SP 800-61: persiapan; deteksi dan analisis; penahanan, pembersihan, dan pemulihan; serta tinjauan setelah insiden.

## 1. Peran

| Peran | Orang | Tugas |
|---|---|---|
| Penanggung jawab insiden | FrostyCB (Security dan Ops) | Memimpin respons, memutuskan tingkat keparahan, menulis laporan insiden |
| Aplikasi dan infrastruktur | Axel-newbie (Dev dan Infra) | Perbaikan kode, konfigurasi container, dan server |
| Penyetuju deploy | Anggota yang tidak membuat perubahan | Menyetujui environment `demo` di GitHub |

Jika penanggung jawab tidak dapat dihubungi, anggota lain mengambil alih. Komunikasi insiden dilakukan di grup tim, dan setiap insiden dicatat sebagai issue GitHub berlabel `insiden`.

## 2. Tingkat keparahan

| Tingkat | Contoh | Target mulai penahanan |
|---|---|---|
| P1 Kritis | Secret produksi bocor ke publik, akses tidak sah berhasil, layanan mati | 1 jam |
| P2 Tinggi | CVE CRITICAL pada service yang menghadap internet, tracker dicuri, alert akses lintas pool | 1 hari |
| P3 Sedang | Lonjakan login gagal tanpa login berhasil, CVE HIGH pada service internal | 3 hari |
| P4 Rendah | Temuan WARNING Semgrep, pengecualian Trivy mendekati kedaluwarsa | Sprint berikutnya |

Target di atas adalah kesepakatan tim untuk proyek ini.

## 3. Sumber deteksi

| Sumber | Yang terdeteksi |
|---|---|
| Gerbang CI (Gitleaks, Semgrep, SCA, Trivy, compose-policy, iot-sim) | Secret, kerentanan kode dan dependency, CVE image, konfigurasi menyimpang |
| Pipeline terjadwal (Senin 09.17 WIB) | Secret lama di riwayat git, CVE baru pada image yang tidak berubah |
| Alert Grafana | Lonjakan perangkat ditolak, lonjakan login gagal, akses lintas pool |
| Dashboard Grafana dan `/api/v1/audit` | Pola event audit, IP pelaku, alasan penolakan |
| Laporan manusia | Tracker hilang, secret terlihat di screenshot atau chat |

## 4. Alur umum

1. **Catat.** Buat issue `insiden`: waktu deteksi, sumber, gejala, dan tingkat keparahan awal.
2. **Analisis.** Pastikan insiden nyata (bukan false positive), tentukan komponen yang terdampak, dan kumpulkan bukti (log, screenshot, isi `audit_log`) sebelum mengubah apa pun.
3. **Tahan.** Hentikan dampak secepatnya, misalnya revoke sertifikat, rotasi secret, atau rollback.
4. **Bersihkan dan pulihkan.** Perbaiki penyebab lewat PR biasa sehingga tetap melewati semua gerbang, lalu deploy.
5. **Tinjau.** Isi laporan insiden (bagian 8) paling lambat tiga hari setelah selesai, dan perbarui threat model bila ditemukan ancaman baru.

Perubahan darurat tetap lewat pull request. Jangan push langsung ke `main` dan jangan melewati gerbang dengan `--no-verify`.

## 5. Playbook

### 5.1 Secret bocor

Pemicu: Gitleaks menemukan secret, secret terlihat di screenshot, log, atau chat, atau berkas secret ikut terunggah.

1. Anggap secret sudah diketahui orang lain, walaupun commit-nya sudah dihapus.
2. Buat secret baru dan **langsung terapkan ke komponen yang memakainya** (Tabel 5.1). Mengganti berkas saja tidak cukup untuk password database, karena PostgreSQL hanya membaca berkas secret saat volume pertama kali dibuat.
3. Setelah rotasi selesai, bersihkan riwayat git dengan `git filter-repo` bila secret ter-commit, koordinasikan force-push dengan anggota lain, lalu minta semua anggota clone ulang.
4. Periksa `audit_log` sejak waktu kebocoran untuk melihat apakah secret sempat dipakai.

Membuat secret baru (berlaku untuk semua secret berbasis teks). Pada Windows, `openssl` menulis akhir baris `\r\n`, sehingga `tr` harus membuang keduanya. Pengalaman uji Grafana menunjukkan satu karakter `\r` yang tertinggal membuat tiap komponen memperlakukan password secara berbeda.

```bash
secret_baru() {
  openssl rand -base64 24 | tr -d '\r\n' > "$1"
  chmod 644 "$1"
  if grep -qU $'\r' "$1"; then echo "MASIH ADA CR: $1"; else echo "ok: $1"; fi
}
```

Tabel 5.1 Cara rotasi per secret

| Secret | Langkah setelah berkas diganti |
|---|---|
| `app_rw_password.txt` | `ALTER ROLE app_rw` (lihat perintah di bawah), lalu `docker compose up -d --force-recreate php` |
| `db_password.txt` (`app_owner`) | `ALTER ROLE app_owner`; service `migrate` memakai berkas baru pada run berikutnya |
| `grafana_db_password.txt` | `ALTER ROLE grafana_ro`, lalu `docker compose up -d --force-recreate grafana` |
| `grafana_admin_password.txt` | `docker compose exec grafana grafana cli admin reset-admin-password "$(cat "$BARAYA_SECRETS/grafana_admin_password.txt")"` |
| `jwt_private.pem`, `jwt_public.pem` | Buat pasangan RSA baru, lalu recreate `php`. Semua token lama langsung tidak berlaku dan semua pengguna harus login ulang |
| `app_key.txt` | Ganti, lalu recreate `php` |
| `seed_passwords.txt` | Perbarui password akun contoh di tabel `users` |
| `tls.key`, `mtls_server.key` | Buat sertifikat baru, lalu recreate `proxy` |
| CA perangkat (`device_ca.crt` dan kuncinya) | Terbitkan ulang sertifikat semua tracker dan perbarui sidik jari di tabel `trackers`. Ini insiden P1 |

Menerapkan password baru ke database. Perintah membaca berkas yang sama yang dipakai container, sehingga isinya pasti sama:

```bash
docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U app_owner -d baraya -v pw="$(cat /run/secrets/app_rw_password)"' <<'SQL'
ALTER ROLE app_rw PASSWORD :'pw';
SQL
```

Ganti `app_rw` dan `app_rw_password` dengan `app_owner` dan `db_password`, atau `grafana_ro` dan `grafana_db_password`, sesuai akun yang dirotasi. Uji koneksinya dari container lain lewat network `backend`, bukan dari dalam container `db`, karena koneksi lokal di dalam container `db` diizinkan tanpa password (`trust`) dan akan selalu tampak berhasil.

### 5.2 Tracker dicuri atau dikloning

Pemicu: kendaraan melaporkan tracker hilang, alert lonjakan perangkat ditolak, atau dashboard menunjukkan satu tracker mengirim posisi yang melompat jauh (`implausible_jump`) atau paket berulang (`replay_or_duplicate`).

1. Cabut sertifikatnya. Mulai saat itu setiap koneksi dengan sertifikat tersebut ditolak dengan alasan `dicabut`:

```bash
docker compose exec -T db psql -U app_owner -d baraya -c \
  "UPDATE trackers SET status = 'revoked', updated_at = now() WHERE device_id = 'BRY-TRK-0001';"
```

2. Pastikan penolakan tercatat:

```bash
docker compose exec -T db psql -U app_owner -d baraya -c \
  "SELECT at, detail, ip FROM audit_log WHERE event = 'device_ditolak' ORDER BY at DESC LIMIT 10;"
```

3. Tandai rentang data yang perlu ditinjau, yaitu posisi yang diterima sejak waktu tracker diduga hilang:

```bash
docker compose exec -T db psql -U app_owner -d baraya -c \
  "SELECT ts, lat, lon, spd_kmh, buf FROM gps_positions WHERE device_id = 'BRY-TRK-0001' AND server_ts > '2026-11-22 08:00+07' ORDER BY ts;"
```

4. Terbitkan sertifikat baru untuk perangkat pengganti, daftarkan sidik jarinya di tabel `trackers`, lalu hubungkan ke kendaraan yang sama.
5. Jika ada indikasi kunci CA perangkat ikut bocor, lanjutkan sebagai rotasi CA (Tabel 5.1).

Kunci tracker tersimpan di flash ESP32 yang dilindungi secure boot dan flash encryption, tetapi serangan fisik tingkat lanjut masih mungkin (threat #227). Karena itu revoke cepat adalah kontrol utama.

### 5.3 CVE CRITICAL pada image yang sudah berjalan

Pemicu: job `image-scan` pada pipeline terjadwal atau PR gagal karena kerentanan baru pada image yang sedang dipakai.

1. Tentukan service dan paparannya. CVE di `proxy` (satu-satunya service yang menerima koneksi dari luar) diperlakukan P2 atau lebih tinggi. CVE di service internal seperti `php`, `db`, atau `grafana` dinilai dari apakah komponen rentannya bisa dicapai penyerang.
2. Cari versi perbaikan (kolom Fixed Version di laporan Trivy). Perbarui base image atau paket di Dockerfile, buat PR, dan deploy setelah semua gerbang lulus. Contoh nyata: run #15 (79 kerentanan pada image nginx) diperbaiki dengan menghapus modul nginx yang tidak dipakai lalu `apk upgrade`.
3. Jika perbaikan belum tersedia:
   - kurangi paparan, misalnya menghapus plugin atau modul yang rentan (seperti plugin bawaan Grafana yang dihapus di `infra/grafana/Dockerfile`), mematikan fitur, atau menambah aturan WAF;
   - bila masih tersisa, tambahkan pengecualian di `.trivyignore.yaml` yang dibatasi ke berkas yang rentan, disertai alasan (`statement`) dan tanggal kedaluwarsa (`expired_at`). Pengecualian wajib direview lewat PR.
4. Jangan menghapus `--exit-code 1` atau menurunkan ambang severity untuk meloloskan pipeline.

### 5.4 Alert Grafana menyala

Lonjakan login gagal (P3):

1. Buka dashboard Baraya - Keamanan, lihat panel IP dengan login gagal terbanyak dan 50 event terakhir.
2. Pastikan rate limit bekerja: percobaan beruntun dari satu IP harus mendapat HTTP 429.
3. Jika satu akun menjadi sasaran, ganti password akun tersebut. Jika satu IP terus menyerang, tambahkan `deny <IP>;` pada blok server listener staf di `infra/proxy/default.conf` lewat PR darurat, lalu recreate `proxy`.
4. Jika ada `login_berhasil` dari IP yang sama setelah rentetan kegagalan, naikkan menjadi P1 dan perlakukan sebagai akun yang disusupi.

Akses lintas pool (P2):

1. Cari pelakunya: `SELECT at, actor_id, actor_role, object, ip FROM audit_log WHERE event = 'bola_ditolak' ORDER BY at DESC LIMIT 20;`
2. Bedakan bug frontend (permintaan otomatis ke pool yang salah) dari percobaan sengaja (mengganti angka ID pool di URL berulang kali).
3. Jika disengaja, ganti password akun tersebut dengan nilai acak. Token yang sudah terbit tetap berlaku sampai kedaluwarsa (maksimal 15 menit). Jika harus diputus seketika, rotasi pasangan kunci JWT (Tabel 5.1).

Lonjakan perangkat ditolak (P2): lihat panel Alasan penolakan.

| Alasan | Arti | Tindakan |
|---|---|---|
| `dicabut` | Tracker yang sudah dicabut masih mencoba terhubung | Pastikan perangkat fisik sudah diamankan (5.2) |
| `tidak_terdaftar` | Sertifikat sah dari CA perangkat tetapi tidak ada di registri | Periksa apakah ada sertifikat yang diterbitkan di luar prosedur |
| `cn_beda` | Sertifikat terdaftar dipakai dengan identitas lain | Indikasi kloning; cabut perangkat terkait |
| `tanpa_verifikasi`, `sertifikat_rusak` | Klien tanpa sertifikat sah | Kemungkinan pemindaian dari luar; cukup dipantau |

### 5.5 Deploy gagal atau regresi setelah deploy

Gunakan prosedur rollback pada bagian 6.

## 6. Rollback

Deploy dilakukan dengan skrip `ops/release.sh`, baik oleh job `deploy` di CI maupun manual di server demo. Skrip ini menyimpan versi yang sedang berjalan dan versi sebelumnya di `$BARAYA_STATE` (bawaan `/opt/baraya/state`), dan menandai setiap image hasil build dengan SHA commit-nya.

Urutan deploy:

1. Backup database ke `$BARAYA_BACKUPS` (bawaan `/opt/baraya/backups`; arahkan ke disk eksternal sesuai rancangan perangkat keras).
2. Checkout commit tujuan, build image, lalu tandai image dengan SHA commit tersebut.
3. Jalankan migrasi.
4. `docker compose up --wait` (semua healthcheck harus lulus), lalu smoke test `GET https://127.0.0.1/api/health`.
5. Jika langkah 3 atau 4 gagal, skrip **otomatis kembali ke versi sebelumnya** memakai image yang sudah ditandai, tanpa build ulang, lalu keluar dengan status gagal sehingga job deploy di GitHub terlihat merah.

Rollback manual, misalnya bila regresi baru ketahuan setelah deploy berhasil:

```bash
ops/release.sh --rollback          # kembali ke versi sebelumnya
ops/release.sh <sha-commit>        # atau ke commit tertentu
```

Migrasi database tidak dibalik otomatis karena pembalikan migrasi dapat menghapus data. Jika versi baru menjalankan migrasi yang tidak cocok dengan versi lama, pulihkan dari backup yang dibuat tepat sebelum deploy:

```bash
ls -1t "$BARAYA_BACKUPS"           # cari baraya-<waktu>-pra-<sha>.dump
ops/restore-db.sh "$BARAYA_BACKUPS/baraya-<waktu>-pra-<sha>.dump"
```

`ops/restore-db.sh` meminta konfirmasi tertulis, membuat backup jaring pengaman terlebih dahulu, menghentikan `php` dan `grafana` selama pemulihan, lalu menyalakannya kembali. Agar rollback aplikasi tanpa restore tetap aman, migrasi sebaiknya kompatibel mundur satu versi: kolom baru ditambahkan lebih dulu, dan kolom lama baru dihapus pada rilis berikutnya.

Backup juga dapat dibuat kapan saja: `ops/backup-db.sh <label>`. Sepuluh backup terakhir disimpan.

## 7. Pemeriksaan sebelum deploy

Job `deploy` menolak berjalan jika salah satu syarat berikut tidak terpenuhi:

- folder `$BARAYA_SECRETS` dan `$BARAYA_CERTS` berizin 700;
- setiap berkas secret dan sertifikat yang dipakai compose ada, tidak kosong, dan tidak dapat ditulis oleh pengguna lain;
- tidak ada berkas secret yang mengandung karakter `\r`.

## 8. Laporan insiden

Simpan di `docs/insiden/<tanggal>-<judul>.md`:

| Bagian | Isi |
|---|---|
| Ringkasan | Satu paragraf: apa yang terjadi dan dampaknya |
| Linimasa | Waktu kejadian, deteksi, penahanan, dan pemulihan (WIB) |
| Deteksi | Sumber deteksi dan apakah deteksinya tepat waktu |
| Akar masalah | Penyebab teknis dan alasan kontrol yang ada tidak mencegahnya |
| Tindakan | Langkah penahanan dan perbaikan, dengan tautan PR |
| Pelajaran dan tindak lanjut | Perubahan pada kode, pipeline, SOP, atau threat model, beserta penanggung jawabnya |

## 9. Insiden yang sudah terjadi

| Tanggal | Insiden | Penanganan | Pelajaran |
|---|---|---|---|
| 10 November 2026 | Trivy menemukan 79 kerentanan (4 CRITICAL) pada image nginx setelah PR #3 di-merge (run #15) | Modul nginx yang tidak dipakai dihapus, paket diperbarui | Branch protection harus aktif agar gerbang merah benar-benar memblokir merge |
| 22 November 2026 | Password admin Grafana terlihat di screenshot saat uji coba | Password diganti dan volume `grafana-data` dibuat ulang | Secret tidak boleh tampil di layar saat dokumentasi |
| 22 November 2026 | Semua secret berakhiran `\r` karena dibuat dengan `openssl` di Git Bash; password database tidak sinkron dengan berkas | Secret dibersihkan, password tiga akun disinkronkan dengan `ALTER ROLE` | Buat secret dengan `tr -d '\r\n'` dan periksa dengan `grep -lU $'\r'`; rotasi password database selalu disertai `ALTER ROLE` |
