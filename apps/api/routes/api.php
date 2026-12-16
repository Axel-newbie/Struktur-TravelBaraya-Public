<?php

use App\Http\Controllers\AuthController;
use App\Http\Controllers\AuditController;
use App\Http\Controllers\FleetController;
use App\Http\Controllers\KeuanganController;
use App\Http\Controllers\ManifestController;
use App\Http\Controllers\TelemetryController;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Route;

Route::get('/health', fn () => response()->json(['status' => 'ok', 'service' => 'api']));
Route::post('/login', [AuthController::class, 'login']);

Route::middleware('jwt')->group(function () {
    Route::get('/me', [AuthController::class, 'me']);
    Route::get('/v1/fleet', [FleetController::class, 'index']);
    Route::get('/v1/audit', [AuditController::class, 'index'])->middleware('role:admin');
    Route::get('/v1/departures', [ManifestController::class, 'index'])->middleware('role:admin,operator,agen');
    Route::get('/v1/departures/{id}/manifest', [ManifestController::class, 'show'])->whereNumber('id')->middleware('role:admin,operator,agen');
    Route::get('/v1/keuangan', [KeuanganController::class, 'index'])->middleware('role:admin');

    Route::get('/pools/{pool}', function (Request $request, int $pool) {
        $a = $request->attributes->get('auth');
        if ($a->role !== 'admin' && (int) $a->pool !== $pool) {
            \App\Services\AuditLog::catat('bola_ditolak', (int) $a->sub, $a->role, 'pools/' . $pool, null, $request->ip());
            return response()->json(['message' => 'Akses ditolak'], 403);
        }
        $row = DB::table('pools')->where('id', $pool)->first(['id', 'name', 'city']);
        return $row ? response()->json($row) : response()->json(['message' => 'Tidak ditemukan'], 404);
    })->whereNumber('pool')->middleware('role:admin,operator');
});

// Telemetri tracker: hanya lewat pendengar mTLS 8443 (443 menutupnya dengan 404)
Route::post('/v1/telemetry', [TelemetryController::class, 'store'])->middleware('device');
