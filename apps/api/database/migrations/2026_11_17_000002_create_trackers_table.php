<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        Schema::create('trackers', function (Blueprint $table) {
            $table->id();
            $table->foreignId('vehicle_id')->constrained('vehicles')->restrictOnDelete();
            $table->string('device_id', 64)->unique();
            $table->string('fingerprint_sha256', 64)->unique();
            $table->string('status', 10)->default('active');
            $table->string('last_boot_id', 64)->nullable();
            $table->integer('last_seq')->nullable();
            $table->timestampTz('last_ts', 3)->nullable();
            $table->double('last_lat')->nullable();
            $table->double('last_lon')->nullable();
            $table->timestamps();
        });
        DB::statement("ALTER TABLE trackers ADD CONSTRAINT trackers_status_check CHECK (status IN ('active','revoked'))");
        DB::statement("ALTER TABLE trackers ADD CONSTRAINT trackers_fp_check CHECK (fingerprint_sha256 ~ '^[0-9a-f]{64}\$')");
    }

    public function down(): void
    {
        Schema::dropIfExists('trackers');
    }
};
