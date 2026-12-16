<?php

namespace App\Http\Controllers;

use Illuminate\Http\JsonResponse;
use Illuminate\Support\Facades\DB;

class KeuanganController extends Controller
{
    public function index(): JsonResponse
    {
        $rows = DB::select("SELECT po.id AS pool_id, po.name AS pool,
                COUNT(pa.id) AS transaksi,
                COUNT(*) FILTER (WHERE pa.status_bayar = 'lunas') AS lunas,
                COUNT(*) FILTER (WHERE pa.status_bayar = 'menunggu') AS menunggu,
                COALESCE(SUM(pa.nominal) FILTER (WHERE pa.status_bayar = 'lunas'), 0) AS pendapatan
            FROM pools po
            LEFT JOIN departures d ON d.pool_id = po.id
            LEFT JOIN passengers pa ON pa.departure_id = d.id
            GROUP BY po.id, po.name ORDER BY po.id");

        $data = array_map(fn ($r) => [
            'pool_id' => (int) $r->pool_id, 'pool' => $r->pool, 'transaksi' => (int) $r->transaksi,
            'lunas' => (int) $r->lunas, 'menunggu' => (int) $r->menunggu, 'pendapatan' => (int) $r->pendapatan,
        ], $rows);

        return response()->json([
            'ringkasan' => [
                'pendapatan' => array_sum(array_column($data, 'pendapatan')),
                'transaksi' => array_sum(array_column($data, 'transaksi')),
                'lunas' => array_sum(array_column($data, 'lunas')),
                'menunggu' => array_sum(array_column($data, 'menunggu')),
                'pool' => count($data),
            ],
            'data' => $data,
        ]);
    }
}
