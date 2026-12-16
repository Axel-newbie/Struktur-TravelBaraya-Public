<?php

namespace App\Http\Middleware;

use App\Services\JwtService;
use Closure;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Log;
use Symfony\Component\HttpFoundation\Response;

class JwtAuth
{
    public function __construct(private JwtService $jwt) {}

    public function handle(Request $request, Closure $next): Response
    {
        $token = $request->bearerToken();
        if (! $token) {
            return response()->json(['message' => 'Token diperlukan'], 401);
        }
        try {
            $request->attributes->set('auth', $this->jwt->verifikasi($token));
        } catch (\Throwable $e) {
            Log::warning('jwt ditolak', ['ip' => $request->ip(), 'sebab' => $e::class]);
            return response()->json(['message' => 'Token tidak valid atau kedaluwarsa'], 401);
        }
        return $next($request);
    }
}
