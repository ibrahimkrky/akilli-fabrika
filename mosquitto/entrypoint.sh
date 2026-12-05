#!/bin/sh
# Parola dosyasını ortam değişkenlerinden üretir, ardından Mosquitto'yu başlatır.
set -e
PASSWD=/mosquitto/data/passwd
: > "$PASSWD"
mosquitto_passwd -b "$PASSWD" simulator "$MQTT_SIMULATOR_PASS"
mosquitto_passwd -b "$PASSWD" ingestion "$MQTT_INGESTION_PASS"
mosquitto_passwd -b "$PASSWD" api "$MQTT_API_PASS"
mosquitto_passwd -b "$PASSWD" admin "$MQTT_ADMIN_PASS"
chown mosquitto:mosquitto "$PASSWD" /mosquitto/data
chmod 0700 "$PASSWD"
exec mosquitto -c /mosquitto/config/mosquitto.conf
