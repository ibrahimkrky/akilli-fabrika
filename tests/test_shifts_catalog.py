import re
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from fabrika_common.catalog import MACHINES
from fabrika_common.shifts import local_midnight_utc, parse_shifts, shift_at

TR = ZoneInfo("Europe/Istanbul")
IKI_VARDIYA = parse_shifts("08:00-16:00,16:00-24:00")


def utc(y, mo, d, h, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=timezone.utc)


def test_utc_yerel_saate_cevrilir():
    # 09:15Z = 12:15 TR -> 08:00-16:00 vardiyası (05:00Z-13:00Z)
    s = shift_at(utc(2026, 11, 2, 9, 15), IKI_VARDIYA, TR)
    assert s.active and s.start == utc(2026, 11, 2, 5) and s.end == utc(2026, 11, 2, 13)


def test_gece_yarisi_biten_vardiya():
    s = shift_at(utc(2026, 11, 2, 20, 30), IKI_VARDIYA, TR)  # 23:30 TR
    assert s.active and s.end == utc(2026, 11, 2, 21)        # 24:00 TR


def test_vardiya_disinda_son_biten_vardiya():
    s = shift_at(utc(2026, 11, 2, 23, 0), IKI_VARDIYA, TR)   # 02:00 TR
    assert not s.active and s.end == utc(2026, 11, 2, 21)


def test_gece_yarisini_gecen_vardiya_tanimi():
    s = shift_at(utc(2026, 11, 2, 21, 30), parse_shifts("22:00-06:00"), TR)  # 00:30 TR
    assert s.active and s.start == utc(2026, 11, 2, 19) and s.end == utc(2026, 11, 3, 3)


def test_yerel_gece_yarisi():
    assert local_midnight_utc(utc(2026, 11, 2, 22, 0), TR) == utc(2026, 11, 2, 21)


@pytest.mark.parametrize("bad", ["", "8-16", "08:00-25:00", "24:30-02:00"])
def test_gecersiz_vardiya(bad):
    with pytest.raises(ValueError):
        parse_shifts(bad)


def test_katalog_ve_veritabani_tohum_verisi_ayni():
    seed = (Path(__file__).resolve().parents[1] / "db/init/02_seed.sql").read_text(encoding="utf-8")
    rows = re.findall(r"\('([A-Z]{3}-\d{2})', '[^']+',\s*'(\w+)', (NULL|\d+),\s*([\d.]+),\s*[\d.]+,\s*(NULL|\d+)", seed)
    db = {code: (line, float(kw), None if ideal == "NULL" else float(ideal)) for code, line, _, kw, ideal in rows}
    py = {m.code: (m.line, float(m.nominal_kw), m.ideal_cycle_s) for m in MACHINES}
    assert db == py
    assert sum(m.nominal_kw for m in MACHINES) == 201   # Rapor: toplam nominal güç 201 kW
