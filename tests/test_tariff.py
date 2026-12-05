"""Tarife dilimleri ve maliyet formülü (Rapor 3.6.2, Denklem 3.8)."""
from datetime import time

import pytest

from fabrika_common.tariff import Period, period_at, validate_periods

RAPOR = [Period("gunduz", time(6), time(17)), Period("puant", time(17), time(22)), Period("gece", time(22), time(6))]


@pytest.mark.parametrize("t, expected", [
    (time(6, 0), "gunduz"), (time(16, 59), "gunduz"), (time(17, 0), "puant"), (time(21, 59), "puant"),
    (time(22, 0), "gece"), (time(0, 0), "gece"), (time(5, 59), "gece"),
])
def test_rapordaki_dilimler(t, expected):
    validate_periods(RAPOR)
    assert period_at(t, RAPOR) == expected


def test_bosluk_reddedilir():
    with pytest.raises(ValueError, match="boşluk 05:00"):
        validate_periods([Period("gunduz", time(6), time(17)), Period("puant", time(17), time(22)),
                          Period("gece", time(22), time(5))])


def test_cakisma_reddedilir():
    with pytest.raises(ValueError, match="çakışıyor"):
        validate_periods([Period("gunduz", time(6), time(18)), Period("puant", time(17), time(22)),
                          Period("gece", time(22), time(6))])


def test_tek_zamanli_tarife_gecerli():
    validate_periods([Period("tek", time(0), time(0, 1)), Period("kalan", time(0, 1), time(0))])


def test_maliyet_formulu_ornek():
    """Denklem 3.8 elle: 100 kWh gündüz × 2,50 + 40 kWh puant × 4,00 + 60 kWh gece × 1,50 = 500 TL."""
    from api.tariff import totals
    rows = [
        {"energy_kwh": 100.0, "cost": 250.0, "unpriced_kwh": 0.0},
        {"energy_kwh": 40.0, "cost": 160.0, "unpriced_kwh": 0.0},
        {"energy_kwh": 60.0, "cost": 90.0, "unpriced_kwh": 0.0},
    ]
    t = totals(rows)
    assert t["cost"] == pytest.approx(500) and t["avg_price"] == pytest.approx(2.5)
    # Fiyatı tanımlanmamış enerji maliyete 0 diye katılmaz, ortalama fiyatı da düşürmez
    t = totals(rows + [{"energy_kwh": 50.0, "cost": None, "unpriced_kwh": 50.0}])
    assert t["cost"] == pytest.approx(500) and t["unpriced_kwh"] == 50 and t["avg_price"] == pytest.approx(2.5)
    assert totals([{"energy_kwh": 50.0, "cost": None, "unpriced_kwh": 50.0}])["cost"] is None
