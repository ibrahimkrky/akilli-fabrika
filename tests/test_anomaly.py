"""Anomali skoru (FR-13): yüzdelik tabanlı sapma, durum ayrımı ve yetersiz veri."""
import random
from datetime import datetime, timedelta, timezone

from fabrika_common.anomaly import (MIN_BASELINE_POINTS, THRESHOLD, Minute, deviation_score, score_machine)

LATEST = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


def history(n=120, level=40.0, noise=0.4, state="calisiyor", seed=1):
    rng = random.Random(seed)
    return [Minute(LATEST - timedelta(minutes=i), level + rng.gauss(0, noise), 60, state) for i in range(n, 0, -1)]


def with_latest(minutes, power, state="calisiyor", samples=60):
    return minutes + [Minute(LATEST, power, samples, state)]


def test_olagan_deger_dusuk_skor():
    s = score_machine("PRS-01", with_latest(history(), 40.2), LATEST)
    assert s.score is not None and abs(s.score) < 1 and not s.flagged
    assert s.n_baseline == 115              # latest-120 … latest-6; son 5 dakika tabana katılmaz


def test_asiri_yuk_isaretlenir():
    s = score_machine("PRS-01", with_latest(history(), 40 * 1.2), LATEST)
    assert s.flagged and s.score > THRESHOLD
    assert abs(s.median_kw - 40) < 0.3


def test_dusuk_guc_de_isaretlenir():
    assert score_machine("PRS-01", with_latest(history(), 30.0), LATEST).score < -THRESHOLD


def test_taban_yalniz_ayni_durumdaki_dakikalardan():
    # Geçmişin yarısı beklemede (düşük güç); çalışan makine yalnızca çalışan dakikalarla karşılaştırılır
    mixed = [m if i % 2 else Minute(m.bucket, 8.0, 60, "beklemede") for i, m in enumerate(history())]
    s = score_machine("PRS-01", with_latest(mixed, 40.0), LATEST)
    assert not s.flagged and abs(s.median_kw - 40) < 0.5
    w = score_machine("PRS-01", with_latest(mixed, 8.1, "beklemede"), LATEST)
    assert not w.flagged and w.state == "beklemede"


def test_uc_degerler_tabani_bozmaz():
    # Tabanda birkaç arıza benzeri uç dakika olsa da medyan/MAD etkilenmez
    hist = history()
    hist[10] = Minute(hist[10].bucket, 200.0, 60, "calisiyor")
    hist[20] = Minute(hist[20].bucket, 0.5, 60, "calisiyor")
    assert not score_machine("PRS-01", with_latest(hist, 40.3), LATEST).flagged


def test_calismayan_makine_skorlanmaz():
    s = score_machine("PRS-01", with_latest(history(), 0.0, "ariza"), LATEST)
    assert s.score is None and s.reason == "makine çalışmıyor"


def test_yetersiz_gecmis():
    s = score_machine("PRS-01", with_latest(history(n=MIN_BASELINE_POINTS), 40.0), LATEST)
    assert s.score is None and "geçmiş" in s.reason


def test_eksik_dakika_skorlanmaz():
    s = score_machine("PRS-01", with_latest(history(), 80.0, samples=10), LATEST)
    assert s.score is None and not s.flagged


def test_yardimci_sistem_durumsuz():
    s = score_machine("KMP-01", with_latest(history(state=None), 40.1, None), LATEST)
    assert s.score is not None and not s.flagged


def test_olcek_alt_siniri_gurultusuz_sinyalde():
    z, med, scale = deviation_score(10.05, [10.0] * 30)
    assert med == 10.0 and scale == 0.2 and abs(z) < 1      # ölçek = max(0, %2·10, 0,05)


def test_genis_yayilimli_tabanda_asiri_yuk():
    # Çalışan makinenin gücü nominalin %50–100'ü arasında gezinir (simülatör modeli); %121 aşırı yük işaretlenir,
    # tabanın en yüksek değeri işaretlenmez. Değiştirilmiş z-skoru bu dağılımda ~2,7'de kalıyordu.
    rng = random.Random(3)
    hist = [Minute(LATEST - timedelta(minutes=i), 30 * (0.3 + 0.7 * rng.uniform(0.5, 1.0)), 60, "calisiyor")
            for i in range(120, 0, -1)]
    assert score_machine("PRS-01", with_latest(hist, 36.3), LATEST).flagged
    assert not score_machine("PRS-01", with_latest(hist, max(m.power_kw for m in hist)), LATEST).flagged


def test_skor_yonu_ve_birimi():
    base = [float(v) for v in range(1, 101)]             # medyan 50,5; P90 ≈ 90,1; P10 ≈ 10,9
    up, med, scale = deviation_score(90.1, base)
    assert abs(up - 1) < 0.02                              # üst sınırda skor 1
    down, _, _ = deviation_score(10.9, base)
    assert abs(down + 1) < 0.02


def test_tekrarlayan_sapma_tabani_yukseltmez():
    # Son 2 saatte iki aşırı yük bölümü (9 dakika, tabanın ~%8'i) olsa da yeni aşırı yük işaretlenir
    hist = history()
    for i in (30, 31, 32, 33, 60, 61, 62, 63, 64):
        hist[i] = Minute(hist[i].bucket, 48.0, 60, "calisiyor")
    assert score_machine("PRS-01", with_latest(hist, 48.0), LATEST).flagged


def test_durum_degisen_dakika_skorlanmaz_ve_tabana_girmez():
    hist = history()
    # Tabandaki geçiş dakikaları (yarı çalışan, yarı bekleyen) düşük güçlüdür; tabana girmemeli
    for i in range(0, 115, 10):
        hist[i] = Minute(hist[i].bucket, 20.0, 60, "gecis")
    s = score_machine("PKT-01", with_latest(hist, 40.0), LATEST)
    assert s.n_baseline == 115 - 12 and not s.flagged
    g = score_machine("PKT-01", with_latest(history(), 20.0, "gecis"), LATEST)
    assert g.score is None and g.reason == "dakika içinde durum değişti"
