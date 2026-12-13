"""Yönetim uçları (Rapor §3.7 Yönetim sayfası, FR-10, FR-12): makineler, hatlar, kullanıcılar, değişiklik kaydı.

Makine ve hatlar önce pasifleştirilir (geçmiş telemetri korunur). Yanlışlıkla eklenen kayıtlar için pasif bir
makine ya da hat kalıcı olarak da silinebilir (`.../purge`); 7 günden eski verisi olan makine silinmez. Her değişiklik audit_log'a yazılır ve
katalog değişince 'kontrol/katalog' konusuna kalıcı MQTT mesajı yayınlanır (simülatör ve gerçek cihazlar için).
"""
from __future__ import annotations

import logging
import re
from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from fabrika_common.catalog import CATALOG_MACHINES_SQL, CATALOG_STATIONS_SQL, Catalog
from .auth import require
from .db import audit, fetch, fetch_one, pool
from .live import hub
from .security import ROLES, hash_password, validate_password

log = logging.getLogger("api.admin")
router = APIRouter(prefix="/api/v1/admin", tags=["yönetim"])

MACHINE_CODE_RE = r"^[A-Z]{2,5}-[0-9]{2,3}$"
LINE_CODE_RE = r"^[a-z][a-z0-9_]{1,19}$"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ------------------------------------------------------------------------------------ katalog
async def publish_catalog() -> None:
    """Etkin makine ve istasyonları 'kontrol/katalog' konusuna kalıcı (retained) mesaj olarak yayınlar."""
    machines = await fetch(CATALOG_MACHINES_SQL)
    stations = await fetch(CATALOG_STATIONS_SQL)
    hub.publish("kontrol/katalog", Catalog.from_rows(machines, stations).to_dict(), retain=True)


def _db_error(exc: psycopg.Error) -> HTTPException:
    if isinstance(exc, psycopg.errors.UniqueViolation):
        return HTTPException(409, "Bu kod zaten kullanılıyor (pasif kayıtlar dahil)")
    if isinstance(exc, (psycopg.errors.CheckViolation, psycopg.errors.ForeignKeyViolation)):
        return HTTPException(422, f"Geçersiz değer: {exc.diag.constraint_name or exc}")
    raise exc


# ------------------------------------------------------------------------------------ makineler
class MachineBase(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    line_id: str = Field(pattern=LINE_CODE_RE)
    nominal_kw: float = Field(gt=0, le=5000, description="Nominal güç (kW)")
    idle_ratio: float = Field(0.30, ge=0, le=0.9, description="Boşta güç / nominal güç")
    ideal_cycle_s: float | None = Field(None, gt=0, le=36000, description="İdeal çevrim süresi (sn); yardımcı sistemde boş")
    line_order: int | None = Field(None, ge=1, le=999, description="Hat içindeki sıra; boşsa sona eklenir")

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


class MachineCreate(MachineBase):
    id: str = Field(pattern=MACHINE_CODE_RE, description="Makine kodu, ör. PRS-02")


MACHINE_COLS = ("id, name, line_id, line_order, nominal_kw, idle_ratio, ideal_cycle_s, is_production, is_active, "
                "created_at, updated_at")


async def _prepare_machine(conn, body: MachineBase, machine_id: str) -> dict:
    """Hat türüne göre alanları doğrular ve tamamlar."""
    line = await fetch_one("SELECT id, is_production, is_active FROM lines WHERE id = %s", (body.line_id,), conn)
    if line is None or not line["is_active"]:
        raise HTTPException(422, f"Hat bulunamadı veya pasif: {body.line_id}")
    data = body.model_dump(exclude={"id"})
    data["id"] = machine_id
    data["is_production"] = line["is_production"]
    if line["is_production"]:
        if body.ideal_cycle_s is None:
            raise HTTPException(422, "Üretim hattındaki makine için ideal çevrim süresi zorunlu (OEE hesabı)")
        if body.line_order is None:
            row = await fetch_one("SELECT COALESCE(max(line_order), 0) + 1 AS n FROM machines "
                                  "WHERE line_id = %s AND id <> %s", (body.line_id, machine_id), conn)
            data["line_order"] = row["n"]
    else:
        if body.ideal_cycle_s is not None:
            raise HTTPException(422, "Yardımcı sistem üretim yapmaz: ideal çevrim süresi boş bırakılmalı")
        data["line_order"] = None
    return data


@router.get("/machines")
async def list_machines(include_inactive: bool = True, _=Depends(require("makine_yonet"))):
    where = "" if include_inactive else "WHERE is_active"
    return await fetch(f"SELECT {MACHINE_COLS} FROM machines {where} ORDER BY line_id, line_order NULLS LAST, id")


@router.post("/machines", status_code=201)
async def create_machine(body: MachineCreate, user=Depends(require("makine_yonet"))):
    try:
        async with pool.connection() as conn, conn.transaction():
            data = await _prepare_machine(conn, body, body.id)
            row = await fetch_one(
                f"""INSERT INTO machines (id, name, line_id, line_order, nominal_kw, idle_ratio, ideal_cycle_s,
                                          is_production)
                    VALUES (%(id)s, %(name)s, %(line_id)s, %(line_order)s, %(nominal_kw)s, %(idle_ratio)s,
                            %(ideal_cycle_s)s, %(is_production)s)
                    RETURNING {MACHINE_COLS}""", data, conn)
            await audit(conn, user, "olustur", "makine", body.id, None, row)
    except psycopg.Error as exc:
        raise _db_error(exc) from exc
    await publish_catalog()
    log.info("Makine eklendi: %s (%s)", body.id, user["email"])
    return row


@router.put("/machines/{machine_id}")
async def update_machine(machine_id: str, body: MachineBase, user=Depends(require("makine_yonet"))):
    machine_id = machine_id.upper()
    try:
        async with pool.connection() as conn, conn.transaction():
            before = await fetch_one(f"SELECT {MACHINE_COLS} FROM machines WHERE id = %s FOR UPDATE",
                                     (machine_id,), conn)
            if before is None:
                raise HTTPException(404, f"Makine bulunamadı: {machine_id}")
            data = await _prepare_machine(conn, body, machine_id)
            if data["is_production"] != before["is_production"]:
                raise HTTPException(422, "Makine üretim hattı ile yardımcı sistemler arasında taşınamaz")
            row = await fetch_one(
                f"""UPDATE machines SET name = %(name)s, line_id = %(line_id)s, line_order = %(line_order)s,
                        nominal_kw = %(nominal_kw)s, idle_ratio = %(idle_ratio)s, ideal_cycle_s = %(ideal_cycle_s)s,
                        updated_at = now()
                    WHERE id = %(id)s RETURNING {MACHINE_COLS}""", data, conn)
            await audit(conn, user, "guncelle", "makine", machine_id, before, row)
    except psycopg.Error as exc:
        raise _db_error(exc) from exc
    await publish_catalog()
    return row


async def _set_machine_active(machine_id: str, active: bool, user: dict) -> dict:
    machine_id = machine_id.upper()
    async with pool.connection() as conn, conn.transaction():
        before = await fetch_one(f"SELECT {MACHINE_COLS} FROM machines WHERE id = %s FOR UPDATE", (machine_id,), conn)
        if before is None:
            raise HTTPException(404, f"Makine bulunamadı: {machine_id}")
        if active:
            line = await fetch_one("SELECT is_active FROM lines WHERE id = %s", (before["line_id"],), conn)
            if not line["is_active"]:
                raise HTTPException(409, "Makinenin hattı pasif; önce hattı etkinleştirin")
        row = await fetch_one(f"UPDATE machines SET is_active = %s, updated_at = now() WHERE id = %s "
                              f"RETURNING {MACHINE_COLS}", (active, machine_id), conn)
        await audit(conn, user, "etkinlestir" if active else "pasiflestir", "makine", machine_id, before, row)
    await publish_catalog()
    return row


@router.delete("/machines/{machine_id}")
async def deactivate_machine(machine_id: str, user=Depends(require("makine_yonet"))):
    """Makineyi pasifleştirir (silmez): veri kabul edilmez, ekranlarda görünmez, geçmiş verisi korunur."""
    return await _set_machine_active(machine_id, False, user)


PURGE_MAX_AGE = "7 days"   # sıkıştırma politikasıyla aynı: daha eski veri raporlarda kullanılmış sayılır

PURGE_MACHINE_SQL = (
    "DELETE FROM telemetry WHERE machine_id = %(id)s",
    "DELETE FROM anomaly_scores WHERE machine_id = %(id)s",
    "DELETE FROM alarms WHERE machine_id = %(id)s",
    "DELETE FROM kpi_current WHERE scope = 'makine' AND ref = %(id)s",
    "DELETE FROM kpi_history WHERE scope = 'makine' AND ref = %(id)s",
    "DELETE FROM machines WHERE id = %(id)s",
)


@router.delete("/machines/{machine_id}/purge")
async def purge_machine(machine_id: str, user=Depends(require("makine_yonet"))):
    """Pasif makineyi ölçümleri, alarmları ve KPI kayıtlarıyla birlikte kalıcı olarak siler.

    Yalnızca yanlışlıkla eklenen kayıtlar içindir: makine önce pasifleştirilmiş olmalı ve en eski verisi
    7 günden yeni olmalıdır. Daha eski geçmişi olan makine pasif kalır (raporlar ve hat toplamları değişmesin).
    Değişiklik kaydı korunur.
    """
    machine_id = machine_id.upper()
    async with pool.connection() as conn, conn.transaction():
        before = await fetch_one(f"SELECT {MACHINE_COLS} FROM machines WHERE id = %s FOR UPDATE", (machine_id,), conn)
        if before is None:
            raise HTTPException(404, f"Makine bulunamadı: {machine_id}")
        if before["is_active"]:
            raise HTTPException(409, "Etkin makine silinemez; önce pasifleştirin")
        data = await fetch_one(
            f"""SELECT min(time) AS first, count(*) AS n, min(time) < now() - INTERVAL '{PURGE_MAX_AGE}' AS too_old
                FROM telemetry WHERE machine_id = %s""", (machine_id,), conn)
        if data["too_old"]:
            raise HTTPException(409, "Makinenin 7 günden eski verisi var; raporlarda kullanıldığı için silinemez. "
                                     "Pasif kalabilir")
        for sql in PURGE_MACHINE_SQL:
            await conn.execute(sql, {"id": machine_id})
        await audit(conn, user, "sil", "makine", machine_id, before, {"silinen_olcum": data["n"]})
    if data["first"] is not None:
        # Dakikalık özetten de çıkar: aynı kodla yeniden eklenen makine eski veriyi görmesin.
        try:
            async with pool.connection() as conn:
                await conn.execute(
                    "CALL refresh_continuous_aggregate('telemetry_1m', time_bucket('1 minute', %s::timestamptz), "
                    "time_bucket('1 minute', now()) + INTERVAL '2 minutes')", (data["first"],))
        except psycopg.Error as exc:   # ham veri silindi; özet bir sonraki zamanlanmış yenilemede düzelir
            log.warning("Dakikalık özet yenilenemedi (%s): %s", machine_id, exc)
    log.info("Makine kalıcı olarak silindi: %s (%s ölçüm)", machine_id, data["n"])
    return {"id": machine_id, "silinen_olcum": data["n"]}


@router.post("/machines/{machine_id}/activate")
async def activate_machine(machine_id: str, user=Depends(require("makine_yonet"))):
    return await _set_machine_active(machine_id, True, user)


# ------------------------------------------------------------------------------------ hatlar
class LineUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=100)


class LineCreate(LineUpdate):
    id: str = Field(pattern=LINE_CODE_RE, description="Hat kodu, ör. hat3 (MQTT konusunda kullanılır)")
    is_production: bool = True


LINE_SQL = """SELECT l.id, l.name, l.is_production, l.is_active,
                     COUNT(m.id) FILTER (WHERE m.is_active) AS active_machines
              FROM lines l LEFT JOIN machines m ON m.line_id = l.id {where} GROUP BY l.id ORDER BY l.id"""


@router.get("/lines")
async def list_lines(_=Depends(require("makine_yonet"))):
    return await fetch(LINE_SQL.format(where=""))


@router.post("/lines", status_code=201)
async def create_line(body: LineCreate, user=Depends(require("hat_yonet"))):
    try:
        async with pool.connection() as conn, conn.transaction():
            row = await fetch_one("INSERT INTO lines (id, name, is_production) VALUES (%s, %s, %s) "
                                  "RETURNING id, name, is_production, is_active",
                                  (body.id, body.name.strip(), body.is_production), conn)
            await audit(conn, user, "olustur", "hat", body.id, None, row)
    except psycopg.Error as exc:
        raise _db_error(exc) from exc
    return row


@router.put("/lines/{line_id}")
async def update_line(line_id: str, body: LineUpdate, user=Depends(require("hat_yonet"))):
    async with pool.connection() as conn, conn.transaction():
        before = await fetch_one("SELECT id, name, is_production, is_active FROM lines WHERE id = %s FOR UPDATE",
                                 (line_id,), conn)
        if before is None:
            raise HTTPException(404, f"Hat bulunamadı: {line_id}")
        row = await fetch_one("UPDATE lines SET name = %s WHERE id = %s RETURNING id, name, is_production, is_active",
                              (body.name.strip(), line_id), conn)
        await audit(conn, user, "guncelle", "hat", line_id, before, row)
    return row


@router.delete("/lines/{line_id}")
async def deactivate_line(line_id: str, user=Depends(require("hat_yonet"))):
    async with pool.connection() as conn, conn.transaction():
        before = await fetch_one(LINE_SQL.format(where="WHERE l.id = %s"), (line_id,), conn)
        if before is None:
            raise HTTPException(404, f"Hat bulunamadı: {line_id}")
        if before["active_machines"]:
            raise HTTPException(409, f"Hatta {before['active_machines']} etkin makine var; önce onları pasifleştirin")
        await conn.execute("UPDATE lines SET is_active = FALSE WHERE id = %s", (line_id,))
        await audit(conn, user, "pasiflestir", "hat", line_id, before, {**before, "is_active": False})
    await publish_catalog()
    return {**before, "is_active": False}


@router.delete("/lines/{line_id}/purge")
async def purge_line(line_id: str, user=Depends(require("hat_yonet"))):
    """Pasif ve boş (makinesi ve ortam istasyonu olmayan) hattı kalıcı olarak siler."""
    async with pool.connection() as conn, conn.transaction():
        before = await fetch_one("SELECT id, name, is_production, is_active FROM lines WHERE id = %s FOR UPDATE",
                                 (line_id,), conn)
        if before is None:
            raise HTTPException(404, f"Hat bulunamadı: {line_id}")
        if before["is_active"]:
            raise HTTPException(409, "Etkin hat silinemez; önce pasifleştirin")
        used = await fetch_one(
            """SELECT (SELECT count(*) FROM machines WHERE line_id = %(id)s) AS machines,
                      (SELECT count(*) FROM ambient_stations WHERE line_id = %(id)s) AS stations""",
            {"id": line_id}, conn)
        if used["machines"]:
            raise HTTPException(409, f"Hatta {used['machines']} makine kayıtlı (pasifler dahil); önce onları "
                                     "başka hatta taşıyın ya da silin")
        if used["stations"]:
            raise HTTPException(409, f"Hatta {used['stations']} ortam istasyonu kayıtlı; hat silinemez")
        await conn.execute("DELETE FROM kpi_current WHERE scope = 'hat' AND ref = %s", (line_id,))
        await conn.execute("DELETE FROM kpi_history WHERE scope = 'hat' AND ref = %s", (line_id,))
        await conn.execute("DELETE FROM lines WHERE id = %s", (line_id,))
        await audit(conn, user, "sil", "hat", line_id, before, None)
    return {"id": line_id}


@router.post("/lines/{line_id}/activate")
async def activate_line(line_id: str, user=Depends(require("hat_yonet"))):
    async with pool.connection() as conn, conn.transaction():
        row = await fetch_one("UPDATE lines SET is_active = TRUE WHERE id = %s "
                              "RETURNING id, name, is_production, is_active", (line_id,), conn)
        if row is None:
            raise HTTPException(404, f"Hat bulunamadı: {line_id}")
        await audit(conn, user, "etkinlestir", "hat", line_id, None, row)
    await publish_catalog()
    return row


# ------------------------------------------------------------------------------------ kullanıcılar
RoleId = Literal["operator", "isletme_yoneticisi", "makine_muhendisi", "sistem_yoneticisi"]
USER_COLS = "id, email, full_name, role_id, is_active, created_at, last_login_at"


class UserUpdate(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    role_id: RoleId
    is_active: bool = True


class UserCreate(UserUpdate):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not EMAIL_RE.match(v):
            raise ValueError("Geçerli bir e-posta adresi girin")
        return v


class PasswordReset(BaseModel):
    new_password: str = Field(max_length=200)


def _check_password(pw: str) -> None:
    try:
        validate_password(pw)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


async def _ensure_admin_remains(conn) -> None:
    row = await fetch_one("SELECT COUNT(*) AS n FROM users WHERE role_id = 'sistem_yoneticisi' AND is_active",
                          conn=conn)
    if row["n"] == 0:
        raise HTTPException(409, "En az bir etkin sistem yöneticisi kalmalı")


@router.get("/roles")
async def roles(_=Depends(require("kullanici_yonet"))):
    return [{"id": k, "name": v} for k, v in ROLES.items()]


@router.get("/users")
async def list_users(_=Depends(require("kullanici_yonet"))):
    return await fetch(f"SELECT {USER_COLS} FROM users ORDER BY is_active DESC, full_name")


@router.post("/users", status_code=201)
async def create_user(body: UserCreate, user=Depends(require("kullanici_yonet"))):
    _check_password(body.password)
    try:
        async with pool.connection() as conn, conn.transaction():
            row = await fetch_one(
                f"INSERT INTO users (email, full_name, password_hash, role_id, is_active) VALUES (%s, %s, %s, %s, %s) "
                f"RETURNING {USER_COLS}",
                (body.email, body.full_name.strip(), hash_password(body.password), body.role_id, body.is_active), conn)
            await audit(conn, user, "olustur", "kullanici", str(row["id"]), None, row)
    except psycopg.errors.UniqueViolation as exc:
        raise HTTPException(409, "Bu e-posta adresiyle bir kullanıcı zaten var") from exc
    return row


@router.put("/users/{user_id}")
async def update_user(user_id: int, body: UserUpdate, user=Depends(require("kullanici_yonet"))):
    async with pool.connection() as conn, conn.transaction():
        before = await fetch_one(f"SELECT {USER_COLS} FROM users WHERE id = %s FOR UPDATE", (user_id,), conn)
        if before is None:
            raise HTTPException(404, "Kullanıcı bulunamadı")
        row = await fetch_one(f"UPDATE users SET full_name = %s, role_id = %s, is_active = %s WHERE id = %s "
                              f"RETURNING {USER_COLS}",
                              (body.full_name.strip(), body.role_id, body.is_active, user_id), conn)
        await _ensure_admin_remains(conn)   # son yöneticinin kendini kilitlemesini önler (işlem geri alınır)
        await audit(conn, user, "guncelle", "kullanici", str(user_id), before, row)
    return row


@router.post("/users/{user_id}/password")
async def reset_password(user_id: int, body: PasswordReset, user=Depends(require("kullanici_yonet"))):
    _check_password(body.new_password)
    async with pool.connection() as conn, conn.transaction():
        # Kullanıcının açık oturumları kapanır (sıfırlamanın sebebi çoğu zaman parolanın ele geçmesidir)
        row = await fetch_one("UPDATE users SET password_hash = %s, sessions_valid_after = now() WHERE id = %s "
                              "RETURNING id",
                              (hash_password(body.new_password), user_id), conn)
        if row is None:
            raise HTTPException(404, "Kullanıcı bulunamadı")
        await audit(conn, user, "parola_sifirla", "kullanici", str(user_id))
    return {"durum": "parola sifirlandi"}


# ------------------------------------------------------------------------------------ değişiklik kaydı
@router.get("/audit")
async def audit_log(
    entity: Literal["makine", "hat", "kullanici", "alarm_kurali", "tarife", "vardiya", "senaryo"] | None = None,
    entity_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    _=Depends(require("degisiklik_kaydi")),
):
    conds, params = ["action <> 'giris'"], {"limit": limit}
    if entity:
        conds.append("entity = %(entity)s")
        params["entity"] = entity
    if entity_id:
        conds.append("entity_id = %(entity_id)s")
        params["entity_id"] = entity_id
    return await fetch(f"SELECT * FROM audit_log WHERE {' AND '.join(conds)} ORDER BY time DESC LIMIT %(limit)s",
                       params)
