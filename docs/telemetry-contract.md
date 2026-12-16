# Kontrak API Telemetri: `POST /api/v1/telemetry`

Sumber: `iot-sim/mock_ingest.py` (acuan perilaku). Backend Laravel harus lulus 20 skenario `iot-sim/run_scenarios.py`.

## Identitas
- Kanal: mTLS TLS 1.3, port 8443 di proxy.
- `device_id` diambil dari CN sertifikat klien, bukan dari body.
- Registri: sidik jari SHA-256 dari sertifikat (DER) -> `{device_id, vehicle_id, status}`.
- Ditolak 401 `device_not_authorized` bila: tidak terdaftar, status bukan `active`, atau CN tidak cocok. Koneksi ditutup.

## Body (JSON, `Content-Type: application/json`, maks 2048 byte)
| Field | Tipe | Wajib | Aturan |
|---|---|---|---|
| v | int | ya | harus 1 |
| boot_id | string | ya | `^[A-Za-z0-9-]{4,64}$` |
| seq | int | ya | 0 <= seq < 2^31 |
| ts | string | ya | `YYYY-MM-DDTHH:MM:SS(.mmm)Z` (UTC) |
| lat | float | ya | -90..90, dan di dalam BBOX |
| lon | float | ya | -180..180, dan di dalam BBOX |
| spd_kmh | float | ya | 0..250 |
| hdg | float | ya | 0 <= hdg < 360 |
| sats | int | ya | 0..64 |
| hdop | float | ya | 0..99.9 |
| fix | int | ya | 0, 1, atau 2 |
| batt_pct | int | ya | 0..100 |
| buf | bool | tidak | true = paket tertunda (store-and-forward) |
| device_id | string | tidak | bila ada harus sama dengan CN |

Field lain ditolak. `bool` tidak diterima sebagai angka. Nilai NaN/Inf ditolak.
BBOX: lat -11.5..6.5, lon 94.5..141.5 (wilayah Indonesia).

## Urutan pemeriksaan dan respons
| Urut | HTTP | Kode | Pemicu |
|---|---|---|---|
| 1 | 401 | device_not_authorized | sertifikat tidak terdaftar / dicabut / CN beda |
| 2 | 411 | length_required | Content-Length tidak valid |
| 3 | 429 | rate_limited | melebihi batas per perangkat; header `Retry-After: 1` |
| 4 | 404 | not_found | path bukan `/api/v1/telemetry` |
| 5 | 415 | unsupported_media_type | bukan application/json |
| 6 | 413 | payload_too_large | body > 2048 byte |
| 7 | 400 | schema | JSON rusak, field tak dikenal/hilang, tipe salah, v/boot_id/ts/seq tidak valid |
| 8 | 403 | device_id_mismatch | device_id di body != CN |
| 9 | 400 | out_of_range | nilai di luar rentang tabel |
| 10 | 422 | no_gps_fix | fix == 0 |
| 11 | 422 | outside_service_area | di luar BBOX |
| 12 | 422 | timestamp_out_of_window | umur paket > 120 s (live) atau > 1800 s (buf=true); atau > 30 s di masa depan |
| 13 | 409 | replay_or_duplicate | boot_id sama dan seq <= seq terakhir |
| 14 | 409 | non_monotonic_ts | ts <= ts terakhir |
| 15 | 422 | implausible_jump | jarak > 100 m dan kecepatan antar-titik > 220 km/jam |

Sukses: `202 {"status":"accepted","seq":N}` (dari `mock_ingest.py` baris 243).
Nilai rate limit (rate, burst) BELUM DIVERIFIKASI.

## Catatan implementasi Laravel
1. State anti-replay per perangkat (boot_id, seq, t, lat, lon) harus disimpan di db atau cache bersama, bukan memori proses. Di mock hanya dict, hilang saat restart.
2. Registri perangkat berupa tabel: fingerprint, device_id, vehicle_id, status.
3. Proxy meneruskan identitas klien ke api lewat header yang dibuat proxy sendiri. Header dengan nama sama dari klien harus ditimpa, bukan dipercaya.
4. Simpan rekaman: device_id, vehicle_id, server_ts, dan seluruh field body.
5. Status "berjalan/berhenti" untuk dashboard diturunkan server dari spd_kmh dan fix, tidak dikirim klien.
