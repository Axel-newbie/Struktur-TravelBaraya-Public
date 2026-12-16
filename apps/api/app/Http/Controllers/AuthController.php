<?php

namespace App\Http\Controllers;

use App\Services\JwtService;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Hash;

class AuthController extends Controller
{
    public function login(Request $request, JwtService $jwt): JsonResponse
    {
        $data = $request->validate([
            'email' => ['required', 'string', 'max:255'],
            'password' => ['required', 'string', 'max:255'],
        ]);

        $user = DB::table('users')->where('email', $data['email'])->first();
        if (! $user) {
            Hash::make($data['password']);
            \App\Services\AuditLog::catat('login_gagal', null, null, 'login', 'email: ' . \App\Services\AuditLog::email($data['email']), $request->ip());
            return response()->json(['message' => 'Email atau password salah'], 401);
        }
        if (! Hash::check($data['password'], $user->password)) {
            \App\Services\AuditLog::catat('login_gagal', (int) $user->id, $user->role, 'login', null, $request->ip());
            return response()->json(['message' => 'Email atau password salah'], 401);
        }

        DB::table('users')->where('id', $user->id)->update(['last_login_at' => now()]);
        [$token, $ttl] = $jwt->terbitkan($user);
        \App\Services\AuditLog::catat('login_berhasil', (int) $user->id, $user->role, 'login', null, $request->ip());

        return response()->json([
            'access_token' => $token,
            'token_type' => 'Bearer',
            'expires_in' => $ttl,
            'user' => ['id' => $user->id, 'name' => $user->name, 'email' => $user->email, 'role' => $user->role, 'pool_id' => $user->pool_id],
        ]);
    }

    public function me(Request $request): JsonResponse
    {
        $a = $request->attributes->get('auth');
        return response()->json(['id' => (int) $a->sub, 'role' => $a->role, 'pool_id' => $a->pool]);
    }
}
