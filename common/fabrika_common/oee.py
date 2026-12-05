"""OEE hesaplama (Rapor Bölüm 3.6.1, Denklem 3.4–3.7).

Varsayımlar (raporda açıkça belirtildiği gibi):
  * 'ariza' ve 'beklemede' durumları duruş süresine dahildir.
  * 'bakim' (planlı bakım) ve 'kapali' (vardiya dışı) planlı süreden düşülür.
  * Hat/tesis OEE'si makine OEE'lerinin ortalaması değil, toplam süre ve adetlerden hesaplanır:
        A = Σ T_çalışma / Σ T_planlı
        P = Σ min(t_ideal,i · N_i , T_çalışma,i) / Σ T_çalışma      (makineler farklı t_ideal'e sahip)
        Q = Σ N_iyi / Σ N_toplam
    Tek makine için bu formüller Denklem 3.4–3.6'ya indirgenir.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class OeeInputs:
    planned_s: float        # T_planlı
    down_s: float           # T_duruş
    ideal_cycle_s: float    # t_ideal
    good: int               # N_iyi
    scrap: int              # N_fire

    @property
    def run_s(self) -> float:
        return max(self.planned_s - self.down_s, 0.0)

    @property
    def total(self) -> int:
        return self.good + self.scrap


@dataclass(frozen=True)
class OeeResult:
    planned_s: float
    run_s: float
    down_s: float
    good: int
    scrap: int
    availability: float | None
    performance: float | None
    quality: float | None
    oee: float | None


def compute_oee(items: Iterable[OeeInputs]) -> OeeResult:
    items = list(items)
    planned = sum(i.planned_s for i in items)
    down = sum(i.down_s for i in items)
    run = sum(i.run_s for i in items)
    good = sum(i.good for i in items)
    scrap = sum(i.scrap for i in items)
    total = good + scrap
    ideal_time = sum(min(i.ideal_cycle_s * i.total, i.run_s) for i in items)

    availability = run / planned if planned > 0 else None
    performance = min(1.0, ideal_time / run) if run > 0 else None
    quality = good / total if total > 0 else None
    oee = None
    if availability is not None:
        # Hiç çalışma yoksa OEE = 0 (A = 0); kalite/performans tanımsız kalır.
        oee = availability * (performance or 0.0) * (quality if quality is not None else 0.0) \
            if run > 0 else 0.0
    return OeeResult(planned, run, down, good, scrap, availability, performance, quality, oee)


def energy_per_unit(energy_kwh: float | None, output_parts: int | None) -> float | None:
    """Birim ürün başına enerji (kWh/adet); iyi ürün yoksa tanımsız."""
    if energy_kwh is None or not output_parts:
        return None
    return energy_kwh / output_parts
