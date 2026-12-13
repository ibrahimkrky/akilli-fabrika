"""Sanal fabrika simülatörü: ölçümleri MQTT (QoS 1) ile yayınlar.

Yayın sıklıkları (Rapor Tablo 3.7): enerji 1 sn (10 varlık), üretim 5 sn (8 makine), ortam 10 sn (4 istasyon).
Senaryolar 'kontrol/simulator' konusundan JSON komutla başlatılır (bkz. scripts/senaryo.py):
    {"senaryo": "asiri_yuk", "makine": "PRS-01", "sure_s": 120}
"""
from __future__ import annotations

import asyncio
import json
import math
import random
import time
from datetime import datetime, timedelta, timezone

import paho.mqtt.client as mqtt

from fabrika_common.catalog import Catalog, static_catalog
from fabrika_common.config import env_float, mqtt_settings, retry, setup_logging
from fabrika_common.schemas import SCHEMA_VERSION, format_ts
from fabrika_common.shifts import ShiftCalendar, default_names, factory_tz, parse_shifts, shift_at

from .model import MachineSim, SimParams

log = setup_logging("simulator")
CONTROL_TOPIC = "kontrol/simulator"
CATALOG_TOPIC = "kontrol/katalog"   # API tarafından yayınlanan kalıcı (retained) katalog
SHIFT_TOPIC = "kontrol/vardiya"     # API tarafından yayınlanan kalıcı vardiya takvimi
STATUS_TOPIC = "kontrol/simulator/durum"   # süren senaryolar (kalıcı); Yönetim → Senaryolar sekmesi okur
STATUS_EVERY_S = 5
# Senaryo -> Overrides alanı (süreli senaryolar)
TIMED = {"asiri_yuk": "overload_until", "ariza": "forced_fault_until", "uzun_bekleme": "forced_wait_until",
         "dusuk_guc_faktoru": "low_pf_until", "veri_kaybi": "silent_until", "bakim": "maintenance_until"}

SCENARIO_DEFAULT_S = {
    "asiri_yuk": 120,          # AR-01: %115 üzeri > 60 sn
    "ariza": 300,              # AR-02
    "uzun_bekleme": 35 * 60,   # AR-04: beklemede > 30 dk
    "dusuk_guc_faktoru": 7 * 60,  # AR-03: cos φ < 0,85 > 5 dk
    "veri_kaybi": 60,          # AR-05: 30 sn mesaj yok
    "bakim": 20 * 60,
    "bozuk_mesaj": 0,
    "normal": 0,
}


class Simulator:
    def __init__(self) -> None:
        self.params = SimParams(
            mtbf_s=env_float("SIM_MTBF_DAKIKA", 180) * 60,
            mttr_min_s=env_float("SIM_MTTR_MIN_DAKIKA", 4) * 60,
            mttr_max_s=env_float("SIM_MTTR_MAX_DAKIKA", 15) * 60,
            wait_interval_s=env_float("SIM_BEKLEME_ARASI_DAKIKA", 45) * 60,
            scrap_rate=env_float("SIM_FIRE_ORANI", 0.02),
        )
        # API'nin kalıcı takvim mesajı gelene kadar .env VARDIYALAR kullanılır
        self.shifts = ShiftCalendar.simple(default_names(parse_shifts()))
        self.tz = factory_tz()
        self.rng = random.Random()
        # API'nin kalıcı katalog mesajı gelene kadar tohum kataloğu kullanılır
        self.catalog = static_catalog()
        self.machines: dict[str, MachineSim] = {}
        self.published_state: dict[str, str] = {}   # makine -> son yayınlanan durum
        self.apply_catalog(self.catalog)
        self.seq: dict[str, int] = {}
        self.current_shift_start: datetime | None = None
        self.client = self._make_client()

    # ------------------------------------------------------------------ MQTT
    def _make_client(self) -> mqtt.Client:
        s = mqtt_settings()
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="fabrika-simulator")
        if s["username"]:
            client.username_pw_set(s["username"], s["password"])
        # Broker kısa süre erişilemezse mesajlar istemcide kuyruklanır.
        client.max_queued_messages_set(50_000)
        client.on_connect = self._on_connect
        client.on_message = self._on_control
        client.reconnect_delay_set(1, 30)
        retry(lambda: client.connect(s["host"], s["port"], keepalive=30), "MQTT bağlantısı", log)
        client.loop_start()
        return client

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            log.error("MQTT bağlantısı reddedildi: %s", reason_code)
            return
        log.info("MQTT aracısına bağlanıldı")
        client.subscribe([(CONTROL_TOPIC, 1), (CATALOG_TOPIC, 1), (SHIFT_TOPIC, 1)])

    def _on_control(self, client, userdata, msg) -> None:
        if msg.topic == CATALOG_TOPIC:
            try:
                self.apply_catalog(Catalog.from_dict(json.loads(msg.payload)))
            except Exception as exc:  # noqa: BLE001
                log.warning("Geçersiz katalog mesajı: %s", exc)
            return
        if msg.topic == SHIFT_TOPIC:
            try:
                cal = ShiftCalendar.from_dict(json.loads(msg.payload))
                if cal != self.shifts:
                    self.shifts = cal
                    log.info("Vardiya takvimi güncellendi: %d plan sürümü, %d çalışılmayan gün",
                             len(cal.versions), len(cal.holidays))
            except Exception as exc:  # noqa: BLE001
                log.warning("Geçersiz vardiya takvimi mesajı: %s", exc)
            return
        try:
            cmd = json.loads(msg.payload)
            self.apply_scenario(cmd["senaryo"], cmd.get("makine"), cmd.get("sure_s"))
        except Exception as exc:  # noqa: BLE001
            log.warning("Geçersiz senaryo komutu %r: %s", msg.payload[:200], exc)

    def apply_catalog(self, catalog: Catalog) -> None:
        """Yönetim sayfasındaki değişiklikleri uygular: yeni makineler veri üretmeye başlar, pasifleştirilenler
        durur; parametresi değişen makine durumunu ve sayaçlarını koruyarak yeni değerlerle devam eder."""
        added, removed = set(catalog.machines) - set(self.machines), set(self.machines) - set(catalog.machines)
        for code in removed:
            del self.machines[code]
        for code, spec in catalog.machines.items():
            if code in self.machines:
                self.machines[code].spec = spec
            else:
                self.machines[code] = MachineSim(spec, self.params, random.Random(self.rng.random()))
        self.catalog = catalog
        if added or removed:
            log.info("Katalog uygulandı: %d makine, %d istasyon (eklenen: %s, çıkarılan: %s)",
                     len(self.machines), len(catalog.stations), sorted(added) or "-", sorted(removed) or "-")

    def apply_scenario(self, name: str, machine: str | None, duration: float | None) -> None:
        if name not in SCENARIO_DEFAULT_S:
            raise ValueError(f"Bilinmeyen senaryo: {name}")
        if machine and machine.upper() not in self.machines:
            raise ValueError(f"Bilinmeyen makine: {machine}")
        targets = [self.machines[machine.upper()]] if machine else list(self.machines.values())
        until = time.monotonic() + float(duration if duration is not None else SCENARIO_DEFAULT_S[name])
        for sim in targets:
            o = sim.overrides
            if name == "normal":
                sim.clear_scenarios(time.monotonic())
            elif name == "asiri_yuk":
                o.overload_until = until
            elif name == "ariza":
                o.forced_fault_until = until
            elif name == "uzun_bekleme":
                o.forced_wait_until = until
            elif name == "dusuk_guc_faktoru":
                o.low_pf_until = until
            elif name == "veri_kaybi":
                o.silent_until = until
            elif name == "bakim":
                o.maintenance_until = until
            elif name == "bozuk_mesaj":
                o.corrupt_next = True
        log.info("Senaryo uygulandı: %s -> %s", name, machine or "tüm makineler")
        self.publish_status()

    def publish_status(self) -> None:
        """Süren senaryoları bitiş zamanlarıyla (UTC) kalıcı mesaj olarak yayınlar."""
        mono, now = time.monotonic(), datetime.now(timezone.utc)
        active = []
        for code, sim in sorted(self.machines.items()):
            for name, attr in TIMED.items():
                left = getattr(sim.overrides, attr) - mono
                if left > 0:
                    active.append({"senaryo": name, "makine": code, "kalan_s": round(left),
                                   "bitis": format_ts(now + timedelta(seconds=left))})
        self.client.publish(STATUS_TOPIC, json.dumps({"ts": format_ts(now), "aktif": active}, ensure_ascii=False),
                            qos=1, retain=True)

    def _next_seq(self, topic: str) -> int:
        self.seq[topic] = self.seq.get(topic, -1) + 1
        return self.seq[topic]

    def publish(self, topic: str, payload: dict) -> None:
        payload = {"v": SCHEMA_VERSION, "ts": payload.pop("ts"), "seq": self._next_seq(topic), **payload}
        self.client.publish(topic, json.dumps(payload, ensure_ascii=False), qos=1)

    # ------------------------------------------------------------------ döngü
    async def run(self) -> None:
        log.info("Simülasyon başladı: %d makine, %d istasyon, vardiyalar=%s",
                 len(self.machines), len(self.catalog.stations),
                 ", ".join(f"{s.name} {s.hours}" for s in self.shifts.versions[-1].shifts))
        tick = 0
        start = time.monotonic()
        last = start
        while True:
            # Duvar saatine hizalı 1 sn adım (kayma birikmez)
            next_at = start + tick + 1
            await asyncio.sleep(max(0.0, next_at - time.monotonic()))
            tick += 1
            mono = time.monotonic()
            dt = mono - last
            last = mono
            self.step(mono, dt, tick)

    def step(self, mono: float, dt: float, tick: int) -> None:
        now = datetime.now(timezone.utc)
        ts = format_ts(now)
        shift = shift_at(now, self.shifts, self.tz)
        if shift.active and shift.start != self.current_shift_start:
            for sim in list(self.machines.values()):
                sim.reset_counters()
            self.current_shift_start = shift.start
            log.info("Vardiya başladı: %s", shift.label(self.tz))
        local = now.astimezone(self.tz)
        hour_local = local.hour + local.minute / 60

        for sim in list(self.machines.values()):
            reading = sim.step(mono, dt, shift.active, hour_local)
            if mono < sim.overrides.silent_until:
                continue  # veri kaybı senaryosu
            base = f"fabrika/{sim.spec.line}/{sim.spec.topic_code}"
            if sim.overrides.corrupt_next:
                sim.overrides.corrupt_next = False
                self.client.publish(f"{base}/enerji", '{"v": 1, "ts": "dun", "guc_kw": "yuksek"', qos=1)
                continue
            self.publish(f"{base}/enerji", {
                "ts": ts,
                "voltaj_v": reading.voltage,
                "akim_a": reading.current,
                "guc_kw": reading.power_kw,
                "reaktif_kvar": reading.reactive_kvar,
                "guc_faktoru": reading.power_factor,
                "enerji_kwh": reading.energy_kwh,
            })
            # Üretim mesajı 5 sn'de bir ve durum değiştiği anda (arıza alarmı periyodu beklemez)
            changed = self.published_state.get(sim.spec.code) != sim.state
            if sim.spec.is_production and (tick % 5 == 0 or changed):
                self.published_state[sim.spec.code] = sim.state
                self.publish(f"{base}/uretim", {
                    "ts": ts,
                    "durum": sim.state,
                    "adet_iyi": sim.good,
                    "adet_fire": sim.scrap,
                    "cevrim_s": sim.last_cycle_s,
                })

        if tick % 10 == 0:
            self.publish_ambient(ts, hour_local, shift.active)
        if tick % STATUS_EVERY_S == 0:
            self.publish_status()

    def publish_ambient(self, ts: str, hour_local: float, active: bool) -> None:
        for station, line in list(self.catalog.stations.items()):
            line_power = sum(s.power_kw for s in list(self.machines.values()) if s.spec.line == line)
            daily = math.sin(math.pi * min(max((hour_local - 6) / 14, 0), 1))
            temp = 21.5 + 3.0 * daily + line_power / 60 + self.rng.gauss(0, 0.15)
            hum = 47 - 5 * daily + self.rng.gauss(0, 0.6)
            co2 = (650 if active else 430) + line_power * 1.5 + self.rng.gauss(0, 12)
            self.publish(f"fabrika/{line}/{station}/ortam", {
                "ts": ts,
                "sicaklik_c": round(temp, 1),
                "nem_yuzde": round(hum, 1),
                "co2_ppm": round(co2),
            })


def main() -> None:
    sim = Simulator()
    asyncio.run(sim.run())


if __name__ == "__main__":
    main()
