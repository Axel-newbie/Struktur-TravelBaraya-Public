<?php

namespace Database\Seeders;

use Illuminate\Database\Seeder;
use Illuminate\Support\Facades\DB;

class FleetSeeder extends Seeder
{
    public function run(): void
    {
        $pools = DB::table('pools')->pluck('id', 'name');
        $armada = [
            ['VHC-001', 'BRY-01', 'Cipaganti'],
            ['VHC-002', 'BRY-02', 'Cipaganti'],
            ['VHC-003', 'BRY-03', 'Surapati'],
        ];
        $rows = [];
        foreach ($armada as [$code, $label, $pool]) {
            if (! isset($pools[$pool])) {
                throw new \RuntimeException("pool tidak ada: {$pool}");
            }
            $rows[] = [
                'pool_id' => $pools[$pool],
                'code' => $code,
                'label' => $label,
                'route_label' => 'Bandung - Jakarta',
                'created_at' => now(),
                'updated_at' => now(),
            ];
        }
        DB::table('vehicles')->insertOrIgnore($rows);
    }
}
