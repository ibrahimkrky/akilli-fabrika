"""Yük ve gecikme testi (H1, H2). Yalnızca Python standart kitaplığı ve Docker gerekir.

    python loadtest/run.py                              # 100, 250, 500, 1000 nokta; adım başına 120 sn
    python loadtest/run.py --adimlar 100,1000 --sure 60
    python loadtest/run.py --birak                      # test ortamını silme (inceleme için)

1. Ayrı bir Docker projesinde ('fabrika-yuk') sistemin bir kopyasını kurar (kendi veritabanıyla).
2. Yük üretecini çalıştırır (loadtest/generator.py); her adımda gecikme ve yazılma oranını alır.
3. Bu sırada 'docker stats' ile test konteynerlerinin CPU ve bellek kullanımını örnekler.
4. Sonuçları loadtest/sonuclar/ altına JSON ve Markdown olarak yazar; test ortamını siler.

Hedefler (Rapor): H1 — yayından ekrana gecikme p95 < 2 sn; H2 — en az 100 noktadan sürekli veri,
1000 noktaya kadar yük testi (gecikme, CPU ve bellekle birlikte raporlanır).
"""
from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ["docker", "compose", "-p", "fabrika-yuk", "-f", str(ROOT / "docker-compose.yml"),
           "-f", str(ROOT / "loadtest" / "docker-compose.yuk.yml")]
SERVICES = ["yuk-mosquitto", "yuk-db", "yuk-simulator", "yuk-ingestion", "yuk-analysis", "yuk-api"]
H1_P95_MS = 2000


def sh(args: list[str], check: bool = True, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=ROOT, check=check, text=True, encoding="utf-8", errors="replace", **kw)


def parse_size(text: str) -> float:
    """'123.4MiB' -> MiB"""
    text = text.strip()
    for unit, mult in (("GiB", 1024), ("MiB", 1), ("KiB", 1 / 1024), ("B", 1 / 1024 / 1024)):
        if text.endswith(unit):
            return float(text[: -len(unit)]) * mult
    return 0.0


class StatsSampler(threading.Thread):
    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.step: int | None = None
        self.samples: dict[int, list[dict]] = {}
        self.stopped = threading.Event()

    def run(self) -> None:
        while not self.stopped.is_set():
            step = self.step
            r = sh(["docker", "stats", "--no-stream", "--format", "{{json .}}", *SERVICES], check=False,
                   capture_output=True)
            if step is not None and r.returncode == 0:
                row = {}
                for line in r.stdout.splitlines():
                    d = json.loads(line)
                    row[d["Name"]] = {"cpu": float(d["CPUPerc"].rstrip("%") or 0),
                                      "mem": parse_size(d["MemUsage"].split("/")[0])}
                if step == self.step:              # adım örnek sırasında değişmediyse
                    self.samples.setdefault(step, []).append(row)
            self.stopped.wait(3)


def wait_api() -> None:
    probe = "import urllib.request;urllib.request.urlopen('http://localhost:8000/api/v1/health',timeout=3)"
    for _ in range(90):
        if sh([*COMPOSE, "exec", "-T", "api", "python", "-c", probe], check=False, capture_output=True).returncode == 0:
            return
        time.sleep(2)
    raise SystemExit("Test ortamındaki API açılmadı")


def summarize(samples: list[dict]) -> dict:
    out = {}
    for name in SERVICES:
        cpu = [s[name]["cpu"] for s in samples if name in s]
        mem = [s[name]["mem"] for s in samples if name in s]
        if cpu:
            out[name.removeprefix("yuk-")] = {"cpu_ort": round(statistics.fmean(cpu), 1), "cpu_maks": round(max(cpu), 1),
                                               "bellek_mib": round(max(mem), 0)}
    total_cpu = [sum(v["cpu"] for v in s.values()) for s in samples]
    total_mem = [sum(v["mem"] for v in s.values()) for s in samples]
    out["toplam"] = {"cpu_ort": round(statistics.fmean(total_cpu), 1) if total_cpu else None,
                     "cpu_maks": round(max(total_cpu), 1) if total_cpu else None,
                     "bellek_mib": round(max(total_mem), 0) if total_mem else None}
    return out


def fmt(v, digits=0, suffix=""):
    if v is None:
        return "–"
    return f"{v:,.{digits}f}".replace(",", " ").replace(".", ",") + suffix


def markdown(results: list[dict], meta: dict) -> str:
    lines = [f"# Yük ve gecikme testi — {meta['zaman']}", "",
             f"Makine: {meta['makine']}. Adım başına {meta['sure_s']} sn ölçüm (+{meta['isinma_s']} sn ısınma). "
             "Nokta başına 1,2 mesaj/sn (enerji 1 sn, üretim 5 sn). Gecikme: yayın anı → API WebSocket'inden alınma.", "",
             "| Nokta | Mesaj/sn | Gecikme p50 | p95 | p99 | Maks | Veritabanına yazılan | Ekrana ulaşan | CPU (toplam ort./maks) | Bellek (toplam) | H1 |",
             "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|:-:|"]
    for r in results:
        g, k = r["gecikme_ms"], r["kaynak"]["toplam"]
        ok = g["p95"] is not None and g["p95"] < H1_P95_MS and (r["yazilma_orani"] or 0) >= 0.999
        lines.append(f"| {r['noktalar']} | {fmt(r['mesaj_hizi'], 0)} | {fmt(g['p50'], 0, ' ms')} | {fmt(g['p95'], 0, ' ms')} | "
                     f"{fmt(g['p99'], 0, ' ms')} | {fmt(g['maks'], 0, ' ms')} | %{fmt(100 * (r['yazilma_orani'] or 0), 2)} | "
                     f"{fmt(r['ekrana_ulasan'])} / {fmt(r['yayinlanan'])} | %{fmt(k['cpu_ort'], 0)} / %{fmt(k['cpu_maks'], 0)} | "
                     f"{fmt(k['bellek_mib'], 0, ' MiB')} | {'✔' if ok else '✘'} |")
    lines += ["", "CPU yüzdesi tek çekirdeğe göredir (%100 = bir çekirdek). Servis bazında:", "",
              "| Nokta | " + " | ".join(s.removeprefix("yuk-") for s in SERVICES) + " |",
              "|---:|" + "---:|" * len(SERVICES)]
    for r in results:
        cells = []
        for s in SERVICES:
            v = r["kaynak"].get(s.removeprefix("yuk-"))
            cells.append(f"%{fmt(v['cpu_ort'], 0)} · {fmt(v['bellek_mib'], 0)} MiB" if v else "–")
        lines.append(f"| {r['noktalar']} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--adimlar", default="100,250,500,1000")
    ap.add_argument("--sure", type=int, default=120)
    ap.add_argument("--isinma", type=int, default=20)
    ap.add_argument("--birak", action="store_true", help="test ortamını silme")
    args = ap.parse_args()

    print("Test ortamı kuruluyor (fabrika-yuk)…", flush=True)
    sh([*COMPOSE, "down", "-v", "--remove-orphans"], check=False, capture_output=True)
    sh([*COMPOSE, "up", "-d", "--build", "--quiet-pull", *[s.removeprefix("yuk-") for s in SERVICES], "mailpit"])
    sh([*COMPOSE, "--profile", "uretec", "build", "uretec"], capture_output=True)
    wait_api()
    time.sleep(5)

    sampler = StatsSampler()
    sampler.start()
    results: list[dict] = []
    proc = subprocess.Popen([*COMPOSE, "--profile", "uretec", "run", "--rm", "--no-deps", "uretec",
                             "--adimlar", args.adimlar, "--sure", str(args.sure), "--isinma", str(args.isinma)],
                            cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                            errors="replace")
    assert proc.stdout
    for line in proc.stdout:
        line = line.rstrip()
        if line.startswith("##ADIM_BASLA"):
            n = int(line.split()[1])
            sampler.step = None
            print(f"\n{n} ölçüm noktası: {args.isinma} sn ısınma + {args.sure} sn ölçüm…", flush=True)
            threading.Timer(args.isinma, lambda n=n: setattr(sampler, "step", n)).start()
        elif line.startswith("##ADIM_SONUC"):
            res = json.loads(line.split(" ", 1)[1])
            step = sampler.step or res["noktalar"]
            sampler.step = None
            res["kaynak"] = summarize(sampler.samples.get(step, []))
            results.append(res)
            g = res["gecikme_ms"]
            print(f"  gecikme p50/p95/p99/maks = {g['p50']}/{g['p95']}/{g['p99']}/{g['maks']} ms, "
                  f"yazılan %{100 * (res['yazilma_orani'] or 0):.2f}, toplam CPU %{res['kaynak']['toplam']['cpu_ort']}",
                  flush=True)
        elif line:
            print("  " + line, flush=True)
    code = proc.wait()
    sampler.stopped.set()

    logs = sh([*COMPOSE, "logs", "--no-color", "ingestion", "api", "analysis"], check=False, capture_output=True).stdout
    if not args.birak:
        sh([*COMPOSE, "--profile", "uretec", "down", "-v", "--remove-orphans"], check=False, capture_output=True)
    if code != 0 or not results:
        print(logs[-4000:])
        raise SystemExit(f"Yük üreteci başarısız oldu (çıkış kodu {code})")

    cpu = sh(["docker", "info", "--format", "{{.NCPU}} çekirdek, {{.MemTotal}} bayt bellek (Docker)"],
             check=False, capture_output=True).stdout.strip()
    meta = {"zaman": datetime.now().strftime("%Y-%m-%d %H:%M"), "makine": cpu, "sure_s": args.sure,
            "isinma_s": args.isinma}
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    out = ROOT / "loadtest" / "sonuclar"
    out.mkdir(exist_ok=True)
    (out / f"yuk_{stamp}.json").write_text(json.dumps({"meta": meta, "adimlar": results}, ensure_ascii=False, indent=2),
                                           encoding="utf-8")
    md = markdown(results, meta)
    (out / f"yuk_{stamp}.md").write_text(md, encoding="utf-8")
    print("\n" + md)
    print(f"Sonuçlar: loadtest/sonuclar/yuk_{stamp}.md")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
