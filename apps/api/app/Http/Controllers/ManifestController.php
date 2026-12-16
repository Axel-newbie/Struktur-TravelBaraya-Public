<?php

namespace App\Http\Controllers;

use App\Services\AuditLog;
use Carbon\CarbonImmutable;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;

class ManifestController extends Controller
{
    private const KAPASITAS = 9;

    public function index(Request $request): JsonResponse
    {
        $a = $request->attributes->get('auth');
        $pool = $request->query('pool');
        if ($pool !== null && (!is_string($pool) || !ctype_digit($pool))) {
            return response()->json(['message' => 'Parameter pool tidak valid'], 422);
        }
        if ($a->role !== 'admin') {
            if ($a->pool === null || ($pool !== null && (int) $pool !== (int) $a->pool)) {
                AuditLog::catat('bola_ditolak', (int) $a->sub, $a->role, 'v1/departures', $pool === null ? null : 'pool=' . $pool, $request->ip());
                return response()->json(['message' => 'Akses ditolak'], 403);
            }
            $pool = (int) $a->pool;
        }

        $sql = 'SELECT d.id, d.pool_id, v.code, v.label, d.tujuan, d.berangkat_at,
                       (SELECT COUNT(*) FROM passengers p WHERE p.departure_id = d.id) AS terisi
                FROM departures d JOIN vehicles v ON v.id = d.vehicle_id';
        $bind = [];
        if ($pool !== null) {
            $sql .= ' WHERE d.pool_id = ?';
            $bind[] = (int) $pool;
        }
        $rows = DB::select($sql . ' ORDER BY d.berangkat_at, d.id', $bind);

        return response()->json(['data' => array_map(fn ($r) => [
            'id' => (int) $r->id, 'pool_id' => (int) $r->pool_id,
            'kendaraan' => $r->code, 'label' => $r->label, 'tujuan' => $r->tujuan,
            'berangkat_at' => CarbonImmutable::parse($r->berangkat_at)->toIso8601String(),
            'terisi' => (int) $r->terisi, 'kapasitas' => self::KAPASITAS,
        ], $rows)]);
    }

    public function show(Request $request, int $id): JsonResponse
    {
        $a = $request->attributes->get('auth');
        $d = DB::selectOne('SELECT d.id, d.pool_id, v.code, v.label, d.tujuan, d.berangkat_at
                            FROM departures d JOIN vehicles v ON v.id = d.vehicle_id WHERE d.id = ?', [$id]);
        if ($a->role !== 'admin' && ($d === null || (int) $d->pool_id !== (int) $a->pool)) {
            AuditLog::catat('bola_ditolak', (int) $a->sub, $a->role, 'v1/departures/' . $id, null, $request->ip());
            return response()->json(['message' => 'Akses ditolak'], 403);
        }
        if ($d === null) {
            return response()->json(['message' => 'Tidak ditemukan'], 404);
        }
        $rows = DB::select('SELECT kursi, nama, telepon, status_bayar FROM passengers WHERE departure_id = ? ORDER BY kursi', [$id]);

        return response()->json([
            'keberangkatan' => [
                'id' => (int) $d->id, 'pool_id' => (int) $d->pool_id,
                'kendaraan' => $d->code, 'label' => $d->label, 'tujuan' => $d->tujuan,
                'berangkat_at' => CarbonImmutable::parse($d->berangkat_at)->toIso8601String(),
            ],
            'kapasitas' => self::KAPASITAS,
            'data' => array_map(fn ($p) => [
                'kursi' => (int) $p->kursi, 'nama' => $p->nama,
                'telepon' => self::samarkan((string) $p->telepon), 'status_bayar' => $p->status_bayar,
            ], $rows),
        ]);
    }

    private static function samarkan(string $t): string
    {
        $n = strlen($t);
        return $n <= 8 ? str_repeat('*', $n) : substr($t, 0, 4) . str_repeat('*', $n - 8) . substr($t, -4);
    }
}
