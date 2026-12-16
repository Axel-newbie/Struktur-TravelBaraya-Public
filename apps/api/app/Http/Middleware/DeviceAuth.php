<?php

namespace App\Http\Middleware;

use Closure;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Log;
use Symfony\Component\HttpFoundation\Response;

class DeviceAuth
{
    public function handle(Request $request, Closure $next): Response
    {
        [$tracker, $alasan, $fp] = $this->kenali($request);
        if ($tracker === null) {
            Log::warning('device ditolak', [
                'alasan' => $alasan,
                'fp' => $fp === null ? null : substr($fp, 0, 16),
                'ip' => $request->ip(),
            ]);
            \App\Services\AuditLog::catat('device_ditolak', null, 'device', $fp === null ? null : substr($fp, 0, 16), $alasan, $request->ip());
            return response()->json(['error' => 'device_not_authorized'], 401);
        }
        $request->attributes->set('tracker', $tracker);
        return $next($request);
    }

    private function kenali(Request $request): array
    {
        if ($request->header('X-Client-Verify') !== 'SUCCESS') {
            return [null, 'tanpa_verifikasi', null];
        }
        $pem = rawurldecode((string) $request->header('X-Client-Cert', ''));
        $x509 = $pem === '' ? false : @openssl_x509_read($pem);
        if ($x509 === false) {
            return [null, 'sertifikat_rusak', null];
        }
        $fp = openssl_x509_fingerprint($x509, 'sha256');
        if ($fp === false) {
            return [null, 'sertifikat_rusak', null];
        }
        $fp = strtolower($fp);
        $cn = openssl_x509_parse($x509)['subject']['CN'] ?? null;
        $t = DB::table('trackers')->where('fingerprint_sha256', $fp)->first();
        if ($t === null) {
            return [null, 'tidak_terdaftar', $fp];
        }
        if ($t->status !== 'active') {
            return [null, 'dicabut', $fp];
        }
        if (!is_string($cn) || $t->device_id !== $cn) {
            return [null, 'cn_beda', $fp];
        }
        return [$t, null, $fp];
    }
}
