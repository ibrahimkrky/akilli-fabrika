"""Canlı veri yolu: WebSocket istemcilerine iki kaynaktan gelen mesajları yayınlar.

* 'dogrulanmis/#' MQTT konusu: doğrulanmış ölçümler (FR-05)
* PostgreSQL 'alarm' kanalı (LISTEN/NOTIFY): alarm açıldı / kapandı / onaylandı olayları, {"tip": "alarm", ...}
  Olay, kaydı yazan işlem tamamlandığında gelir; ekrandaki alarm her zaman veritabanında da vardır.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time

from collections.abc import Awaitable, Callable

import paho.mqtt.client as mqtt
import psycopg
from fastapi import WebSocket

from fabrika_common.config import db_dsn, mqtt_settings

log = logging.getLogger("api.live")


SIM_STATUS_TOPIC = "kontrol/simulator/durum"


class LiveHub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self.loop: asyncio.AbstractEventLoop | None = None
        self.queue: asyncio.Queue[str] | None = None
        self.client: mqtt.Client | None = None
        self._tasks: list[asyncio.Task] = []
        # Her MQTT (yeniden) bağlantısında çalışır: ör. kalıcı katalog mesajını yeniden yayınla
        self.on_connected: Callable[[], Awaitable[None]] | None = None
        # Simülatörün son senaryo durumu (kontrol/simulator/durum) ve alındığı an
        self.sim_status: dict | None = None
        self.sim_status_at: float | None = None

    # ---------------------------------------------------------------- yaşam döngüsü
    async def start(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.queue = asyncio.Queue(maxsize=10_000)
        s = mqtt_settings()
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="fabrika-api-live")
        if s["username"]:
            client.username_pw_set(s["username"], s["password"])
        client.on_connect = self._on_connect
        client.on_message = self._on_mqtt
        client.reconnect_delay_set(1, 30)
        client.connect_async(s["host"], s["port"], keepalive=30)
        client.loop_start()
        self.client = client
        self._tasks = [asyncio.create_task(self._broadcast_loop()), asyncio.create_task(self._listen_alarms())]

    async def stop(self) -> None:
        if self.client:
            self.client.loop_stop()
            self.client.disconnect()
        for task in self._tasks:
            task.cancel()

    def publish(self, topic: str, payload: dict, retain: bool = False) -> None:
        if self.client is None:
            raise RuntimeError("MQTT istemcisi hazır değil")
        self.client.publish(topic, json.dumps(payload, ensure_ascii=False), qos=1, retain=retain)

    # ---------------------------------------------------------------- MQTT -> kuyruk
    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            log.error("MQTT bağlantısı reddedildi: %s", reason_code)
            return
        log.info("Canlı veri için MQTT'ye bağlanıldı")
        client.subscribe([("dogrulanmis/#", 0), (SIM_STATUS_TOPIC, 1)])
        if self.on_connected and self.loop:
            asyncio.run_coroutine_threadsafe(self._run_hook(), self.loop)

    async def _run_hook(self) -> None:
        try:
            await self.on_connected()
        except Exception:  # noqa: BLE001
            log.exception("Bağlantı sonrası işlem başarısız")

    def _on_mqtt(self, client, userdata, msg) -> None:
        text = msg.payload.decode("utf-8", errors="replace")
        if msg.topic == SIM_STATUS_TOPIC:
            try:
                self.sim_status, self.sim_status_at = json.loads(text), time.time()
            except ValueError:
                log.warning("Geçersiz simülatör durumu")
            return
        assert self.loop and self.queue
        self.loop.call_soon_threadsafe(self._enqueue, text)

    def _enqueue(self, text: str) -> None:
        assert self.queue
        if self.queue.full():
            self.queue.get_nowait()   # yavaş istemcide en eskiyi at (canlı veri)
        self.queue.put_nowait(text)

    # ---------------------------------------------------------------- PostgreSQL NOTIFY -> kuyruk
    async def _listen_alarms(self) -> None:
        delay = 1.0
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(db_dsn(), autocommit=True) as conn:
                    await conn.execute("LISTEN alarm")
                    log.info("Alarm olayları dinleniyor (LISTEN alarm)")
                    delay = 1.0
                    async for note in conn.notifies():
                        event = json.loads(note.payload)
                        event["tip"] = "alarm"
                        self._enqueue(json.dumps(event, ensure_ascii=False))
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - yeniden bağlan
                log.warning("Alarm dinleyicisi koptu: %s; %.0f sn sonra yeniden denenecek", exc, delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30)

    # ---------------------------------------------------------------- kuyruk -> WebSocket
    async def _broadcast_loop(self) -> None:
        assert self.queue
        while True:
            first = await self.queue.get()
            batch = [first]
            # Aynı anda gelen mesajları tek çerçevede gönder (her saniye ~10 enerji mesajı)
            while not self.queue.empty() and len(batch) < 500:
                batch.append(self.queue.get_nowait())
            frame = "[" + ",".join(batch) + "]"
            dead = []
            for ws in list(self.clients):
                try:
                    await asyncio.wait_for(ws.send_text(frame), timeout=2)
                except Exception:  # noqa: BLE001
                    dead.append(ws)
            for ws in dead:
                self.clients.discard(ws)

    async def handle(self, ws: WebSocket) -> None:
        """Çağıran, bağlantıyı kabul etmeden önce kimliği doğrulamış olmalı."""
        await ws.accept()
        self.clients.add(ws)
        try:
            while True:
                await ws.receive_text()   # istemciden gelen mesaj beklenmiyor; bağlantıyı açık tut
        except Exception:  # noqa: BLE001 - bağlantı kapandı
            pass
        finally:
            self.clients.discard(ws)


hub = LiveHub()
