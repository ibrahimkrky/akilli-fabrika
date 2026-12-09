"""Yük üreteci (H1, H2): N ölçüm noktası gibi MQTT'ye yayın yapar, uçtan uca gecikmeyi ölçer.

Yalıtılmış test ortamında (loadtest/run.py, Docker projesi 'fabrika-yuk') çalışır; ana sistemin veritabanına
dokunmaz.

* Ölçüm noktası = enerji ölçeri olan bir makine. Her nokta saniyede bir enerji mesajı, 5 saniyede bir üretim
  mesajı gönderir (simülatörle aynı sıklık: nokta başına 1,2 mesaj/sn). Makineler 'yuk' hattına, test
  veritabanına doğrudan eklenir (YKA-001 … YKJ-100).
* Gecikme: mesajın 'ts' alanı (yayın anı) ile aynı mesajın API'nin WebSocket'inden (/ws/live, ekrana giden yol)
  alındığı an arasındaki fark. Üreteç ve sistem aynı makinede çalışır; saat farkı yoktur.
* Kalıcılık: adım bittikten sonra bu adımda yayınlanan mesajların kaçının veritabanına yazıldığı sayılır.

Çıktı: her adım için '##ADIM_BASLA <n>' ve '##ADIM_SONUC <json>' satırları (run.py bunları okur).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import statistics
import threading
import time
import urllib.request
from datetime import datetime, timezone

import paho.mqtt.client as mqtt
import psycopg
import websockets

LINE = "yuk"
PREFIXES = [f"YK{c}" for c in "ABCDEFGHIJ"]          # 10 × 100 = 1000 nokta
CLIENTS = 4                                        # yayın bağlantısı sayısı (bir ağ geçidi gibi)


def code(i: int) -> str:
    return f"{PREFIXES[i // 100]}-{i % 100 + 1:03d}"


def ts_now() -> str:
    u = datetime.now(timezone.utc)
    return u.strftime("%Y-%m-%dT%H:%M:%S.") + f"{u.microsecond // 1000:03d}Z"


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    k = max(0, min(len(s) - 1, round(p / 100 * len(s) + 0.5) - 1))
    return s[k]


# ------------------------------------------------------------------------------------ veritabanı
def dsn() -> str:
    return (f"host={os.environ['POSTGRES_HOST']} dbname={os.environ['POSTGRES_DB']} "
            f"user={os.environ['POSTGRES_USER']} password={os.environ['POSTGRES_PASSWORD']}")


def register_machines(n: int) -> None:
    with psycopg.connect(dsn(), autocommit=True) as conn:
        conn.execute("INSERT INTO lines (id, name, is_production) VALUES (%s, 'Yük testi', TRUE) "
                     "ON CONFLICT (id) DO NOTHING", (LINE,))
        rows = [(code(i), f"Yük noktası {i + 1}", LINE, i + 1, 15.0, 0.3, 30.0, True) for i in range(n)]
        with conn.cursor() as cur:
            cur.executemany("""INSERT INTO machines (id, name, line_id, line_order, nominal_kw, idle_ratio,
                               ideal_cycle_s, is_production) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                               ON CONFLICT (id) DO NOTHING""", rows)


def stored_count(start: datetime, end: datetime) -> int:
    with psycopg.connect(dsn()) as conn:
        return conn.execute("SELECT count(*) FROM telemetry WHERE machine_id LIKE 'YK%%' AND time >= %s AND time < %s",
                            (start, end)).fetchone()[0]


# ------------------------------------------------------------------------------------ yayın
class Publisher:
    def __init__(self) -> None:
        self.clients = []
        for k in range(CLIENTS):
            c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"yuk-uretec-{k}")
            c.username_pw_set(os.environ["MQTT_USER"], os.environ["MQTT_PASS"])
            c.max_inflight_messages_set(1000)
            c.max_queued_messages_set(0)
            c.connect(os.environ.get("MQTT_HOST", "mosquitto"), 1883, keepalive=30)
            c.loop_start()
            self.clients.append(c)
        self.energy = {}
        self.seq = {}
        self.rng = random.Random(1)

    def publish(self, i: int, kind: str, payload: dict) -> None:
        c = code(i)
        topic = f"fabrika/{LINE}/{c.replace('-', '').lower()}/{kind}"
        self.seq[(c, kind)] = self.seq.get((c, kind), -1) + 1
        body = {"v": 1, "ts": ts_now(), "seq": self.seq[(c, kind)], **payload}
        self.clients[i % CLIENTS].publish(topic, json.dumps(body), qos=1)

    def tick(self, n: int, t: int) -> int:
        sent = 0
        for i in range(n):
            p = 10 + self.rng.random() * 3
            self.energy[i] = self.energy.get(i, 0.0) + p / 3600
            self.publish(i, "enerji", {"voltaj_v": 400.0, "akim_a": round(p * 1000 / (692.8 * 0.9), 2), "guc_kw": round(p, 3),
                                       "reaktif_kvar": round(p * 0.48, 3), "guc_faktoru": 0.9,
                                       "enerji_kwh": round(self.energy[i], 5)})
            sent += 1
            if (i + t) % 5 == 0:
                self.publish(i, "uretim", {"durum": "calisiyor", "adet_iyi": t // 30, "adet_fire": 0, "cevrim_s": 30.0})
                sent += 1
        return sent

    def close(self) -> None:
        for c in self.clients:
            c.loop_stop()
            c.disconnect()


# ------------------------------------------------------------------------------------ WebSocket ölçümü
class Receiver:
    def __init__(self) -> None:
        self.latencies: list[float] = []
        self.count = 0
        self.lock = threading.Lock()

    def login_cookie(self) -> str:
        base = os.environ.get("API_URL", "http://api:8000")
        body = json.dumps({"email": os.environ["ILK_YONETICI_EMAIL"], "password": os.environ["ILK_YONETICI_PAROLA"]})
        req = urllib.request.Request(f"{base}/api/v1/auth/login", data=body.encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            for h in r.headers.get_all("Set-Cookie") or []:
                if h.startswith("fabrika_oturum="):
                    return h.split(";")[0]
        raise RuntimeError("Oturum çerezi alınamadı")

    async def run(self, stop: asyncio.Event) -> None:
        url = os.environ.get("API_URL", "http://api:8000").replace("http", "ws") + "/ws/live"
        async with websockets.connect(url, additional_headers={"Cookie": self.login_cookie()}, max_size=None) as ws:
            while not stop.is_set():
                try:
                    frame = await asyncio.wait_for(ws.recv(), timeout=1)
                except asyncio.TimeoutError:
                    continue
                now = time.time()
                for m in json.loads(frame):
                    ref = m.get("ref") or ""
                    if not ref.startswith("YK") or "ts" not in m:
                        continue
                    sent = datetime.fromisoformat(m["ts"].replace("Z", "+00:00")).timestamp()
                    with self.lock:
                        self.count += 1
                        self.latencies.append((now - sent) * 1000)

    def take(self) -> tuple[int, list[float]]:
        with self.lock:
            out = (self.count, self.latencies)
            self.count, self.latencies = 0, []
            return out


# ------------------------------------------------------------------------------------ akış
async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adimlar", default="100,250,500,1000", help="ölçüm noktası sayıları")
    ap.add_argument("--sure", type=int, default=120, help="her adımın ölçüm süresi (sn)")
    ap.add_argument("--isinma", type=int, default=20, help="her adımın başındaki ölçülmeyen süre (sn)")
    args = ap.parse_args()
    steps = [int(x) for x in args.adimlar.split(",")]

    register_machines(max(steps))
    print(f"{max(steps)} ölçüm noktası test veritabanına eklendi; veri alma servisinin kataloğu yenilemesi bekleniyor",
          flush=True)
    pub = Publisher()
    # Katalog 30 sn'de bir yenilenir; bilinmeyen cihaz görülünce 5 sn içinde yenilenir. İlk mesajlar
    # reddedilebileceği için ölçüm 35 sn ısınmadan sonra başlar.
    for t in range(35):
        pub.tick(1, t)
        await asyncio.sleep(1)

    rec = Receiver()
    stop = asyncio.Event()
    ws_task = asyncio.create_task(rec.run(stop))
    loop = asyncio.get_running_loop()
    t = 0
    for n in steps:
        print(f"##ADIM_BASLA {n}", flush=True)
        measured_start = None
        sent, slow_ticks, tick_ms = 0, 0, []
        total = args.isinma + args.sure
        next_at = time.monotonic()
        for k in range(total):
            if k == args.isinma:
                rec.take()                           # ısınmadaki ölçümleri at
                # ts milisaniyeye kesilir: başlangıç da kesilmezse aynı milisaniyedeki ilk mesajlar pencere dışında kalır
                now = datetime.now(timezone.utc)
                measured_start, sent, tick_ms = now.replace(microsecond=now.microsecond // 1000 * 1000), 0, []
            began = time.monotonic()
            sent += await loop.run_in_executor(None, pub.tick, n, t)
            tick_ms.append((time.monotonic() - began) * 1000)
            t += 1
            next_at += 1
            delay = next_at - time.monotonic()
            if delay < 0:
                slow_ticks += 1
                next_at = time.monotonic()
            else:
                await asyncio.sleep(delay)
        measured_end = datetime.now(timezone.utc)
        await asyncio.sleep(5)                       # kuyruktaki mesajlar yazılsın / ekrana ulaşsın
        received, lat = rec.take()
        stored = stored_count(measured_start, measured_end)
        res = {
            "noktalar": n, "sure_s": args.sure, "yayinlanan": sent, "mesaj_hizi": round(sent / args.sure, 1),
            "ekrana_ulasan": received, "veritabanina_yazilan": stored,
            "yazilma_orani": round(stored / sent, 4) if sent else None,
            "gecikme_ms": {"p50": percentile(lat, 50), "p95": percentile(lat, 95), "p99": percentile(lat, 99),
                           "maks": max(lat) if lat else None, "ort": statistics.fmean(lat) if lat else None},
            "uretec_gec_kalan_saniye": slow_ticks, "uretec_tur_ms_p95": percentile(tick_ms, 95),
        }
        res["gecikme_ms"] = {k: (round(v, 1) if v is not None else None) for k, v in res["gecikme_ms"].items()}
        print("##ADIM_SONUC " + json.dumps(res), flush=True)
    stop.set()
    await ws_task
    pub.close()


if __name__ == "__main__":
    asyncio.run(main())
