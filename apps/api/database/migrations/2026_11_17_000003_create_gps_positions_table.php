<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        Schema::create('gps_positions', function (Blueprint $table) {
            $table->id();
            $table->foreignId('vehicle_id')->constrained('vehicles')->restrictOnDelete();
            $table->string('device_id', 64);
            $table->string('boot_id', 64);
            $table->integer('seq');
            $table->timestampTz('ts', 3);
            $table->timestampTz('server_ts', 3);
            $table->double('lat');
            $table->double('lon');
            $table->double('spd_kmh');
            $table->double('hdg');
            $table->smallInteger('sats');
            $table->double('hdop');
            $table->smallInteger('fix');
            $table->smallInteger('batt_pct');
            $table->boolean('buf')->default(false);
            $table->foreign('device_id')->references('device_id')->on('trackers')->restrictOnDelete();
            $table->unique(['device_id', 'boot_id', 'seq']);
            $table->index(['vehicle_id', 'ts']);
        });
        DB::statement('ALTER TABLE gps_positions ADD CONSTRAINT gps_positions_range_check CHECK (fix IN (1,2) AND spd_kmh BETWEEN 0 AND 250 AND hdg >= 0 AND hdg < 360 AND sats BETWEEN 0 AND 64 AND hdop BETWEEN 0 AND 99.9 AND batt_pct BETWEEN 0 AND 100 AND lat BETWEEN -11.5 AND 6.5 AND lon BETWEEN 94.5 AND 141.5)');
    }

    public function down(): void
    {
        Schema::dropIfExists('gps_positions');
    }
};
