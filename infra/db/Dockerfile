FROM postgres:16

# Perbarui pustaka sistem yang punya perbaikan keamanan dari Debian (temuan Trivy).
# krb5 (libgssapi-krb5-2, libk5crypto3, libkrb5-3, libkrb5support0): 13 CVE HIGH, 23 Nov 2026, diperbaiki di 1.21.3-5+deb13u2.
# zstd HIGH (CVE-2026-124851) sudah ada perbaikannya di Debian, base image belum memuatnya
# shadow-utils CVE-2026-150246 (login.defs, passwd; fix 1:4.17.5-0+deb13u1), temuan CI repo public 16 Des 2026
# glibc CVE-2026-136270 (fix 2.41-12+deb13u6) dan openssl CVE-2026-107494, CVE-2026-124709 (fix 3.5.10-1~deb13u1), temuan CI 12 Des 2026
RUN apt-get update \
    && apt-get install -y --no-install-recommends --only-upgrade libzstd1 zstd \
    && rm -rf /var/lib/apt/lists/*

RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends --only-upgrade \
        zlib1g libgssapi-krb5-2 libk5crypto3 libkrb5-3 libkrb5support0 \
        libc6 libc-bin libc-l10n locales libssl3t64 openssl openssl-provider-legacy \
        login.defs passwd; \
    rm -f /usr/local/bin/gosu /etc/ssl/private/ssl-cert-snakeoil.key; \
    find / -xdev -type f -perm /6000 -exec chmod a-s {} +; \
    rm -rf /var/lib/apt/lists/*

USER 999:999
HEALTHCHECK --interval=10s --timeout=5s --start-period=20s --retries=5 \
  CMD pg_isready -U app_owner -d baraya
