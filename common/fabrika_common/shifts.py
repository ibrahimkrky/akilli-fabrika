"""Vardiya takvimi. Mesajlar UTC taşır; vardiya ve tarife saatleri yereldir (FABRIKA_TZ).

Tüm dönüşümler burada yapılır; başka hiçbir yerde yerel saat hesaplanmaz.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

DEFAULT_SHIFTS = "08:00-16:00,16:00-24:00"


def factory_tz() -> ZoneInfo:
    return ZoneInfo(os.getenv("FABRIKA_TZ", "Europe/Istanbul"))


@dataclass(frozen=True)
class ShiftDef:
    start: time
    end_minutes: int  # gün başından dakika; 24:00 = 1440; başlangıçtan küçükse ertesi gün

    @property
    def start_minutes(self) -> int:
        return self.start.hour * 60 + self.start.minute


@dataclass(frozen=True)
class ShiftWindow:
    start: datetime   # UTC
    end: datetime     # UTC
    active: bool      # şu an bu vardiyanın içinde miyiz

    def label(self, tz: ZoneInfo | None = None) -> str:
        tz = tz or factory_tz()
        s, e = self.start.astimezone(tz), self.end.astimezone(tz)
        end_txt = "24:00" if e.time() == time(0) and e.date() > s.date() else e.strftime("%H:%M")
        return f"{s:%d.%m.%Y} {s:%H:%M}-{end_txt}"


def parse_shifts(text: str | None = None) -> list[ShiftDef]:
    text = text if text is not None else os.getenv("VARDIYALAR", DEFAULT_SHIFTS)
    result: list[ShiftDef] = []
    for part in filter(None, (p.strip() for p in text.split(","))):
        try:
            a, b = part.split("-")
            sh, sm = map(int, a.split(":"))
            eh, em = map(int, b.split(":"))
        except ValueError as exc:
            raise ValueError(f"Geçersiz vardiya tanımı: {part!r} (ör. 08:00-16:00)") from exc
        if not (0 <= sh < 24 and 0 <= sm < 60 and 0 <= eh <= 24 and 0 <= em < 60) or (eh == 24 and em):
            raise ValueError(f"Geçersiz saat: {part!r}")
        result.append(ShiftDef(time(sh, sm), eh * 60 + em))
    if not result:
        raise ValueError("En az bir vardiya tanımlanmalı")
    return result


def _windows_for_day(day: date, shifts: list[ShiftDef], tz: ZoneInfo):
    for sd in shifts:
        start_local = datetime.combine(day, sd.start, tzinfo=tz)
        end_day_offset = 0 if sd.end_minutes > sd.start_minutes else 1
        end_local = datetime.combine(day + timedelta(days=end_day_offset), time(0), tzinfo=tz) + \
            timedelta(minutes=sd.end_minutes)
        yield start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)


def shift_at(now: datetime, shifts: list[ShiftDef] | None = None, tz: ZoneInfo | None = None) -> ShiftWindow:
    """`now` anındaki vardiya; vardiya dışındaysak en son biten vardiya (active=False)."""
    shifts = shifts or parse_shifts()
    tz = tz or factory_tz()
    local_day = now.astimezone(tz).date()
    windows = []
    for offset in (-2, -1, 0):
        windows.extend(_windows_for_day(local_day + timedelta(days=offset), shifts, tz))
    for start, end in windows:
        if start <= now < end:
            return ShiftWindow(start, end, True)
    finished = [w for w in windows if w[1] <= now]
    start, end = max(finished, key=lambda w: w[1])
    return ShiftWindow(start, end, False)


def in_shift(now: datetime, shifts: list[ShiftDef] | None = None, tz: ZoneInfo | None = None) -> bool:
    return shift_at(now, shifts, tz).active


def local_midnight_utc(now: datetime, tz: ZoneInfo | None = None) -> datetime:
    tz = tz or factory_tz()
    local = now.astimezone(tz)
    return datetime.combine(local.date(), time(0), tzinfo=tz).astimezone(timezone.utc)


def shifts_between(start: datetime, end: datetime, shifts: list[ShiftDef] | None = None,
                   tz: ZoneInfo | None = None) -> list[tuple[datetime, datetime]]:
    """[start, end) aralığıyla kesişen vardiya pencereleri (UTC), başlangıca göre sıralı. Kırpılmaz:
    raporlar vardiyayı bütün olarak değerlendirir (üretim sayaçları vardiya başında sıfırlanır)."""
    shifts = shifts or parse_shifts()
    tz = tz or factory_tz()
    day = start.astimezone(tz).date() - timedelta(days=1)
    last = end.astimezone(tz).date()
    result = []
    while day <= last:
        for s, e in _windows_for_day(day, shifts, tz):
            if s < end and e > start:
                result.append((s, e))
        day += timedelta(days=1)
    return sorted(set(result))
