"""Backend REST API ve WebSocket (Rapor Tablo 3.5).

Okuma uçları ve canlı veri giriş yapmış her role açıktır; yönetim uçları (admin.py) role göre kısıtlıdır.
Alarm uçları alarms.py'de, tarife ve maliyet uçları tariff.py'de, rapor uçları (CSV/PDF) reports.py'de.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, WebSocket

from fabrika_common.anomaly import THRESHOLD as ANOMALY_THRESHOLD
from fabrika_common.config import setup_logging
from fabrika_common.queries import ENERGY_BETWEEN, ENERGY_BUCKETED
from fabrika_common.shifts import factory_tz, local_midnight_utc, shift_at

from . import admin, alarms, auth, reports, scenarios, shiftcal, tariff
from .db import fetch, pool, run_migrations
from .live import hub

log = setup_logging("api")
TZ = factory_tz()


async def on_mqtt_connected() -> None:
    """MQTT bağlantısı (yeniden) kurulunca kalıcı yapılandırma mesajları: makine kataloğu ve vardiya takvimi."""
    await admin.publish_catalog()
    await shiftcal.publish()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await pool.open(wait=True, timeout=120)
    await run_migrations()
    await auth.ensure_first_admin()
    await shiftcal.ensure_calendar()
    hub.on_connected = on_mqtt_connected
    await hub.start()
    yield
    await hub.stop()
    await pool.close()


app = FastAPI(
    title="Akıllı Fabrika İzleme Sistemi API",
    version="0.1.0",
    description="IoT tabanlı enerji ve üretim izleme — Parça 1 (okuma uçları ve canlı veri)",
    lifespan=lifespan,
)
# Okuma uçları: giriş yapmış her rol (FR-12)
router = APIRouter(dependencies=[Depends(auth.current_user)])


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def time_range(start: datetime | None, end: datetime | None, default: timedelta) -> tuple[datetime, datetime]:
    end = end or utcnow()
    start = start or end - default
    if start.tzinfo is None or end.tzinfo is None:
        raise HTTPException(422, "Zaman parametreleri saat dilimi içermeli (ör. 2026-11-02T09:00:00Z)")
    if start >= end:
        raise HTTPException(422, "Başlangıç bitişten önce olmalı")
    if end - start > timedelta(days=93):
        raise HTTPException(422, "En fazla 93 günlük aralık sorgulanabilir")
    return start, end


async def ensure_machine(machine_id: str) -> dict:
    rows = await fetch("SELECT * FROM machines WHERE id = %s AND is_active", (machine_id.upper(),))
    if not rows:
        raise HTTPException(404, f"Makine bulunamadı: {machine_id}")
    return rows[0]


# ---------------------------------------------------------------------------------- genel
@app.get("/api/v1/health", tags=["genel"])
async def health():
    await fetch("SELECT 1")
    return {"durum": "ok", "canli_istemci": len(hub.clients), "zaman": utcnow()}


@router.get("/api/v1/shift", tags=["genel"])
async def current_shift():
    s = shift_at(utcnow(), await shiftcal.get_calendar(), TZ)
    return {"start": s.start, "end": s.end, "active": s.active, "label": s.label(TZ)}


@router.get("/api/v1/lines", tags=["fabrika"])
async def lines():
    return await fetch("SELECT * FROM lines ORDER BY id")


# ---------------------------------------------------------------------------------- makineler
MACHINES_SQL = """
SELECT m.id, m.name, m.line_id, l.name AS line_name, m.line_order, m.nominal_kw, m.ideal_cycle_s,
       m.is_production,
       e.time AS energy_time, e.active_power, e.power_factor, e.voltage, e.current, e.energy_kwh,
       p.time AS production_time, p.status, p.good_parts, p.scrap_parts, p.cycle_time,
       k.availability, k.performance, k.quality, k.oee, k.energy_kwh AS shift_energy_kwh,
       k.kwh_per_unit
FROM machines m
JOIN lines l ON l.id = m.line_id
LEFT JOIN LATERAL (
    SELECT time, active_power, power_factor, voltage, current, energy_kwh FROM telemetry t
    WHERE t.machine_id = m.id AND t.msg_type = 'enerji' AND t.time > now() - INTERVAL '1 day'
    ORDER BY time DESC LIMIT 1) e ON TRUE
LEFT JOIN LATERAL (
    SELECT time, status, good_parts, scrap_parts, cycle_time FROM telemetry t
    WHERE t.machine_id = m.id AND t.msg_type = 'uretim' AND t.time > now() - INTERVAL '1 day'
    ORDER BY time DESC LIMIT 1) p ON TRUE
LEFT JOIN kpi_current k ON k.scope = 'makine' AND k.ref = m.id
WHERE m.is_active AND l.is_active {where}
ORDER BY m.line_id, m.line_order NULLS LAST, m.id
"""


@router.get("/api/v1/machines", tags=["makineler"])
async def machines():
    """Makinelerin listesi, anlık durumları ve vardiya göstergeleri."""
    return await fetch(MACHINES_SQL.format(where=""))


@router.get("/api/v1/machines/{machine_id}", tags=["makineler"])
async def machine(machine_id: str):
    rows = await fetch(MACHINES_SQL.format(where="AND m.id = %s"), (machine_id.upper(),))
    if not rows:
        raise HTTPException(404, f"Makine bulunamadı: {machine_id}")
    return rows[0]


@router.get("/api/v1/machines/{machine_id}/telemetry", tags=["makineler"])
async def machine_telemetry(
    machine_id: str,
    start: Annotated[datetime | None, Query(alias="from")] = None,
    end: Annotated[datetime | None, Query(alias="to")] = None,
):
    """Seçilen aralıkta güç geçmişi. Çözünürlük aralığa göre seçilir: ≤30 dk ham, ≤3 gün dakikalık, üstü saatlik."""
    m = await ensure_machine(machine_id)
    start, end = time_range(start, end, timedelta(minutes=15))
    span = end - start
    params = {"id": m["id"], "start": start, "end": end}
    if span <= timedelta(minutes=30):
        rows = await fetch("""
            SELECT time, active_power AS power_kw, power_factor, voltage, current, energy_kwh
            FROM telemetry WHERE machine_id = %(id)s AND msg_type = 'enerji'
              AND time >= %(start)s AND time < %(end)s ORDER BY time""", params)
        resolution = "ham"
    else:
        bucket = "1 minute" if span <= timedelta(days=3) else "1 hour"
        rows = await fetch("""
            SELECT time_bucket(%(bucket)s::interval, bucket) AS time,
                   avg(avg_power) AS power_kw, max(max_power) AS max_power_kw
            FROM telemetry_1m WHERE machine_id = %(id)s AND bucket >= %(start)s AND bucket < %(end)s
            GROUP BY 1 ORDER BY 1""", {**params, "bucket": bucket})
        resolution = "1 dk" if bucket == "1 minute" else "1 sa"
    return {"machine_id": m["id"], "from": start, "to": end, "resolution": resolution, "points": rows}


@router.get("/api/v1/machines/{machine_id}/production", tags=["makineler"])
async def machine_production(
    machine_id: str,
    start: Annotated[datetime | None, Query(alias="from")] = None,
    end: Annotated[datetime | None, Query(alias="to")] = None,
):
    """Üretim mesajları (durum zaman çizelgesi ve sayaçlar)."""
    m = await ensure_machine(machine_id)
    start, end = time_range(start, end, timedelta(hours=1))
    rows = await fetch("""
        SELECT time, status, good_parts, scrap_parts, cycle_time FROM telemetry
        WHERE machine_id = %(id)s AND msg_type = 'uretim' AND time >= %(start)s AND time < %(end)s
        ORDER BY time""", {"id": m["id"], "start": start, "end": end})
    return {"machine_id": m["id"], "from": start, "to": end, "points": rows}


@router.get("/api/v1/machines/{machine_id}/anomaly", tags=["makineler"])
async def machine_anomaly(
    machine_id: str,
    start: Annotated[datetime | None, Query(alias="from")] = None,
    end: Annotated[datetime | None, Query(alias="to")] = None,
):
    """Anomali skoru geçmişi (FR-13): dakikalık sapma skoru, taban medyanı ve işaret."""
    m = await ensure_machine(machine_id)
    start, end = time_range(start, end, timedelta(hours=1))
    rows = await fetch("""
        SELECT time, state, power_kw, median_kw, scale_kw, n_baseline, score, flagged, reason
        FROM anomaly_scores WHERE machine_id = %(id)s AND time >= %(start)s AND time < %(end)s
        ORDER BY time""", {"id": m["id"], "start": start, "end": end})
    return {"machine_id": m["id"], "from": start, "to": end, "threshold": ANOMALY_THRESHOLD, "points": rows}


@router.get("/api/v1/anomaly", tags=["göstergeler"])
async def anomaly_latest():
    """Her etkin makinenin son anomali skoru (son 5 dakika içinde hesaplanmışsa)."""
    rows = await fetch("""
        SELECT DISTINCT ON (a.machine_id) a.machine_id, a.time, a.state, a.power_kw, a.median_kw, a.score,
               a.flagged, a.reason
        FROM anomaly_scores a JOIN machines m ON m.id = a.machine_id AND m.is_active
        WHERE a.time >= now() - interval '5 minutes'
        ORDER BY a.machine_id, a.time DESC""")
    return {"threshold": ANOMALY_THRESHOLD, "machines": rows}


# ---------------------------------------------------------------------------------- göstergeler
@router.get("/api/v1/kpi/oee", tags=["göstergeler"])
async def kpi_oee(
    scope: Literal["tesis", "hat", "makine", "yardimci", "tumu"] = "tumu",
    ref: str | None = None,
):
    """Güncel vardiyanın OEE (A·P·Q), enerji ve kWh/adet değerleri (analiz servisi hesaplar)."""
    sql = "SELECT * FROM kpi_current"
    conds, params = [], {}
    if scope != "tumu":
        conds.append("scope = %(scope)s")
        params["scope"] = scope
    if ref:
        conds.append("ref = %(ref)s")
        params["ref"] = ref.upper() if scope == "makine" else ref
    if conds:
        sql += " WHERE " + " AND ".join(conds)
    return await fetch(sql + " ORDER BY scope, ref", params)


@router.get("/api/v1/kpi/summary", tags=["göstergeler"])
async def kpi_summary():
    """Genel bakış ekranının üst bölümü: anlık güç, bugünkü enerji, tesis OEE ve kWh/adet."""
    now = utcnow()
    power = await fetch("""
        SELECT COALESCE(SUM(active_power), 0) AS total_kw, COUNT(*) AS reporting
        FROM (SELECT DISTINCT ON (machine_id) machine_id, active_power FROM telemetry
              WHERE msg_type = 'enerji' AND time > now() - INTERVAL '15 seconds'
              ORDER BY machine_id, time DESC) s""")
    today = await fetch(ENERGY_BETWEEN, {"start": local_midnight_utc(now, TZ), "end": now})
    aux_ids = {r["id"] for r in await fetch("SELECT id FROM machines WHERE NOT is_production")}
    active_ids = {r["id"] for r in await fetch("SELECT id FROM machines WHERE is_active")}
    kpis = {(r["scope"], r["ref"]): r for r in await fetch(
        "SELECT * FROM kpi_current WHERE scope IN ('tesis', 'hat', 'yardimci')")}
    s = shift_at(now, await shiftcal.get_calendar(), TZ)
    cost = await tariff.today_and_shift_cost(now, min(s.start, now))
    plant = kpis.get(("tesis", "tesis"))
    output = plant["output_parts"] if plant else None
    return {
        "time": now,
        "total_power_kw": power[0]["total_kw"],
        "reporting_assets": power[0]["reporting"],
        "active_assets": len(active_ids),
        "today_energy_kwh": sum(r["energy_kwh"] for r in today),
        "today_aux_energy_kwh": sum(r["energy_kwh"] for r in today if r["machine_id"] in aux_ids),
        "shift": {"start": s.start, "end": s.end, "active": s.active, "label": s.label(TZ)},
        "plant": plant,
        # Maliyet (FR-08): fiyat tanımlanmamışsa None; *_unpriced_kwh fiyatlanamayan enerji
        "today_cost": cost["today"]["cost"],
        "today_unpriced_kwh": cost["today"]["unpriced_kwh"],
        "shift_cost": cost["shift"]["cost"],
        "cost_per_unit": cost["shift"]["cost"] / output if cost["shift"]["cost"] is not None and output else None,
        "lines": [v for (scope, _), v in kpis.items() if scope == "hat"],
        "aux": kpis.get(("yardimci", "yardimci")),
    }


# ---------------------------------------------------------------------------------- enerji
@router.get("/api/v1/energy/hourly", tags=["enerji"])
async def energy_hourly(
    start: Annotated[datetime | None, Query(alias="from")] = None,
    end: Annotated[datetime | None, Query(alias="to")] = None,
):
    """Makine bazında saatlik enerji (kWh); hat/tesis toplamları arayüzde gruplanır (FR-06)."""
    start, end = time_range(start, end, timedelta(hours=24))
    rows = await fetch(ENERGY_BUCKETED, {"start": start, "end": end, "bucket": "1 hour", "tz": str(TZ)})
    return {"from": start, "to": end, "points": rows}


@router.get("/api/v1/power/plant", tags=["enerji"])
async def plant_power(minutes: Annotated[int, Query(ge=1, le=120)] = 10):
    """Tesis toplam gücünün son dakikalardaki seyri (5 sn çözünürlük)."""
    return await fetch("""
        SELECT b AS time, SUM(p) AS power_kw FROM (
            SELECT time_bucket('5 seconds', time) AS b, machine_id, avg(active_power) AS p
            FROM telemetry WHERE msg_type = 'enerji' AND time > now() - make_interval(mins => %(m)s)
            GROUP BY 1, 2) s
        GROUP BY b HAVING COUNT(*) >= 8 ORDER BY b""", {"m": minutes})


# ---------------------------------------------------------------------------------- ortam
@router.get("/api/v1/ambient/latest", tags=["ortam"])
async def ambient_latest():
    """Ortam istasyonlarının son ölçümleri (FR-14)."""
    return await fetch("""
        SELECT s.id, s.name, s.line_id, a.time, a.temperature_c, a.humidity_pct, a.co2_ppm
        FROM ambient_stations s
        LEFT JOIN LATERAL (SELECT * FROM ambient WHERE station_id = s.id AND time > now() - INTERVAL '1 day'
                           ORDER BY time DESC LIMIT 1) a ON TRUE
        WHERE s.is_active ORDER BY s.id""")


@router.get("/api/v1/rejected", tags=["genel"])
async def rejected(limit: Annotated[int, Query(ge=1, le=500)] = 50):
    """Şemaya uymayan son mesajlar (FR-03)."""
    return await fetch("SELECT * FROM rejected_messages ORDER BY received_at DESC LIMIT %s", (limit,))


# ---------------------------------------------------------------------------------- canlı
@app.websocket("/ws/live")
async def ws_live(ws: WebSocket):
    """Doğrulanmış ölçümler JSON dizisi olarak yayınlanır (FR-05). Oturum çerezi gerekir."""
    if await auth.websocket_user(ws) is None:
        # Kabul etmeden kapatmak HTTP 403 döndürür; istemci 4401 ile oturumun bittiğini ayırt eder.
        await ws.accept()
        await ws.close(code=4401, reason="Oturum açmanız gerekiyor")
        return
    await hub.handle(ws)


app.include_router(router)
app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(alarms.router)
app.include_router(tariff.router)
app.include_router(reports.router)
app.include_router(shiftcal.router)
app.include_router(scenarios.router)
