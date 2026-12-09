"""Analiz servisi (Rapor Şekil 3.1, ok 5).

Periyodik olarak (ANALIZ_PERIYOT_S) güncel vardiyanın OEE, birim ürün başına enerji ve enerji
toplamlarını hesaplar; 'kpi_current' tablosunu günceller ve dakikada bir 'kpi_history'ye ekler.
Alarm motoru (alarm_service.py) aynı serviste, kendi periyoduyla ayrı bir iş parçacığında çalışır
(Rapor 3.3: "Analiz ve alarm servisi").
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timezone

import psycopg
from psycopg.rows import dict_row

from fabrika_common.config import db_dsn, env_float, retry, setup_logging
from fabrika_common.queries import ENERGY_BETWEEN, PRODUCTION_AGG, SHIFT_DEFINITIONS, SHIFT_HOLIDAYS, SHIFT_VERSIONS
from fabrika_common.shifts import (ShiftCalendar, ShiftWindow, calendar_from_rows, default_names, factory_tz,
                                   parse_shifts, shift_at)

from .alarm_service import AlarmService
from fabrika_common.kpi import Kpi, MachineRow, ProdAgg, build_kpis

log = setup_logging("analysis")
GAP_S = 15  # üretim mesajları 5 sn'de bir; 3 mesaj gelmezse aradaki süre 'veri yok'
CALENDAR_RELOAD_S = 30

UPSERT = """
INSERT INTO {table} (scope, ref, shift_start, shift_end, planned_s, run_s, down_s, availability,
                     performance, quality, oee, good_parts, scrap_parts, output_parts, energy_kwh,
                     kwh_per_unit, computed_at)
VALUES (%(scope)s, %(ref)s, %(shift_start)s, %(shift_end)s, %(planned_s)s, %(run_s)s, %(down_s)s,
        %(availability)s, %(performance)s, %(quality)s, %(oee)s, %(good)s, %(scrap)s, %(output)s,
        %(energy)s, %(kwh_per_unit)s, %(computed_at)s)
{conflict}
"""
CONFLICT = """
ON CONFLICT (scope, ref) DO UPDATE SET
    shift_start = EXCLUDED.shift_start, shift_end = EXCLUDED.shift_end, planned_s = EXCLUDED.planned_s,
    run_s = EXCLUDED.run_s, down_s = EXCLUDED.down_s, availability = EXCLUDED.availability,
    performance = EXCLUDED.performance, quality = EXCLUDED.quality, oee = EXCLUDED.oee,
    good_parts = EXCLUDED.good_parts, scrap_parts = EXCLUDED.scrap_parts,
    output_parts = EXCLUDED.output_parts, energy_kwh = EXCLUDED.energy_kwh,
    kwh_per_unit = EXCLUDED.kwh_per_unit, computed_at = EXCLUDED.computed_at
"""


def kpi_params(k: Kpi, shift: ShiftWindow, computed_at: datetime) -> dict:
    o = k.oee
    return {
        "scope": k.scope, "ref": k.ref, "shift_start": shift.start, "shift_end": shift.end,
        "planned_s": o.planned_s if o else None, "run_s": o.run_s if o else None,
        "down_s": o.down_s if o else None, "availability": o.availability if o else None,
        "performance": o.performance if o else None, "quality": o.quality if o else None,
        "oee": o.oee if o else None, "good": o.good if o else None, "scrap": o.scrap if o else None,
        "output": k.output_parts, "energy": k.energy_kwh, "kwh_per_unit": k.kwh_per_unit,
        "computed_at": computed_at,
    }


def load_calendar(conn: psycopg.Connection) -> ShiftCalendar:
    """Vardiya takvimi veritabanından (Yönetim → Vardiya takvimi); tablo henüz yoksa ya da boşsa VARDIYALAR."""
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            rows = []
            for sql in (SHIFT_VERSIONS, SHIFT_DEFINITIONS, SHIFT_HOLIDAYS):
                cur.execute(sql)
                rows.append(cur.fetchall())
        conn.commit()
        cal = calendar_from_rows(*rows)
    except psycopg.errors.UndefinedTable:
        conn.rollback()
        cal = None
    return cal or ShiftCalendar.simple(default_names(parse_shifts()))


def compute_once(conn: psycopg.Connection, shifts, tz, write_history: bool) -> list[Kpi]:
    now = datetime.now(timezone.utc)
    shift = shift_at(now, shifts, tz)
    params = {"start": shift.start, "end": min(now, shift.end), "gap": GAP_S}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""SELECT m.id, m.line_id, m.line_order, m.ideal_cycle_s, m.is_production
                       FROM machines m JOIN lines l ON l.id = m.line_id
                       WHERE m.is_active AND l.is_active""")
        machines = [MachineRow(**r) for r in cur.fetchall()]
        cur.execute(PRODUCTION_AGG, params)
        prod = {r["machine_id"]: ProdAgg(float(r["run_s"]), float(r["down_s"]), int(r["good"]), int(r["scrap"]))
                for r in cur.fetchall()}
        cur.execute(ENERGY_BETWEEN, params)
        energy = {r["machine_id"]: float(r["energy_kwh"]) for r in cur.fetchall()}

    kpis = build_kpis(machines, prod, energy)
    rows = [kpi_params(k, shift, now) for k in kpis]
    with conn.cursor() as cur:
        cur.executemany(UPSERT.format(table="kpi_current", conflict=CONFLICT), rows)
        # Pasifleştirilen makinelerin/hatların eski satırları güncel göstergelerden kaldırılır
        cur.execute("DELETE FROM kpi_current WHERE computed_at < %s", (now,))
        if write_history:
            cur.executemany(UPSERT.format(table="kpi_history", conflict=""), rows)
    conn.commit()
    return kpis


def main() -> None:
    period = env_float("ANALIZ_PERIYOT_S", 5)
    tz = factory_tz()
    shifts: ShiftCalendar | None = None
    conn = None
    last_history = last_calendar = 0.0
    log.info("Analiz servisi başladı (periyot %.0f sn)", period)
    threading.Thread(target=AlarmService().run, name="alarm", daemon=True).start()
    while True:
        started = time.monotonic()
        try:
            if conn is None or conn.closed:
                conn = retry(lambda: psycopg.connect(db_dsn()), "Veritabanı bağlantısı", log)
            if shifts is None or started - last_calendar >= CALENDAR_RELOAD_S:
                shifts, last_calendar = load_calendar(conn), started
            write_history = started - last_history >= 60
            kpis = compute_once(conn, shifts, tz, write_history)
            if write_history:
                last_history = started
                plant = next(k for k in kpis if k.scope == "tesis")
                o = plant.oee
                log.info("Tesis: OEE=%s enerji=%.1f kWh çıktı=%s adet (%.0f ms)",
                         f"{o.oee:.3f}" if o and o.oee is not None else "-", plant.energy_kwh,
                         plant.output_parts, (time.monotonic() - started) * 1000)
        except psycopg.OperationalError as exc:
            log.warning("Veritabanı hatası: %s", exc)
            conn = None
        except Exception:  # noqa: BLE001 - döngü durmamalı
            log.exception("Analiz hesaplaması başarısız")
            if conn is not None and not conn.closed:
                conn.rollback()
        time.sleep(max(0.0, period - (time.monotonic() - started)))


if __name__ == "__main__":
    main()
