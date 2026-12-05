"""Tarife ve enerji maliyeti uçları (Rapor 3.6.2, Denklem 3.8, FR-08).

* Birim fiyatlar geçerlilik tarihli sürümlerdir: yeni fiyat eklemek geçmiş maliyetleri değiştirmez.
  Geriye dönük tarih (ör. faturası sonradan gelen fiyat düzeltmesi) ve ileri tarih (planlı zam) verilebilir.
* Fiyatları işletme yöneticisi ve sistem yöneticisi tanımlar (Rapor: "birim fiyatlar yönetici tarafından
  arayüz üzerinden tanımlanır"). Maliyeti giriş yapmış her rol görür.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from fabrika_common.queries import COST_BUCKETED
from fabrika_common.shifts import factory_tz, local_midnight_utc
from fabrika_common.tariff import Period, validate_periods

from .auth import current_user, require
from .db import audit, fetch, fetch_one, pool

router = APIRouter(tags=["tarife ve maliyet"], dependencies=[Depends(current_user)])
TZ = factory_tz()
MAX_COST_RANGE = timedelta(days=93)

CURRENT_PRICE_SQL = """
SELECT DISTINCT ON (period_id) period_id, price_per_kwh::float8 AS price, valid_from
FROM tariff_prices WHERE valid_from <= %(at)s ORDER BY period_id, valid_from DESC
"""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ------------------------------------------------------------------------------------ maliyet
async def cost_rows(start: datetime, end: datetime, bucket: str = "1 hour") -> list[dict]:
    return await fetch(COST_BUCKETED, {"start": start, "end": end, "bucket": bucket, "tz": str(TZ)})


def totals(rows: list[dict]) -> dict:
    energy = sum(r["energy_kwh"] or 0 for r in rows)
    unpriced = sum(r["unpriced_kwh"] or 0 for r in rows)
    cost = sum(r["cost"] or 0 for r in rows)
    return {
        "energy_kwh": energy,
        "cost": cost if energy - unpriced > 0 else None,      # hiç fiyatlı enerji yoksa maliyet bilinmiyor
        "unpriced_kwh": unpriced,
        "avg_price": cost / (energy - unpriced) if energy - unpriced > 0 else None,
    }


@router.get("/api/v1/cost")
async def energy_cost(
    start: Annotated[datetime | None, Query(alias="from")] = None,
    end: Annotated[datetime | None, Query(alias="to")] = None,
    bucket: Literal["saat", "gun"] = "saat",
):
    """Makine ve tarife dilimi bazında enerji (kWh) ve maliyet (TL). Varsayılan: son 24 saat, saatlik.

    'unpriced_kwh' > 0 ise o dönem için birim fiyat tanımlanmamıştır; bu enerji maliyete dahil değildir.
    """
    end = end or utcnow()
    start = start or end - timedelta(hours=24)
    if start.tzinfo is None or end.tzinfo is None:
        raise HTTPException(422, "Zaman parametreleri saat dilimi içermeli (ör. 2026-11-02T09:00:00Z)")
    if not start < end or end - start > MAX_COST_RANGE:
        raise HTTPException(422, "Aralık geçersiz (en fazla 93 gün)")
    rows = await cost_rows(start, end, "1 hour" if bucket == "saat" else "1 day")
    by_period: dict[str, list[dict]] = {}
    for r in rows:
        by_period.setdefault(r["period"], []).append(r)
    return {
        "from": start, "to": end, "bucket": bucket,
        "totals": totals(rows),
        "by_period": {p: totals(v) for p, v in by_period.items()},
        "points": rows,
    }


async def cost_between(start: datetime, end: datetime) -> dict:
    """Özet ekranlar için toplam (ör. bugün, güncel vardiya)."""
    if end <= start:
        return totals([])
    return totals(await cost_rows(start, end, "1 day"))


# ------------------------------------------------------------------------------------ tarife
@router.get("/api/v1/tariff")
async def get_tariff():
    """Dilimler, şu an geçerli fiyatlar ve fiyat geçmişi."""
    now = utcnow()
    periods = await fetch("SELECT id, name, start_local, end_local, updated_at FROM tariff_periods ORDER BY start_local")
    current = {r["period_id"]: r for r in await fetch(CURRENT_PRICE_SQL, {"at": now})}
    history = await fetch("""
        SELECT p.id, p.period_id, p.valid_from, p.price_per_kwh::float8 AS price, p.created_at,
               u.full_name AS created_by_name
        FROM tariff_prices p LEFT JOIN users u ON u.id = p.created_by
        ORDER BY p.valid_from DESC, p.period_id LIMIT 300""")
    for p in periods:
        c = current.get(p["id"])
        p["price"] = c["price"] if c else None
        p["price_valid_from"] = c["valid_from"] if c else None
    return {
        "currency": "TL",
        "timezone": str(TZ),
        "periods": periods,
        "history": history,
        "complete": all(p["price"] is not None for p in periods),
    }


class PricesIn(BaseModel):
    prices: dict[str, Annotated[Decimal, Field(gt=0, lt=1000, max_digits=10, decimal_places=4)]] = Field(
        description="Dilim kodu → TL/kWh, ör. {\"gunduz\": 2.85, \"puant\": 4.30, \"gece\": 1.95}")
    valid_from: datetime | None = Field(None, description="Geçerlilik başlangıcı; boşsa hemen")


@router.post("/api/v1/tariff/prices", status_code=201)
async def add_prices(body: PricesIn, user=Depends(require("tarife_yonet"))):
    """Yeni fiyat sürümü. Verilmeyen dilimlerin fiyatı değişmez."""
    if not body.prices:
        raise HTTPException(422, "En az bir dilim fiyatı girin")
    valid_from = body.valid_from or utcnow()
    if valid_from.tzinfo is None:
        raise HTTPException(422, "Geçerlilik zamanı saat dilimi içermeli")
    known = {r["id"] for r in await fetch("SELECT id FROM tariff_periods")}
    unknown = set(body.prices) - known
    if unknown:
        raise HTTPException(422, f"Bilinmeyen dilim: {', '.join(sorted(unknown))}")
    try:
        async with pool.connection() as conn, conn.transaction():
            rows = []
            for period_id, price in sorted(body.prices.items()):
                rows.append(await fetch_one(
                    """INSERT INTO tariff_prices (period_id, valid_from, price_per_kwh, created_by)
                       VALUES (%s, %s, %s, %s) RETURNING id, period_id, valid_from, price_per_kwh::float8 AS price""",
                    (period_id, valid_from, price, user["id"]), conn))
            await audit(conn, user, "fiyat_ekle", "tarife", valid_from.isoformat(), None,
                        {r["period_id"]: r["price"] for r in rows})
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(409, "Bu dilim için aynı geçerlilik zamanında fiyat zaten var") from exc
    return rows


@router.delete("/api/v1/tariff/prices/{price_id}")
async def delete_price(price_id: int, user=Depends(require("tarife_yonet"))):
    """Hatalı girilmiş fiyat sürümünü siler; o dönemin maliyeti bir önceki fiyatla hesaplanır."""
    async with pool.connection() as conn, conn.transaction():
        row = await fetch_one("""DELETE FROM tariff_prices WHERE id = %s
                                 RETURNING id, period_id, valid_from, price_per_kwh::float8 AS price""", (price_id,), conn)
        if row is None:
            raise HTTPException(404, "Fiyat kaydı bulunamadı")
        await audit(conn, user, "fiyat_sil", "tarife", row["valid_from"].isoformat(), row, None)
    return row


class PeriodIn(BaseModel):
    id: str
    name: str = Field(min_length=2, max_length=40)
    start_local: time
    end_local: time


@router.put("/api/v1/tariff/periods")
async def update_periods(body: list[PeriodIn], user=Depends(require("tarife_yonet"))):
    """Dilim saatlerini ve adlarını günceller. Dilimler 24 saati boşluksuz ve çakışmasız kapsamalıdır.

    Dilim saatleri sürümlenmez: değişiklik geçmiş maliyetlerin hesabını da etkiler.
    """
    async with pool.connection() as conn, conn.transaction():
        before = await fetch("SELECT id, name, start_local, end_local FROM tariff_periods ORDER BY id FOR UPDATE", conn=conn)
        if {p.id for p in body} != {b["id"] for b in before} or len(body) != len(before):
            raise HTTPException(422, "Tüm dilimler (ve yalnızca mevcut dilimler) gönderilmeli")
        try:
            validate_periods([Period(p.id, p.start_local, p.end_local) for p in body])
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        for p in body:
            await conn.execute("""UPDATE tariff_periods SET name = %s, start_local = %s, end_local = %s, updated_at = now()
                                  WHERE id = %s""", (p.name.strip(), p.start_local, p.end_local, p.id))
        after = await fetch("SELECT id, name, start_local, end_local FROM tariff_periods ORDER BY id", conn=conn)
        await audit(conn, user, "guncelle", "tarife", "dilimler",
                    {b["id"]: f"{b['start_local']:%H:%M}-{b['end_local']:%H:%M}" for b in before},
                    {a["id"]: f"{a['start_local']:%H:%M}-{a['end_local']:%H:%M}" for a in after})
    return after


async def today_and_shift_cost(now: datetime, shift_start: datetime) -> dict:
    today = await cost_between(local_midnight_utc(now, TZ), now)
    shift = await cost_between(shift_start, now)
    return {"today": today, "shift": shift}
