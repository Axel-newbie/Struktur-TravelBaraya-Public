<?php

namespace App\Services;

use Firebase\JWT\JWT;
use Firebase\JWT\Key;

class JwtService
{
    private const TTL = 900;
    private const ISS = 'baraya-api';

    private function baca(string $env): string
    {
        $path = getenv($env);
        if (! $path || ! is_readable($path)) {
            throw new \RuntimeException("$env tidak ada atau tidak terbaca");
        }
        return (string) file_get_contents($path);
    }

    public function terbitkan(object $user): array
    {
        $now = time();
        $token = JWT::encode([
            'iss' => self::ISS,
            'sub' => (string) $user->id,
            'role' => $user->role,
            'pool' => $user->pool_id,
            'iat' => $now,
            'exp' => $now + self::TTL,
            'jti' => bin2hex(random_bytes(8)),
        ], $this->baca('JWT_PRIVATE_KEY_FILE'), 'RS256');

        return [$token, self::TTL];
    }

    public function verifikasi(string $token): object
    {
        $data = JWT::decode($token, new Key($this->baca('JWT_PUBLIC_KEY_FILE'), 'RS256'));
        if (($data->iss ?? null) !== self::ISS) {
            throw new \UnexpectedValueException('iss salah');
        }
        return $data;
    }
}
