#checkov:skip=CKV_DOCKER_2: healthcheck grafana didefinisikan di docker-compose.yml, bukan di image
# Grafana untuk Baraya: hanya datasource PostgreSQL, Loki (log terpusat), dan panel canvas yang dipertahankan.
# Plugin bawaan lain (MySQL, Tempo, Prometheus, dll.) tidak dipakai dan membawa
# library dengan kerentanan HIGH (temuan Trivy, 22 Nov 2026), jadi dihapus dari image.
# Daftar yang dipertahankan bersifat allowlist: plugin baru di versi berikutnya ikut terhapus.
FROM grafana/grafana:13.3.2@sha256:81556409ba48b2b922e0adb69a2511337d8ba7578f11962eefa6149a2d815101

USER root
RUN set -eux; \
    apk upgrade --no-cache; \
    cd /usr/share/grafana/data/plugins-bundled; \
    find . -mindepth 1 -maxdepth 1 ! -name grafana-postgresql-datasource ! -name canvas ! -name '*loki*' -exec rm -rf {} +; \
    ls

USER 472
