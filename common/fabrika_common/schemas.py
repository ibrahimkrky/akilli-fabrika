"""Mesaj sözleşmesi (Rapor Bölüm 3.4.3) — şema sürümü v1.

Konu kalıbı:  fabrika/{hat}/{makine|istasyon}/{enerji|uretim|ortam}
Yardımcı sistemler için {hat} = 'yardimci' (ör. fabrika/yardimci/kmp01/enerji).

Rapora göre eklemeler (Sprint 1'de sözleşme dondurulmadan önce):
  * ts milisaniye hassasiyetli UTC zaman damgasıdır (ör. 2026-11-02T09:15:04.123Z)
  * seq: yayıncının her konu için artan sıra numarası (kayıp/tekrar tespiti)
  * guc_faktoru, güç 0 iken (arıza/bakım/kapalı) null olabilir
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .catalog import Catalog, MachineSpec, static_catalog

SCHEMA_VERSION = 1
MACHINE_STATES = ("calisiyor", "beklemede", "ariza", "bakim", "kapali")
MachineState = Literal["calisiyor", "beklemede", "ariza", "bakim", "kapali"]


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")

    v: Literal[1]
    ts: datetime
    seq: int = Field(ge=0)

    @field_validator("ts")
    @classmethod
    def _tz_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("ts saat dilimi içermeli (UTC, 'Z' ile)")
        return value


class EnerjiMsg(_Base):
    voltaj_v: float = Field(ge=0, le=1000)
    akim_a: float = Field(ge=0, le=5000)
    guc_kw: float = Field(ge=0, le=1000)
    reaktif_kvar: float = Field(ge=0, le=1000)
    guc_faktoru: float | None = Field(default=None, ge=0, le=1)
    enerji_kwh: float = Field(ge=0)


class UretimMsg(_Base):
    durum: MachineState
    adet_iyi: int = Field(ge=0)
    adet_fire: int = Field(ge=0)
    cevrim_s: float | None = Field(default=None, ge=0)


class OrtamMsg(_Base):
    sicaklik_c: float = Field(ge=-40, le=85)
    nem_yuzde: float = Field(ge=0, le=100)
    co2_ppm: float = Field(ge=0, le=10000)


Payload = Union[EnerjiMsg, UretimMsg, OrtamMsg]
MSG_MODELS: dict[str, type[_Base]] = {"enerji": EnerjiMsg, "uretim": UretimMsg, "ortam": OrtamMsg}


class MessageError(ValueError):
    """Konu ya da içerik sözleşmeye uymuyor."""


@dataclass(frozen=True)
class ParsedTopic:
    line: str
    device: str                 # konu kodu: 'prs01' veya 'ist01'
    msg_type: str               # enerji | uretim | ortam
    machine: MachineSpec | None  # ortam mesajlarında None


class UnknownDeviceError(MessageError):
    """Konudaki makine/istasyon katalogda yok (yeni eklenmiş olabilir; katalog yenilenip tekrar denenir)."""


def parse_topic(topic: str, catalog: Catalog | None = None) -> ParsedTopic:
    catalog = catalog or static_catalog()
    parts = topic.split("/")
    if len(parts) != 4 or parts[0] != "fabrika":
        raise MessageError(f"Konu kalıba uymuyor: {topic!r}")
    _, line, device, msg_type = parts
    if msg_type not in MSG_MODELS:
        raise MessageError(f"Bilinmeyen veri tipi: {msg_type!r}")
    if msg_type == "ortam":
        if catalog.stations.get(device) != line:
            raise UnknownDeviceError(f"Bilinmeyen veya pasif ortam istasyonu: {line}/{device}")
        return ParsedTopic(line, device, msg_type, None)
    machine = catalog.by_topic.get(device)
    if machine is None or machine.line != line:
        raise UnknownDeviceError(f"Bilinmeyen veya pasif makine: {line}/{device}")
    if msg_type == "uretim" and not machine.is_production:
        raise MessageError(f"{machine.code} üretim verisi yayınlamaz")
    return ParsedTopic(line, device, msg_type, machine)


def parse_message(topic: str, raw: bytes | str, catalog: Catalog | None = None) -> tuple[ParsedTopic, Payload]:
    """Konuyu ve JSON içeriği doğrular; hata durumunda MessageError fırlatır."""
    parsed = parse_topic(topic, catalog)
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise MessageError(f"Geçersiz JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise MessageError("İçerik bir JSON nesnesi olmalı")
    try:
        payload = MSG_MODELS[parsed.msg_type].model_validate(data)
    except ValidationError as exc:
        errors = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        raise MessageError(f"Şema hatası: {errors}") from exc
    return parsed, payload


def format_ts(dt: datetime) -> str:
    """UTC, milisaniye hassasiyetli ISO-8601 ('...T09:15:04.123Z')."""
    u = dt.astimezone(timezone.utc)
    return u.strftime("%Y-%m-%dT%H:%M:%S.") + f"{u.microsecond // 1000:03d}Z"
