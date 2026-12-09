#!/usr/bin/env bash
# Akıllı Fabrika — bulut sunucusuna kurulum (Ubuntu 22.04 / 24.04, herhangi bir sağlayıcı).
#
# Kullanım (sunucuda, depo klasörünün içinde):
#   sudo ALAN_ADI=fabrika.ornek.com ACME_EPOSTA=it@ornek.com ILK_YONETICI_EMAIL=ad.soyad@ornek.com \
#        bash deploy/kurulum.sh
#
# İsteğe bağlı: SMTP_HOST, SMTP_PORT, SMTP_STARTTLS, SMTP_KULLANICI, SMTP_PAROLA, SMTP_GONDEREN, VARDIYALAR
#
# Yaptıkları:
#  1. Docker Engine ve Compose eklentisini Ubuntu paket deposundan kurar (yoksa).
#  2. Güvenlik duvarında yalnızca 22, 80 ve 443 numaralı portları açar.
#  3. .env yoksa .env.example'dan üretir: tüm parolalar ve JWT anahtarı rastgele oluşturulur.
#     İlk yönetici parolası ekrana BİR KEZ yazılır; ilk girişten sonra değiştirin.
#  4. Sistemi üretim ayarlarıyla başlatır ve sağlık denetimi yapar.
#  5. Gece 03:00'te veritabanı yedeği alan cron görevini ekler (deploy/yedek.sh).
set -euo pipefail

cd "$(dirname "$0")/.."
ROOT=$(pwd)

if [[ $EUID -ne 0 ]]; then
  echo "Bu betik sudo ile çalıştırılmalı." >&2
  exit 1
fi

# ---------------------------------------------------------------- 1. Docker
if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
  echo "Docker kuruluyor…"
  apt-get update -q
  apt-get install -y -q docker.io docker-compose-v2 ufw openssl
  systemctl enable --now docker
fi

# ---------------------------------------------------------------- 2. Güvenlik duvarı
if command -v ufw >/dev/null; then
  ufw allow 22/tcp >/dev/null
  ufw allow 80/tcp >/dev/null
  ufw allow 443/tcp >/dev/null
  ufw allow 443/udp >/dev/null
  ufw --force enable >/dev/null
  echo "Güvenlik duvarı: yalnızca 22, 80, 443 açık"
fi

# ---------------------------------------------------------------- 3. .env
rand() { openssl rand -base64 48 | tr -dc 'A-Za-z0-9' | head -c "$1"; }
set_env() {   # set_env ANAHTAR değer: .env içindeki satırı değiştirir (değerdeki özel karakterler korunur)
  local key=$1 value=$2
  grep -v "^${key}=" .env > .env.tmp || true
  printf '%s=%s\n' "$key" "$value" >> .env.tmp
  mv .env.tmp .env
  chmod 600 .env
}

if [[ ! -f .env ]]; then
  : "${ALAN_ADI:?ALAN_ADI verilmeli (ör. fabrika.ornek.com)}"
  : "${ACME_EPOSTA:?ACME_EPOSTA verilmeli (Let’s Encrypt bildirimleri)}"
  : "${ILK_YONETICI_EMAIL:?ILK_YONETICI_EMAIL verilmeli}"
  cp .env.example .env
  chmod 600 .env
  ADMIN_PASS="$(rand 12)Aa1!"
  set_env POSTGRES_PASSWORD "$(rand 32)"
  set_env MQTT_SIMULATOR_PASS "$(rand 24)"
  set_env MQTT_INGESTION_PASS "$(rand 24)"
  set_env MQTT_API_PASS "$(rand 24)"
  set_env MQTT_ADMIN_PASS "$(rand 24)"
  set_env JWT_SECRET "$(rand 64)"
  set_env ILK_YONETICI_EMAIL "$ILK_YONETICI_EMAIL"
  set_env ILK_YONETICI_PAROLA "$ADMIN_PASS"
  set_env COOKIE_SECURE true
  set_env ALAN_ADI "$ALAN_ADI"
  set_env ACME_EPOSTA "$ACME_EPOSTA"
  set_env UYGULAMA_ADRESI "https://${ALAN_ADI}"
  set_env SMTP_HOST "${SMTP_HOST:-}"
  for k in SMTP_PORT SMTP_STARTTLS SMTP_KULLANICI SMTP_PAROLA SMTP_GONDEREN VARDIYALAR; do
    [[ -n "${!k:-}" ]] && set_env "$k" "${!k}"
  done
  echo
  echo "================================================================"
  echo " .env oluşturuldu (yalnızca root okuyabilir)."
  echo " İlk yönetici: ${ILK_YONETICI_EMAIL}"
  echo " Geçici parola: ${ADMIN_PASS}"
  echo " Bu parolayı şimdi not edin ve ilk girişten sonra değiştirin."
  echo "================================================================"
  echo
else
  echo ".env zaten var; değiştirilmedi."
fi

# ---------------------------------------------------------------- 4. Başlat
COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.prod.yml)
"${COMPOSE[@]}" up -d --build --remove-orphans

DOMAIN=$(grep '^ALAN_ADI=' .env | cut -d= -f2)
echo "API'nin açılması bekleniyor…"
for _ in $(seq 1 60); do
  if "${COMPOSE[@]}" exec -T api python -c \
     "import urllib.request;urllib.request.urlopen('http://localhost:8000/api/v1/health',timeout=3)" 2>/dev/null; then
    echo "Sistem çalışıyor: https://${DOMAIN}"
    break
  fi
  sleep 3
done

# ---------------------------------------------------------------- 5. Yedek
CRON=/etc/cron.d/fabrika-yedek
echo "0 3 * * * root ${ROOT}/deploy/yedek.sh >> /var/log/fabrika-yedek.log 2>&1" > "$CRON"
chmod 644 "$CRON"
echo "Günlük veritabanı yedeği: her gece 03:00, /var/backups/fabrika (14 gün saklanır)"
echo "Sertifika ilk istekte alınır; DNS kaydı henüz yayılmadıysa birkaç dakika sonra tekrar deneyin."
