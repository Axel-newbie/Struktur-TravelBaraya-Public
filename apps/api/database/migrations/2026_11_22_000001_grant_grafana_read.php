<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Support\Facades\DB;

// Grafana (monitoring) hanya boleh membaca tabel operasional dan audit.
// Tabel users (hash password, secret MFA) sengaja tidak diberikan.
return new class extends Migration
{
    private const TABEL = ['audit_log', 'gps_positions', 'trackers', 'vehicles', 'pools'];

    public function up(): void
    {
        $daftar = implode(', ', self::TABEL);
        DB::statement("DO \$\$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN GRANT SELECT ON {$daftar} TO grafana_ro; END IF; END \$\$");
    }

    public function down(): void
    {
        $daftar = implode(', ', self::TABEL);
        DB::statement("DO \$\$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN REVOKE SELECT ON {$daftar} FROM grafana_ro; END IF; END \$\$");
    }
};
