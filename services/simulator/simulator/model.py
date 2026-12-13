"""Sanal sensör modeli (Rapor Bölüm 3.5.1).

Her makine kendi durum makinesini çalıştırır:
    calisiyor <-> beklemede (malzeme bekleme), calisiyor -> ariza -> calisiyor,
    bakim (planlı, senaryo ile), kapali (vardiya dışı).

Güç (Denklem 3.1):   P = P_boşta + (P_nom - P_boşta) · y + ε
Akım (Denklem 3.2):  I = 1000 · P / (√3 · V · cos φ)
Enerji (Denk. 3.3):  E_{k+1} = E_k + P_k · Δt / 3600

Rapordan bilinçli sapmalar (README'de gerekçeleriyle):
  * Aşırı yükte y = 1,30 alınır: P_boşta = 0,3·P_nom iken y = 1,15 yalnızca P = 1,105·P_nom
    verir ve AR-01 (%115) tetiklenmez. y = 1,30 -> P ≈ 1,21·P_nom.
  * Vardiya dışında makineler 'kapali' durumundadır (P = 0); aksi hâlde AR-04 her gece tetiklenirdi.
  * Beklemede cos φ daha düşüktür (asenkron motor boşta); AR-03 yalnızca çalışırken değerlendirilir.
  * Arızalar üstel dağılımla (ortalama MTBF), onarım süresi düzgün dağılımla (MTTR aralığı) üretilir.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from fabrika_common.catalog import MachineSpec

SQRT3 = math.sqrt(3)
NOMINAL_V = 400.0
OVERLOAD_Y = 1.30


@dataclass
class SimParams:
    mtbf_s: float = 180 * 60
    mttr_min_s: float = 4 * 60
    mttr_max_s: float = 15 * 60
    wait_interval_s: float = 45 * 60
    wait_min_s: float = 60
    wait_max_s: float = 6 * 60
    scrap_rate: float = 0.02


@dataclass
class Overrides:
    """Senaryo motorunun etkileri (bitiş zamanları, monoton saniye cinsinden)."""
    overload_until: float = 0.0
    low_pf_until: float = 0.0
    forced_wait_until: float = 0.0
    forced_fault_until: float = 0.0
    maintenance_until: float = 0.0
    silent_until: float = 0.0
    corrupt_next: bool = False

    def clear(self) -> None:
        self.__init__()  # type: ignore[misc]


@dataclass
class EnergyReading:
    voltage: float
    current: float
    power_kw: float
    reactive_kvar: float
    power_factor: float | None
    energy_kwh: float


@dataclass
class MachineSim:
    spec: MachineSpec
    params: SimParams = field(default_factory=SimParams)
    rng: random.Random = field(default_factory=random.Random)

    state: str = "kapali"
    state_until: float = 0.0
    load: float = 0.8            # y(t) çalışırken 0,5–1,0 arasında yavaş rastgele yürüyüş
    pf_running: float = 0.92
    energy_kwh: float = 0.0
    good: int = 0
    scrap: int = 0
    cycle_elapsed: float = 0.0
    cycle_target: float = 0.0
    last_cycle_s: float | None = None
    power_kw: float = 0.0
    overrides: Overrides = field(default_factory=Overrides)
    # yardımcı sistem (kompresör) yükleme/boşaltma çevrimi
    _aux_loaded: bool = True
    _aux_until: float = 0.0

    def __post_init__(self) -> None:
        self.load = self.rng.uniform(0.65, 0.9)
        self.pf_running = self.rng.uniform(0.89, 0.94)
        if self.spec.is_production:
            self.cycle_target = self._new_cycle_target()

    # ------------------------------------------------------------------ durum
    def reset_counters(self) -> None:
        """Vardiya başında iyi/fire sayaçları sıfırlanır (Rapor 3.4.3)."""
        self.good = 0
        self.scrap = 0

    def _new_cycle_target(self) -> float:
        ideal = self.spec.ideal_cycle_s or 1.0
        # Gerçek çevrim ideal sürenin biraz üzerindedir (küçük kayıplar).
        return ideal * max(0.98, self.rng.gauss(1.04, 0.03))

    def _set_state(self, state: str, until: float = 0.0) -> None:
        self.state = state
        self.state_until = until

    def clear_scenarios(self, now: float) -> None:
        """'normal' senaryosu: süren senaryoları hemen bitirir.

        Zorla başlatılan arıza ve bekleme, durumun bitiş zamanını da belirler; yalnızca
        senaryo alanları silinirse makine o zamana kadar arızada ya da beklemede kalır.
        Kendiliğinden (rastgele) oluşan arıza ve beklemeye dokunulmaz.
        """
        o = self.overrides
        forced = {"ariza": o.forced_fault_until, "beklemede": o.forced_wait_until}
        if self.state in forced and forced[self.state] > now and self.state_until == forced[self.state]:
            self.state_until = now
        o.clear()

    def update_state(self, now: float, dt: float, in_shift: bool) -> None:
        o = self.overrides
        if not self.spec.is_production:
            self._set_state("calisiyor")
            return
        if now < o.maintenance_until:
            self._set_state("bakim", o.maintenance_until)
            return
        if now < o.forced_fault_until:
            self._set_state("ariza", o.forced_fault_until)
            return
        if not in_shift:
            self._set_state("kapali")
            return
        if now < o.forced_wait_until:
            self._set_state("beklemede", o.forced_wait_until)
            return

        p = self.params
        if self.state in ("kapali", "bakim"):
            self._set_state("calisiyor")
        elif self.state in ("ariza", "beklemede"):
            if now >= self.state_until:
                self._set_state("calisiyor")
        elif self.state == "calisiyor":
            if self.rng.random() < dt / p.mtbf_s:
                self._set_state("ariza", now + self.rng.uniform(p.mttr_min_s, p.mttr_max_s))
            elif self.rng.random() < dt / p.wait_interval_s:
                self._set_state("beklemede", now + self.rng.uniform(p.wait_min_s, p.wait_max_s))

    # ---------------------------------------------------------------- üretim
    def update_production(self, dt: float) -> None:
        if not self.spec.is_production or self.state != "calisiyor":
            return
        self.cycle_elapsed += dt
        while self.cycle_elapsed >= self.cycle_target:
            self.cycle_elapsed -= self.cycle_target
            self.last_cycle_s = round(self.cycle_target, 2)
            if self.rng.random() < self.params.scrap_rate:
                self.scrap += 1
            else:
                self.good += 1
            self.cycle_target = self._new_cycle_target()

    # ------------------------------------------------------------------ enerji
    def load_factor(self, now: float, hour_local: float) -> float:
        """y(t): duruma ve senaryoya bağlı yük oranı."""
        spec = self.spec
        if spec.code.startswith("KMP"):
            # Kompresör: yüklü (y=1) / boşta (y=0) çevrimi; vardiya saatlerinde daha sık yüklü
            if now >= self._aux_until:
                busy = 8 <= hour_local < 24
                self._aux_loaded = self.rng.random() < (0.65 if busy else 0.25)
                self._aux_until = now + self.rng.uniform(20, 90)
            return 1.0 if self._aux_loaded else 0.0
        if spec.code.startswith("HVC"):
            # İklimlendirme: gün ortasında daha yüklü
            base = 0.45 + 0.35 * math.sin(math.pi * min(max((hour_local - 6) / 14, 0), 1))
            return min(1.0, max(0.1, base + self.rng.gauss(0, 0.03)))
        if self.state != "calisiyor":
            return 0.0
        self.load = min(1.0, max(0.5, self.load + self.rng.gauss(0, 0.02)))
        if now < self.overrides.overload_until:
            return OVERLOAD_Y
        return self.load

    def power_factor(self, now: float) -> float | None:
        if self.power_kw <= 0:
            return None
        if now < self.overrides.low_pf_until:
            return self.rng.uniform(0.78, 0.82)
        if self.state == "beklemede":
            return self.rng.uniform(0.72, 0.80)
        self.pf_running = min(0.95, max(0.88, self.pf_running + self.rng.gauss(0, 0.003)))
        return self.pf_running

    def update_energy(self, now: float, dt: float, hour_local: float) -> EnergyReading:
        spec = self.spec
        if self.state in ("ariza", "bakim", "kapali"):
            self.power_kw = 0.0
        else:
            y = self.load_factor(now, hour_local)
            p_idle = spec.idle_ratio * spec.nominal_kw
            noise = self.rng.gauss(0, 0.01 * spec.nominal_kw)
            self.power_kw = max(0.0, p_idle + (spec.nominal_kw - p_idle) * y + noise)
        pf = self.power_factor(now)
        voltage = NOMINAL_V + self.rng.gauss(0, 2.0)
        if pf:
            current = 1000 * self.power_kw / (SQRT3 * voltage * pf)
            reactive = self.power_kw * math.tan(math.acos(pf))
        else:
            current = reactive = 0.0
        self.energy_kwh += self.power_kw * dt / 3600
        return EnergyReading(
            voltage=round(voltage, 1),
            current=round(current, 2),
            power_kw=round(self.power_kw, 3),
            reactive_kvar=round(reactive, 3),
            power_factor=round(pf, 3) if pf else None,
            energy_kwh=round(self.energy_kwh, 4),
        )

    def step(self, now: float, dt: float, in_shift: bool, hour_local: float) -> EnergyReading:
        self.update_state(now, dt, in_shift)
        self.update_production(dt)
        return self.update_energy(now, dt, hour_local)
