<?php

namespace App\Http\Middleware;

use Closure;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Log;
use Symfony\Component\HttpFoundation\Response;

class RoleMiddleware
{
    public function handle(Request $request, Closure $next, string ...$roles): Response
    {
        $a = $request->attributes->get('auth');
        if (! $a || ! in_array($a->role, $roles, true)) {
            Log::warning('rbac menolak', ['sub' => $a->sub ?? null, 'role' => $a->role ?? null, 'path' => $request->path(), 'ip' => $request->ip()]);
            \App\Services\AuditLog::catat('akses_ditolak', isset($a->sub) ? (int) $a->sub : null, $a->role ?? null, $request->path(), null, $request->ip());
            return response()->json(['message' => 'Akses ditolak'], 403);
        }
        return $next($request);
    }
}
