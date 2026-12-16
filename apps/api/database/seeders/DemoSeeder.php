<?php

namespace Database\Seeders;

use Illuminate\Database\Seeder;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Hash;

class DemoSeeder extends Seeder
{
    public function run(): void
    {
        $file = getenv('SEED_PASSWORDS_FILE');
        if (! $file || ! is_readable($file)) {
            throw new \RuntimeException('SEED_PASSWORDS_FILE tidak ada atau tidak terbaca');
        }

        $pw = [];
        foreach (file($file, FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES) as $baris) {
            [$kunci, $nilai] = array_pad(explode('=', $baris, 2), 2, '');
            $pw[trim($kunci)] = $nilai;
        }

        $now = now();
        foreach (['Cipaganti', 'Surapati'] as $nama) {
            if (! DB::table('pools')->where('name', $nama)->exists()) {
                DB::table('pools')->insert(['name' => $nama, 'city' => 'Bandung', 'created_at' => $now, 'updated_at' => $now]);
            }
        }
        $cipaganti = DB::table('pools')->where('name', 'Cipaganti')->value('id');

        $akun = [
            ['admin', 'admin@baraya.local', 'Admin Pusat', 'admin', null],
            ['operator', 'operator@baraya.local', 'Operator Cipaganti', 'operator', $cipaganti],
            ['agen', 'agen@baraya.local', 'Agen Cipaganti', 'agen', $cipaganti],
        ];
        foreach ($akun as [$kunci, $email, $nama, $role, $pool]) {
            if (strlen($pw[$kunci] ?? '') < 16) {
                throw new \RuntimeException("password untuk $kunci kosong atau terlalu pendek");
            }
            if (DB::table('users')->where('email', $email)->exists()) {
                continue;
            }
            DB::table('users')->insert([
                'pool_id' => $pool, 'name' => $nama, 'email' => $email,
                'password' => Hash::make($pw[$kunci]), 'role' => $role,
                'mfa_enabled' => false, 'created_at' => $now, 'updated_at' => $now,
            ]);
        }
    }
}
