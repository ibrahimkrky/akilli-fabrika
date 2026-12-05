"""Kritik alarm e-postası (FR-09, Şekil 3.1 ok 8).

Gönderim ayrı bir iş parçacığında yapılır; SMTP sunucusu yavaşsa veya erişilemiyorsa alarm motoru beklemez.
Sonuç 'alarms.notified_at' / 'alarms.notify_error' sütunlarına yazılır.
Alıcılar: ALARM_EPOSTA_ROLLERI rollerindeki etkin kullanıcılar ve ALARM_EPOSTA_EK_ALICILAR adresleri.
Geliştirme ortamında Mailpit (http://localhost:8025) gönderilen e-postaları gösterir.
"""
from __future__ import annotations

import logging
import queue
import smtplib
import threading
import time
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

import psycopg
from psycopg.rows import dict_row

from fabrika_common.config import db_dsn, env
from fabrika_common.shifts import factory_tz

log = logging.getLogger("analysis.notify")
RETRY_DELAYS_S = (5, 30, 120)
SEVERITY_TR = {"kritik": "KRİTİK", "uyari": "Uyarı", "bilgi": "Bilgi"}

ALARM_SQL = """
SELECT a.id, a.rule_id, r.name AS rule_name, a.severity, a.machine_id, m.name AS machine_name,
       l.name AS line_name, a.opened_at, a.message, a.notified_at
FROM alarms a JOIN alarm_rules r ON r.id = a.rule_id
JOIN machines m ON m.id = a.machine_id JOIN lines l ON l.id = m.line_id
WHERE a.id = %s
"""
RECIPIENTS_SQL = "SELECT email FROM users WHERE is_active AND role_id = ANY(%s) ORDER BY email"


def build_message(alarm: dict, sender: str, recipients: list[str], app_url: str) -> EmailMessage:
    local = alarm["opened_at"].astimezone(factory_tz())
    msg = EmailMessage()
    msg["Subject"] = (f"[{SEVERITY_TR.get(alarm['severity'], alarm['severity'])}] {alarm['rule_id']} "
                      f"{alarm['rule_name']} — {alarm['machine_id']}")
    msg["From"] = sender
    msg["To"] = ", ".join(recipients)
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain="fabrika.local")
    msg.set_content(
        f"Alarm: {alarm['rule_id']} {alarm['rule_name']}\n"
        f"Makine: {alarm['machine_id']} {alarm['machine_name']} ({alarm['line_name']})\n"
        f"Zaman: {local:%d.%m.%Y %H:%M:%S}\n"
        f"Ayrıntı: {alarm['message']}\n\n"
        f"Alarmı onaylamak için: {app_url.rstrip('/')}/alarmlar\n\n"
        "Bu e-posta Akıllı Fabrika İzleme Sistemi tarafından otomatik gönderilmiştir."
    )
    return msg


class EmailNotifier:
    def __init__(self) -> None:
        self.host = env("SMTP_HOST", "")
        self.port = int(env("SMTP_PORT", "25"))
        self.user = env("SMTP_KULLANICI", "")
        self.password = env("SMTP_PAROLA", "")
        self.starttls = env("SMTP_STARTTLS", "false").lower() == "true"
        self.sender = env("SMTP_GONDEREN", "alarm@fabrika.local")
        self.roles = [r.strip() for r in env("ALARM_EPOSTA_ROLLERI", "makine_muhendisi,sistem_yoneticisi").split(",") if r.strip()]
        self.extra = [a.strip() for a in env("ALARM_EPOSTA_EK_ALICILAR", "").split(",") if a.strip()]
        self.app_url = env("UYGULAMA_ADRESI", "http://localhost:8080")
        self.queue: queue.Queue[int] = queue.Queue()
        self.enabled = bool(self.host)
        if self.enabled:
            threading.Thread(target=self._worker, name="eposta", daemon=True).start()
            log.info("Kritik alarm e-postası etkin (%s:%s, roller: %s)", self.host, self.port, ", ".join(self.roles))
        else:
            log.warning("SMTP_HOST tanımlı değil: kritik alarmlar e-postayla bildirilmeyecek")

    def submit(self, alarm_id: int) -> None:
        if self.enabled:
            self.queue.put(alarm_id)

    # ------------------------------------------------------------------ iş parçacığı
    def _worker(self) -> None:
        while True:
            alarm_id = self.queue.get()
            for attempt, delay in enumerate((0, *RETRY_DELAYS_S)):
                time.sleep(delay)
                try:
                    self._send(alarm_id)
                    break
                except Exception as exc:  # noqa: BLE001 - kayıt edilip yeniden denenir
                    last = attempt == len(RETRY_DELAYS_S)
                    log.warning("Alarm %s e-postası gönderilemedi (deneme %d): %s", alarm_id, attempt + 1, exc)
                    self._record(alarm_id, error=str(exc)[:500] if last else None)

    def _send(self, alarm_id: int) -> None:
        with psycopg.connect(db_dsn(), row_factory=dict_row) as conn:
            alarm = conn.execute(ALARM_SQL, (alarm_id,)).fetchone()
            if alarm is None or alarm["notified_at"] is not None:
                return
            recipients = sorted({r["email"] for r in conn.execute(RECIPIENTS_SQL, (self.roles,))} | set(self.extra))
        if not recipients:
            self._record(alarm_id, error="Alıcı yok (ALARM_EPOSTA_ROLLERI rollerinde etkin kullanıcı bulunamadı)")
            return
        msg = build_message(alarm, self.sender, recipients, self.app_url)
        with smtplib.SMTP(self.host, self.port, timeout=15) as smtp:
            if self.starttls:
                smtp.starttls()
            if self.user:
                smtp.login(self.user, self.password)
            smtp.send_message(msg)
        self._record(alarm_id, sent=True)
        log.info("Alarm %s e-postası gönderildi: %s", alarm_id, ", ".join(recipients))

    def _record(self, alarm_id: int, sent: bool = False, error: str | None = None) -> None:
        if not sent and error is None:
            return
        try:
            with psycopg.connect(db_dsn()) as conn:
                conn.execute("UPDATE alarms SET notified_at = CASE WHEN %s THEN now() END, notify_error = %s WHERE id = %s",
                             (sent, error, alarm_id))
        except psycopg.Error as exc:
            log.warning("E-posta sonucu kaydedilemedi: %s", exc)
