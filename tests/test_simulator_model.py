import math
import random

import pytest

from fabrika_common.catalog import MACHINE_BY_CODE
from simulator.model import SQRT3, MachineSim, SimParams


def sim(code="PRS-01", seed=1, **params):
    p = SimParams(mtbf_s=1e12, wait_interval_s=1e12, **params)  # rastgele arıza/bekleme kapalı
    return MachineSim(MACHINE_BY_CODE[code], p, random.Random(seed))


def run(m, seconds, t0=0.0, in_shift=True):
    r = None
    for i in range(seconds):
        r = m.step(t0 + i + 1, 1.0, in_shift, 10.0)
    return r


def test_calisirken_guc_bosta_ile_nominal_arasinda():
    m = sim()
    powers = [m.step(i, 1.0, True, 10.0).power_kw for i in range(1, 600)]
    assert m.state == "calisiyor"
    assert min(powers) > 0.5 * 30 * 0.9 and max(powers) < 30 * 1.05


def test_asiri_yuk_senaryosu_AR01_esigini_asar():
    m = sim()
    run(m, 5)
    m.overrides.overload_until = 1e9
    powers = [m.step(10 + i, 1.0, True, 10.0).power_kw for i in range(120)]
    # AR-01: nominalin %115'i (34,5 kW) 60 sn'den uzun aşılmalı
    assert sum(p > 1.15 * 30 for p in powers) >= 110


def test_akim_ve_reaktif_guc_fiziksel_tutarli():
    m = sim()
    r = run(m, 30)
    assert r.current == pytest.approx(1000 * r.power_kw / (SQRT3 * r.voltage * r.power_factor), rel=0.01)
    assert r.reactive_kvar == pytest.approx(r.power_kw * math.tan(math.acos(r.power_factor)), rel=0.01)


def test_kumulatif_enerji_denklem_3_3():
    m = sim()
    total = 0.0
    for i in range(3600):
        m.step(i + 1, 1.0, True, 10.0)
        total += m.power_kw / 3600
    assert m.energy_kwh == pytest.approx(total)


def test_vardiya_disinda_kapali_ve_guc_sifir():
    m = sim()
    r = run(m, 10, in_shift=False)
    assert m.state == "kapali"
    assert r.power_kw == 0 and r.power_factor is None and r.current == 0


def test_ariza_senaryosu_uretimi_durdurur():
    m = sim()
    run(m, 120)
    before = m.good + m.scrap
    m.overrides.forced_fault_until = 1e9
    r = run(m, 300, t0=200)
    assert m.state == "ariza" and r.power_kw == 0
    assert m.good + m.scrap == before


def test_normal_senaryosu_zorunlu_ariza_ve_beklemeyi_hemen_bitirir():
    for field, state in (("forced_fault_until", "ariza"), ("forced_wait_until", "beklemede")):
        m = sim()
        run(m, 10)
        setattr(m.overrides, field, 1000.0)
        run(m, 10, t0=10)
        assert m.state == state
        m.clear_scenarios(20.0)
        run(m, 1, t0=20)
        assert m.state == "calisiyor"


def test_normal_senaryosu_kendiliginden_arizaya_dokunmaz():
    m = sim()
    run(m, 10)
    m._set_state("ariza", 500.0)   # rastgele arıza (MTTR sonunda biter)
    m.clear_scenarios(20.0)
    run(m, 1, t0=20)
    assert m.state == "ariza"


def test_uretim_hizi_ideal_cevrime_yakin_ve_fire_orani():
    m = sim(seed=3)
    run(m, 8 * 3600)
    total = m.good + m.scrap
    ideal_max = 8 * 3600 / 12
    assert 0.90 * ideal_max < total <= ideal_max
    assert 0.01 < m.scrap / total < 0.03


def test_yardimci_sistem_uretim_yapmaz_ama_enerji_ceker():
    m = sim("KMP-01")
    run(m, 300, in_shift=False)
    assert m.good == 0 and m.energy_kwh > 0
