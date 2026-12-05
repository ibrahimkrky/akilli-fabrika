"""Alarm kural motoru (Rapor 3.6.3, Tablo 3.10). Veritabanından bağımsızdır; birim testleri buna yöneliktir.

Motor ölçümleri mesaj zamanına göre sırayla işler ve 'aç' / 'kapat' olayları üretir:

  AR-01  P / P_nom > açılma eşiği, süre boyunca kesintisiz       kapanma: P / P_nom < kapanma eşiği
  AR-02  durum = ariza                                           kapanma: durum değişir
  AR-03  cos φ < açılma eşiği, YALNIZCA 'calisiyor' iken         kapanma: cos φ ≥ kapanma eşiği
  AR-04  durum = beklemede, süre boyunca                         kapanma: durum değişir
  AR-05  süre boyunca makineden hiç mesaj yok                    kapanma: mesaj yeniden gelir

Histerezis: açılma ve kapanma eşikleri farklıdır; ikisinin arasında alarm olduğu gibi kalır.
Süre, koşulun sağlandığı ardışık örnekler arasındaki zaman toplanarak ölçülür. İki örnek arasındaki
boşluk en fazla GAP_CAP_S kadar sayılır, böylece veri kaybı süresi koşulun sürdüğü kabul edilmez.
AR-03'te makine çalışmıyorken gelen örnekler yok sayılır: süre sıfırlanmaz, ilerlemez, alarm kapanmaz.
Durum bilgisi göndermeyen yardımcı sistemler sürekli çalışıyor kabul edilir.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

GAP_CAP_S = {"enerji": 5.0, "uretim": 15.0}   # mesaj aralıkları: enerji 1 sn, üretim 5 sn


# Kapanış nedeninde kullanıcıya gösterilen durum adları (Rapor Tablo 3.3)
STATUS_TR = {"calisiyor": "çalışıyor", "beklemede": "beklemede", "ariza": "arıza", "bakim": "bakım", "kapali": "kapalı"}


@dataclass(frozen=True)
class Rule:
    id: str
    name: str
    severity: str
    open_threshold: float | None
    close_threshold: float | None
    duration_s: float
    enabled: bool = True


@dataclass(frozen=True)
class MachineInfo:
    id: str
    nominal_kw: float
    has_state: bool          # üretim mesajı (durum) gönderiyor mu


@dataclass(frozen=True)
class AlarmEvent:
    kind: str                # 'ac' | 'kapat'
    rule_id: str
    machine_id: str
    time: datetime
    value: float | None
    message: str


class _Timer:
    """Koşulun kesintisiz sürdüğü toplam süre."""

    __slots__ = ("acc", "last")

    def __init__(self) -> None:
        self.acc = 0.0
        self.last: datetime | None = None

    def update(self, ts: datetime, cond: bool, cap: float) -> float:
        if not cond:
            self.reset()
            return 0.0
        if self.last is not None and ts > self.last:
            self.acc += min((ts - self.last).total_seconds(), cap)
        self.last = ts if self.last is None else max(self.last, ts)
        return self.acc

    def reset(self) -> None:
        self.acc, self.last = 0.0, None


def _dur(s: float) -> str:
    return f"{s / 60:g} dk" if s >= 120 and s % 60 == 0 else f"{s:g} sn"


def _longer_than(s: float) -> str:
    """'5 dk'dan uzun', '30 sn'den uzun' (Türkçe ünlü uyumu)"""
    text = _dur(s)
    return f"{text}'{'dan' if text.endswith('dk') else 'den'} uzun"


def _n(x: float, digits: int) -> str:
    return f"{x:.{digits}f}".replace(".", ",")


class AlarmEngine:
    def __init__(self) -> None:
        self.rules: dict[str, Rule] = {}
        self.machines: dict[str, MachineInfo] = {}
        self.active: dict[tuple[str, str], datetime] = {}     # (kural, makine) -> açılma zamanı
        self.state: dict[str, str] = {}                        # makine -> son bildirilen durum
        self.last_seen: dict[str, datetime] = {}
        self._timers: dict[tuple[str, str], _Timer] = defaultdict(_Timer)

    # ------------------------------------------------------------------ yapılandırma
    def restore(self, rule_id: str, machine_id: str, opened_at: datetime) -> None:
        """Veritabanında açık duran alarmı motora tanıt (yeniden başlatma)."""
        self.active[(rule_id, machine_id)] = opened_at

    def set_rules(self, rules: dict[str, Rule], now: datetime) -> list[AlarmEvent]:
        self.rules = rules
        events = []
        for (rid, mid) in list(self.active):
            if rid not in rules or not rules[rid].enabled:
                events += self._close(rid, mid, now, None, "Kural devre dışı bırakıldı", force=True)
        for key in [k for k in self._timers if k[0] not in rules or not rules[k[0]].enabled]:
            del self._timers[key]
        return events

    def set_machines(self, machines: dict[str, MachineInfo], now: datetime) -> list[AlarmEvent]:
        events = []
        for (rid, mid) in list(self.active):
            if mid not in machines:
                events += self._close(rid, mid, now, None, "Makine pasifleştirildi", force=True)
        for mid in set(self.machines) - set(machines):
            self.state.pop(mid, None)
            self.last_seen.pop(mid, None)
            for key in [k for k in self._timers if k[1] == mid]:
                del self._timers[key]
        for mid in machines:
            # Yeni makineye (ve motorun ilk açılışına) bir AR-05 süresi kadar tolerans
            self.last_seen.setdefault(mid, now)
        self.machines = machines
        return events

    # ------------------------------------------------------------------ ölçümler
    def energy(self, mid: str, ts: datetime, power_kw: float | None, pf: float | None) -> list[AlarmEvent]:
        m = self.machines.get(mid)
        if m is None:
            return []
        events = self._seen(mid, ts)
        cap = GAP_CAP_S["enerji"]

        r = self._rule("AR-01")
        if r and power_kw is not None and m.nominal_kw > 0:
            ratio = power_kw / m.nominal_kw
            if (r.id, mid) in self.active:
                if ratio < r.close_threshold:
                    events += self._close(r.id, mid, ts, ratio,
                                          f"Güç %{ratio * 100:.0f} P_nom değerine indi (kapanma eşiği %{r.close_threshold * 100:.0f})")
            elif self._timers[(r.id, mid)].update(ts, ratio > r.open_threshold, cap) >= r.duration_s \
                    and ratio > r.open_threshold:
                events += self._open(r, mid, ts, ratio,
                                     f"Güç %{ratio * 100:.0f} P_nom ({_n(power_kw, 1)} / {_n(m.nominal_kw, 1)} kW): "
                                     f"%{r.open_threshold * 100:.0f} eşiği {_longer_than(r.duration_s)} süre aşıldı")

        r = self._rule("AR-03")
        running = (self.state.get(mid) if m.has_state else "calisiyor") == "calisiyor"
        if r and pf is not None and running:
            if (r.id, mid) in self.active:
                if pf >= r.close_threshold:
                    events += self._close(r.id, mid, ts, pf, f"Güç faktörü {_n(pf, 2)} değerine yükseldi (kapanma eşiği {_n(r.close_threshold, 2)})")
            elif self._timers[(r.id, mid)].update(ts, pf < r.open_threshold, cap) >= r.duration_s \
                    and pf < r.open_threshold:
                events += self._open(r, mid, ts, pf,
                                     f"Güç faktörü {_n(pf, 2)}: çalışırken {_longer_than(r.duration_s)} süre "
                                     f"{_n(r.open_threshold, 2)} altında")
        return events

    def production(self, mid: str, ts: datetime, status: str) -> list[AlarmEvent]:
        if mid not in self.machines:
            return []
        events = self._seen(mid, ts)
        self.state[mid] = status
        events += self._state_rule("AR-02", mid, ts, status, "ariza", "Makine arızada")
        events += self._state_rule("AR-04", mid, ts, status, "beklemede", "Makine vardiya içinde beklemede")
        return events

    def tick(self, now: datetime) -> list[AlarmEvent]:
        """AR-05: mesaj gelmeyen makineler. Periyodik çağrılır."""
        r = self._rule("AR-05")
        if r is None:
            return []
        events = []
        for mid, seen in self.last_seen.items():
            age = (now - seen).total_seconds()
            if age > r.duration_s and (r.id, mid) not in self.active:
                events += self._open(r, mid, seen + timedelta(seconds=r.duration_s), age,
                                     f"{_longer_than(r.duration_s)} süredir mesaj alınamıyor")
        return events

    # ------------------------------------------------------------------ yardımcılar
    def _rule(self, rid: str) -> Rule | None:
        r = self.rules.get(rid)
        return r if r is not None and r.enabled else None

    def _seen(self, mid: str, ts: datetime) -> list[AlarmEvent]:
        prev = self.last_seen.get(mid)
        self.last_seen[mid] = ts if prev is None else max(prev, ts)
        if ("AR-05", mid) in self.active:
            gap = (ts - prev).total_seconds() if prev else None
            return self._close("AR-05", mid, ts, gap, "Mesaj yeniden alındı")
        return []

    def _state_rule(self, rid: str, mid: str, ts: datetime, status: str, target: str, text: str) -> list[AlarmEvent]:
        r = self._rule(rid)
        if r is None:
            return []
        cond = status == target
        if (rid, mid) in self.active:
            return [] if cond else self._close(rid, mid, ts, None, f"Durum değişti: {STATUS_TR.get(status, status)}")
        held = self._timers[(rid, mid)].update(ts, cond, GAP_CAP_S["uretim"])
        if cond and held >= r.duration_s:
            suffix = f" ({_longer_than(r.duration_s)} süredir)" if r.duration_s else ""
            return self._open(r, mid, ts, held, text + suffix)
        return []

    def _open(self, r: Rule, mid: str, ts: datetime, value: float | None, message: str) -> list[AlarmEvent]:
        key = (r.id, mid)
        if key in self.active:
            return []
        self.active[key] = ts
        return [AlarmEvent("ac", r.id, mid, ts, value, message)]

    def _close(self, rid: str, mid: str, ts: datetime, value: float | None, reason: str,
               force: bool = False) -> list[AlarmEvent]:
        key = (rid, mid)
        opened = self.active.get(key)
        # Yeniden başlatmada geriye dönük işlenen eski örnekler, sonradan açılmış alarmı kapatamaz
        if opened is None or (not force and ts <= opened):
            return []
        del self.active[key]
        self._timers.pop(key, None)
        return [AlarmEvent("kapat", rid, mid, max(ts, opened), value, reason)]
