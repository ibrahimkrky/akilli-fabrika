"""Vardiya takvimi. Mesajlar UTC taşır; vardiya ve tarife saatleri yereldir (FABRIKA_TZ).

Tüm dönüşümler burada yapılır; başka hiçbir yerde yerel saat hesaplanmaz.

Takvim (ShiftCalendar):
* Haftalık plan, geçerlilik tarihli **sürümlerdir** (tarife fiyatları gibi): plan değişince yeni sürüm eklenir,
  geçmiş günler eski planla değerlendirilmeye devam eder (raporlar değişmez).
* Her vardiyanın adı, başlangıç/bitiş saati ve çalıştığı haftanın günleri vardır. Gün, vardiyanın **başladığı**
  gündür: Cuma 22:00–06:00 vardiyası Cumartesi sabahı biter.
* Tatil günlerinde (çalışılmayan gün) o gün başlayan vardiya yoktur.
* Takvim veritabanında tutulur (Yönetim → Vardiya takvimi). Veritabanı henüz hazır değilken ya da veritabanına
  bağlanmayan simülatör MQTT'den takvimi alana kadar `.env` dosyasındaki VARDIYALAR kullanılır.
"""
from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

DEFAULT_SHIFTS = "08:00-16:00,16:00-24:00"
ALL_DAYS: frozenset[int] = frozenset(range(1, 8))          # ISO: 1 = Pazartesi … 7 = Pazar
DAY_NAMES = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
LOOKBACK_DAYS = 31                                         # son biten vardiya en fazla bu kadar geride aranır


def factory_tz() -> ZoneInfo:
    return ZoneInfo(os.getenv("FABRIKA_TZ", "Europe/Istanbul"))


def hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def parse_hhmm(text: str, allow_24: bool = False) -> int:
    """'08:30' → 510 dakika. Bitiş için '24:00' (gün sonu) kabul edilir."""
    try:
        h, m = map(int, text.strip().split(":"))
    except ValueError as exc:
        raise ValueError(f"Geçersiz saat: {text!r} (ör. 08:00)") from exc
    if not (0 <= h < 24 and 0 <= m < 60) and not (allow_24 and h == 24 and m == 0):
        raise ValueError(f"Geçersiz saat: {text!r}")
    return h * 60 + m


@dataclass(frozen=True)
class ShiftDef:
    start: time
    end_minutes: int                        # gün başından dakika; 24:00 = 1440; başlangıçtan küçükse ertesi gün
    name: str = ""
    weekdays: frozenset[int] = ALL_DAYS     # vardiyanın başladığı günler (ISO)

    @property
    def start_minutes(self) -> int:
        return self.start.hour * 60 + self.start.minute

    @property
    def duration_minutes(self) -> int:
        d = self.end_minutes - self.start_minutes
        return d if d > 0 else d + 1440

    @property
    def hours(self) -> str:
        return f"{hhmm(self.start_minutes)}-{hhmm(self.end_minutes)}"

    def to_dict(self) -> dict:
        return {"name": self.name, "start": hhmm(self.start_minutes), "end": hhmm(self.end_minutes),
                "weekdays": sorted(self.weekdays)}

    @classmethod
    def from_dict(cls, d: dict) -> ShiftDef:
        start = parse_hhmm(d["start"])
        return cls(time(start // 60, start % 60), parse_hhmm(d["end"], allow_24=True), d.get("name", ""),
                   frozenset(int(x) for x in d.get("weekdays", ALL_DAYS)))


@dataclass(frozen=True)
class CalendarVersion:
    valid_from: date
    shifts: tuple[ShiftDef, ...]


@dataclass(frozen=True)
class ShiftCalendar:
    versions: tuple[CalendarVersion, ...]           # valid_from'a göre artan
    holidays: frozenset[date] = field(default_factory=frozenset)

    @classmethod
    def simple(cls, shifts: Iterable[ShiftDef]) -> ShiftCalendar:
        """Her gün aynı plan, tatil yok (eski VARDIYALAR davranışı)."""
        return cls((CalendarVersion(date.min, tuple(shifts)),))

    def version_on(self, day: date) -> CalendarVersion | None:
        current = None
        for v in self.versions:
            if v.valid_from <= day:
                current = v
            else:
                break
        return current

    def defs_for_day(self, day: date) -> list[ShiftDef]:
        if day in self.holidays:
            return []
        v = self.version_on(day)
        if v is None:
            return []
        wd = day.isoweekday()
        return [s for s in v.shifts if wd in s.weekdays]

    # MQTT ile simülatöre iletim (kontrol/vardiya, kalıcı mesaj)
    def to_dict(self) -> dict:
        return {"versions": [{"valid_from": v.valid_from.isoformat(), "shifts": [s.to_dict() for s in v.shifts]}
                             for v in self.versions],
                "holidays": sorted(d.isoformat() for d in self.holidays)}

    @classmethod
    def from_dict(cls, d: dict) -> ShiftCalendar:
        versions = tuple(sorted((CalendarVersion(date.fromisoformat(v["valid_from"]),
                                                 tuple(ShiftDef.from_dict(s) for s in v["shifts"]))
                                 for v in d["versions"]), key=lambda v: v.valid_from))
        if not versions:
            raise ValueError("Takvimde sürüm yok")
        return cls(versions, frozenset(date.fromisoformat(x) for x in d.get("holidays", [])))


@dataclass(frozen=True)
class ShiftWindow:
    start: datetime   # UTC
    end: datetime     # UTC
    active: bool      # şu an bu vardiyanın içinde miyiz
    name: str = ""

    def label(self, tz: ZoneInfo | None = None) -> str:
        tz = tz or factory_tz()
        s, e = self.start.astimezone(tz), self.end.astimezone(tz)
        end_txt = "24:00" if e.time() == time(0) and e.date() > s.date() else e.strftime("%H:%M")
        text = f"{s:%d.%m.%Y} {s:%H:%M}-{end_txt}"
        return f"{text} {self.name}" if self.name else text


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


def default_names(shifts: list[ShiftDef]) -> list[ShiftDef]:
    """VARDIYALAR'dan gelen adsız vardiyalara başlangıç saatine göre ad verir (Sabah, Akşam, Gece)."""
    out, used = [], {}
    for s in shifts:
        h = s.start.hour
        base = "Sabah" if 5 <= h < 12 else "Akşam" if 12 <= h < 20 else "Gece"
        used[base] = used.get(base, 0) + 1
        name = base if used[base] == 1 else f"{base} {used[base]}"
        out.append(ShiftDef(s.start, s.end_minutes, s.name or name, s.weekdays))
    return out


def validate_shifts(shifts: list[ShiftDef]) -> None:
    """Bir haftalık plan: adlar benzersiz, her vardiya en az bir günde, aynı anda iki vardiya yok
    (gece yarısını geçen vardiyanın ertesi güne taşan kısmı da denetlenir)."""
    if not shifts:
        raise ValueError("En az bir vardiya tanımlanmalı")
    names = [s.name.strip() for s in shifts]
    if any(not n for n in names):
        raise ValueError("Her vardiyanın adı olmalı")
    if len(set(n.lower() for n in names)) != len(names):
        raise ValueError("Vardiya adları benzersiz olmalı")
    owner: dict[int, str] = {}
    week = 7 * 1440
    for s in shifts:
        if not s.weekdays or not s.weekdays <= ALL_DAYS:
            raise ValueError(f"{s.name}: en az bir gün seçilmeli")
        if s.end_minutes % 1440 == s.start_minutes and s.end_minutes != s.start_minutes + 1440:
            raise ValueError(f"{s.name}: başlangıç ve bitiş aynı olamaz")
        for wd in sorted(s.weekdays):
            first = (wd - 1) * 1440 + s.start_minutes
            for m in range(first, first + s.duration_minutes):
                k = m % week
                if k in owner:
                    day, minute = divmod(k, 1440)
                    raise ValueError(f"{s.name} ile {owner[k]} çakışıyor ({DAY_NAMES[day]} {hhmm(minute)})")
                owner[k] = s.name


def as_calendar(shifts: list[ShiftDef] | ShiftCalendar | None) -> ShiftCalendar:
    if isinstance(shifts, ShiftCalendar):
        return shifts
    return ShiftCalendar.simple(shifts or parse_shifts())


def _windows_for_day(day: date, cal: ShiftCalendar, tz: ZoneInfo):
    for sd in cal.defs_for_day(day):
        start_local = datetime.combine(day, sd.start, tzinfo=tz)
        end_local = start_local + timedelta(minutes=sd.duration_minutes)
        yield start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc), sd.name


def shift_at(now: datetime, shifts: list[ShiftDef] | ShiftCalendar | None = None,
             tz: ZoneInfo | None = None) -> ShiftWindow:
    """`now` anındaki vardiya; vardiya dışındaysak en son biten vardiya (active=False).
    Son 31 günde hiç vardiya yoksa sıfır uzunlukta bir pencere döner."""
    cal = as_calendar(shifts)
    tz = tz or factory_tz()
    local_day = now.astimezone(tz).date()
    for offset in (0, -1):          # süren vardiya bugün ya da (gece yarısını geçiyorsa) dün başlamıştır
        for start, end, name in _windows_for_day(local_day + timedelta(days=offset), cal, tz):
            if start <= now < end:
                return ShiftWindow(start, end, True, name)
    for offset in range(0, LOOKBACK_DAYS + 1):
        finished = [w for w in _windows_for_day(local_day - timedelta(days=offset), cal, tz) if w[1] <= now]
        if finished:
            start, end, name = max(finished, key=lambda w: w[1])
            return ShiftWindow(start, end, False, name)
    return ShiftWindow(now, now, False)


def in_shift(now: datetime, shifts: list[ShiftDef] | ShiftCalendar | None = None, tz: ZoneInfo | None = None) -> bool:
    return shift_at(now, shifts, tz).active


def local_midnight_utc(now: datetime, tz: ZoneInfo | None = None) -> datetime:
    tz = tz or factory_tz()
    local = now.astimezone(tz)
    return datetime.combine(local.date(), time(0), tzinfo=tz).astimezone(timezone.utc)


def windows_between(start: datetime, end: datetime, shifts: list[ShiftDef] | ShiftCalendar | None = None,
                    tz: ZoneInfo | None = None) -> list[ShiftWindow]:
    """[start, end) aralığıyla kesişen vardiya pencereleri (adlarıyla), başlangıca göre sıralı. Kırpılmaz:
    raporlar vardiyayı bütün olarak değerlendirir (üretim sayaçları vardiya başında sıfırlanır)."""
    cal = as_calendar(shifts)
    tz = tz or factory_tz()
    day = start.astimezone(tz).date() - timedelta(days=1)
    last = end.astimezone(tz).date()
    result: dict[tuple[datetime, datetime], str] = {}
    while day <= last:
        for s, e, name in _windows_for_day(day, cal, tz):
            if s < end and e > start:
                result[(s, e)] = name
        day += timedelta(days=1)
    return [ShiftWindow(s, e, False, n) for (s, e), n in sorted(result.items())]


def shifts_between(start: datetime, end: datetime, shifts: list[ShiftDef] | ShiftCalendar | None = None,
                   tz: ZoneInfo | None = None) -> list[tuple[datetime, datetime]]:
    return [(w.start, w.end) for w in windows_between(start, end, shifts, tz)]


def calendar_from_rows(versions: list[dict], definitions: list[dict], holidays: list[dict]) -> ShiftCalendar | None:
    """Veritabanı satırlarından takvim (queries.SHIFT_* sorguları); sürüm yoksa None."""
    by_version: dict[int, list[ShiftDef]] = {v["id"]: [] for v in versions}
    for d in definitions:
        st: time = d["start_local"]
        by_version[d["calendar_id"]].append(
            ShiftDef(st, int(d["end_minutes"]), d["name"], frozenset(int(x) for x in d["weekdays"])))
    vs = tuple(CalendarVersion(v["valid_from"], tuple(sorted(by_version[v["id"]], key=lambda s: s.start_minutes)))
               for v in sorted(versions, key=lambda v: v["valid_from"]))
    if not vs:
        return None
    return ShiftCalendar(vs, frozenset(h["day"] for h in holidays))
