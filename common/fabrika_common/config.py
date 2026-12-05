"""Ortam değişkenlerinden ortak ayarlar ve bağlantı yardımcıları."""
from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")


def env(name: str, default: str | None = None) -> str:
    value = os.getenv(name, default)
    if value is None:
        raise RuntimeError(f"Ortam değişkeni eksik: {name}")
    return value


def env_float(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)).split("#")[0].strip())


def db_dsn() -> str:
    return (
        f"host={env('POSTGRES_HOST', 'localhost')} port={env('POSTGRES_PORT', '5432')} "
        f"dbname={env('POSTGRES_DB', 'fabrika')} user={env('POSTGRES_USER', 'fabrika')} "
        f"password={env('POSTGRES_PASSWORD', 'fabrika_dev_parola')}"
    )


def mqtt_settings() -> dict:
    return {
        "host": env("MQTT_HOST", "localhost"),
        "port": int(env("MQTT_PORT", "1883")),
        "username": os.getenv("MQTT_USER"),
        "password": os.getenv("MQTT_PASS"),
    }


def setup_logging(service: str) -> logging.Logger:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format=f"%(asctime)s [{service}] %(levelname)s %(message)s",
    )
    return logging.getLogger(service)


def retry(fn: Callable[[], T], what: str, log: logging.Logger, max_wait: float = 30.0) -> T:
    """Bağlantı kurulana kadar artan beklemeyle yeniden dener."""
    wait = 1.0
    while True:
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - her bağlantı hatasında yeniden dene
            log.warning("%s başarısız (%s); %.0f sn sonra yeniden denenecek", what, exc, wait)
            time.sleep(wait)
            wait = min(wait * 2, max_wait)
