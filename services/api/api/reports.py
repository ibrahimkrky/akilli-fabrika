"""Rapor uçları (FR-11): geçmiş veri, tarih aralığı ve çözünürlük seçilerek sorgulanır; CSV veya PDF indirilir.

Rapor türleri:
* enerji  — Enerji ve maliyet (makine, hat, tarife dilimi; Denklem 3.8)
* olcum   — Güç ölçümleri (ortalama/tepe güç, enerji, veri oranı)
* oee     — Üretim ve OEE (vardiya veya gün bazında; Denklem 3.4–3.7, birim ürün başına enerji)
* alarm   — Alarm kaydı (açılış, kapanış, onay, süre)

Hesaplar ekrandaki göstergelerle aynı SQL'i ve aynı Python fonksiyonlarını kullanır (queries.py, kpi.py),
böylece rapor ile ekran aynı sayıyı verir. Raporlar okuma işlemidir; değişiklik kaydına yazılmaz, servis
günlüğüne yazılır.
"""
from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from fabrika_common.kpi import MachineRow, ProdAgg, build_kpis
from fabrika_common.queries import COST_BUCKETED, ENERGY_BETWEEN, ENERGY_BUCKETED, PRODUCTION_AGG
from fabrika_common.shifts import factory_tz, windows_between

from .alarms import ALARM_SELECT
from .auth import current_user, require
from .db import fetch
from .shiftcal import get_calendar
from .report_render import Chart, Column, Report, Table, duration_text, to_csv, to_json, to_pdf, tr_number
from .tariff import totals

log = logging.getLogger("api.reports")
router = APIRouter(prefix="/api/v1/reports", tags=["raporlar"], dependencies=[Depends(current_user)])
TZ = factory_tz()
GAP_S = 15                      # analiz servisiyle aynı: 15 sn'den uzun boşluk 'veri yok'
CHART_MAX_BARS = 200

# tür → çözünürlük → (zaman kovası, en uzun aralık gün)
RESOLUTIONS: dict[str, dict[str, tuple[str | None, int]]] = {
    "enerji": {"15dk": ("15 minutes", 31), "saat": ("1 hour", 93), "gun": ("1 day", 93)},
    "olcum": {"1dk": ("1 minute", 2), "15dk": ("15 minutes", 31), "saat": ("1 hour", 93), "gun": ("1 day", 93)},
    "oee": {"vardiya": (None, 31), "gun": (None, 31)},
    "alarm": {"kayit": (None, 93)},
}
DEFAULT_RES = {"enerji": "saat", "olcum": "15dk", "oee": "vardiya", "alarm": "kayit"}
RES_LABEL = {"1dk": "1 dakika", "15dk": "15 dakika", "saat": "1 saat", "gun": "1 gün", "vardiya": "Vardiya",
             "kayit": "Kayıt bazında"}
TITLES = {"enerji": "Enerji ve maliyet raporu", "olcum": "Güç ölçümleri raporu", "oee": "Üretim ve OEE raporu",
          "alarm": "Alarm raporu"}
DESCRIPTIONS = {
    "enerji": "Makine, hat ve tarife dilimi bazında tüketilen enerji (kWh) ve maliyeti (TL)",
    "olcum": "Makine bazında ortalama ve tepe güç, enerji ve veri oranı",
    "oee": "Vardiya veya gün bazında kullanılabilirlik, performans, kalite, OEE ve birim ürün başına enerji",
    "alarm": "Aralıkta açılan alarmlar: süre, onay ve kapanış bilgisi",
}
FILE_SLUG = {"enerji": "enerji-maliyet", "olcum": "guc-olcumleri", "oee": "uretim-oee", "alarm": "alarmlar"}
SCOPE_LABEL = {"tesis": "Tesis", "hat": "Hat", "makine": "Makine", "yardimci": "Yardımcı sistemler"}
SEVERITY_LABEL = {"kritik": "Kritik", "uyari": "Uyarı", "bilgi": "Bilgi"}
STATE_LABEL = {"acik": "Açık", "onaylandi": "Onaylandı", "kapandi": "Kapandı"}

MACHINES_SQL = """
SELECT m.id, m.name, m.line_id, l.name AS line_name, m.line_order, m.ideal_cycle_s, m.is_production,
       m.is_active AND l.is_active AS is_active
FROM machines m JOIN lines l ON l.id = m.line_id
ORDER BY m.line_id, m.line_order NULLS LAST, m.id
"""
POWER_BUCKETED = """
SELECT time_bucket(%(bucket)s::interval, bucket, %(tz)s) AS bucket, machine_id,
       avg(avg_power) AS avg_kw, max(max_power) AS max_kw, sum(samples)::float8 AS samples
FROM telemetry_1m
WHERE bucket >= %(start)s AND bucket < %(end)s
GROUP BY 1, 2
ORDER BY 1, 2
"""


@dataclass(frozen=True)
class Params:
    kind: str
    start: datetime
    end: datetime
    resolution: str
    machine: str | None
    user: dict


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def share(part: float, whole: float) -> float | None:
    return part / whole if whole else None


def bucket_label(t: datetime, resolution: str, multi_day: bool) -> str:
    t = t.astimezone(TZ)
    if resolution == "gun":
        return f"{t:%d.%m}"
    return f"{t:%d.%m %H:%M}" if multi_day else f"{t:%H:%M}"


def time_col(resolution: str) -> Column:
    return Column("bucket", "Gün" if resolution == "gun" else "Zaman", "tarih" if resolution == "gun" else "zaman")


def kpi_num(value: float | None, digits: int, unit: str) -> str:
    return "–" if value is None else f"{tr_number(value, digits)} {unit}".strip()


def kpi_pct(value: float | None) -> str:
    return "–" if value is None else f"%{tr_number(value * 100, 1)}"


async def machine_info() -> dict[str, dict]:
    return {m["id"]: m for m in await fetch(MACHINES_SQL)}


def base_report(p: Params) -> Report:
    return Report(kind=p.kind, title=TITLES[p.kind], start=p.start, end=p.end,
                  resolution=RES_LABEL[p.resolution] if p.kind != "alarm" else None, tz=TZ,
                  created_by=p.user["full_name"], created_at=utcnow(),
                  filters=[("Makine", p.machine)] if p.machine else [])


# ------------------------------------------------------------------------------ enerji ve maliyet
async def build_energy(p: Params) -> Report:
    bucket = RESOLUTIONS["enerji"][p.resolution][0]
    rows = await fetch(COST_BUCKETED, {"start": p.start, "end": p.end, "bucket": bucket, "tz": str(TZ)})
    info = await machine_info()
    periods = await fetch("SELECT id, name, start_local, end_local FROM tariff_periods ORDER BY start_local")
    pinfo = {x["id"]: x for x in periods}
    if p.machine:
        rows = [r for r in rows if r["machine_id"] == p.machine]

    detail = []
    by: dict[str, dict] = {"period": defaultdict(list), "machine": defaultdict(list), "line": defaultdict(list),
                           "time": defaultdict(list)}
    for r in rows:
        m = info.get(r["machine_id"], {})
        detail.append({"bucket": r["bucket"], "machine_id": r["machine_id"], "name": m.get("name"),
                       "line_name": m.get("line_name"), "period": pinfo.get(r["period"], {}).get("name", r["period"]),
                       "energy_kwh": r["energy_kwh"], "cost": r["cost"], "unpriced_kwh": r["unpriced_kwh"] or None})
        by["period"][r["period"]].append(r)
        by["machine"][r["machine_id"]].append(r)
        by["line"][m.get("line_id", "?")].append(r)
        by["time"][r["bucket"]].append(r)
    total = totals(rows)
    energy = total["energy_kwh"]

    rep = base_report(p)
    rep.kpis = [("Toplam enerji", kpi_num(energy, 1, "kWh")),
                ("Toplam maliyet", kpi_num(total["cost"], 2, "TL")),
                ("Ortalama birim fiyat", kpi_num(total["avg_price"], 3, "TL/kWh"))]
    if total["unpriced_kwh"] > 0.005:
        rep.kpis.append(("Fiyatlanmamış enerji", kpi_num(total["unpriced_kwh"], 1, "kWh")))
        rep.notes.append(f"{tr_number(total['unpriced_kwh'], 1)} kWh enerji, birim fiyatı tanımlanmamış bir döneme "
                         "düştüğü için maliyete dahil edilmedi.")
    rep.notes.append("Maliyet = Σ (dilimdeki enerji × o anda geçerli birim fiyat) — Rapor Denklem 3.8. Dakikalık enerji "
                     "yerel saate göre dilime atanır. Yardımcı sistemlerin enerjisi ayrı kalem olarak gösterilir.")

    period_rows = []
    for pid, x in sorted(pinfo.items(), key=lambda kv: kv[1]["start_local"]):
        t = totals(by["period"].get(pid, []))
        period_rows.append({"name": x["name"], "hours": f"{x['start_local']:%H:%M}–{x['end_local']:%H:%M}",
                            "energy_kwh": t["energy_kwh"], "cost": t["cost"], "avg_price": t["avg_price"],
                            "share": share(t["energy_kwh"], energy)})
    line_names = {m["line_id"]: m["line_name"] for m in info.values()}
    line_rows = [{"name": line_names.get(lid, lid), "energy_kwh": t["energy_kwh"], "cost": t["cost"],
                  "share": share(t["energy_kwh"], energy)}
                 for lid, t in ((lid, totals(v)) for lid, v in by["line"].items())]
    machine_rows = []
    for mid, v in by["machine"].items():
        t = totals(v)
        m = info.get(mid, {})
        machine_rows.append({"machine_id": mid, "name": m.get("name"), "line_name": m.get("line_name"),
                             "energy_kwh": t["energy_kwh"], "cost": t["cost"], "share": share(t["energy_kwh"], energy)})
    time_rows = [{"bucket": b, **{k: totals(v)[k] for k in ("energy_kwh", "cost", "avg_price")}}
                 for b, v in sorted(by["time"].items())]

    e_col, c_col, s_col = Column("energy_kwh", "Enerji (kWh)", "sayi", 2), Column("cost", "Maliyet", "tl"), \
        Column("share", "Pay", "yuzde")
    rep.summary = [
        Table("Tarife dilimine göre", [Column("name", "Dilim"), Column("hours", "Saatler"), e_col, c_col,
                                       Column("avg_price", "Ort. birim fiyat (TL/kWh)", "sayi", 3), s_col], period_rows),
        Table("Hatlara göre", [Column("name", "Hat"), e_col, c_col, s_col],
              sorted(line_rows, key=lambda r: -r["energy_kwh"])),
        Table("Makinelere göre", [Column("machine_id", "Makine"), Column("name", "Ad"), Column("line_name", "Hat"),
                                  e_col, c_col, s_col], sorted(machine_rows, key=lambda r: -r["energy_kwh"])),
        Table(f"Zamana göre ({RES_LABEL[p.resolution]})",
              [time_col(p.resolution), e_col, c_col,
               Column("avg_price", "Ort. birim fiyat (TL/kWh)", "sayi", 3)], time_rows),
    ]
    rep.detail = Table("Ayrıntı (zaman × makine × dilim)", [
        time_col(p.resolution), Column("machine_id", "Makine"), Column("name", "Makine adı"),
        Column("line_name", "Hat"), Column("period", "Tarife dilimi"), Column("energy_kwh", "Enerji (kWh)", "sayi", 3),
        Column("cost", "Maliyet", "tl"), Column("unpriced_kwh", "Fiyatlanmamış enerji (kWh)", "sayi", 3)], detail)
    multi = p.end - p.start > timedelta(days=1)
    if 0 < len(time_rows) <= CHART_MAX_BARS:
        rep.chart = Chart(f"Enerji tüketimi ({RES_LABEL[p.resolution]})",
                          [bucket_label(r["bucket"], p.resolution, multi) for r in time_rows],
                          [r["energy_kwh"] for r in time_rows], "kWh")
    return rep


# ------------------------------------------------------------------------------ güç ölçümleri
async def build_power(p: Params) -> Report:
    bucket = RESOLUTIONS["olcum"][p.resolution][0]
    params = {"start": p.start, "end": p.end, "bucket": bucket, "tz": str(TZ)}
    power, energy, info = await asyncio.gather(fetch(POWER_BUCKETED, params), fetch(ENERGY_BUCKETED, params),
                                               machine_info())
    ekey = {(r["bucket"], r["machine_id"]): r["energy_kwh"] for r in energy}
    step = {"1dk": timedelta(minutes=1), "15dk": timedelta(minutes=15), "saat": timedelta(hours=1),
            "gun": timedelta(days=1)}[p.resolution]
    now = utcnow()

    def expected(b: datetime) -> float:
        """Kovada beklenen ölçüm sayısı (1 sn'de bir): aralık sınırı ve 'şimdi' ile kırpılır."""
        return max((min(b + step, p.end, now) - max(b, p.start)).total_seconds(), 0.0)

    detail = []
    for r in power:
        if p.machine and r["machine_id"] != p.machine:
            continue
        m = info.get(r["machine_id"], {})
        exp = expected(r["bucket"])
        detail.append({"bucket": r["bucket"], "machine_id": r["machine_id"], "name": m.get("name"),
                       "line_name": m.get("line_name"), "avg_kw": r["avg_kw"], "max_kw": r["max_kw"],
                       "energy_kwh": ekey.get((r["bucket"], r["machine_id"]), 0.0), "samples": r["samples"],
                       "expected": exp, "coverage": min(r["samples"] / exp, 1.0) if exp else None})

    per_machine: dict[str, list[dict]] = defaultdict(list)
    per_time: dict[datetime, list[dict]] = defaultdict(list)
    for d in detail:
        per_machine[d["machine_id"]].append(d)
        per_time[d["bucket"]].append(d)

    def coverage(items: list[dict]) -> float | None:
        exp = sum(i["expected"] for i in items)
        return min(sum(i["samples"] for i in items) / exp, 1.0) if exp else None

    machine_rows = []
    for mid, items in per_machine.items():
        m = info.get(mid, {})
        w = sum(i["samples"] for i in items)
        machine_rows.append({"machine_id": mid, "name": m.get("name"), "line_name": m.get("line_name"),
                             # ortalama, ölçüm sayısıyla ağırlıklı (eksik kovalar ortalamayı bozmaz)
                             "avg_kw": sum(i["avg_kw"] * i["samples"] for i in items) / w if w else None,
                             "max_kw": max(i["max_kw"] for i in items),
                             "energy_kwh": sum(i["energy_kwh"] for i in items), "coverage": coverage(items)})
    time_rows = [{"bucket": b, "avg_kw": sum(i["avg_kw"] for i in items),
                  "energy_kwh": sum(i["energy_kwh"] for i in items), "coverage": coverage(items)}
                 for b, items in sorted(per_time.items())]
    total_energy = sum(d["energy_kwh"] for d in detail)
    rep = base_report(p)
    rep.kpis = [("Toplam enerji", kpi_num(total_energy, 1, "kWh")),
                ("Ortalama güç", kpi_num(sum(r["avg_kw"] for r in time_rows) / len(time_rows) if time_rows else None,
                                         1, "kW")),
                (f"En yüksek {RES_LABEL[p.resolution].lower()} ortalaması",
                 kpi_num(max((r["avg_kw"] for r in time_rows), default=None), 1, "kW")),
                ("Veri oranı", kpi_pct(coverage(detail)))]
    rep.notes.append("Güç değerleri dakikalık özetlerden (telemetry_1m) hesaplanır. Veri oranı: saniyede bir gelmesi "
                     "beklenen ölçümlerin veritabanına ulaşan kısmıdır (NFR-03). Tesis ortalaması, makine "
                     "ortalamalarının toplamıdır.")
    kw = Column("avg_kw", "Ort. güç (kW)", "sayi", 2)
    rep.summary = [
        Table("Makinelere göre", [Column("machine_id", "Makine"), Column("name", "Ad"), Column("line_name", "Hat"), kw,
                                  Column("max_kw", "Tepe güç (kW)", "sayi", 2),
                                  Column("energy_kwh", "Enerji (kWh)", "sayi", 2),
                                  Column("coverage", "Veri oranı", "yuzde")],
              sorted(machine_rows, key=lambda r: -r["energy_kwh"])),
        Table(f"Tesis toplamı ({RES_LABEL[p.resolution]})",
              [time_col(p.resolution), Column("avg_kw", "Toplam ort. güç (kW)", "sayi", 2),
               Column("energy_kwh", "Enerji (kWh)", "sayi", 2), Column("coverage", "Veri oranı", "yuzde")], time_rows),
    ]
    rep.detail = Table("Ayrıntı (zaman × makine)", [
        time_col(p.resolution), Column("machine_id", "Makine"), Column("name", "Makine adı"),
        Column("line_name", "Hat"), kw, Column("max_kw", "Tepe güç (kW)", "sayi", 2),
        Column("energy_kwh", "Enerji (kWh)", "sayi", 3), Column("coverage", "Veri oranı", "yuzde")], detail)
    multi = p.end - p.start > timedelta(days=1)
    if 0 < len(time_rows) <= CHART_MAX_BARS:
        rep.chart = Chart(f"Tesis ortalama gücü ({RES_LABEL[p.resolution]})",
                          [bucket_label(r["bucket"], p.resolution, multi) for r in time_rows],
                          [r["avg_kw"] for r in time_rows], "kW")
    return rep


# ------------------------------------------------------------------------------ üretim ve OEE
OEE_COLS = [
    Column("planned_s", "Planlı süre", "sure"), Column("run_s", "Çalışma", "sure"), Column("down_s", "Duruş", "sure"),
    Column("good", "İyi", "sayi", 0), Column("scrap", "Fire", "sayi", 0),
    Column("availability", "Kullanılabilirlik", "yuzde"), Column("performance", "Performans", "yuzde"),
    Column("quality", "Kalite", "yuzde"), Column("oee", "OEE", "yuzde"),
    Column("energy_kwh", "Enerji (kWh)", "sayi", 2), Column("output_parts", "Çıktı (adet)", "sayi", 0),
    Column("kwh_per_unit", "kWh/adet", "sayi", 3),
]


def kpi_row(k, info: dict[str, dict]) -> dict:
    o = k.oee
    if k.scope == "makine":
        name = f"{k.ref} {info.get(k.ref, {}).get('name', '')}".strip()
    elif k.scope == "hat":
        name = next((m["line_name"] for m in info.values() if m["line_id"] == k.ref), k.ref)
    else:
        name = SCOPE_LABEL[k.scope]
    return {"scope": SCOPE_LABEL[k.scope], "name": name,
            "planned_s": o.planned_s if o else None, "run_s": o.run_s if o else None,
            "down_s": o.down_s if o else None, "good": o.good if o else None, "scrap": o.scrap if o else None,
            "availability": o.availability if o else None, "performance": o.performance if o else None,
            "quality": o.quality if o else None, "oee": o.oee if o else None, "energy_kwh": k.energy_kwh,
            "output_parts": k.output_parts, "kwh_per_unit": k.kwh_per_unit}


def kpis_for(prod: dict[str, ProdAgg], energy: dict[str, float], info: dict[str, dict]):
    """Pencerede verisi olan etkin makinelerle hat/tesis göstergeleri (analiz servisiyle aynı fonksiyon ve aynı
    makine kümesi: pasif makine hattın 'son makinesi' sayılıp hat çıktısını bozmasın)."""
    present = set(prod) | {k for k, v in energy.items() if v > 0}
    machines = [MachineRow(m["id"], m["line_id"], m["line_order"], m["ideal_cycle_s"], m["is_production"])
                for m in info.values() if m["id"] in present and m["is_active"]]
    return build_kpis(machines, prod, energy)


def add_prod(a: ProdAgg, b: ProdAgg) -> ProdAgg:
    return ProdAgg(a.run_s + b.run_s, a.down_s + b.down_s, a.good + b.good, a.scrap + b.scrap)


async def build_oee(p: Params) -> Report:
    now = utcnow()
    windows = [w for w in windows_between(p.start, p.end, await get_calendar(), TZ) if w.start < now]
    info = await machine_info()

    async def one(s: datetime, e: datetime):
        params = {"start": s, "end": min(e, now), "gap": GAP_S}
        prod, energy = await asyncio.gather(fetch(PRODUCTION_AGG, params), fetch(ENERGY_BETWEEN, params))
        return ({r["machine_id"]: ProdAgg(float(r["run_s"]), float(r["down_s"]), int(r["good"]), int(r["scrap"]))
                 for r in prod}, {r["machine_id"]: float(r["energy_kwh"]) for r in energy})

    results = []
    for i in range(0, len(windows), 4):          # havuzu tüketmemek için en fazla 4 vardiya aynı anda
        results += await asyncio.gather(*(one(w.start, w.end) for w in windows[i:i + 4]))

    # Dönemler: vardiya ya da gün (vardiyanın başladığı yerel gün)
    groups: dict[str, dict] = {}
    for w, (prod, energy) in zip(windows, results):
        s, e = w.start, w.end
        if not prod and not any(energy.values()):
            continue                                # verisi olmayan vardiya (sistem kapalıydı)
        if p.resolution == "vardiya":
            key = w.label(TZ) + (" (sürüyor)" if e > now else "")
        else:
            key = f"{s.astimezone(TZ):%d.%m.%Y}"
        g = groups.setdefault(key, {"start": s, "prod": {}, "energy": defaultdict(float)})
        for mid, a in prod.items():
            g["prod"][mid] = add_prod(g["prod"].get(mid, ProdAgg()), a)
        for mid, v in energy.items():
            g["energy"][mid] += v

    all_prod: dict[str, ProdAgg] = {}
    all_energy: dict[str, float] = defaultdict(float)
    detail, plant_rows = [], []
    for key, g in groups.items():
        for mid, a in g["prod"].items():
            all_prod[mid] = add_prod(all_prod.get(mid, ProdAgg()), a)
        for mid, v in g["energy"].items():
            all_energy[mid] += v
        for k in kpis_for(g["prod"], g["energy"], info):
            row = {"period": key, **kpi_row(k, info)}
            detail.append(row)
            if k.scope in ("tesis", "hat"):
                plant_rows.append(row)

    overall = kpis_for(all_prod, all_energy, info)
    plant = next((k for k in overall if k.scope == "tesis"), None)
    o = plant.oee if plant else None
    aux = next((k for k in overall if k.scope == "yardimci"), None)
    rep = base_report(p)
    rep.kpis = [("OEE", kpi_pct(o.oee if o else None)), ("Kullanılabilirlik", kpi_pct(o.availability if o else None)),
                ("Performans", kpi_pct(o.performance if o else None)), ("Kalite", kpi_pct(o.quality if o else None)),
                ("Tesis çıktısı", kpi_num(plant.output_parts if plant else None, 0, "adet")),
                ("Birim ürün başına enerji", kpi_num(plant.kwh_per_unit if plant else None, 3, "kWh/adet")),
                ("Yardımcı sistem enerjisi", kpi_num(aux.energy_kwh if aux else None, 1, "kWh"))]
    excluded = sorted(mid for mid in set(all_prod) | {k for k, v in all_energy.items() if v > 0}
                      if not info.get(mid, {}).get("is_active"))
    if excluded:
        rep.notes.append(f"Pasif makineler OEE ve çıktı hesabına katılmadı: {', '.join(excluded)} "
                         "(enerjileri Enerji ve maliyet raporunda yer alır).")
    used = sum(1 for _, (pr, en) in zip(windows, results) if pr or any(en.values()))
    rep.notes.append(f"{used} vardiya ({len(windows) - used} vardiyada veri yok). Vardiyalar bütün olarak değerlendirilir (üretim sayaçları vardiya "
                     "başında sıfırlanır); süren vardiya şu ana kadarki değerlerle gösterilir. Aralık OEE'si "
                     "vardiya OEE'lerinin ortalaması değil, toplam süre ve adetlerden hesaplanır (Rapor 3.6.1). "
                     "Hat ve tesis satırlarındaki süreler makine sürelerinin toplamıdır (makine-saat). İdeal çevrim süresi ve hat "
                     "sırası makinelerin güncel tanımlarından alınır.")
    period_col = Column("period", "Vardiya" if p.resolution == "vardiya" else "Gün")
    rep.summary = [
        Table("Tesis ve hatlar", [period_col, Column("name", "Kapsam")] + OEE_COLS, plant_rows),
        Table("Makineler (tüm dönem)", [Column("name", "Makine")] + OEE_COLS,
              [kpi_row(k, info) for k in overall if k.scope == "makine"]),
    ]
    rep.detail = Table("Ayrıntı (dönem × kapsam)", [period_col, Column("scope", "Kapsam türü"),
                                                    Column("name", "Kapsam")] + OEE_COLS, detail)
    tesis = [r for r in plant_rows if r["scope"] == "Tesis"]
    if 0 < len(tesis) <= CHART_MAX_BARS:
        rep.chart = Chart("Tesis OEE (%)", [r["period"].replace(" (sürüyor)", "*") for r in tesis],
                          [(r["oee"] or 0) * 100 for r in tesis], "%")
    return rep


# ------------------------------------------------------------------------------ alarmlar
async def build_alarms(p: Params) -> Report:
    where = "a.opened_at >= %(start)s AND a.opened_at < %(end)s"
    params: dict = {"start": p.start, "end": p.end}
    if p.machine:
        where += " AND a.machine_id = %(machine)s"
        params["machine"] = p.machine
    rows = await fetch(f"{ALARM_SELECT} WHERE {where} ORDER BY a.opened_at LIMIT 20000", params)
    for r in rows:
        r["severity_label"] = SEVERITY_LABEL.get(r["severity"], r["severity"])
        r["state_label"] = STATE_LABEL.get(r["state"], r["state"])
        r["ack_s"] = (r["acked_at"] - r["opened_at"]).total_seconds() if r["acked_at"] else None
        r["email"] = "Gönderildi" if r["notified_at"] else ("Hata" if r["notify_error"] else None)

    by_rule: dict[str, list] = defaultdict(list)
    by_machine: dict[str, list] = defaultdict(list)
    for r in rows:
        by_rule[r["rule_id"]].append(r)
        by_machine[r["machine_id"]].append(r)

    def stats(items: list[dict]) -> dict:
        acks = [i["ack_s"] for i in items if i["ack_s"] is not None]
        return {"count": len(items), "critical": sum(i["severity"] == "kritik" for i in items),
                "total_s": sum(i["duration_s"] for i in items),
                "avg_s": sum(i["duration_s"] for i in items) / len(items) if items else None,
                "avg_ack_s": sum(acks) / len(acks) if acks else None,
                "unacked": sum(i["acked_at"] is None for i in items)}

    total = stats(rows)
    rep = base_report(p)
    rep.kpis = [("Toplam alarm", str(total["count"])), ("Kritik", str(total["critical"])),
                ("Hâlâ açık", str(sum(r["closed_at"] is None for r in rows))),
                ("Onaylanmamış", str(total["unacked"])),
                ("Ortalama onay süresi", "–" if total["avg_ack_s"] is None else duration_text(total["avg_ack_s"]))]
    if len(rows) == 20000:
        rep.notes.append("Aralıkta 20.000'den fazla alarm var; ilk 20.000 kayıt raporlandı. Aralığı daraltın.")
    rep.notes.append("Süre: açılıştan kapanışa (açık alarmlarda şu ana) kadar geçen süre. Onay süresi: açılıştan "
                     "onaya kadar geçen süre.")
    cnt = [Column("count", "Adet", "sayi", 0), Column("critical", "Kritik", "sayi", 0),
           Column("total_s", "Toplam süre", "sure"), Column("avg_s", "Ort. süre", "sure"),
           Column("avg_ack_s", "Ort. onay süresi", "sure"), Column("unacked", "Onaylanmamış", "sayi", 0)]
    rule_rows = [{"rule_id": rid, "rule_name": items[0]["rule_name"], **stats(items)}
                 for rid, items in sorted(by_rule.items())]
    machine_rows = [{"machine_id": mid, "name": items[0]["machine_name"], "line_name": items[0]["line_name"],
                     **stats(items)} for mid, items in sorted(by_machine.items(), key=lambda kv: -len(kv[1]))]
    rep.summary = [
        Table("Kurallara göre", [Column("rule_id", "Kural"), Column("rule_name", "Ad")] + cnt, rule_rows),
        Table("Makinelere göre", [Column("machine_id", "Makine"), Column("name", "Ad"),
                                  Column("line_name", "Hat")] + cnt, machine_rows),
    ]
    rep.detail = Table("Alarm listesi", [
        Column("opened_at", "Açılış", "zaman"), Column("closed_at", "Kapanış", "zaman"),
        Column("duration_s", "Süre", "sure"), Column("rule_id", "Kural"), Column("severity_label", "Önem"),
        Column("machine_id", "Makine"), Column("line_name", "Hat"), Column("message", "Mesaj"),
        Column("state_label", "Durum"), Column("acked_by_name", "Onaylayan"), Column("acked_at", "Onay", "zaman"),
        Column("close_reason", "Kapanış nedeni"), Column("email", "E-posta")], rows)
    rep.detail_in_pdf = True
    return rep


BUILDERS = {"enerji": build_energy, "olcum": build_power, "oee": build_oee, "alarm": build_alarms}


# ------------------------------------------------------------------------------ uçlar
@router.get("")
async def catalog():
    """Rapor türleri, çözünürlükleri ve en uzun sorgu aralıkları (arayüz formu bu yanıttan kurulur)."""
    return [{"id": k, "title": TITLES[k], "description": DESCRIPTIONS[k], "default_resolution": DEFAULT_RES[k],
             "machine_filter": k in ("enerji", "olcum", "alarm"),
             "resolutions": [{"id": r, "label": RES_LABEL[r], "max_days": d} for r, (_, d) in res.items()]}
            for k, res in RESOLUTIONS.items()]


def validate(kind: str, start: datetime | None, end: datetime | None, resolution: str | None):
    end = end or utcnow()
    start = start or end - timedelta(days=1)
    if start.tzinfo is None or end.tzinfo is None:
        raise HTTPException(422, "Zaman parametreleri saat dilimi içermeli (ör. 2026-11-02T00:00:00+03:00)")
    if start >= end:
        raise HTTPException(422, "Başlangıç bitişten önce olmalı")
    resolution = resolution or DEFAULT_RES[kind]
    if resolution not in RESOLUTIONS[kind]:
        raise HTTPException(422, f"Bu rapor için çözünürlük: {', '.join(RESOLUTIONS[kind])}")
    max_days = RESOLUTIONS[kind][resolution][1]
    if end - start > timedelta(days=max_days, minutes=1):
        raise HTTPException(422, f"{RES_LABEL[resolution]} çözünürlükte en fazla {max_days} günlük aralık "
                                 "seçilebilir; aralığı daraltın veya çözünürlüğü büyütün")
    return start, end, resolution


def filename(rep: Report, ext: str) -> str:
    s = rep.start.astimezone(TZ)
    e = (rep.end - timedelta(seconds=1)).astimezone(TZ)
    dates = f"{s:%Y%m%d}" if s.date() == e.date() else f"{s:%Y%m%d}-{e:%Y%m%d}"
    return f"{FILE_SLUG[rep.kind]}_{dates}.{ext}"


@router.get("/{kind}")
async def get_report(
    kind: Literal["enerji", "olcum", "oee", "alarm"],
    start: Annotated[datetime | None, Query(alias="from")] = None,
    end: Annotated[datetime | None, Query(alias="to")] = None,
    cozunurluk: str | None = None,
    makine: str | None = None,
    bicim: Literal["json", "csv", "pdf"] = "json",
    csv_bicimi: Literal["excel", "standart"] = "excel",
    user=Depends(require("rapor_al")),
):
    """Raporu JSON (ekran önizlemesi), CSV (ayrıntı tablosu) veya PDF (özet, grafik ve tablolar) olarak döndürür.

    CSV 'excel' biçimi Türkçe Excel içindir (';' ayraç, ondalık virgül, UTF-8 BOM); 'standart' biçim programlar
    içindir (',' ayraç, ondalık nokta). Zamanlar fabrika saat dilimindedir.
    """
    start, end, resolution = validate(kind, start, end, cozunurluk)
    machine = makine.upper() if makine else None
    if machine and kind == "oee":
        raise HTTPException(422, "OEE raporu tesis, hat ve makinelerin tümünü içerir; makine filtresi yok")
    p = Params(kind, start, end, resolution, machine, user)
    rep = await BUILDERS[kind](p)
    log.info("Rapor: %s %s %s→%s (%s satır) %s", kind, bicim, start.isoformat(), end.isoformat(),
             len(rep.detail.rows) if rep.detail else 0, user["email"])
    if bicim == "json":
        return to_json(rep)
    if bicim == "csv":
        content, media = to_csv(rep, excel=csv_bicimi == "excel"), "text/csv; charset=utf-8"
    else:
        content, media = await run_in_threadpool(to_pdf, rep), "application/pdf"
    return Response(content, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{filename(rep, bicim)}"',
                             "Cache-Control": "no-store"})
