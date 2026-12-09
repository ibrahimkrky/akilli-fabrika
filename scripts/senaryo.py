"""Simülasyon senaryosu başlatır (Rapor Tablo 3.8). Aynı işlem arayüzde Yönetim → Senaryolar sekmesinden yapılır.

Kullanım:
    python scripts/senaryo.py asiri_yuk --makine PRS-01 [--sure 120]
    python scripts/senaryo.py ariza --makine ENJ-01
    python scripts/senaryo.py normal                 # tüm senaryoları temizle

Senaryolar: normal, asiri_yuk, ariza, uzun_bekleme, dusuk_guc_faktoru, veri_kaybi, bozuk_mesaj, bakim
Gerekli paket: pip install paho-mqtt   (bağlantı bilgisi .env dosyasından okunur)
"""
import argparse
import json
from pathlib import Path

import paho.mqtt.client as mqtt
import paho.mqtt.publish as publish

SENARYOLAR = ["normal", "asiri_yuk", "ariza", "uzun_bekleme", "dusuk_guc_faktoru", "veri_kaybi", "bozuk_mesaj", "bakim"]


def read_env() -> dict:
    env = {}
    path = Path(__file__).resolve().parents[1] / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.split("#")[0].strip()
    return env


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("senaryo", choices=SENARYOLAR)
    ap.add_argument("--makine", help="ör. PRS-01; verilmezse tüm makineler")
    ap.add_argument("--sure", type=float, help="saniye; verilmezse senaryonun varsayılanı")
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=1883)
    args = ap.parse_args()

    env = read_env()
    cmd = {"senaryo": args.senaryo}
    if args.makine:
        cmd["makine"] = args.makine
    if args.sure is not None:
        cmd["sure_s"] = args.sure
    publish.single("kontrol/simulator", json.dumps(cmd), qos=1, hostname=args.host, port=args.port,
                   auth={"username": "admin", "password": env.get("MQTT_ADMIN_PASS", "admin_dev_parola")},
                   protocol=mqtt.MQTTv311)
    print("Gönderildi:", cmd)


if __name__ == "__main__":
    main()
