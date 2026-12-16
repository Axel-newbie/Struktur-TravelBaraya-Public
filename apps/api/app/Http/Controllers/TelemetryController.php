<?php

namespace App\Http\Controllers;

use DateTimeImmutable;
use DateTimeZone;
use Illuminate\Database\UniqueConstraintViolationException;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Log;

class TelemetryController extends Controller
{
    private const SCHEMA = [
        'v' => ['int', true], 'boot_id' => ['string', true], 'seq' => ['int', true], 'ts' => ['string', true],
        'lat' => ['float', true], 'lon' => ['float', true], 'spd_kmh' => ['float', true], 'hdg' => ['float', true],
        'sats' => ['int', true], 'hdop' => ['float', true], 'fix' => ['int', true], 'batt_pct' => ['int', true],
        'buf' => ['bool', false], 'device_id' => ['string', false],
    ];
    private const BBOX = [-11.5, 6.5, 94.5, 141.5];

    public function store(Request $request): JsonResponse
    {
        $tracker = $request->attributes->get('tracker');
        $dev = $tracker->device_id;

        if (!str_contains((string) $request->header('Content-Type'), 'application/json')) {
            return $this->tolak($dev, 415, 'unsupported_media_type');
        }
        $p = json_decode($request->getContent(), true);
        if (!is_array($p)) {
            return $this->tolak($dev, 400, 'schema', 'JSON tidak valid');
        }
        $t = 0.0;
        $bad = $this->periksa($p, $dev, microtime(true), $t);
        if ($bad !== null) {
            return $this->tolak($dev, $bad[0], $bad[1], $bad[2]);
        }

        try {
            return DB::transaction(function () use ($tracker, $p, $t, $dev) {
                $row = DB::table('trackers')->where('id', $tracker->id)->lockForUpdate()->first();
                if ($row->last_boot_id !== null) {
                    $lastT = (float) (new DateTimeImmutable($row->last_ts))->format('U.v');
                    if ($p['boot_id'] === $row->last_boot_id && $p['seq'] <= $row->last_seq) {
                        return $this->tolak($dev, 409, 'replay_or_duplicate', 'seq tidak naik (replay/duplikat)');
                    }
                    if ($t <= $lastT) {
                        return $this->tolak($dev, 409, 'non_monotonic_ts', 'timestamp tidak maju');
                    }
                    $jarak = $this->haversine((float) $row->last_lat, (float) $row->last_lon, (float) $p['lat'], (float) $p['lon']);
                    $kmh = $jarak / 1000 / (($t - $lastT) / 3600);
                    if ($jarak > 100 && $kmh > 220) {
                        return $this->tolak($dev, 422, 'implausible_jump', sprintf('lompatan %.1f km (~%.0f km/jam)', $jarak / 1000, $kmh));
                    }
                }
                DB::table('gps_positions')->insert([
                    'vehicle_id' => $row->vehicle_id,
                    'device_id' => $dev,
                    'boot_id' => $p['boot_id'],
                    'seq' => $p['seq'],
                    'ts' => $p['ts'],
                    'server_ts' => (new DateTimeImmutable('now', new DateTimeZone('UTC')))->format('Y-m-d\TH:i:s.v\Z'),
                    'lat' => $p['lat'],
                    'lon' => $p['lon'],
                    'spd_kmh' => $p['spd_kmh'],
                    'hdg' => $p['hdg'],
                    'sats' => $p['sats'],
                    'hdop' => $p['hdop'],
                    'fix' => $p['fix'],
                    'batt_pct' => $p['batt_pct'],
                    'buf' => $p['buf'] ?? false,
                ]);
                DB::table('trackers')->where('id', $row->id)->update([
                    'last_boot_id' => $p['boot_id'],
                    'last_seq' => $p['seq'],
                    'last_ts' => $p['ts'],
                    'last_lat' => $p['lat'],
                    'last_lon' => $p['lon'],
                    'updated_at' => now(),
                ]);
                return response()->json(['status' => 'accepted', 'seq' => $p['seq']], 202);
            });
        } catch (UniqueConstraintViolationException) {
            return $this->tolak($dev, 409, 'replay_or_duplicate', 'seq sudah tersimpan');
        }
    }

    private function periksa(array $p, string $dev, float $now, float &$t): ?array
    {
        $tak = array_diff(array_keys($p), array_keys(self::SCHEMA));
        if ($tak) {
            return [400, 'schema', 'field tak dikenal: ' . implode(',', $tak)];
        }
        foreach (self::SCHEMA as $k => [$tipe, $wajib]) {
            if (!array_key_exists($k, $p)) {
                if ($wajib) {
                    return [400, 'schema', "field wajib hilang: $k"];
                }
                continue;
            }
            $v = $p[$k];
            $ok = match ($tipe) {
                'float' => (is_int($v) || is_float($v)) && is_finite($v),
                'int' => is_int($v),
                'string' => is_string($v),
                'bool' => is_bool($v),
            };
            if (!$ok) {
                return [400, 'schema', "tipe salah: $k"];
            }
        }
        if ($p['v'] !== 1
            || !preg_match('/^[A-Za-z0-9-]{4,64}$/D', $p['boot_id'])
            || !preg_match('/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,3})?Z$/D', $p['ts'])
            || $p['seq'] < 0 || $p['seq'] >= 2147483648) {
            return [400, 'schema', 'nilai v/boot_id/ts/seq tidak valid'];
        }
        $waktu = $this->urai($p['ts']);
        if ($waktu === null) {
            return [400, 'schema', 'ts bukan tanggal valid'];
        }
        if (array_key_exists('device_id', $p) && $p['device_id'] !== $dev) {
            return [403, 'device_id_mismatch', 'device_id payload != identitas pada sertifikat'];
        }
        if (!($p['lat'] >= -90 && $p['lat'] <= 90 && $p['lon'] >= -180 && $p['lon'] <= 180
            && $p['spd_kmh'] >= 0 && $p['spd_kmh'] <= 250 && $p['hdg'] >= 0 && $p['hdg'] < 360
            && $p['sats'] >= 0 && $p['sats'] <= 64 && $p['hdop'] >= 0 && $p['hdop'] <= 99.9
            && $p['batt_pct'] >= 0 && $p['batt_pct'] <= 100 && in_array($p['fix'], [0, 1, 2], true))) {
            return [400, 'out_of_range', 'nilai di luar rentang yang diizinkan'];
        }
        if ($p['fix'] === 0) {
            return [422, 'no_gps_fix', 'tidak ada fix GPS'];
        }
        [$latMin, $latMax, $lonMin, $lonMax] = self::BBOX;
        if (!($p['lat'] >= $latMin && $p['lat'] <= $latMax && $p['lon'] >= $lonMin && $p['lon'] <= $lonMax)) {
            return [422, 'outside_service_area', 'koordinat di luar wilayah layanan'];
        }
        $umur = $now - $waktu;
        $batas = ($p['buf'] ?? false) ? 1800 : 120;
        if ($umur > $batas || $umur < -30) {
            return [422, 'timestamp_out_of_window', sprintf('umur paket %.0fs di luar jendela', $umur)];
        }
        $t = $waktu;
        return null;
    }

    private function urai(string $ts): ?float
    {
        $fmt = str_contains($ts, '.') ? 'Y-m-d\TH:i:s.v\Z' : 'Y-m-d\TH:i:s\Z';
        $d = DateTimeImmutable::createFromFormat('!' . $fmt, $ts, new DateTimeZone('UTC'));
        $e = DateTimeImmutable::getLastErrors();
        if ($d === false || ($e !== false && ($e['warning_count'] > 0 || $e['error_count'] > 0))) {
            return null;
        }
        return (float) $d->format('U.v');
    }

    private function haversine(float $a1, float $o1, float $a2, float $o2): float
    {
        $r = 6371000.0;
        $p1 = deg2rad($a1);
        $p2 = deg2rad($a2);
        $dp = $p2 - $p1;
        $dl = deg2rad($o2 - $o1);
        $h = sin($dp / 2) ** 2 + cos($p1) * cos($p2) * sin($dl / 2) ** 2;
        return 2 * $r * asin(sqrt($h));
    }

    private function tolak(string $dev, int $status, string $kode, ?string $detail = null): JsonResponse
    {
        Log::warning('telemetri ditolak', ['device' => $dev, 'kode' => $kode, 'detail' => $detail]);
        \App\Services\AuditLog::catat('telemetri_ditolak', null, 'device', $dev, $kode, request()->ip());
        return response()->json($detail === null ? ['error' => $kode] : ['error' => $kode, 'detail' => $detail], $status);
    }
}
