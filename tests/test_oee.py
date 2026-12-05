"""H3: OEE ve birim enerji sonuçları elle yapılan hesapla tutmalı."""
import pytest

from fabrika_common.kpi import MachineRow, ProdAgg, build_kpis
from fabrika_common.oee import OeeInputs, compute_oee, energy_per_unit


def test_rapor_tablo_3_9_ornegi():
    # 480 dk planlı, 48 dk duruş, t_ideal 12 sn, 1900 adet / 38 fire
    r = compute_oee([OeeInputs(planned_s=480 * 60, down_s=48 * 60, ideal_cycle_s=12, good=1862, scrap=38)])
    assert r.run_s == 25_920
    assert r.availability == pytest.approx(0.900)
    assert r.performance == pytest.approx(22_800 / 25_920)   # 0,880
    assert r.quality == pytest.approx(0.980)
    assert r.oee == pytest.approx(0.7758, abs=5e-4)          # ≈ %77,6


def test_performans_1_ile_sinirli():
    r = compute_oee([OeeInputs(planned_s=100, down_s=0, ideal_cycle_s=10, good=20, scrap=0)])
    assert r.performance == 1.0


def test_hic_veri_yoksa_tanimsiz():
    r = compute_oee([OeeInputs(0, 0, 10, 0, 0)])
    assert r.availability is None and r.performance is None and r.oee is None


def test_hat_oee_ortalama_degil_toplamdan():
    a = OeeInputs(planned_s=1000, down_s=0, ideal_cycle_s=10, good=90, scrap=10)    # A=1, P=1, Q=0,9
    b = OeeInputs(planned_s=1000, down_s=500, ideal_cycle_s=5, good=50, scrap=0)    # A=0,5, P=0,5, Q=1
    line = compute_oee([a, b])
    assert line.availability == pytest.approx(1500 / 2000)
    assert line.performance == pytest.approx((10 * 100 + 5 * 50) / 1500)
    assert line.quality == pytest.approx(140 / 150)
    avg = (compute_oee([a]).oee + compute_oee([b]).oee) / 2
    assert line.oee != pytest.approx(avg)


def test_birim_enerji():
    assert energy_per_unit(100.0, 400) == pytest.approx(0.25)
    assert energy_per_unit(100.0, 0) is None


def test_hat_cikisi_son_makine_ve_yardimci_ayri():
    machines = [
        MachineRow("A-01", "hat1", 1, 10, True),
        MachineRow("B-01", "hat1", 2, 10, True),
        MachineRow("KMP-01", "yardimci", None, None, False),
    ]
    prod = {"A-01": ProdAgg(1000, 0, 100, 0), "B-01": ProdAgg(1000, 0, 95, 5)}
    energy = {"A-01": 30.0, "B-01": 20.0, "KMP-01": 40.0}
    kpis = {(k.scope, k.ref): k for k in build_kpis(machines, prod, energy)}
    line = kpis[("hat", "hat1")]
    assert line.output_parts == 95                     # son makinenin iyi adedi, 195 değil
    assert line.kwh_per_unit == pytest.approx(50 / 95)  # yardımcı sistem enerjisi dahil değil
    assert kpis[("yardimci", "yardimci")].energy_kwh == 40.0
    assert kpis[("tesis", "tesis")].energy_kwh == 50.0
