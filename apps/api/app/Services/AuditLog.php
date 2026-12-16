<?php

namespace App\Services;

use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Log;
use Throwable;

class AuditLog
{
    public static function catat(string $event, ?int $actorId, ?string $role, ?string $object, ?string $detail, ?string $ip): void
    {
        try {
            DB::table('audit_log')->insert([
                'event' => $event,
                'actor_id' => $actorId,
                'actor_role' => $role === null ? null : mb_substr($role, 0, 10),
                'object' => $object === null ? null : mb_substr($object, 0, 120),
                'ip' => $ip,
                'detail' => $detail === null ? null : mb_substr($detail, 0, 255),
            ]);
        } catch (Throwable $e) {
            Log::error('audit_log gagal ditulis', ['event' => $event, 'error' => get_class($e)]);
        }
    }

    public static function email(mixed $v): string
    {
        $v = is_string($v) ? trim($v) : '';
        return filter_var($v, FILTER_VALIDATE_EMAIL) ? mb_substr($v, 0, 100) : '[bukan email]';
    }
}
