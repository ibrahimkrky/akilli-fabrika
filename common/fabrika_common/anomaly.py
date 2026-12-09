"""Anomali skoru (FR-13, Could): makine gücünün kendi yakın geçmişinden sapması.

Yöntem: yüzdelik tabanlı sapma skoru

    x ≥ medyan:  s = (x − medyan) / (P90 − medyan)
    x < medyan:  s = (x − medyan) / (medyan − P10)

- x: makinenin son tamamlanmış dakikadaki ortalama gücü.
- Taban: aynı makinenin aynı durumdaki (çalışıyor / beklemede) son 2 saatteki dakikaları.
- Durumun dakika içinde değiştiği dakikalar (ör. çalışıyor → beklemede) skorlanmaz ve tabana girmez.
- s = ±1: taban dakikalarının %80'inin kaldığı aralığın (P10–P90) sınırı.
- |s| > 2 olan dakika "olağan dışı" diye işaretlenir: değer medyandan bu sınırın iki katı uzakta demektir.
- P90 (P97,5 yerine): son 2 saatte sapma tekrarlansa da (tabanın %10'una kadar) sınır yükselmez.
- Yüzdelikler uç değerlerden az etkilenir; tabandaki tek tük arıza dakikaları ölçütü bozmaz.
- Kayan taban, vardiya içindeki yük değişimine uyum sağlar.

Neden z-skoru değil: Makinelerin çalışırken çektiği güç dar bir çan eğrisi değildir; yük oranı nominalin
%50–100'ü arasında sürekli gezinir. Medyan mutlak sapmaya dayalı değiştirilmiş z-skoru (Iglewicz ve Hoaglin)
bu yaygın dağılımda %121'lik aşırı yükü bile çoğu zaman eşiğin altında bıraktı.
`scripts/anomali_degerlendirme.py` iki yöntemi simülatör modeliyle karşılaştırır (README, sapma 28).

Makine öğrenmesi modeli yerine bu istatistiksel ölçütün seçilmesinin gerekçesi README'de (sapma 28).
Skor alarm üretmez; makine detayında ve genel bakışta işaret olarak gösterilir (kural tabanlı alarmların yanında).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median, quantiles

THRESHOLD = 2.0            # medyandan, yüzdelik sınırına (P10 / P90) uzaklığın iki katı
QUANTILE = 0.90
BASELINE_MIN = 120         # taban penceresi (dakika)
EXCLUDE_RECENT_MIN = 5     # son dakikalar tabana katılmaz (sürmekte olan sapma tabanı kirletmesin)
MIN_BASELINE_POINTS = 20   # daha az taban dakikası varsa skor hesaplanmaz
MIN_SAMPLES = 30           # dakikada en az 30 ölçüm (1 sn'lik akışın yarısı); eksik dakika skorlanmaz
SCORED_STATES = (None, "calisiyor", "beklemede")   # None: üretim mesajı olmayan yardımcı sistemler
TRANSITION = "gecis"       # dakika içinde durum değişti: ortalama iki durumu karıştırır, skorlanmaz ve tabana girmez
SCALE_FLOOR_RATIO = 0.02   # ölçek, medyanın %2'sinden ...
SCALE_FLOOR_KW = 0.05      # ... ve 0,05 kW'tan küçük alınmaz (gürültüsüz sinyalde sonsuz skoru önler)


@dataclass(frozen=True)
class Minute:
    bucket: datetime
    power_kw: float
    samples: int
    state: str | None


@dataclass(frozen=True)
class Score:
    machine_id: str
    bucket: datetime            # skorlanan dakika
    state: str | None
    power_kw: float | None
    median_kw: float | None
    scale_kw: float | None      # medyandan yüzdelik sınırına uzaklık (skorun birimi)
    n_baseline: int
    score: float | None         # None: hesaplanamadı (reason)
    flagged: bool
    reason: str | None = None


def deviation_score(value: float, baseline: list[float]) -> tuple[float, float, float]:
    """(skor, medyan, ölçek) döner. Ölçek, değerin bulunduğu taraftaki medyan–yüzdelik uzaklığıdır."""
    med = median(baseline)
    qs = quantiles(baseline, n=1000, method="inclusive")
    hi, lo = qs[round(QUANTILE * 1000) - 1], qs[round((1 - QUANTILE) * 1000) - 1]
    floor = max(SCALE_FLOOR_RATIO * abs(med), SCALE_FLOOR_KW)
    scale = max(hi - med, floor) if value >= med else max(med - lo, floor)
    return (value - med) / scale, med, scale


def score_machine(machine_id: str, minutes: list[Minute], latest: datetime) -> Score:
    """`latest` dakikasını, `minutes` içindeki aynı durumdaki önceki dakikalarla karşılaştırır."""
    by_bucket = {m.bucket: m for m in minutes}
    cur = by_bucket.get(latest)

    def empty(reason: str, state=None, power=None, n=0) -> Score:
        return Score(machine_id, latest, state, power, None, None, n, None, False, reason)

    if cur is None or cur.samples < MIN_SAMPLES:
        return empty("son dakikada yeterli ölçüm yok")
    if cur.state == TRANSITION:
        return empty("dakika içinde durum değişti", cur.state, cur.power_kw)
    if cur.state not in SCORED_STATES:
        return empty("makine çalışmıyor", cur.state, cur.power_kw)
    cutoff = latest - timedelta(minutes=EXCLUDE_RECENT_MIN)
    start = latest - timedelta(minutes=BASELINE_MIN)
    baseline = [m.power_kw for m in minutes
                if start <= m.bucket < cutoff and m.state == cur.state and m.samples >= MIN_SAMPLES]
    if len(baseline) < MIN_BASELINE_POINTS:
        return empty("aynı durumda yeterli geçmiş yok", cur.state, cur.power_kw, len(baseline))
    z, med, scale = deviation_score(cur.power_kw, baseline)
    return Score(machine_id, latest, cur.state, cur.power_kw, med, scale, len(baseline), z, abs(z) > THRESHOLD)
