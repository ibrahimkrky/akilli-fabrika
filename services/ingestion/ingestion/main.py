"""Veri alma servisi (Rapor Şekil 3.1, oklar 2–4).

  * Kalıcı oturumla (clean_session=False, sabit client id) 'fabrika/#' konusuna QoS 1 abone olur.
  * Her mesajı mesaj sözleşmesine göre doğrular (FR-03); geçersiz mesaj 'rejected_messages'e yazılır.
  * Geçerli mesaj zaman serisi tablosuna yazılır (FR-04); (makine, tip, zaman) tekrarları yok sayılır (NFR-03).
  * Mesajlar gruplar hâlinde yazılır: 20 ms içinde gelenler (en fazla 500) tek veritabanı işleminde. Mesaj başına
    ayrı işlem saniyede ~350 mesajda tıkanıyordu (yük testi, 500 ölçüm noktası); grupla 1000 nokta karşılanır.
  * PUBACK yalnızca veritabanı yazımı onaylandıktan SONRA gönderilir (manual_ack). Servis yazımdan önce
    çökerse aracı mesajı yeniden gönderir; tekrar gelen mesaj tekilleştirme ile tek kayıt olur.
  * Doğrulanan veri 'dogrulanmis/...' konusuna yeniden yayınlanır; API bunu WebSocket'e iletir
    (Şekil 3.1 ok 4: veritabanı beklenmeden canlı yol).
"""
from __future__ import annotations

import json
import queue
import time
from datetime import datetime, timezone
from typing import NamedTuple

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
BATCH_MAX = 500              # bir veritabanı işleminde en fazla mesaj
BATCH_WAIT_S = 0.02          # ilk mesajdan sonra grubu toplamak için beklenen en uzun süre


class Incoming(NamedTuple):
    topic: str
    raw: bytes
    mid: int
    qos: int
    received: datetime


class Ingestion:
    def __init__(self) -> None:
        self.conn: psycopg.Connection | None = None
        self.stats = {"ok": 0, "duplicate": 0, "rejected": 0}
        self.catalog = Catalog()
        self._catalog_loaded_at = 0.0
        self._last_report = time.monotonic()
        self.queue: queue.Queue[Incoming] = queue.Queue()
        self.batches = self.batch_msgs = 0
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

    def write(self, fn):
        """Yazımı DB erişilebilir olana kadar yeniden dener; fn'in sonucunu döndürür."""
        wait = 1.0
        while True:
            conn = self.db()
            try:
                with conn.cursor() as cur:
                    result = fn(cur)
                conn.commit()
                return result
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
            def names(codes: set[str]) -> str:   # yüzlerce makine eklenince günlüğü doldurmasın
                items = sorted(codes)
                return ", ".join(items[:10]) + (f" … (+{len(items) - 10})" if len(items) > 10 else "") if items else "-"
            log.info("Katalog: %d makine, %d istasyon (eklenen: %s; çıkarılan: %s)", len(new),
                     len(self.catalog.stations), names(new - old), names(old - new))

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
        # MQTT iş parçacığı yalnızca kuyruğa ekler; yazım ve PUBACK işçi döngüsündedir (run).
        self.queue.put(Incoming(msg.topic, msg.payload, msg.mid, msg.qos, datetime.now(timezone.utc)))

    # ------------------------------------------------------------- toplu işleme
    def next_batch(self) -> list[Incoming]:
        """İlk mesajı bekler, ardından BATCH_WAIT_S içinde gelenleri (en fazla BATCH_MAX) toplar."""
        batch = [self.queue.get()]
        deadline = time.monotonic() + BATCH_WAIT_S
        while len(batch) < BATCH_MAX:
            left = deadline - time.monotonic()
            try:
                batch.append(self.queue.get(timeout=left) if left > 0 else self.queue.get_nowait())
            except queue.Empty:
                break
        return batch

    def parse(self, item: Incoming):
        """Doğrulanmış (parsed, payload) ya da reddedilen mesaj satırı döndürür."""
        try:
            try:
                return parse_message(item.topic, item.raw, self.catalog), None
            except UnknownDeviceError:
                # Makine Yönetim sayfasından az önce eklenmiş olabilir: kataloğu yenile, bir kez daha dene
                if not self.maybe_refresh_catalog(CATALOG_MISS_REFRESH_S):
                    raise
                return parse_message(item.topic, item.raw, self.catalog), None
        except MessageError as exc:
            log.warning("Mesaj reddedildi [%s]: %s", item.topic, exc)
            return None, (item.topic, item.raw.decode("utf-8", errors="replace")[:4000], str(exc))

    def process(self, batch: list[Incoming]) -> None:
        """Bir grup mesajı tek veritabanı işleminde yazar, ardından PUBACK gönderir ve canlı yola yayınlar.
        Grup yazımı veri hatasıyla başarısız olursa mesajlar tek tek yazılır (hatalı olan reddedilir)."""
        self.maybe_refresh_catalog()
        rows: dict[str, list[tuple]] = {"enerji": [], "uretim": [], "ortam": []}
        valid: list[tuple[str, int, Incoming, object, object]] = []   # (tip, satır sırası, mesaj, parsed, payload)
        rejected: list[tuple] = []
        for item in batch:
            result, reject = self.parse(item)
            if reject:
                rejected.append(reject)
                continue
            parsed, payload = result
            if isinstance(payload, EnerjiMsg):
                row = (payload.ts, parsed.machine.code, payload.seq, payload.voltaj_v, payload.akim_a, payload.guc_kw,
                       payload.reaktif_kvar, payload.guc_faktoru, payload.enerji_kwh)
            elif isinstance(payload, UretimMsg):
                row = (payload.ts, parsed.machine.code, payload.seq, payload.durum, payload.adet_iyi, payload.adet_fire,
                       payload.cevrim_s)
            else:
                assert isinstance(payload, OrtamMsg)
                row = (payload.ts, parsed.device, payload.seq, payload.sicaklik_c, payload.nem_yuzde, payload.co2_ppm)
            kind = parsed.msg_type
            valid.append((kind, len(rows[kind]), item, parsed, payload))
            rows[kind].append(row)

        def write_all(cur) -> dict[str, list[bool]]:
            inserted = {}
            for kind, sql in (("enerji", INSERT_ENERGY), ("uretim", INSERT_PRODUCTION), ("ortam", INSERT_AMBIENT)):
                if not rows[kind]:
                    continue
                cur.executemany(sql + " RETURNING 1", rows[kind], returning=True)
                flags = []
                while True:                       # her satırın sonucu: yazıldı mı, tekrar mı
                    flags.append(cur.fetchone() is not None)
                    if not cur.nextset():
                        break
                inserted[kind] = flags
            if rejected:
                cur.executemany(INSERT_REJECTED, rejected)
            return inserted

        try:
            inserted = self.write(write_all)
        except psycopg.Error as exc:
            if len(batch) == 1:
                item = batch[0]
                log.exception("Mesaj işlenemedi [%s]", item.topic)
                text = item.raw.decode("utf-8", errors="replace")[:4000]
                self.write(lambda cur: cur.execute(INSERT_REJECTED, (item.topic, text, f"İşlenemedi: {exc}")))
                self.stats["rejected"] += 1
                self.client.ack(item.mid, item.qos)
                return
            log.warning("Grup yazımı başarısız (%s); %d mesaj tek tek yazılıyor", exc, len(batch))
            for item in batch:
                self.process([item])
            return

        # Yazım kalıcı: PUBACK gönder (servis bundan önce çökerse aracı mesajları yeniden gönderir)
        for item in batch:
            self.client.ack(item.mid, item.qos)
        self.stats["rejected"] += len(rejected)
        for kind, idx, item, parsed, payload in valid:
            if not inserted[kind][idx]:
                self.stats["duplicate"] += 1
                continue                          # tekrar eden mesaj: canlı yola da tekrar gönderme
            self.stats["ok"] += 1
            ref = parsed.machine.code if parsed.machine else parsed.device
            live = payload.model_dump(mode="json")
            live.update({"ts": format_ts(payload.ts), "ref": ref, "hat": parsed.line, "tip": parsed.msg_type,
                         "alindi_ts": format_ts(item.received)})
            self.client.publish(f"dogrulanmis/{parsed.line}/{parsed.device}/{parsed.msg_type}",
                                json.dumps(live, ensure_ascii=False), qos=0)
        self.batches += 1
        self.batch_msgs += len(batch)

    def _maybe_report(self) -> None:
        if time.monotonic() - self._last_report >= 60:
            log.info("Son 60 sn: kaydedilen=%d tekrar=%d reddedilen=%d (ortalama grup %.1f mesaj, kuyruk %d)",
                     self.stats["ok"], self.stats["duplicate"], self.stats["rejected"],
                     self.batch_msgs / self.batches if self.batches else 0, self.queue.qsize())
            self.stats = dict.fromkeys(self.stats, 0)
            self.batches = self.batch_msgs = 0
            self._last_report = time.monotonic()

    def run(self) -> None:
        retry(self.load_catalog, "Katalog yükleme", log)
        retry(lambda: self.client.connect(self.mqtt["host"], self.mqtt["port"], keepalive=30),
              "MQTT bağlantısı", log)
        self.client.loop_start()
        while True:
            batch = self.next_batch()
            try:
                self.process(batch)
            except Exception:  # noqa: BLE001 - beklenmeyen hata servisi durdurmamalı
                log.exception("Mesaj grubu işlenemedi")
                for item in batch:
                    self.client.ack(item.mid, item.qos)
            self._maybe_report()


def main() -> None:
    Ingestion().run()


if __name__ == "__main__":
    main()
