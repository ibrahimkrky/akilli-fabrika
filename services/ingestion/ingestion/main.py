"""Veri alma servisi (Rapor Şekil 3.1, oklar 2–4).

  * Kalıcı oturumla (clean_session=False, sabit client id) 'fabrika/#' konusuna QoS 1 abone olur.
  * Her mesajı mesaj sözleşmesine göre doğrular (FR-03); geçersiz mesaj 'rejected_messages'e yazılır.
  * Geçerli mesaj zaman serisi tablosuna yazılır (FR-04); (makine, tip, zaman) tekrarları yok sayılır (NFR-03).
  * PUBACK yalnızca veritabanı yazımı onaylandıktan SONRA gönderilir (manual_ack). Servis yazımdan önce
    çökerse aracı mesajı yeniden gönderir; tekrar gelen mesaj tekilleştirme ile tek kayıt olur.
  * Doğrulanan veri 'dogrulanmis/...' konusuna yeniden yayınlanır; API bunu WebSocket'e iletir
    (Şekil 3.1 ok 4: veritabanı beklenmeden canlı yol).
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone

import paho.mqtt.client as mqtt
import psycopg

from psycopg.rows import dict_row

from fabrika_common.catalog import CATALOG_MACHINES_SQL, CATALOG_STATIONS_SQL, Catalog
from fabrika_common.config import db_dsn, mqtt_settings, retry, setup_logging
from fabrika_common.schemas import (EnerjiMsg, MessageError, OrtamMsg, UnknownDeviceError, UretimMsg, format_ts,
                                    parse_message)

log = setup_logging("ingestion")

INSERT_ENERGY = """
INSERT INTO telemetry (time, machine_id, msg_type, seq, voltage, current, active_power,
                       reactive_power, power_factor, energy_kwh)
VALUES (%s, %s, 'enerji', %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (machine_id, msg_type, time) DO NOTHING
"""
INSERT_PRODUCTION = """
INSERT INTO telemetry (time, machine_id, msg_type, seq, status, good_parts, scrap_parts, cycle_time)
VALUES (%s, %s, 'uretim', %s, %s, %s, %s, %s)
ON CONFLICT (machine_id, msg_type, time) DO NOTHING
"""
INSERT_AMBIENT = """
INSERT INTO ambient (time, station_id, seq, temperature_c, humidity_pct, co2_ppm)
VALUES (%s, %s, %s, %s, %s, %s)
ON CONFLICT (station_id, time) DO NOTHING
"""
INSERT_REJECTED = "INSERT INTO rejected_messages (topic, raw_payload, error) VALUES (%s, %s, %s)"
CATALOG_REFRESH_S = 30       # katalog bu aralıkla yenilenir
CATALOG_MISS_REFRESH_S = 5   # bilinmeyen cihaz gelirse en erken bu kadar sonra yeniden okunur


class Ingestion:
    def __init__(self) -> None:
        self.conn: psycopg.Connection | None = None
        self.stats = {"ok": 0, "duplicate": 0, "rejected": 0}
        self.catalog = Catalog()
        self._catalog_loaded_at = 0.0
        self._last_report = time.monotonic()
        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id="fabrika-ingestion",
            clean_session=False,        # kalıcı oturum
            manual_ack=True,            # PUBACK'i DB yazımından sonra biz göndeririz
        )
        s = mqtt_settings()
        if s["username"]:
            self.client.username_pw_set(s["username"], s["password"])
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message
        self.client.reconnect_delay_set(1, 30)
        self.mqtt = s

    # ------------------------------------------------------------- veritabanı
    def db(self) -> psycopg.Connection:
        if self.conn is None or self.conn.closed:
            self.conn = retry(lambda: psycopg.connect(db_dsn(), autocommit=False), "Veritabanı bağlantısı", log)
            log.info("Veritabanına bağlanıldı")
        return self.conn

    def write(self, fn) -> int:
        """Yazımı DB erişilebilir olana kadar yeniden dener; etkilenen satır sayısını döndürür."""
        wait = 1.0
        while True:
            conn = self.db()
            try:
                with conn.cursor() as cur:
                    fn(cur)
                    rowcount = cur.rowcount
                conn.commit()
                return rowcount
            except psycopg.OperationalError as exc:
                log.warning("Veritabanı yazımı başarısız (%s); yeniden denenecek", exc)
                try:
                    conn.close()
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(wait)
                wait = min(wait * 2, 30)
            except psycopg.Error:
                conn.rollback()
                raise

    # ---------------------------------------------------------------- katalog
    def load_catalog(self) -> None:
        """Etkin makine ve istasyonları veritabanından okur (Yönetim sayfasındaki değişiklikler)."""
        conn = self.db()
        try:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(CATALOG_MACHINES_SQL)
                machines = cur.fetchall()
                cur.execute(CATALOG_STATIONS_SQL)
                stations = cur.fetchall()
            conn.commit()
        except psycopg.Error:
            conn.rollback()
            raise
        old = set(self.catalog.machines)
        self.catalog = Catalog.from_rows(machines, stations)
        self._catalog_loaded_at = time.monotonic()
        new = set(self.catalog.machines)
        if old != new:
            log.info("Katalog: %d makine, %d istasyon (eklenen: %s, çıkarılan: %s)", len(new),
                     len(self.catalog.stations), sorted(new - old) or "-", sorted(old - new) or "-")

    def maybe_refresh_catalog(self, force_after: float = CATALOG_REFRESH_S) -> bool:
        if time.monotonic() - self._catalog_loaded_at < force_after:
            return False
        try:
            self.load_catalog()
            return True
        except psycopg.Error as exc:
            log.warning("Katalog yenilenemedi: %s", exc)
            return False

    # ------------------------------------------------------------------ MQTT
    def on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            log.error("MQTT bağlantısı reddedildi: %s", reason_code)
            return
        log.info("MQTT aracısına bağlanıldı (oturum devam ediyor: %s)", flags.session_present)
        client.subscribe("fabrika/#", qos=1)

    def on_message(self, client, userdata, msg) -> None:
        received = datetime.now(timezone.utc)
        try:
            self.handle(msg.topic, msg.payload, received)
        except Exception as exc:  # noqa: BLE001 - beklenmeyen hata servisi durdurmamalı
            log.exception("Mesaj işlenemedi [%s]", msg.topic)
            text = msg.payload.decode("utf-8", errors="replace")[:4000]
            self.write(lambda cur: cur.execute(INSERT_REJECTED, (msg.topic, text, f"İşlenemedi: {exc}")))
        finally:
            client.ack(msg.mid, msg.qos)
        self._maybe_report()

    def handle(self, topic: str, raw: bytes, received: datetime) -> None:
        self.maybe_refresh_catalog()
        try:
            try:
                parsed, payload = parse_message(topic, raw, self.catalog)
            except UnknownDeviceError:
                # Makine Yönetim sayfasından az önce eklenmiş olabilir: kataloğu yenile, bir kez daha dene
                if not self.maybe_refresh_catalog(CATALOG_MISS_REFRESH_S):
                    raise
                parsed, payload = parse_message(topic, raw, self.catalog)
        except MessageError as exc:
            self.stats["rejected"] += 1
            text = raw.decode("utf-8", errors="replace")[:4000]
            self.write(lambda cur: cur.execute(INSERT_REJECTED, (topic, text, str(exc))))
            log.warning("Mesaj reddedildi [%s]: %s", topic, exc)
            return

        if isinstance(payload, EnerjiMsg):
            m = parsed.machine
            n = self.write(lambda cur: cur.execute(INSERT_ENERGY, (
                payload.ts, m.code, payload.seq, payload.voltaj_v, payload.akim_a, payload.guc_kw,
                payload.reaktif_kvar, payload.guc_faktoru, payload.enerji_kwh)))
            ref = m.code
        elif isinstance(payload, UretimMsg):
            m = parsed.machine
            n = self.write(lambda cur: cur.execute(INSERT_PRODUCTION, (
                payload.ts, m.code, payload.seq, payload.durum, payload.adet_iyi, payload.adet_fire,
                payload.cevrim_s)))
            ref = m.code
        else:
            assert isinstance(payload, OrtamMsg)
            n = self.write(lambda cur: cur.execute(INSERT_AMBIENT, (
                payload.ts, parsed.device, payload.seq, payload.sicaklik_c, payload.nem_yuzde,
                payload.co2_ppm)))
            ref = parsed.device

        if n == 0:
            self.stats["duplicate"] += 1
            return  # tekrar eden mesaj: canlı yola da tekrar gönderme
        self.stats["ok"] += 1

        live = payload.model_dump(mode="json")
        live.update({"ts": format_ts(payload.ts), "ref": ref, "hat": parsed.line, "tip": parsed.msg_type,
                     "alindi_ts": format_ts(received)})
        self.client.publish(f"dogrulanmis/{parsed.line}/{parsed.device}/{parsed.msg_type}",
                            json.dumps(live, ensure_ascii=False), qos=0)

    def _maybe_report(self) -> None:
        if time.monotonic() - self._last_report >= 60:
            log.info("Son 60 sn: kaydedilen=%(ok)d tekrar=%(duplicate)d reddedilen=%(rejected)d", self.stats)
            self.stats = dict.fromkeys(self.stats, 0)
            self._last_report = time.monotonic()

    def run(self) -> None:
        retry(self.load_catalog, "Katalog yükleme", log)
        retry(lambda: self.client.connect(self.mqtt["host"], self.mqtt["port"], keepalive=30),
              "MQTT bağlantısı", log)
        self.client.loop_forever(retry_first_connection=True)


def main() -> None:
    Ingestion().run()


if __name__ == "__main__":
    main()
