"""Makine, hat, tesis ve yardımcı sistem göstergelerini veritabanı toplamlarından üretir (saf fonksiyonlar)."""
from __future__ import annotations

from dataclasses import dataclass

from fabrika_common.oee import OeeInputs, OeeResult, compute_oee, energy_per_unit


@dataclass(frozen=True)
class MachineRow:
    id: str
    line_id: str
    line_order: int | None
    ideal_cycle_s: float | None
    is_production: bool


@dataclass(frozen=True)
class ProdAgg:
    run_s: float = 0.0
    down_s: float = 0.0
    good: int = 0
    scrap: int = 0


@dataclass(frozen=True)
class Kpi:
    scope: str          # makine | hat | tesis | yardimci
    ref: str
    oee: OeeResult | None
    output_parts: int | None
    energy_kwh: float

    @property
    def kwh_per_unit(self) -> float | None:
        return energy_per_unit(self.energy_kwh, self.output_parts)


def build_kpis(machines: list[MachineRow], prod: dict[str, ProdAgg], energy: dict[str, float]) -> list[Kpi]:
    kpis: list[Kpi] = []
    inputs: dict[str, OeeInputs] = {}
    for m in machines:
        e = energy.get(m.id, 0.0)
        if not m.is_production:
            kpis.append(Kpi("makine", m.id, None, None, e))
            continue
        a = prod.get(m.id, ProdAgg())
        inp = OeeInputs(planned_s=a.run_s + a.down_s, down_s=a.down_s,
                        ideal_cycle_s=m.ideal_cycle_s or 1.0, good=a.good, scrap=a.scrap)
        inputs[m.id] = inp
        kpis.append(Kpi("makine", m.id, compute_oee([inp]), a.good, e))

    production_lines = sorted({m.line_id for m in machines if m.is_production})
    plant_output = 0
    plant_energy = 0.0
    for line in production_lines:
        members = [m for m in machines if m.line_id == line and m.is_production]
        # Seri hat: hattın çıktısı son makinenin iyi adedidir (parça her makinede tekrar sayılmaz).
        last = max(members, key=lambda m: m.line_order or 0)
        output = inputs[last.id].good
        line_energy = sum(energy.get(m.id, 0.0) for m in members)
        kpis.append(Kpi("hat", line, compute_oee(inputs[m.id] for m in members), output, line_energy))
        plant_output += output
        plant_energy += line_energy

    kpis.append(Kpi("tesis", "tesis", compute_oee(inputs.values()), plant_output, plant_energy))
    aux_energy = sum(energy.get(m.id, 0.0) for m in machines if not m.is_production)
    # Yardımcı sistem enerjisi makinelere dağıtılmaz, ayrı kalem olarak raporlanır (Rapor 3.6.1).
    kpis.append(Kpi("yardimci", "yardimci", None, None, aux_energy))
    return kpis
