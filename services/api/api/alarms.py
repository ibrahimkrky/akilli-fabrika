"""Alarm uçları (Rapor Tablo 3.5, FR-09, FR-10).

Alarmları analiz servisindeki motor üretir; API listeler, onaylatır ve kural eşiklerini değiştirir.
Açılma, kapanma ve onay olayları PostgreSQL 'alarm' kanalından (NOTIFY) WebSocket'e iletilir (live.py).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .auth import current_user, require
from .db import audit, fetch, fetch_one, pool

router = APIRouter(prefix="/api/v1/alarms", tags=["alarmlar"], dependencies=[Depends(current_user)])

ALARM_SELECT = """
SELECT a.id, a.rule_id, r.name AS rule_name, a.severity, a.machine_id, m.name AS machine_name,
       l.id AS line_id, l.name AS line_name, a.state, a.opened_at, a.closed_at, a.acked_at,
       u.full_name AS acked_by_name, a.value, a.close_value, a.message, a.close_reason,
       a.notified_at, a.notify_error,
       extract(epoch FROM coalesce(a.closed_at, now()) - a.opened_at)::float AS duration_s
FROM alarms a
JOIN alarm_rules r ON r.id = a.rule_id
JOIN machines m ON m.id = a.machine_id
JOIN lines l ON l.id = m.line_id
LEFT JOIN users u ON u.id = a.acked_by
"""
SEVERITY_ORDER = "CASE a.severity WHEN 'kritik' THEN 0 WHEN 'uyari' THEN 1 ELSE 2 END"


@router.get("")
async def list_alarms(
    durum: Literal["acik", "gecmis", "tumu"] = "acik",
    onaylanmamis: bool = False,
    machine_id: str | None = None,
    rule_id: str | None = None,
    start: datetime | None = Query(None, alias="from"),
    end: datetime | None = Query(None, alias="to"),
    limit: int = Query(300, ge=1, le=2000),
):
    """Açık alarmlar önem derecesine, geçmiş alarmlar zamana göre sıralanır."""
    where, params = [], {"limit": limit}
    if durum == "acik":
        where.append("a.closed_at IS NULL")
    else:
        if durum == "gecmis":
            where.append("a.closed_at IS NOT NULL")
        params["end"] = end or datetime.now(timezone.utc)
        params["start"] = start or params["end"] - timedelta(days=7)
        where.append("a.opened_at BETWEEN %(start)s AND %(end)s")
    if onaylanmamis:
        where.append("a.acked_at IS NULL")
    if machine_id:
        where.append("a.machine_id = %(machine_id)s")
        params["machine_id"] = machine_id.upper()
    if rule_id:
        where.append("a.rule_id = %(rule_id)s")
        params["rule_id"] = rule_id.upper()
    order = f"{SEVERITY_ORDER}, a.opened_at DESC" if durum == "acik" else "a.opened_at DESC"
    return await fetch(f"{ALARM_SELECT} WHERE {' AND '.join(where)} ORDER BY {order} LIMIT %(limit)s", params)


@router.get("/summary")
async def alarm_summary():
    """Açık alarm sayıları ve makine başına en yüksek önem (genel bakış ve makine kartları için)."""
    rows = await fetch("""SELECT machine_id, severity, acked_at IS NULL AS unacked FROM alarms
                          WHERE closed_at IS NULL""")
    rank = {"kritik": 0, "uyari": 1, "bilgi": 2}
    machines: dict[str, str] = {}
    for r in rows:
        cur = machines.get(r["machine_id"])
        if cur is None or rank[r["severity"]] < rank[cur]:
            machines[r["machine_id"]] = r["severity"]
    return {
        "open": len(rows),
        "unacked": sum(r["unacked"] for r in rows),
        "by_severity": {s: sum(r["severity"] == s for r in rows) for s in rank},
        "machines": machines,
    }


@router.post("/{alarm_id}/ack")
async def ack_alarm(alarm_id: int, user=Depends(require("alarm_onayla"))):
    """Alarmı onaylar (FR-09). Koşul sürüyorsa alarm 'onaylandi' durumunda açık kalır."""
    async with pool.connection() as conn, conn.transaction():
        row = await fetch_one(
            """UPDATE alarms SET acked_at = now(), acked_by = %s,
                      state = CASE WHEN state = 'acik' THEN 'onaylandi' ELSE state END
               WHERE id = %s AND acked_at IS NULL
               RETURNING id, rule_id, machine_id, severity, acked_at""", (user["id"], alarm_id), conn)
        if row is None:
            exists = await fetch_one("SELECT acked_at FROM alarms WHERE id = %s", (alarm_id,), conn)
            raise HTTPException(404 if exists is None else 409,
                                "Alarm bulunamadı" if exists is None else "Alarm zaten onaylanmış")
        payload = {"olay": "onaylandi", "id": row["id"], "kural": row["rule_id"], "makine": row["machine_id"],
                   "onem": row["severity"], "zaman": row["acked_at"].isoformat(), "kullanici": user["full_name"]}
        await conn.execute("SELECT pg_notify('alarm', %s)", (json.dumps(payload, ensure_ascii=False),))
    return (await fetch(f"{ALARM_SELECT} WHERE a.id = %s", (alarm_id,)))[0]


# ------------------------------------------------------------------------------------ kurallar
RULE_COLS = "id, name, severity, open_threshold, close_threshold, duration_s, enabled, description, updated_at"
# Kural türü eşiklerin anlamını belirler: güç oranı (P/P_nom), güç faktörü, ya da eşiksiz durum/süre kuralı
RULE_KIND = {"AR-01": "oran", "AR-03": "guc_faktoru"}
DURATION_LIMITS = {"AR-04": (60, 86_400), "AR-05": (10, 3_600)}


class RuleUpdate(BaseModel):
    severity: Literal["bilgi", "uyari", "kritik"]
    open_threshold: float | None = None
    close_threshold: float | None = None
    duration_s: int = Field(ge=0, le=86_400)
    enabled: bool = True


def validate_rule(rule_id: str, body: RuleUpdate) -> None:
    kind = RULE_KIND.get(rule_id)
    o, c = body.open_threshold, body.close_threshold
    if kind is None:
        if o is not None or c is not None:
            raise HTTPException(422, f"{rule_id} eşik kullanmaz; yalnızca süre ve önem değiştirilebilir")
    elif o is None or c is None:
        raise HTTPException(422, "Açılma ve kapanma eşiği zorunlu")
    elif kind == "oran":
        if not (1.0 < o <= 3.0 and 0.5 <= c < o):
            raise HTTPException(422, "Güç oranı: 1,00 < açılma ≤ 3,00 ve 0,50 ≤ kapanma < açılma olmalı (histerezis)")
    elif not (0.5 <= o < c <= 1.0):
        raise HTTPException(422, "Güç faktörü: 0,50 ≤ açılma < kapanma ≤ 1,00 olmalı (histerezis)")
    lo, hi = DURATION_LIMITS.get(rule_id, (0, 3_600))
    if not lo <= body.duration_s <= hi:
        raise HTTPException(422, f"{rule_id} süresi {lo}–{hi} sn arasında olmalı")


@router.get("/rules")
async def list_rules():
    rows = await fetch(f"SELECT {RULE_COLS} FROM alarm_rules ORDER BY id")
    for r in rows:
        r["kind"] = RULE_KIND.get(r["id"], "durum")
    return rows


@router.put("/rules/{rule_id}")
async def update_rule(rule_id: str, body: RuleUpdate, user=Depends(require("alarm_kurali"))):
    """Eşik, süre, önem ve etkinlik (FR-10). Motor değişikliği birkaç saniye içinde uygular."""
    rule_id = rule_id.upper()
    validate_rule(rule_id, body)
    async with pool.connection() as conn, conn.transaction():
        before = await fetch_one(f"SELECT {RULE_COLS} FROM alarm_rules WHERE id = %s FOR UPDATE", (rule_id,), conn)
        if before is None:
            raise HTTPException(404, f"Kural bulunamadı: {rule_id}")
        row = await fetch_one(
            f"""UPDATE alarm_rules SET severity = %(severity)s, open_threshold = %(open_threshold)s,
                    close_threshold = %(close_threshold)s, duration_s = %(duration_s)s, enabled = %(enabled)s,
                    updated_at = now()
                WHERE id = %(id)s RETURNING {RULE_COLS}""", {**body.model_dump(), "id": rule_id}, conn)
        await audit(conn, user, "guncelle", "alarm_kurali", rule_id, before, row)
    row["kind"] = RULE_KIND.get(rule_id, "durum")
    return row
