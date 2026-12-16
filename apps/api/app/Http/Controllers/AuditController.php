<?php

namespace App\Http\Controllers;

use Illuminate\Http\JsonResponse;
use Illuminate\Support\Facades\DB;

class AuditController extends Controller
{
    public function index(): JsonResponse
    {
        $rows = DB::select("SELECT id, to_char(at AT TIME ZONE 'Asia/Jakarta', 'YYYY-MM-DD HH24:MI:SS') AS waktu, event, actor_id, actor_role, object, ip, detail FROM audit_log ORDER BY id DESC LIMIT 100");
        return response()->json(['data' => $rows]);
    }
}
