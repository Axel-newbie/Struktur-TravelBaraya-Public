# Simulator tracker GPS (`iot-sim/`)

Simulator ini meniru firmware tracker ESP32 di armada: kendaraan bergerak di rute Bandung-Jakarta, modul GPS menghasilkan kalimat NMEA, modem 4G bisa putus, dan setiap paket dikirim lewat mTLS TLS 1.3 dengan sertifikat unik per perangkat. Data yang tertahan saat sinyal putus dikirim ulang berurutan dengan tanda `buf=true`.

Tracker bisa dikirim ke dua tujuan: server uji `mock_ingest.py` (tanpa Docker), atau aplikasi Baraya yang sedang berjalan, yaitu endpoint Laravel `POST /api/v1/telemetry` di belakang listener mTLS proxy (`infra/proxy/mtls.conf`, port 8443 di host). Kontrak endpoint ada di [`telemetry-contract.md`](telemetry-contract.md).

| Berkas | Isi |
|---|---|
| `iot-sim/pki/gen_pki.sh` | Membuat CA, sertifikat server, 4 sertifikat perangkat, dan registri D6 di `iot-sim/pki/out/` |
| `iot-sim/mock_ingest.py` | Server uji (proses 3.1 dan 3.2 di DFD): mTLS, registri, anti-replay, validasi, rate limit |
| `iot-sim/tracker_sim.py` | Tracker (firmware ESP32 tiruan) |
| `iot-sim/run_scenarios.py` | 20 skenario normal dan serangan; juga dijalankan job `iot-sim` di CI |

Perangkat simulasi: `BRY-TRK-0001` dan `0002` aktif, `0003` sudah dicabut, `0004` tidak terdaftar di registri.

## Persiapan (sekali)

Jalankan di Linux atau WSL Ubuntu, bukan PowerShell atau Git Bash (skrip memakai `select` pada pipe yang tidak didukung Python Windows).

```bash
sudo apt install -y python3 openssl
cd <folder repo>
bash iot-sim/pki/gen_pki.sh
```

`iot-sim/pki/out/` berisi kunci privat simulasi. Folder itu sudah ada di `.gitignore` dan diblokir Gitleaks; jangan di-commit.

## Uji otomatis

```bash
python3 iot-sim/run_scenarios.py            # 20 skenario, hasil akhir: 20/20 skenario lulus
python3 iot-sim/run_scenarios.py --list     # daftar skenario dan nomor threat
python3 iot-sim/run_scenarios.py --only replay,id_spoof,revoked_cert,wrong_ca
```

`run_scenarios.py` menyalakan server ujinya sendiri di port acak, jadi tidak perlu menjalankan `mock_ingest.py` dulu.

## Melihat cara kerjanya dengan server uji (3 terminal)

Bagian ini tidak butuh Docker. Kalau aplikasi Baraya sedang berjalan, lihat catatan port di bagian berikutnya. Buka tiga terminal di folder repo dan jalankan berurutan.

Terminal 1, server uji. Tunggu sampai muncul `READY https://127.0.0.1:8443`:

```bash
python3 iot-sim/mock_ingest.py
```

Terminal 2, posisi yang diterima server (data yang lolos validasi ditulis ke `out/telemetry.jsonl`):

```bash
python3 -u -c 'import json, os, time
p = "out/telemetry.jsonl"; pos = os.path.getsize(p) if os.path.exists(p) else 0
print("Menunggu data baru di", p)
while True:
    if os.path.exists(p):
        if os.path.getsize(p) < pos: pos = 0
        with open(p) as f:
            f.seek(pos)
            while True:
                l = f.readline()
                if not l.endswith("\n"): break
                pos = f.tell(); d = json.loads(l)
                print("seq %3d | lat %.5f | lon %.5f | %5.1f km/j %s" % (d["seq"], d["lat"], d["lon"], d["spd_kmh"], "| dikirim ulang" if d.get("buf") else ""))
    time.sleep(0.5)'
```

Terminal 3, tracker. Berjalan 60 detik dengan sinyal 4G yang sesekali putus; `--seed 7` membuat urutan kejadiannya sama setiap kali:

```bash
python3 iot-sim/tracker_sim.py --duration 60 --interval-moving 2 --interval-idle 2 --no-latency --outage-prob 0.004 --gps-dropout-prob 0.03 --seed 7
```

Arti baris output tracker:

| Event | Arti |
|---|---|
| `boot` | Tracker menyala |
| `tx` dengan `status: 202` | Paket diterima server |
| `no_fix` | GPS kehilangan satelit; tidak ada posisi yang dikirim |
| `tx_error` dengan `kind: conn_closed` | Sinyal 4G putus; paket disimpan di antrean |
| `tx` dengan `buf: true` | Sinyal pulih; paket tertahan dikirim berurutan |
| `summary` | Ringkasan; `pending: 0` berarti tidak ada data yang hilang |

Mencoba perangkat yang ditolak (perhatikan event `device_auth_failed` di Terminal 1):

```bash
python3 iot-sim/tracker_sim.py --device BRY-TRK-0003 --duration 6 --interval-idle 2 --no-latency   # dicabut -> 401
python3 iot-sim/tracker_sim.py --device BRY-TRK-0004 --duration 6 --interval-idle 2 --no-latency   # tidak terdaftar -> 401
```

## Mengirim ke aplikasi Baraya (endpoint Laravel)

Langkah ini butuh aplikasi yang sudah berjalan dengan `docker compose up` (folder secret di `$BARAYA_SECRETS` dan sertifikat di `$BARAYA_CERTS`), termasuk `FleetSeeder` yang membuat kendaraan `VHC-001` sampai `VHC-003`. Selama aplikasi berjalan, port 8443 dipakai proxy, jadi jangan jalankan `mock_ingest.py` di port yang sama.

1. Pasang sertifikat simulasi ke proxy. CA perangkat dipakai proxy untuk memverifikasi tracker, dan sertifikat server dipakai tracker untuk memverifikasi proxy:

```bash
cp iot-sim/pki/out/ca/ca.crt         "$BARAYA_CERTS/device_ca.crt"
cp iot-sim/pki/out/server/server.crt "$BARAYA_CERTS/mtls_server.crt"
cp iot-sim/pki/out/server/server.key "$BARAYA_CERTS/mtls_server.key"
chmod 644 "$BARAYA_CERTS"/device_ca.crt "$BARAYA_CERTS"/mtls_server.*
docker compose up -d --force-recreate proxy
```

2. Daftarkan perangkat ke registri (tabel `trackers`) dari `registry.json`. `BRY-TRK-0003` masuk dengan status `revoked`, dan `BRY-TRK-0004` sengaja tidak didaftarkan:

```bash
python3 -c 'import json
for d in json.load(open("iot-sim/pki/out/registry.json")):
    print("INSERT INTO trackers (vehicle_id, device_id, fingerprint_sha256, status, created_at, updated_at) "
          "SELECT id, %r, %r, %r, now(), now() FROM vehicles WHERE code = %r "
          "ON CONFLICT (device_id) DO UPDATE SET fingerprint_sha256 = EXCLUDED.fingerprint_sha256, "
          "status = EXCLUDED.status, updated_at = now();" % (d["device_id"], d["fingerprint_sha256"], d["status"], d["vehicle_id"]))' \
  | docker compose exec -T db psql -U app_owner -d baraya
```

`gen_pki.sh` membuat sertifikat baru setiap kali dijalankan. Setelah menjalankannya lagi, ulangi langkah 1 dan 2 karena sidik jarinya berubah.

3. Jalankan tracker. Tanpa opsi `--host` dan `--port`, tracker mengirim ke `127.0.0.1:8443`, yaitu proxy:

```bash
python3 iot-sim/tracker_sim.py --duration 60 --interval-moving 2 --interval-idle 2 --no-latency --outage-prob 0.004 --seed 7
```

Data yang diterima tersimpan di tabel `gps_positions`:

```bash
docker compose exec db psql -U app_owner -d baraya -c "select device_id, seq, lat, lon, buf from gps_positions order by id desc limit 5"
```

Penolakan perangkat dan paket tercatat di log php (`device ditolak`, `telemetri ditolak`) dan di tabel audit.

4. Uji 20 skenario terhadap aplikasi:

```bash
python3 iot-sim/run_scenarios.py --target 127.0.0.1:8443
```

Skenario yang butuh state server bersih dilewati pada mode `--target`. Opsi `--lenient` menerima kode 4xx apa pun sebagai penolakan, berguna kalau ada kode respons yang belum persis mengikuti kontrak.

Untuk memakai server uji saat aplikasi sedang berjalan, pindahkan ke port lain: `python3 iot-sim/mock_ingest.py --port 8444` dan tambahkan `--port 8444` pada perintah tracker.

## Masalah umum

| Gejala | Penyebab dan solusi |
|---|---|
| `$'\r': command not found` saat `gen_pki.sh` | Akhir baris Windows. `.gitattributes` mencegahnya untuk clone baru; untuk clone lama jalankan `sed -i 's/\r$//' iot-sim/pki/gen_pki.sh` |
| `Address already in use` | Port 8443 dipakai `mock_ingest.py` lama (`pkill -f mock_ingest.py`) atau proxy aplikasi (pakai `--port 8444`) |
| Tracker hanya menampilkan `tx_error` | Terminal 1 belum jalan |
| `FileNotFoundError ... pki/out` | Jalankan `bash iot-sim/pki/gen_pki.sh` |
| Terminal 2 kosong | Jalankan Terminal 2 sebelum tracker, dan pastikan semua terminal di folder repo |
