"""Alarm kuralları (Rapor Tablo 3.10, 3.6.3) — H4'ün mantık kısmı."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from analysis.alarms import AlarmEngine, MachineInfo, Rule

T0 = datetime(2026, 11, 2, 9, 0, tzinfo=timezone.utc)
RULES = {
    "AR-01": Rule("AR-01", "Yüksek güç", "uyari", 1.15, 1.05, 60),
    "AR-02": Rule("AR-02", "Arıza", "kritik", None, None, 0),
    "AR-03": Rule("AR-03", "Düşük güç faktörü", "uyari", 0.85, 0.88, 300),
    "AR-04": Rule("AR-04", "Uzun süreli boşta çalışma", "bilgi", None, None, 1800),
    "AR-05": Rule("AR-05", "Veri yok", "uyari", None, None, 30),
}
MACHINES = {"PRS-01": MachineInfo("PRS-01", 30.0, True), "KMP-01": MachineInfo("KMP-01", 37.0, False)}


def t(s: float) -> datetime:
    return T0 + timedelta(seconds=s)


@pytest.fixture
def eng():
    e = AlarmEngine()
    e.set_rules(RULES, T0)
    e.set_machines(MACHINES, T0)
    return e


def feed_power(e, mid, start, end, kw, pf=0.92):
    out = []
    for s in range(start, end):
        out += e.energy(mid, t(s), kw, pf)
    return out


def kinds(events):
    return [(ev.kind, ev.rule_id, ev.machine_id) for ev in events]


# ---------------------------------------------------------------- AR-01
def test_ar01_60_sn_dolmadan_acilmaz(eng):
    assert feed_power(eng, "PRS-01", 0, 60, 36.3) == []          # 59 sn boyunca %121
    ev = eng.energy("PRS-01", t(60), 36.3, 0.92)
    assert kinds(ev) == [("ac", "AR-01", "PRS-01")]
    assert ev[0].time == t(60) and ev[0].value == pytest.approx(1.21)


def test_ar01_kisa_dusus_sayaci_sifirlar(eng):
    feed_power(eng, "PRS-01", 0, 50, 36.3)
    eng.energy("PRS-01", t(50), 33.0, 0.92)                       # %110: eşik altı
    assert feed_power(eng, "PRS-01", 51, 110, 36.3) == []
    assert kinds(eng.energy("PRS-01", t(111), 36.3, 0.92)) == [("ac", "AR-01", "PRS-01")]


def test_ar01_histerezis(eng):
    feed_power(eng, "PRS-01", 0, 61, 36.3)
    assert feed_power(eng, "PRS-01", 61, 200, 33.0) == []         # %110: açık kalır
    ev = eng.energy("PRS-01", t(200), 31.0, 0.92)                 # %103,3 < %105
    assert kinds(ev) == [("kapat", "AR-01", "PRS-01")]
    assert feed_power(eng, "PRS-01", 201, 260, 36.3) == []       # yeniden 60 sn gerekir


def test_veri_kaybi_suresi_kosula_sayilmaz(eng):
    feed_power(eng, "PRS-01", 0, 10, 36.3)
    # 10. ve 70. saniye arası mesaj yok: boşluk en fazla 5 sn sayılır
    assert eng.energy("PRS-01", t(70), 36.3, 0.92) == []


# ---------------------------------------------------------------- AR-02 / AR-04
def test_ar02_aninda_acilir_durum_degisince_kapanir(eng):
    assert eng.production("PRS-01", t(0), "calisiyor") == []
    ev = eng.production("PRS-01", t(5), "ariza")
    assert kinds(ev) == [("ac", "AR-02", "PRS-01")] and ev[0].time == t(5)
    assert eng.production("PRS-01", t(10), "ariza") == []
    assert kinds(eng.production("PRS-01", t(15), "calisiyor")) == [("kapat", "AR-02", "PRS-01")]


def test_ar04_30_dk_beklemede(eng):
    out = []
    for s in range(0, 1800, 5):
        out += eng.production("PRS-01", t(s), "beklemede")
    assert out == []
    assert kinds(eng.production("PRS-01", t(1800), "beklemede")) == [("ac", "AR-04", "PRS-01")]
    assert kinds(eng.production("PRS-01", t(1805), "calisiyor")) == [("kapat", "AR-04", "PRS-01")]


# ---------------------------------------------------------------- AR-03
def test_ar03_yalnizca_calisirken(eng):
    eng.production("PRS-01", t(0), "beklemede")
    assert feed_power(eng, "PRS-01", 0, 400, 9.0, pf=0.75) == []  # beklemedeyken düşük cos φ normaldir
    eng.production("PRS-01", t(400), "calisiyor")
    assert feed_power(eng, "PRS-01", 400, 700, 24.0, pf=0.80) == []
    assert kinds(eng.energy("PRS-01", t(700), 24.0, 0.80)) == [("ac", "AR-03", "PRS-01")]
    # Makine dururken alarm kapanmaz (cos φ düzelmedi), çalışınca 0,88 üstünde kapanır
    eng.production("PRS-01", t(705), "beklemede")
    assert eng.energy("PRS-01", t(706), 9.0, 0.95) == []
    eng.production("PRS-01", t(710), "calisiyor")
    assert eng.energy("PRS-01", t(711), 24.0, 0.86) == []         # histerezis bandı
    assert kinds(eng.energy("PRS-01", t(712), 24.0, 0.90)) == [("kapat", "AR-03", "PRS-01")]


def test_ar03_durum_gondermeyen_yardimci_sistem(eng):
    assert feed_power(eng, "KMP-01", 0, 300, 30.0, pf=0.80) == []
    assert kinds(eng.energy("KMP-01", t(300), 30.0, 0.80)) == [("ac", "AR-03", "KMP-01")]


# ---------------------------------------------------------------- AR-05
def test_ar05_veri_yok(eng):
    feed_power(eng, "PRS-01", 0, 10, 20.0)
    eng.energy("KMP-01", t(35), 20.0, 0.9)
    assert eng.tick(t(39)) == []                                   # PRS-01: 30 sn dolmadı
    ev = eng.tick(t(41))
    assert kinds(ev) == [("ac", "AR-05", "PRS-01")]
    assert ev[0].time == t(39)                                     # koşulun sağlandığı an
    assert eng.tick(t(60)) == []
    ev = eng.energy("PRS-01", t(61), 20.0, 0.9)
    assert kinds(ev) == [("kapat", "AR-05", "PRS-01")] and ev[0].value == pytest.approx(52)


def test_ar05_yeni_makineye_tolerans(eng):
    machines = dict(MACHINES, **{"PRS-02": MachineInfo("PRS-02", 40.0, True)})
    eng.set_machines(machines, t(100))
    feed_power(eng, "PRS-01", 100, 120, 20.0)
    eng.energy("KMP-01", t(120), 20.0, 0.9)
    assert eng.tick(t(125)) == []
    assert kinds(eng.tick(t(131))) == [("ac", "AR-05", "PRS-02")]


# ---------------------------------------------------------------- yapılandırma
def test_kural_devre_disi_acik_alarmi_kapatir(eng):
    eng.production("PRS-01", t(0), "ariza")
    rules = dict(RULES, **{"AR-02": replace(RULES["AR-02"], enabled=False)})
    ev = eng.set_rules(rules, t(10))
    assert kinds(ev) == [("kapat", "AR-02", "PRS-01")]
    assert eng.production("PRS-01", t(15), "ariza") == []


def test_esik_degisikligi_hemen_uygulanir(eng):
    eng.set_rules(dict(RULES, **{"AR-01": replace(RULES["AR-01"], open_threshold=1.0, duration_s=10)}), T0)
    feed_power(eng, "PRS-01", 0, 10, 31.5)
    assert kinds(eng.energy("PRS-01", t(10), 31.5, 0.9)) == [("ac", "AR-01", "PRS-01")]


def test_pasiflestirilen_makinenin_alarmi_kapanir(eng):
    eng.production("PRS-01", t(0), "ariza")
    ev = eng.set_machines({"KMP-01": MACHINES["KMP-01"]}, t(20))
    assert kinds(ev) == [("kapat", "AR-02", "PRS-01")]
    assert eng.energy("PRS-01", t(21), 50.0, 0.5) == []
    assert "PRS-01" not in eng.last_seen


def test_yeniden_baslatmada_eski_ornek_acik_alarmi_kapatmaz(eng):
    eng.restore("AR-01", "PRS-01", t(100))
    assert eng.energy("PRS-01", t(50), 20.0, 0.9) == []           # alarmdan önceki örnek
    assert kinds(eng.energy("PRS-01", t(150), 20.0, 0.9)) == [("kapat", "AR-01", "PRS-01")]


def test_bilinmeyen_makine_yok_sayilir(eng):
    assert eng.energy("XXX-01", t(0), 99.0, 0.1) == []
    assert eng.production("XXX-01", t(0), "ariza") == []


# ---------------------------------------------------------------- API kural doğrulaması ve e-posta
from fastapi import HTTPException  # noqa: E402

from analysis.notify import build_message  # noqa: E402


@pytest.fixture
def api_alarms(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "x" * 48)
    from api import alarms
    return alarms


@pytest.mark.parametrize("rule_id, body", [
    ("AR-01", dict(open_threshold=1.15, close_threshold=1.20, duration_s=60)),   # kapanma > açılma
    ("AR-01", dict(open_threshold=0.95, close_threshold=0.90, duration_s=60)),   # nominalin altı
    ("AR-03", dict(open_threshold=0.88, close_threshold=0.85, duration_s=300)),  # ters histerezis
    ("AR-02", dict(open_threshold=1.0, duration_s=0)),                           # eşiksiz kural
    ("AR-05", dict(duration_s=2)),                                               # mesaj aralığından kısa
    ("AR-04", dict(duration_s=10)),
])
def test_gecersiz_kural_reddedilir(api_alarms, rule_id, body):
    with pytest.raises(HTTPException) as exc:
        api_alarms.validate_rule(rule_id, api_alarms.RuleUpdate(severity="uyari", **body))
    assert exc.value.status_code == 422


def test_gecerli_kural(api_alarms):
    for rid, body in [("AR-01", dict(open_threshold=1.20, close_threshold=1.05, duration_s=90)),
                      ("AR-03", dict(open_threshold=0.85, close_threshold=0.88, duration_s=300)),
                      ("AR-05", dict(duration_s=30))]:
        api_alarms.validate_rule(rid, api_alarms.RuleUpdate(severity="kritik", **body))


def test_kritik_alarm_epostasi():
    alarm = {"rule_id": "AR-02", "rule_name": "Arıza", "severity": "kritik", "machine_id": "ENJ-01",
             "machine_name": "Plastik enjeksiyon makinesi", "line_name": "Hat 2", "opened_at": t(0),
             "message": "Makine arızada"}
    msg = build_message(alarm, "alarm@fabrika.local", ["a@x.com", "b@x.com"], "http://fabrika:8080/")
    assert msg["Subject"] == "[KRİTİK] AR-02 Arıza — ENJ-01"
    assert msg["To"] == "a@x.com, b@x.com"
    body = msg.get_content()
    assert "02.11.2026 12:00:00" in body          # 09:00 UTC = 12:00 İstanbul
    assert "http://fabrika:8080/alarmlar" in body
