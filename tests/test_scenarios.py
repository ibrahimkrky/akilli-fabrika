"""Senaryo uçları: katalog simülatörle aynı, girdi doğrulaması ve yetki."""
import pytest
from pydantic import ValidationError

from api import security as sec
from api.scenarios import BY_ID, SCENARIOS, ScenarioIn


def test_katalog_simulatorle_ayni():
    from simulator.main import SCENARIO_DEFAULT_S, TIMED
    assert {s["id"]: s["default_s"] for s in SCENARIOS} == SCENARIO_DEFAULT_S
    # süre alan senaryolar simülatörde süreli olanlardır
    assert {s["id"] for s in SCENARIOS if s["max_s"]} == set(TIMED)


def test_alarm_kodlari():
    assert [BY_ID[k]["alarm"] for k in ("asiri_yuk", "ariza", "dusuk_guc_faktoru", "uzun_bekleme", "veri_kaybi")] == \
        ["AR-01", "AR-02", "AR-03", "AR-04", "AR-05"]


def test_girdi_dogrulama():
    assert ScenarioIn(senaryo="ariza", makine="PRS-01").sure_s is None
    with pytest.raises(ValidationError):
        ScenarioIn(senaryo="patlama")
    with pytest.raises(ValidationError):
        ScenarioIn(senaryo="ariza", sure_s=5)


def test_senaryo_yetkisi():
    assert sec.allowed("makine_muhendisi", "senaryo_baslat") and sec.allowed("sistem_yoneticisi", "senaryo_baslat")
    assert not sec.allowed("operator", "senaryo_baslat") and not sec.allowed("isletme_yoneticisi", "senaryo_baslat")
