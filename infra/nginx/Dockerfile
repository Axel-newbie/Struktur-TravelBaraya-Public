FROM nginxinc/nginx-unprivileged:1.28-alpine
USER root
# Modul nginx (njs, geoip, image-filter, xslt) tidak dipakai config repo; modul itu menahan nginx di 1.28.2.
# Pin versi di /etc/apk/world dilepas supaya nginx bisa naik.
RUN apk update \
 && apk del nginx-module-njs nginx-module-geoip nginx-module-image-filter nginx-module-xslt \
 && sed -i -E 's/=.*$//' /etc/apk/world \
 && apk upgrade \
 && rm -rf /var/cache/apk/*
USER 101
HEALTHCHECK --interval=10s --timeout=5s --start-period=5s --retries=5 \
  CMD pidof nginx >/dev/null || exit 1
