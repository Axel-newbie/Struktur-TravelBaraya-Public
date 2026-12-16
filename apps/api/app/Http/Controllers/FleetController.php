<?php

namespace App\Http\Controllers;

use Carbon\CarbonImmutable;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;

class FleetController extends Controller
{
    private const OFFLINE_DETIK = 120;
    private const BERJALAN_KMH = 3.0;

    public function index(Request $request): JsonResponse
    {
        $a = $request->attributes->get('auth');
        $pool = $request->query('pool');
        if ($pool !== null && (!is_string($pool) || !ctype_digit($pool))) {
            return response()->json(['message' => 'Parameter pool tidak valid'], 422);
        }
        if ($a->role !== 'admin') {
            if ($a->pool === null || ($pool !== null && (int) $pool !== (int) $a->pool)) {
                \App\Services\AuditLog::catat('bola_ditolak', (int) $a->sub, $a->role, 'v1/fleet', $pool === null ? null : 'pool=' . $pool, $request->ip());
                return response()->json(['message' => 'Akses ditolak'], 403);
            }
            $pool = (int) $a->pool;
        }

        $sql = "SELECT v.code, v.label, v.route_label, v.pool_id, t.device_id, p.ts, p.lat, p.lon, p.spd_kmh
                FROM vehicles v
                LEFT JOIN trackers t ON t.vehicle_id = v.id AND t.status = 'active'
                LEFT JOIN LATERAL (SELECT ts, lat, lon, spd_kmh FROM gps_positions g
                                   WHERE g.vehicle_id = v.id ORDER BY g.ts DESC LIMIT 1) p ON true";
        $bind = [];
        if ($pool !== null) {
            $sql .= ' WHERE v.pool_id = ?';
            $bind[] = (int) $pool;
        }
        $rows = DB::select($sql . ' ORDER BY v.pool_id, v.code', $bind);

        $now = time();
        $hit = ['berjalan' => 0, 'berhenti' => 0, 'offline' => 0];
        $data = [];
        foreach ($rows as $r) {
            $waktu = $r->ts === null ? null : CarbonImmutable::parse($r->ts);
            $umur = $waktu === null ? null : $now - $waktu->getTimestamp();
            if ($r->device_id === null || $umur === null || $umur > self::OFFLINE_DETIK) {
                $status = 'offline';
            } elseif ($r->spd_kmh >= self::BERJALAN_KMH) {
                $status = 'berjalan';
            } else {
                $status = 'berhenti';
            }
            $hit[$status]++;
            $data[] = [
                'code' => $r->code, 'label' => $r->label, 'rute' => $r->route_label,
                'pool_id' => $r->pool_id, 'status' => $status,
                'kecepatan_kmh' => $r->spd_kmh, 'lat' => $r->lat, 'lon' => $r->lon,
                'update_terakhir' => $waktu?->toIso8601String(), 'umur_detik' => $umur,
            ];
        }

        return response()->json([
            'ringkasan' => [
                'total' => count($data),
                'aktif' => $hit['berjalan'] + $hit['berhenti'],
                'berjalan' => $hit['berjalan'],
                'berhenti' => $hit['berhenti'],
                'offline' => $hit['offline'],
            ],
            'data' => $data,
        ]);
    }
}
