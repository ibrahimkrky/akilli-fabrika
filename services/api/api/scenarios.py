"""Simülasyon senaryoları (Rapor Tablo 3.8): arayüzden başlatma ve süren senaryoların izlenmesi.

* Komut 'kontrol/simulator' konusuna gönderilir (scripts/senaryo.py ile aynı biçim).
* Simülatör süren senaryoları 'kontrol/simulator/durum' konusuna kalıcı mesaj olarak 5 sn'de bir yayınlar;
  API son durumu bellekte tutar (live.hub.sim_status).
* Senaryo başlatma değişiklik kaydına yazılır (kim, ne zaman, hangi makinede).
* Yalnızca makine mühendisi ve sistem yöneticisi başlatabilir: senaryolar alarm ve e-posta üretir.
"""
from __future__ import annotations

import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .auth import current_user, require
from .db import audit, fetch, fetch_one, pool
from .live import hub

router = APIRouter(prefix="/api/v1/scenarios", tags=["senaryolar"], dependencies=[Depends(current_user)])
TOPIC = "kontrol/simulator"
STATUS_STALE_S = 15

# Simülatördeki SCENARIO_DEFAULT_S ile aynı varsayılanlar
SCENARIOS = [
    {"id": "asiri_yuk", "name": "Aşırı yük", "alarm": "AR-01", "default_s": 120, "max_s": 3600,
     "description": "Güç nominal değerin yaklaşık %120'sine çıkar; 60 sn sonra AR-01 (kritik) açılır."},
    {"id": "ariza", "name": "Arıza", "alarm": "AR-02", "default_s": 300, "max_s": 3600,
     "description": "Makine arıza durumuna geçer, üretim durur; AR-02 (kritik) hemen açılır."},
    {"id": "dusuk_guc_faktoru", "name": "Düşük güç faktörü", "alarm": "AR-03", "default_s": 420, "max_s": 3600,
     "description": "Çalışırken cos φ ≈ 0,80; 5 dk sonra AR-03 (uyarı) açılır."},
    {"id": "uzun_bekleme", "name": "Uzun bekleme", "alarm": "AR-04", "default_s": 2100, "max_s": 7200,
     "description": "Makine vardiya içinde beklemede kalır; 30 dk sonra AR-04 (uyarı) açılır."},
    {"id": "veri_kaybi", "name": "Veri kaybı", "alarm": "AR-05", "default_s": 60, "max_s": 3600,
     "description": "Makine mesaj göndermez; 30 sn sonra AR-05 (kritik) açılır."},
    {"id": "bakim", "name": "Planlı bakım", "alarm": None, "default_s": 1200, "max_s": 14400,
     "description": "Makine bakım durumuna geçer; duruş OEE'de kullanılabilirliği düşürür, alarm açılmaz."},
    {"id": "bozuk_mesaj", "name": "Bozuk mesaj", "alarm": None, "default_s": 0, "max_s": 0,
     "description": "Bir adet geçersiz enerji mesajı gönderilir; veri alma servisi reddeder (FR-03)."},
    {"id": "normal", "name": "Normale dön", "alarm": None, "default_s": 0, "max_s": 0,
     "description": "Seçilen makinedeki (ya da tüm makinelerdeki) süren senaryoları bitirir."},
]
BY_ID = {s["id"]: s for s in SCENARIOS}
ScenarioId = Literal["asiri_yuk", "ariza", "dusuk_guc_faktoru", "uzun_bekleme", "veri_kaybi", "bakim",
                     "bozuk_mesaj", "normal"]


@router.get("")
async def list_scenarios():
    """Senaryo kataloğu, süren senaryolar ve son başlatılanlar."""
    status = hub.sim_status
    age = time.time() - hub.sim_status_at if hub.sim_status_at else None
    history = await fetch("""
        SELECT a.time, a.entity_id, a.after, u.full_name AS user_name
        FROM audit_log a LEFT JOIN users u ON u.id = a.user_id
        WHERE a.entity = 'senaryo' ORDER BY a.time DESC LIMIT 20""")
    return {
        "scenarios": SCENARIOS,
        "simulator": {"connected": age is not None and age < STATUS_STALE_S,
                      "last_seen_s": round(age, 1) if age is not None else None},
        "active": (status or {}).get("aktif", []) if age is not None and age < STATUS_STALE_S else [],
        "history": history,
    }


class ScenarioIn(BaseModel):
    senaryo: ScenarioId
    makine: str | None = Field(None, description="Makine kodu; boşsa tüm etkin makineler")
    sure_s: int | None = Field(None, ge=10, description="Süre (sn); boşsa senaryonun varsayılanı")


@router.post("", status_code=202)
async def start_scenario(body: ScenarioIn, user=Depends(require("senaryo_baslat"))):
    """Senaryoyu simülatöre gönderir. Simülatör komutu ~1 sn içinde uygular."""
    spec = BY_ID[body.senaryo]
    if body.sure_s is not None and (spec["max_s"] == 0 or body.sure_s > spec["max_s"]):
        raise HTTPException(422, f"{spec['name']} için süre en fazla {spec['max_s']} sn olabilir"
                            if spec["max_s"] else f"{spec['name']} süre almaz")
    machine = body.makine.upper() if body.makine else None
    if machine:
        row = await fetch_one("SELECT id, is_active FROM machines WHERE id = %s", (machine,))
        if row is None or not row["is_active"]:
            raise HTTPException(422, f"Etkin makine bulunamadı: {machine}")
    cmd = {"senaryo": body.senaryo}
    if machine:
        cmd["makine"] = machine
    if body.sure_s is not None:
        cmd["sure_s"] = body.sure_s
    try:
        hub.publish(TOPIC, cmd)
    except RuntimeError as exc:
        raise HTTPException(503, "MQTT bağlantısı yok; senaryo gönderilemedi") from exc
    duration = body.sure_s if body.sure_s is not None else spec["default_s"]
    async with pool.connection() as conn, conn.transaction():
        await audit(conn, user, "baslat", "senaryo", body.senaryo, None,
                    {"makine": machine or "tümü", "sure_s": duration})
    return {"sent": cmd, "duration_s": duration}
