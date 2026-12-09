"""Vardiya takvimi: haftanın günleri, tatiller, plan sürümleri ve çakışma denetimi."""
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

import pytest

from fabrika_common.shifts import (CalendarVersion, ShiftCalendar, ShiftDef, calendar_from_rows, default_names,
                                   parse_shifts, shift_at, shifts_between, validate_shifts, windows_between)

TR = ZoneInfo("Europe/Istanbul")
HAFTAICI = frozenset(range(1, 6))


def utc(y, mo, d, h, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=timezone.utc)


def sd(start, end, name, days=frozenset(range(1, 8))):
    h, m = map(int, start.split(":"))
    eh, em = map(int, end.split(":"))
    return ShiftDef(time(h, m), eh * 60 + em, name, frozenset(days))


# 2026-12-04 Cuma, 12-05 Cumartesi, 12-07 Pazartesi
PLAN = ShiftCalendar((CalendarVersion(date(2026, 1, 1), (sd("08:00", "16:00", "Sabah", HAFTAICI),
                                                          sd("22:00", "06:00", "Gece", {5}))),))


def test_hafta_sonu_vardiya_yok_son_biten_doner():
    s = shift_at(utc(2026, 12, 5, 10), PLAN, TR)            # Cumartesi 13:00
    # Cuma 22:00 başlayan gece vardiyası Cumartesi 06:00'da (03:00Z) bitti
    assert not s.active and s.name == "Gece" and s.end == utc(2026, 12, 5, 3)


def test_gece_yarisini_gecen_vardiya_basladigi_gune_aittir():
    s = shift_at(utc(2026, 12, 4, 23), PLAN, TR)            # Cumartesi 02:00
    assert s.active and s.name == "Gece" and s.start == utc(2026, 12, 4, 19)


def test_tatil_gununde_vardiya_baslamaz():
    cal = ShiftCalendar(PLAN.versions, frozenset({date(2026, 12, 7)}))
    s = shift_at(utc(2026, 12, 7, 9), cal, TR)               # Pazartesi 12:00, tatil
    assert not s.active and s.name == "Gece"
    assert len(shifts_between(utc(2026, 12, 6, 21), utc(2026, 12, 8, 21), cal, TR)) == 1   # yalnız Salı


def test_plan_surumu_gecerlilik_tarihinden_itibaren_uygulanir():
    yeni = CalendarVersion(date(2026, 12, 8), (sd("06:00", "14:00", "Sabah"), sd("14:00", "22:00", "Akşam")))
    cal = ShiftCalendar(PLAN.versions + (yeni,))
    eski = windows_between(utc(2026, 12, 6, 21), utc(2026, 12, 7, 21), cal, TR)   # Pazartesi
    yeni_gun = windows_between(utc(2026, 12, 7, 21), utc(2026, 12, 8, 21), cal, TR)  # Salı
    assert [(w.name, w.start.astimezone(TR).hour) for w in eski] == [("Sabah", 8)]
    assert [(w.name, w.start.astimezone(TR).hour) for w in yeni_gun] == [("Sabah", 6), ("Akşam", 14)]


def test_uzun_suredir_vardiya_yoksa_sifir_pencere():
    cal = ShiftCalendar(PLAN.versions, frozenset(date(2026, 11, d) for d in range(1, 31))
                        | frozenset(date(2026, 12, d) for d in range(1, 11)))
    now = utc(2026, 12, 10, 9)
    s = shift_at(now, cal, TR)
    assert not s.active and s.start == s.end == now


def test_etiket_vardiya_adini_icerir():
    s = shift_at(utc(2026, 12, 7, 9), PLAN, TR)
    assert s.label(TR) == "07.12.2026 08:00-16:00 Sabah"


def test_eski_vardiyalar_davranisi_korunur():
    liste = parse_shifts("00:00-08:00,08:00-16:00,16:00-24:00")
    assert shift_at(utc(2026, 12, 6, 20, 30), liste, TR).end == utc(2026, 12, 6, 21)
    assert [s.name for s in default_names(liste)] == ["Gece", "Sabah", "Akşam"]


@pytest.mark.parametrize("shifts, msg", [
    ([sd("08:00", "16:00", "A"), sd("15:00", "23:00", "B")], "çakışıyor"),
    ([sd("22:00", "06:00", "Gece", {1}), sd("05:00", "13:00", "Sabah", {2})], "Salı 05:00"),
    ([sd("08:00", "16:00", "A"), sd("16:00", "24:00", "a")], "benzersiz"),
    ([sd("08:00", "16:00", "A", set())], "gün"),
    ([sd("08:00", "08:00", "A")], "aynı olamaz"),
])
def test_gecersiz_plan(shifts, msg):
    with pytest.raises(ValueError, match=msg):
        validate_shifts(shifts)


def test_pazar_gece_vardiyasi_pazartesi_ile_cakisir():
    with pytest.raises(ValueError, match="Pazartesi 05:00"):
        validate_shifts([sd("22:00", "06:00", "Gece", {7}), sd("05:00", "13:00", "Sabah", {1})])


def test_bitisik_vardiyalar_gecerli():
    validate_shifts([sd("00:00", "08:00", "Gece"), sd("08:00", "16:00", "Sabah"), sd("16:00", "24:00", "Akşam")])


def test_mqtt_ve_veritabani_donusumu():
    cal = ShiftCalendar(PLAN.versions, frozenset({date(2026, 12, 31)}))
    assert ShiftCalendar.from_dict(cal.to_dict()) == cal
    rows = calendar_from_rows(
        [{"id": 1, "valid_from": date(2026, 1, 1)}],
        [{"calendar_id": 1, "name": "Gece", "start_local": time(22), "end_minutes": 360, "weekdays": [5]},
         {"calendar_id": 1, "name": "Sabah", "start_local": time(8), "end_minutes": 960, "weekdays": [1, 2, 3, 4, 5]}],
        [{"day": date(2026, 12, 31)}])
    assert rows == cal
    assert calendar_from_rows([], [], []) is None


def test_vardiya_yetkisi():
    from api import security as sec
    assert sec.allowed("isletme_yoneticisi", "vardiya_yonet") and sec.allowed("sistem_yoneticisi", "vardiya_yonet")
    assert not sec.allowed("makine_muhendisi", "vardiya_yonet") and not sec.allowed("operator", "vardiya_yonet")


def test_api_plan_girdisi_dogrulanir():
    from api.shiftcal import ShiftIn
    d = ShiftIn(name=" Gece ", start="22:00", end="06:00", weekdays=[5]).to_def()
    assert d.name == "Gece" and d.duration_minutes == 480 and d.weekdays == {5}
    assert ShiftIn(name="Akşam", start="16:00", end="24:00", weekdays=[1]).to_def().end_minutes == 1440
    with pytest.raises(ValueError):
        ShiftIn(name="X", start="08:00", end="16:00", weekdays=[8]).to_def()
    with pytest.raises(ValueError):
        ShiftIn(name="X", start="24:00", end="06:00", weekdays=[1]).to_def()
