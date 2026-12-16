#!/bin/bash
# Akun baca-saja untuk Grafana. Idempoten: aman dijalankan ulang.
# Hak SELECT per tabel diberikan oleh migrasi Laravel (grant_grafana_read), karena tabel
# baru ada setelah migrasi berjalan. Tabel users sengaja TIDAK diberikan.
set -euo pipefail
GRAFANA_PW="$(cat /run/secrets/grafana_db_password)"
psql -v ON_ERROR_STOP=1 -v pw="$GRAFANA_PW" \
  --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
SELECT format('CREATE ROLE grafana_ro LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE', :'pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') \gexec
GRANT CONNECT ON DATABASE baraya TO grafana_ro;
GRANT USAGE ON SCHEMA public TO grafana_ro;
ALTER ROLE grafana_ro SET default_transaction_read_only = on;
ALTER ROLE grafana_ro SET statement_timeout = '10s';
SQL
