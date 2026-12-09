#!/usr/bin/env bash
# Veritabanı yedeği (pg_dump, sıkıştırılmış özel biçim). kurulum.sh her gece 03:00 için cron görevi ekler.
#   sudo bash deploy/yedek.sh
# Geri yükleme: README → Bulut dağıtımı → Yedekten geri yükleme (TimescaleDB, boş veritabanına
# timescaledb_pre_restore() / timescaledb_post_restore() arasında pg_restore ister).
set -euo pipefail
cd "$(dirname "$0")/.."

DIR=${YEDEK_KLASORU:-/var/backups/fabrika}
KEEP_DAYS=${YEDEK_GUN:-14}
DB=$(grep '^POSTGRES_DB=' .env | cut -d= -f2)
PG_USER=$(grep '^POSTGRES_USER=' .env | cut -d= -f2)

mkdir -p "$DIR"
chmod 700 "$DIR"
FILE="$DIR/fabrika_$(date +%Y%m%d_%H%M).dump"
# TimescaleDB: pg_dump uyarıları (sürekli toplulaştırma, hiper tablo parçaları) beklenen durumdur.
docker exec "${DB_KONTEYNER:-fabrika-db}" pg_dump -U "$PG_USER" -d "$DB" -Fc > "$FILE.tmp"
mv "$FILE.tmp" "$FILE"
find "$DIR" -name 'fabrika_*.dump' -mtime +"$KEEP_DAYS" -delete
echo "$(date '+%F %T') yedek alındı: $FILE ($(du -h "$FILE" | cut -f1))"
