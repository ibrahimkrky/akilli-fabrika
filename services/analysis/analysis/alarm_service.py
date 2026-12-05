"""Alarm servisi: veritabanındaki yeni ölçümleri kısa periyotla okur, kural motorunu çalıştırır, olayları yazar.

* Periyot ALARM_PERIYOT_S (varsayılan 2 sn). H4: koşul sağlandıktan sonra alarm 5 sn içinde ekranda.
* Olay yazımı ve 'pg_notify' aynı işlemde yapılır; API bildirimi yalnızca kayıt kalıcı olunca alır.
* Kurallar ve makine listesi KATALOG_YENILEME_S saniyede bir yeniden okunur (Yönetim sayfasındaki değişiklikler).
* Yeniden başlatma: açık alarmlar motora yüklenir, son RAPOR süresi kadar ölçüm yeniden işlenerek süre sayaçları
  ısıtılır. Önceki çalışmada işlenmiş zamana ('alarm_engine_state') ait olaylar tekrar yazılmaz.
"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timedelta, timezone

import psycopg
from psycopg.rows import dict_row

from fabrika_common.config import db_dsn, env_float, retry

from .alarms import AlarmEngine, AlarmEvent, MachineInfo, Rule
from .notify import EmailNotifier

log = logging.getLogger("analysis.alarm")
RELOAD_S = 5.0
MAX_REPLAY = timedelta(hours=2)
LATE_MARGIN = timedelta(seconds=10)     # geç kaydedilen ölçümler için geriye bakma payı

RULES_SQL = """SELECT id, name, severity, open_threshold, close_threshold, duration_s, enabled FROM alarm_rules"""
MACHINES_SQL = """SELECT m.id, m.nominal_kw, l.is_production AS has_state
                  FROM machines m JOIN lines l ON l.id = m.line_id WHERE m.is_active AND l.is_active"""
ROWS_SQL = """SELECT time, machine_id, msg_type, active_power, power_factor, status
              FROM telemetry WHERE time > %s AND time <= %s ORDER BY time"""
INSERT_SQL = """
INSERT INTO alarms (rule_id, machine_id, severity, state, opened_at, value, message)
VALUES (%(rule_id)s, %(machine_id)s, %(severity)s, 'acik', %(time)s, %(value)s, %(message)s)
ON CONFLICT (rule_id, machine_id) WHERE closed_at IS NULL DO NOTHING
RETURNING id
"""
CLOSE_SQL = """
UPDATE alarms SET state = 'kapandi', closed_at = %(time)s, close_value = %(value)s, close_reason = %(message)s
WHERE rule_id = %(rule_id)s AND machine_id = %(machine_id)s AND closed_at IS NULL
RETURNING id, severity
"""
WATERMARK_SQL = """
INSERT INTO alarm_engine_state (id, processed_until) VALUES (1, %s)
ON CONFLICT (id) DO UPDATE SET processed_until = GREATEST(alarm_engine_state.processed_until, EXCLUDED.processed_until)
"""


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class AlarmService:
    def __init__(self) -> None:
        self.period = env_float("ALARM_PERIYOT_S", 2)
        self.notifier = EmailNotifier()
        self.conn: psycopg.Connection | None = None
        self.engine: AlarmEngine | None = None

    def run(self) -> None:
        log.info("Alarm motoru başladı (periyot %.1f sn)", self.period)
        while True:
            started = time.monotonic()
            try:
                if self.conn is None or self.conn.closed:
                    self.conn = retry(lambda: psycopg.connect(db_dsn(), row_factory=dict_row), "Veritabanı bağlantısı", log)
                    self.engine = None
                if self.engine is None:
                    self._init()
                self._step()
            except psycopg.OperationalError as exc:
                log.warning("Veritabanı hatası: %s", exc)
                self.conn = None
            except (psycopg.errors.UndefinedTable, psycopg.errors.UndefinedColumn) as exc:
                # API şema göçünü açılışta uygular; ilk saniyelerde tablo henüz olmayabilir
                log.warning("Şema göçü bekleniyor: %s", str(exc).splitlines()[0])
                self.conn.rollback()
                self.engine = None
                time.sleep(3)
            except Exception:  # noqa: BLE001 - döngü durmamalı; motor baştan kurulur
                log.exception("Alarm değerlendirmesi başarısız")
                if self.conn is not None and not self.conn.closed:
                    self.conn.rollback()
                self.engine = None
                time.sleep(5)
            time.sleep(max(0.0, self.period - (time.monotonic() - started)))

    # ------------------------------------------------------------------ kurulum
    def _init(self) -> None:
        assert self.conn
        now = datetime.now(timezone.utc)
        eng = AlarmEngine()
        cur = self.conn.cursor()
        for r in cur.execute("SELECT rule_id, machine_id, opened_at FROM alarms WHERE closed_at IS NULL"):
            eng.restore(r["rule_id"], r["machine_id"], r["opened_at"])
        restored = len(eng.active)
        row = cur.execute("SELECT processed_until FROM alarm_engine_state WHERE id = 1").fetchone()
        # Bu zamana kadarki ölçümlerin olayları önceki çalışmada yazıldı; geri oynatmada yalnızca sayaçları ısıtır
        self.replay_until = row["processed_until"] if row else now
        self.engine = eng
        self._pending: list[AlarmEvent] = []
        self._reload(now)
        lookback = timedelta(seconds=max((r.duration_s for r in eng.rules.values() if r.enabled), default=0) + 60)
        self.cursor: dict[tuple[str, str], datetime] = {}
        self.since = now - min(lookback, MAX_REPLAY)
        self.last_reload = time.monotonic()
        # Bildirimi yarım kalmış kritik alarmlar (ör. servis gönderimden önce yeniden başladı)
        for r in cur.execute("""SELECT id FROM alarms WHERE severity = 'kritik' AND notified_at IS NULL
                                AND notify_error IS NULL AND opened_at > now() - interval '1 hour'"""):
            self.notifier.submit(r["id"])
        self.conn.commit()
        log.info("Alarm motoru hazır: %d kural, %d makine, %d açık alarm; %s geriye işlenecek",
                 len(eng.rules), len(eng.machines), restored, lookback)

    def _reload(self, now: datetime) -> None:
        assert self.conn and self.engine
        cur = self.conn.cursor()
        rules = {r["id"]: Rule(r["id"], r["name"], r["severity"], r["open_threshold"], r["close_threshold"],
                               float(r["duration_s"]), r["enabled"]) for r in cur.execute(RULES_SQL)}
        machines = {r["id"]: MachineInfo(r["id"], float(r["nominal_kw"]), r["has_state"]) for r in cur.execute(MACHINES_SQL)}
        self._pending += self.engine.set_rules(rules, now) + self.engine.set_machines(machines, now)

    # ------------------------------------------------------------------ periyodik adım
    def _step(self) -> None:
        assert self.conn and self.engine
        eng = self.engine
        now = datetime.now(timezone.utc)
        if time.monotonic() - self.last_reload >= RELOAD_S:
            self._reload(now)
            self.last_reload = time.monotonic()

        events, self._pending = self._pending, []
        latest = self.since
        for row in self.conn.execute(ROWS_SQL, (self.since, now)):
            key = (row["machine_id"], row["msg_type"])
            t = row["time"]
            if t <= self.cursor.get(key, self.since):
                continue   # aynı ölçüm bir önceki adımda işlendi
            self.cursor[key] = t
            latest = max(latest, t)
            if row["msg_type"] == "enerji":
                events += eng.energy(row["machine_id"], t, row["active_power"], row["power_factor"])
            elif row["status"]:
                events += eng.production(row["machine_id"], t, row["status"])
        events += eng.tick(now)

        # Sonraki pencere: en yeni ölçümden LATE_MARGIN geriye. Bundan daha geç kaydedilen ölçüm
        # (ör. uzun kesinti sonrası birikmiş kuyruk) motor tarafından atlanır.
        for key in [k for k in self.cursor if k[0] not in eng.machines]:
            del self.cursor[key]
        self.since = max(self.since, latest - LATE_MARGIN)
        self._write([e for e in events if e.time > self.replay_until], latest)

    def _write(self, events: list[AlarmEvent], processed_until: datetime) -> None:
        assert self.conn and self.engine
        critical: list[int] = []
        with self.conn.cursor() as cur:
            for e in events:
                rule = self.engine.rules.get(e.rule_id)
                p = {"rule_id": e.rule_id, "machine_id": e.machine_id, "time": e.time, "value": e.value,
                     "message": e.message, "severity": rule.severity if rule else "uyari"}
                row = cur.execute(INSERT_SQL if e.kind == "ac" else CLOSE_SQL, p).fetchone()
                if row is None:
                    continue    # zaten açık / zaten kapalı
                severity = p["severity"] if e.kind == "ac" else row["severity"]
                payload = {"olay": "acildi" if e.kind == "ac" else "kapandi", "id": row["id"], "kural": e.rule_id,
                           "makine": e.machine_id, "onem": severity, "zaman": _iso(e.time), "mesaj": e.message}
                cur.execute("SELECT pg_notify('alarm', %s)", (json.dumps(payload, ensure_ascii=False),))
                log.info("Alarm %s: %s %s — %s", payload["olay"], e.rule_id, e.machine_id, e.message)
                if e.kind == "ac" and severity == "kritik":
                    critical.append(row["id"])
            cur.execute(WATERMARK_SQL, (processed_until,))
        self.conn.commit()
        for alarm_id in critical:
            self.notifier.submit(alarm_id)
