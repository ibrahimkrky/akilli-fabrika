"""Fabrika varlık kataloğu.

Kataloğun tek doğru kaynağı veritabanıdır (machines, lines, ambient_stations tabloları);
kullanıcılar Yönetim sayfasından makine ekler, düzenler ve pasifleştirir.

  * Veri alma servisi ve analiz servisi kataloğu doğrudan veritabanından okur.
  * Simülatör bir uç cihaz gibi davranır ve veritabanına erişmez: API, katalog her değiştiğinde
    'kontrol/katalog' konusuna kalıcı (retained) bir MQTT mesajı yayınlar, simülatör onu dinler.

Aşağıdaki STATIC_* değerleri yalnızca ilk kurulumun tohum verisi (db/init/02_seed.sql ile aynı,
tests/test_shifts_catalog.py denetler), birim testleri ve API'ye ulaşılamadığı ilk açılış içindir.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class MachineSpec:
    code: str              # 'PRS-01'
    name: str
    line: str              # 'hat1' | 'hat2' | 'yardimci' | yeni hatlar
    nominal_kw: float
    ideal_cycle_s: float | None   # yardımcı sistemlerde None
    line_order: int | None = None
    idle_ratio: float = 0.30      # P_boşta / P_nom

    @property
    def is_production(self) -> bool:
        return self.ideal_cycle_s is not None

    @property
    def topic_code(self) -> str:
        """Konu adındaki makine kodu: 'PRS-01' -> 'prs01'."""
        return machine_topic_code(self.code)


def machine_topic_code(code: str) -> str:
    return code.replace("-", "").lower()


@dataclass
class Catalog:
    machines: dict[str, MachineSpec] = field(default_factory=dict)   # kod -> makine (yalnızca etkin)
    stations: dict[str, str] = field(default_factory=dict)            # istasyon -> hat (yalnızca etkin)

    def __post_init__(self) -> None:
        self.by_topic = {m.topic_code: m for m in self.machines.values()}

    @classmethod
    def from_rows(cls, machine_rows: list[dict], station_rows: list[dict]) -> "Catalog":
        machines = {
            r["id"]: MachineSpec(
                code=r["id"], name=r["name"], line=r["line_id"], nominal_kw=float(r["nominal_kw"]),
                ideal_cycle_s=float(r["ideal_cycle_s"]) if r.get("ideal_cycle_s") is not None else None,
                line_order=r.get("line_order"), idle_ratio=float(r.get("idle_ratio", 0.30)),
            )
            for r in machine_rows
        }
        return cls(machines, {r["id"]: r["line_id"] for r in station_rows})

    def to_dict(self) -> dict:
        return {"makineler": [asdict(m) for m in self.machines.values()], "istasyonlar": self.stations}

    @classmethod
    def from_dict(cls, data: dict) -> "Catalog":
        machines = {m["code"]: MachineSpec(**m) for m in data["makineler"]}
        return cls(machines, dict(data["istasyonlar"]))


# Veritabanından kataloğu okuyan sorgular (psycopg, dict satırlar)
CATALOG_MACHINES_SQL = """
SELECT m.id, m.name, m.line_id, m.line_order, m.nominal_kw, m.idle_ratio, m.ideal_cycle_s
FROM machines m JOIN lines l ON l.id = m.line_id
WHERE m.is_active AND l.is_active
ORDER BY m.line_id, m.line_order NULLS LAST, m.id
"""
CATALOG_STATIONS_SQL = """
SELECT s.id, s.line_id FROM ambient_stations s JOIN lines l ON l.id = s.line_id
WHERE s.is_active AND l.is_active ORDER BY s.id
"""

# --------------------------------------------------------------------------- tohum verisi
STATIC_MACHINES: tuple[MachineSpec, ...] = (
    MachineSpec("CNC-01", "CNC torna", "hat1", 15, 45, 1),
    MachineSpec("CNC-02", "CNC freze", "hat1", 22, 60, 2),
    MachineSpec("PRS-01", "Hidrolik pres", "hat1", 30, 12, 3),
    MachineSpec("TSL-01", "Taşlama makinesi", "hat1", 11, 30, 4),
    MachineSpec("ENJ-01", "Plastik enjeksiyon makinesi", "hat2", 45, 25, 1),
    MachineSpec("ROB-01", "Montaj robotu", "hat2", 7.5, 15, 2),
    MachineSpec("CNV-01", "Konveyör", "hat2", 3, 8, 3),
    MachineSpec("PKT-01", "Paketleme makinesi", "hat2", 5.5, 6, 4),
    MachineSpec("KMP-01", "Hava kompresörü", "yardimci", 37, None),
    MachineSpec("HVC-01", "İklimlendirme", "yardimci", 25, None),
)
STATIC_STATIONS: dict[str, str] = {"ist01": "hat1", "ist02": "hat1", "ist03": "hat2", "ist04": "hat2"}


def static_catalog() -> Catalog:
    return Catalog({m.code: m for m in STATIC_MACHINES}, dict(STATIC_STATIONS))


# Geriye dönük uyumluluk (testler ve eski içe aktarmalar)
MACHINES = STATIC_MACHINES
AMBIENT_STATIONS = STATIC_STATIONS
MACHINE_BY_CODE: dict[str, MachineSpec] = {m.code: m for m in STATIC_MACHINES}
