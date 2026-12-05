import json

import pytest

from fabrika_common.schemas import EnerjiMsg, MessageError, UretimMsg, parse_message, parse_topic

ENERJI = {"v": 1, "ts": "2026-11-02T09:15:04.123Z", "seq": 7, "voltaj_v": 398.4, "akim_a": 38.0,
          "guc_kw": 24.1, "reaktif_kvar": 10.3, "guc_faktoru": 0.92, "enerji_kwh": 1532.4}


def test_gecerli_enerji_mesaji():
    parsed, msg = parse_message("fabrika/hat1/prs01/enerji", json.dumps(ENERJI))
    assert parsed.machine.code == "PRS-01"
    assert isinstance(msg, EnerjiMsg) and msg.ts.microsecond == 123000


def test_gecerli_uretim_ve_null_guc_faktoru():
    _, msg = parse_message("fabrika/hat2/enj01/uretim", json.dumps(
        {"v": 1, "ts": "2026-11-02T09:15:05Z", "seq": 1, "durum": "ariza", "adet_iyi": 3, "adet_fire": 0,
         "cevrim_s": None}))
    assert isinstance(msg, UretimMsg)
    parse_message("fabrika/hat1/prs01/enerji", json.dumps({**ENERJI, "guc_faktoru": None, "guc_kw": 0}))


def test_yardimci_sistem_konusu():
    assert parse_topic("fabrika/yardimci/kmp01/enerji").machine.code == "KMP-01"
    with pytest.raises(MessageError):
        parse_topic("fabrika/yardimci/kmp01/uretim")   # kompresör üretim verisi yayınlamaz


@pytest.mark.parametrize("topic", [
    "fabrika/hat2/prs01/enerji",   # makine yanlış hatta
    "fabrika/hat1/xyz01/enerji",   # bilinmeyen makine
    "fabrika/hat1/prs01/sicaklik", # bilinmeyen tip
    "baska/hat1/prs01/enerji",
])
def test_gecersiz_konu(topic):
    with pytest.raises(MessageError):
        parse_message(topic, json.dumps(ENERJI))


@pytest.mark.parametrize("payload", [
    '{"v": 1, "ts": "dun", "guc_kw": "yuksek"',                 # bozuk JSON (simülatör senaryosu)
    json.dumps({**ENERJI, "ts": "2026-11-02T09:15:04"}),        # saat dilimi yok
    json.dumps({**ENERJI, "guc_faktoru": 1.4}),                 # fiziksel olarak imkânsız
    json.dumps({**ENERJI, "v": 2}),                              # bilinmeyen şema sürümü
    json.dumps({**ENERJI, "fazladan": 1}),                       # sözleşmede olmayan alan
    json.dumps({k: v for k, v in ENERJI.items() if k != "seq"}), # eksik alan
])
def test_gecersiz_icerik_reddedilir(payload):
    with pytest.raises(MessageError):
        parse_message("fabrika/hat1/prs01/enerji", payload)
