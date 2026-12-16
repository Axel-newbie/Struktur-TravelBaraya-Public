<?php

use Carbon\CarbonImmutable;
use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        Schema::create('departures', function (Blueprint $table) {
            $table->id();
            $table->foreignId('pool_id')->constrained('pools');
            $table->foreignId('vehicle_id')->constrained('vehicles');
            $table->string('tujuan', 80);
            $table->timestampTz('berangkat_at');
            $table->timestamps();
            $table->index(['pool_id', 'berangkat_at']);
        });
        Schema::create('passengers', function (Blueprint $table) {
            $table->id();
            $table->foreignId('departure_id')->constrained('departures');
            $table->string('nama', 80);
            $table->string('telepon', 20);
            $table->unsignedSmallInteger('kursi');
            $table->string('status_bayar', 10);
            $table->unsignedInteger('nominal');
            $table->timestamps();
            $table->unique(['departure_id', 'kursi']);
        });
        DB::statement("ALTER TABLE passengers ADD CONSTRAINT passengers_status_bayar_cek CHECK (status_bayar IN ('lunas','menunggu'))");
        DB::statement("ALTER TABLE passengers ADD CONSTRAINT passengers_kursi_cek CHECK (kursi BETWEEN 1 AND 9)");
        $this->isiDataUji();
        DB::statement("DO \$\$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_rw') THEN REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON departures, passengers FROM app_rw; END IF; END \$\$");
    }

    private function isiDataUji(): void
    {
        $pool = DB::table('pools')->pluck('id', 'name');
        $kend = DB::table('vehicles')->pluck('id', 'code');
        $hari = CarbonImmutable::now('Asia/Jakarta')->startOfDay();
        $jadwal = [
            ['Cipaganti', 'VHC-001', 'Cipaganti - Jakarta', 7, 6],
            ['Cipaganti', 'VHC-002', 'Cipaganti - Jakarta', 9, 5],
            ['Surapati', 'VHC-003', 'Surapati - Jakarta', 8, 4],
        ];
        $now = now();
        $n = 0;
        foreach ($jadwal as [$namaPool, $kode, $tujuan, $jam, $jumlah]) {
            if (! isset($pool[$namaPool], $kend[$kode])) {
                continue;
            }
            $did = DB::table('departures')->insertGetId([
                'pool_id' => $pool[$namaPool], 'vehicle_id' => $kend[$kode], 'tujuan' => $tujuan,
                'berangkat_at' => $hari->setTime($jam, 0)->toIso8601String(),
                'created_at' => $now, 'updated_at' => $now,
            ]);
            for ($k = 1; $k <= $jumlah; $k++) {
                $n++;
                DB::table('passengers')->insert([
                    'departure_id' => $did, 'nama' => 'Penumpang Uji ' . $n,
                    'telepon' => '0812000' . str_pad((string) $n, 5, '0', STR_PAD_LEFT),
                    'kursi' => $k, 'status_bayar' => $k % 3 === 0 ? 'menunggu' : 'lunas',
                    'nominal' => 150000, 'created_at' => $now, 'updated_at' => $now,
                ]);
            }
        }
    }

    public function down(): void
    {
        Schema::dropIfExists('passengers');
        Schema::dropIfExists('departures');
    }
};
