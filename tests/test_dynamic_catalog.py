"""Yönetim sayfasından eklenen/değiştirilen makinelerin servislere yansıması."""
import json

import pytest

from fabrika_common.catalog import Catalog, MachineSpec, static_catalog
from fabrika_common.schemas import UnknownDeviceError, parse_message
from simulator.main import Simulator

ROW = {"id": "PRS-02", "name": "Pres 2", "line_id": "hat3", "line_order": 1, "nominal_kw": 40.0,
       "idle_ratio": 0.25, "ideal_cycle_s": 10.0}
MSG = json.dumps({"v": 1, "ts": "2026-11-02T09:15:04.123Z", "seq": 1, "voltaj_v": 400, "akim_a": 50,
                  "guc_kw": 30, "reaktif_kvar": 12, "guc_faktoru": 0.92, "enerji_kwh": 1})


def test_katalog_mqtt_gidis_donus():
    cat = static_catalog()
    again = Catalog.from_dict(json.loads(json.dumps(cat.to_dict())))
    assert again.machines == cat.machines and again.stations == cat.stations


def test_yeni_makine_ve_hat_kabul_edilir():
    with pytest.raises(UnknownDeviceError):
        parse_message("fabrika/hat3/prs02/enerji", MSG)            # tohum kataloğunda yok
    cat = Catalog.from_rows([ROW], [])
    parsed, _ = parse_message("fabrika/hat3/prs02/enerji", MSG, cat)
    assert parsed.machine.code == "PRS-02" and parsed.machine.idle_ratio == 0.25


def test_pasif_makinenin_mesaji_reddedilir():
    cat = static_catalog()
    del cat.machines["PRS-01"]
    cat = Catalog(cat.machines, cat.stations)
    with pytest.raises(UnknownDeviceError):
        parse_message("fabrika/hat1/prs01/enerji", MSG, cat)


@pytest.fixture
def sim(monkeypatch):
    # MQTT'ye bağlanmadan simülatör nesnesi
    monkeypatch.setattr(Simulator, "_make_client", lambda self: None)
    return Simulator()


def test_simulator_katalog_degisikligini_uygular(sim):
    sim.machines["PRS-01"].good = 42
    sim.machines["PRS-01"].energy_kwh = 3.5
    machines = dict(static_catalog().machines)
    del machines["CNV-01"]
    machines["PRS-01"] = MachineSpec("PRS-01", "Hidrolik pres", "hat1", 35, 11, 3)   # parametre değişti
    machines["PRS-02"] = MachineSpec("PRS-02", "Pres 2", "hat1", 40, 10, 5)
    sim.apply_catalog(Catalog(machines, static_catalog().stations))

    assert "CNV-01" not in sim.machines and "PRS-02" in sim.machines
    prs = sim.machines["PRS-01"]
    assert prs.spec.nominal_kw == 35 and prs.spec.ideal_cycle_s == 11
    assert prs.good == 42 and prs.energy_kwh == 3.5          # durum ve sayaçlar korunur
