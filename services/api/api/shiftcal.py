"""Vardiya takvimi uçları (Rapor §3.7 Yönetim sayfası): haftalık plan sürümleri ve çalışılmayan günler.

* Plan, geçerlilik tarihli sürümlerdir. Yeni sürüm bugünden ya da ileri bir tarihten geçerli olur; geçmişe
  dönük sürüm eklenemez, çünkü geçmiş vardiyaların göstergeleri (kpi_history) o planla hesaplanıp kaydedildi.
  Henüz başlamamış (ileri tarihli) sürüm silinebilir.
* Çalışılmayan gün bugün ya da ileri bir tarih olabilir.
* Takvimi işletme yöneticisi ve sistem yöneticisi yönetir; giriş yapmış her rol görür.
* Her değişiklik değişiklik kaydına yazılır ve takvim 'kontrol/vardiya' konusuna kalıcı MQTT mesajı olarak
  yayınlanır (veritabanına bağlanmayan simülatör için). Analiz servisi takvimi veritabanından okur.
"""
from __future__ import annotations

import logging
import time as _time
from datetime import date, datetime, timedelta, timezone
from datetime import time as dt_time

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from fabrika_common.queries import SHIFT_DEFINITIONS, SHIFT_HOLIDAYS, SHIFT_VERSIONS
from fabrika_common.shifts import (ALL_DAYS, ShiftCalendar, ShiftDef, calendar_from_rows, default_names,
                                   factory_tz, parse_hhmm, parse_shifts, validate_shifts, windows_between)

from .auth import current_user, require
from .db import audit, fetch, fetch_one, pool
from .live import hub

log = logging.getLogger("api.shifts")
router = APIRouter(prefix="/api/v1/shifts", tags=["vardiya takvimi"], dependencies=[Depends(current_user)])
TZ = factory_tz()
TOPIC = "kontrol/vardiya"
CACHE_S = 10.0
SEED_FROM = date(2000, 1, 1)

_cache: tuple[float, ShiftCalendar] | None = None


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def today_local() -> date:
    return utcnow().astimezone(TZ).date()


async def load_calendar() -> ShiftCalendar:
    rows = await fetch(SHIFT_VERSIONS), await fetch(SHIFT_DEFINITIONS), await fetch(SHIFT_HOLIDAYS)
    return calendar_from_rows(*rows) or ShiftCalendar.simple(default_names(parse_shifts()))


async def get_calendar() -> ShiftCalendar:
    """Diğer uçlar (güncel vardiya, raporlar) için takvim; 10 sn önbellekli, değişiklikte hemen yenilenir."""
    global _cache
    if _cache is None or _time.monotonic() - _cache[0] > CACHE_S:
        _cache = (_time.monotonic(), await load_calendar())
    return _cache[1]


async def publish() -> None:
    global _cache
    _cache = None
    hub.publish(TOPIC, (await get_calendar()).to_dict(), retain=True)


async def ensure_calendar() -> None:
    """İlk açılış: takvim boşsa .env'deki VARDIYALAR'dan, her gün geçerli bir ilk sürüm oluşturur."""
    async with pool.connection() as conn, conn.transaction():
        await conn.execute("LOCK TABLE shift_calendars IN EXCLUSIVE MODE")
        if await fetch_one("SELECT 1 FROM shift_calendars LIMIT 1", conn=conn):
            return
        shifts = default_names(parse_shifts())
        cal = await fetch_one("INSERT INTO shift_calendars (valid_from, note) VALUES (%s, %s) RETURNING id",
                              (SEED_FROM, "Kurulum: .env VARDIYALAR"), conn)
        for s in shifts:
            await conn.execute("""INSERT INTO shift_definitions (calendar_id, name, start_local, end_minutes, weekdays)
                                  VALUES (%s, %s, %s, %s, %s)""",
                               (cal["id"], s.name, s.start, s.end_minutes, sorted(s.weekdays)))
        log.info("Vardiya takvimi VARDIYALAR'dan oluşturuldu: %s", ", ".join(f"{s.name} {s.hours}" for s in shifts))


# ------------------------------------------------------------------------------------ okuma
@router.get("/calendar")
async def get_shift_calendar():
    """Plan sürümleri (geçmiş, geçerli, planlı), çalışılmayan günler ve önümüzdeki 7 günün vardiyaları."""
    today = today_local()
    versions = await fetch("""
        SELECT c.id, c.valid_from, c.note, c.created_at, u.full_name AS created_by_name
        FROM shift_calendars c LEFT JOIN users u ON u.id = c.created_by ORDER BY c.valid_from DESC""")
    defs = await fetch("""SELECT calendar_id, name, start_local, end_minutes, weekdays FROM shift_definitions
                          ORDER BY start_local""")
    current_id = next((v["id"] for v in versions if v["valid_from"] <= today), None)
    for v in versions:
        v["shifts"] = [ShiftDef(d["start_local"], d["end_minutes"], d["name"], frozenset(d["weekdays"])).to_dict()
                       for d in defs if d["calendar_id"] == v["id"]]
        v["status"] = "planli" if v["valid_from"] > today else "gecerli" if v["id"] == current_id else "gecmis"
    holidays = await fetch("""SELECT h.day, h.name, h.created_at, u.full_name AS created_by_name
                              FROM shift_holidays h LEFT JOIN users u ON u.id = h.created_by
                              WHERE h.day >= %s - 365 ORDER BY h.day""", (today,))
    cal = await get_calendar()
    start = datetime.combine(today, dt_time(0), tzinfo=TZ)
    upcoming = [{"start": w.start, "end": w.end, "name": w.name, "label": w.label(TZ)}
                for w in windows_between(start, start + timedelta(days=7), cal, TZ) if w.start >= start and w.end > utcnow()]
    return {"timezone": str(TZ), "today": today, "versions": versions, "holidays": holidays, "upcoming": upcoming}


# ------------------------------------------------------------------------------------ plan sürümleri
class ShiftIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    start: str = Field(description="Başlangıç, ör. 08:00")
    end: str = Field(description="Bitiş, ör. 16:00; gün sonu için 24:00; başlangıçtan küçükse ertesi gün")
    weekdays: list[int] = Field(min_length=1, description="Vardiyanın başladığı günler, 1 = Pazartesi … 7 = Pazar")

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return v.strip()

    def to_def(self) -> ShiftDef:
        start = parse_hhmm(self.start)
        if set(self.weekdays) - ALL_DAYS:
            raise ValueError(f"{self.name}: gün 1 (Pazartesi) ile 7 (Pazar) arasında olmalı")
        return ShiftDef(dt_time(start // 60, start % 60),
                        parse_hhmm(self.end, allow_24=True), self.name, frozenset(self.weekdays))


class CalendarIn(BaseModel):
    valid_from: date = Field(description="Geçerlilik başlangıcı (yerel tarih); bugün ya da ileri bir tarih")
    note: str | None = Field(None, max_length=200)
    shifts: list[ShiftIn] = Field(min_length=1, max_length=12)


@router.post("/calendar", status_code=201)
async def add_version(body: CalendarIn, user=Depends(require("vardiya_yonet"))):
    """Yeni haftalık plan sürümü. Geçmiş tarihli sürüm eklenemez."""
    if body.valid_from < today_local():
        raise HTTPException(422, "Geçerlilik tarihi bugün ya da ileri bir tarih olmalı (geçmiş vardiyaların "
                                 "göstergeleri kayıtlıdır)")
    try:
        shifts = [s.to_def() for s in body.shifts]
        validate_shifts(shifts)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        async with pool.connection() as conn, conn.transaction():
            cal = await fetch_one("""INSERT INTO shift_calendars (valid_from, note, created_by) VALUES (%s, %s, %s)
                                     RETURNING id, valid_from""", (body.valid_from, body.note, user["id"]), conn)
            for s in shifts:
                await conn.execute("""INSERT INTO shift_definitions (calendar_id, name, start_local, end_minutes,
                                      weekdays) VALUES (%s, %s, %s, %s, %s)""",
                                   (cal["id"], s.name, s.start, s.end_minutes, sorted(s.weekdays)))
            await audit(conn, user, "ekle", "vardiya", f"plan {body.valid_from.isoformat()}", None,
                        {"not": body.note, "vardiyalar": [s.to_dict() for s in shifts]})
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(409, "Bu tarihten geçerli bir plan zaten var; önce onu silin") from exc
    await publish()
    return {"id": cal["id"], "valid_from": cal["valid_from"], "shifts": [s.to_dict() for s in shifts]}


@router.delete("/calendar/{calendar_id}")
async def delete_version(calendar_id: int, user=Depends(require("vardiya_yonet"))):
    """Henüz başlamamış (ileri tarihli) plan sürümünü siler."""
    async with pool.connection() as conn, conn.transaction():
        row = await fetch_one("SELECT id, valid_from FROM shift_calendars WHERE id = %s FOR UPDATE",
                              (calendar_id,), conn)
        if row is None:
            raise HTTPException(404, "Plan sürümü bulunamadı")
        if row["valid_from"] <= today_local():
            raise HTTPException(409, "Başlamış ya da geçmiş bir plan silinemez; yerine yeni bir sürüm ekleyin")
        defs = await fetch("""SELECT name, start_local, end_minutes, weekdays FROM shift_definitions
                              WHERE calendar_id = %s""", (calendar_id,), conn)
        await conn.execute("DELETE FROM shift_calendars WHERE id = %s", (calendar_id,))
        await audit(conn, user, "sil", "vardiya", f"plan {row['valid_from'].isoformat()}",
                    {"vardiyalar": [ShiftDef(d["start_local"], d["end_minutes"], d["name"],
                                             frozenset(d["weekdays"])).to_dict() for d in defs]}, None)
    await publish()
    return {"deleted": calendar_id}


# ------------------------------------------------------------------------------------ çalışılmayan günler
class HolidayIn(BaseModel):
    day: date
    name: str = Field(min_length=2, max_length=80)


@router.post("/holidays", status_code=201)
async def add_holiday(body: HolidayIn, user=Depends(require("vardiya_yonet"))):
    """Çalışılmayan gün: o gün başlayan vardiya olmaz (resmî tatil, planlı duruş)."""
    if body.day < today_local():
        raise HTTPException(422, "Geçmiş bir gün çalışılmayan gün yapılamaz")
    try:
        async with pool.connection() as conn, conn.transaction():
            row = await fetch_one("""INSERT INTO shift_holidays (day, name, created_by) VALUES (%s, %s, %s)
                                     RETURNING day, name""", (body.day, body.name.strip(), user["id"]), conn)
            await audit(conn, user, "ekle", "vardiya", f"tatil {body.day.isoformat()}", None, {"ad": row["name"]})
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(409, "Bu gün zaten çalışılmayan gün") from exc
    await publish()
    return row


@router.delete("/holidays/{day}")
async def delete_holiday(day: date, user=Depends(require("vardiya_yonet"))):
    if day < today_local():
        raise HTTPException(409, "Geçmiş bir çalışılmayan gün silinemez")
    async with pool.connection() as conn, conn.transaction():
        row = await fetch_one("DELETE FROM shift_holidays WHERE day = %s RETURNING day, name", (day,), conn)
        if row is None:
            raise HTTPException(404, "Çalışılmayan gün bulunamadı")
        await audit(conn, user, "sil", "vardiya", f"tatil {day.isoformat()}", {"ad": row["name"]}, None)
    await publish()
    return row
