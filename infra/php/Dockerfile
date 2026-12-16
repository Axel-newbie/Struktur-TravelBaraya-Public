FROM composer:2 AS vendor
WORKDIR /app
COPY composer.json composer.lock ./
RUN composer install --no-dev --no-scripts --no-autoloader --prefer-dist --no-interaction
COPY . ./
RUN composer dump-autoload --no-dev --no-scripts --optimize --classmap-authoritative

FROM php:8.5-fpm-alpine
# sockets: dipakai Monolog SyslogUdpHandler untuk mengirim log Laravel ke Alloy/Loki
RUN apk add --no-cache libpq \
 && apk add --no-cache --virtual .build postgresql-dev linux-headers $PHPIZE_DEPS \
 && docker-php-ext-install pdo_pgsql sockets \
 && apk del .build \
 && apk upgrade --no-cache \
 && mv "$PHP_INI_DIR/php.ini-production" "$PHP_INI_DIR/php.ini" \
 && printf 'expose_php=Off\n' > "$PHP_INI_DIR/conf.d/99-hardening.ini"
WORKDIR /var/www/html
COPY --from=vendor /app /var/www/html
USER www-data
EXPOSE 9000
HEALTHCHECK --interval=10s --timeout=5s --start-period=10s --retries=5 \
  CMD pidof php-fpm >/dev/null || exit 1
