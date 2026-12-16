<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        Schema::create('audit_log', function (Blueprint $table) {
            $table->id();
            $table->timestampTz('at', 3)->useCurrent();
            $table->string('event', 40);
            $table->unsignedBigInteger('actor_id')->nullable();
            $table->string('actor_role', 10)->nullable();
            $table->string('object', 120)->nullable();
            $table->string('ip', 45)->nullable();
            $table->string('detail', 255)->nullable();
            $table->index('at');
            $table->index('event');
        });
        DB::statement("DO \$\$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_rw') THEN REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM app_rw; END IF; END \$\$");
    }

    public function down(): void
    {
        Schema::dropIfExists('audit_log');
    }
};
