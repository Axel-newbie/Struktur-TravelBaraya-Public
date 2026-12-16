#!/bin/sh
set -eu
baca() { [ -r "$1" ] || { echo "secret tidak terbaca: $1" >&2; exit 1; }; cat "$1"; }
if [ -n "${APP_KEY_FILE:-}" ]; then APP_KEY="$(baca "$APP_KEY_FILE")"; export APP_KEY; fi
if [ -n "${DB_PASSWORD_FILE:-}" ]; then DB_PASSWORD="$(baca "$DB_PASSWORD_FILE")"; export DB_PASSWORD; fi
unset APP_KEY_FILE DB_PASSWORD_FILE
exec docker-php-entrypoint "$@"
