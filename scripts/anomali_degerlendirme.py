"""Anomali skorunun çevrimdışı değerlendirmesi (FR-13).

Simülatörün kendi modeliyle (services/simulator/simulator/model.py) her makine için `--saat` saatlik veri üretir.
Düzenli aralıklarla aşırı yük ve "düşük güçte çalışma" bölümleri ekler. Ardından analiz servisinin kullandığı
`score_machine` fonksiyonunu her dakika için iki yöntemle (yüzdelik tabanlı sapma ve değiştirilmiş z-skoru)
çalıştırır ve şunları ölçer:

- Yanlış işaret oranı: olağan dakikalardan işaretlenenlerin payı.
- Yakalama oranı: tamamı bölüm içinde kalan dakikalardan işaretlenenlerin payı.
- Bölüm yakalama: en az bir dakikası işaretlenen bölümlerin payı.

Kullanım:  python scripts/anomali_degerlendirme.py [--saat 24] [--tohum 7]
"""
from __future__ import annotations

import argparse
import random
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "common"), str(ROOT / "services" / "simulator")]

from fabrika_common import anomaly  # noqa: E402
from fabrika_common.anomaly import Minute  # noqa: E402
from fabrika_common.catalog import static_catalog  # noqa: E402
from simulator.model import MachineSim, SimParams  # noqa: E402

EPISODE_EVERY_MIN = 150      # her 2,5 saatte bir bölüm
EPISODE_LEN_MIN = 4
UNDERPOWER_RATIO = 0.55      # "düşük güçte çalışma": çalışırken gücün %55'e düşmesi (ör. körelmiş takım, kayış kayması)


def simulate(spec, hours: int, seed: int) -> tuple[list[Minute], dict[datetime, str]]:
    """Dakikalık ortalama güç ve durum; bölüm dakikaları {dakika: 'asiri_yuk' | 'dusuk_guc'}."""
    sim = MachineSim(spec, SimParams(), random.Random(seed))
    t0 = datetime(2026, 12, 1, tzinfo=timezone.utc)
    minutes, episodes = [], {}
    for m in range(hours * 60):
        bucket = t0 + timedelta(minutes=m)
        every = EPISODE_EVERY_MIN
        k = m % every
        kind = None
        if m >= 150 and every - EPISODE_LEN_MIN <= k:
            kind = "asiri_yuk" if (m // every) % 2 and spec.is_production else "dusuk_guc"
            # (aşırı yük senaryosu simülatörde yalnızca üretim makinelerine uygulanır)
        powers, states = [], Counter()
        for s in range(60):
            now = m * 60 + s
            if kind == "asiri_yuk":
                sim.overrides.overload_until = now + 1
            r = sim.step(now, 1.0, True, 12.0)
            p = r.power_kw * (UNDERPOWER_RATIO if kind == "dusuk_guc" and sim.state == "calisiyor" else 1.0)
            powers.append(p)
            if s % 5 == 0 and spec.is_production:
                states[sim.state] += 1
        # analiz servisindeki gibi: dakika içinde durum değiştiyse "gecis"
        state = (next(iter(states)) if len(states) == 1 else anomaly.TRANSITION) if states else None
        minutes.append(Minute(bucket, sum(powers) / 60, 60, state))
        if kind and state in ("calisiyor", None):
            episodes[bucket] = kind
    return minutes, episodes


def modified_z(value: float, baseline: list[float]) -> tuple[float, float, float]:
    """Karşılaştırma için: değiştirilmiş z-skoru (Iglewicz ve Hoaglin), eşik 3,5."""
    med = median(baseline)
    mad = max(median(abs(v - med) for v in baseline), anomaly.SCALE_FLOOR_RATIO * abs(med), anomaly.SCALE_FLOOR_KW)
    return 0.6745 * (value - med) / mad, med, mad


METHODS = {
    "yuzdelik": ("Yüzdelik tabanlı sapma (seçilen: P10/P90, eşik 2)", anomaly.deviation_score, anomaly.THRESHOLD),
    "z": ("Değiştirilmiş z-skoru (eşik 3,5)", modified_z, 3.5),
}


def evaluate(data, method: str) -> None:
    title, fn, threshold = METHODS[method]
    saved = anomaly.deviation_score, anomaly.THRESHOLD
    anomaly.deviation_score, anomaly.THRESHOLD = fn, threshold    # score_machine modül adlarını çağrı anında okur
    try:
        print(f"\n### {title}\n")
        print("| Makine | Olağan dakika | Yanlış işaret | Aşırı yük yakalama | Düşük güç yakalama | Bölüm yakalama |")
        print("|---|---:|---:|---:|---:|---:|")
        tot = Counter()
        for code, minutes, episodes in data:
            c = Counter()
            hit_eps: set[tuple[str, int]] = set()
            all_eps: set[tuple[str, int]] = set()
            for j, m in enumerate(minutes):
                if j < 125:
                    continue
                s = anomaly.score_machine(code, minutes[max(0, j - 130):j + 1], m.bucket)
                if s.score is None:
                    continue
                kind = episodes.get(m.bucket)
                # bölümden hemen sonraki dakika sayılmaz (ortalama iki durumu karıştırabilir)
                prev = episodes.get(m.bucket - timedelta(minutes=1))
                if kind:
                    ep = (kind, j // EPISODE_EVERY_MIN)
                    all_eps.add(ep)
                    c[f"{kind}_n"] += 1
                    if s.flagged:
                        c[f"{kind}_hit"] += 1
                        hit_eps.add(ep)
                elif not prev:
                    c["normal_n"] += 1
                    c["fp"] += s.flagged
            c["eps"], c["eps_hit"] = len(all_eps), len(hit_eps)
            tot.update(c)
            print(row(code, c))
        print(row("**Toplam**", tot))
    finally:
        anomaly.deviation_score, anomaly.THRESHOLD = saved


def row(name: str, c: Counter) -> str:
    def r(a, b):
        return f"%{100 * c[a] / c[b]:.1f}".replace(".", ",") if c[b] else "-"
    return (f"| {name} | {c['normal_n']} | {r('fp', 'normal_n')} | {r('asiri_yuk_hit', 'asiri_yuk_n')} | "
            f"{r('dusuk_guc_hit', 'dusuk_guc_n')} | {c['eps_hit']}/{c['eps']} |")


def main() -> None:
    global EPISODE_EVERY_MIN
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--saat", type=int, default=24)
    ap.add_argument("--tohum", type=int, default=7)
    ap.add_argument("--aralik", type=int, default=EPISODE_EVERY_MIN,
                    help="bölümler arası dakika (60: 2 saatlik tabanda iki bölüm, yani sık tekrarlayan sapma)")
    args = ap.parse_args()
    EPISODE_EVERY_MIN = args.aralik
    print(f"{args.saat} saatlik simülasyon; her {EPISODE_EVERY_MIN} dakikada {EPISODE_LEN_MIN} dakikalık bölüm "
          f"(üretim makinelerinde aşırı yük ile düşük güç sırayla, yardımcı sistemlerde düşük güç)")
    data = [(spec.code, *simulate(spec, args.saat, args.tohum + i))
            for i, spec in enumerate(static_catalog().machines.values())]
    for method in METHODS:
        evaluate(data, method)


if __name__ == "__main__":
    main()
