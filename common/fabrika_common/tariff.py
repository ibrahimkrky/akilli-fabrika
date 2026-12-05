"""Tarife dilimleri (Rapor 3.6.2): yerel saat aralıkları ve doğrulama.

Bir dilim [başlangıç, bitiş) aralığıdır; başlangıç ≥ bitiş ise gece yarısını geçer (ör. gece 22:00–06:00).
Dilimler günün 24 saatini boşluksuz ve çakışmasız kapsamalıdır; aksi hâlde bir kısım enerji ya hiç
fiyatlanmaz ya da iki kez fiyatlanır. Aynı kural maliyet sorgusunda (queries.COST_BUCKETED) SQL ile uygulanır.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import time


@dataclass(frozen=True)
class Period:
    id: str
    start: time
    end: time

    def contains(self, t: time) -> bool:
        if self.start < self.end:
            return self.start <= t < self.end
        return t >= self.start or t < self.end


def _minute(t: time) -> int:
    return t.hour * 60 + t.minute


def validate_periods(periods: list[Period]) -> None:
    """24 saati dakika çözünürlüğünde tam bir kez kapsamıyorsa ValueError."""
    if not periods:
        raise ValueError("En az bir tarife dilimi gerekli")
    owner: list[str | None] = [None] * 1440
    for p in periods:
        if p.start.second or p.end.second or p.start.microsecond or p.end.microsecond:
            raise ValueError(f"{p.id}: saatler dakika hassasiyetinde olmalı")
        if p.start == p.end:
            raise ValueError(f"{p.id}: başlangıç ve bitiş aynı olamaz")
        m, end = _minute(p.start), _minute(p.end)
        while m != end:
            if owner[m] is not None:
                raise ValueError(f"{p.id} ile {owner[m]} çakışıyor ({m // 60:02d}:{m % 60:02d})")
            owner[m] = p.id
            m = (m + 1) % 1440
    gaps = [m for m, o in enumerate(owner) if o is None]
    if gaps:
        raise ValueError(f"Hiçbir dilime ait olmayan saatler var (ilk boşluk {gaps[0] // 60:02d}:{gaps[0] % 60:02d})")


def period_at(t: time, periods: list[Period]) -> str:
    for p in periods:
        if p.contains(t):
            return p.id
    raise ValueError(f"{t} hiçbir dilime ait değil")
