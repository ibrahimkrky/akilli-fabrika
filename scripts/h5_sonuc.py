"""H5 kullanılabilirlik denemesinin sonuçlarını hesaplar (docs/kullanilabilirlik_testi.md).

    python scripts/h5_sonuc.py docs/h5_sonuclar.csv            # Markdown tablo ve karar
    python scripts/h5_sonuc.py docs/h5_sonuclar.csv --cikti docs/h5_rapor.md

CSV sütunları (ayraç ';' ya da ','):
    katilimci;gorev;sonuc;sure_s;hata;seq
    K1;G1;yardimsiz;48;0;6
sonuc: yardimsiz | yardimli | basarisiz.  seq: Tek Kolaylık Sorusu, 1 (çok zor) – 7 (çok kolay); boş olabilir.

Başarı ölçütü (Rapor H5 eşik vermez; bu projenin tanımı): en az 5 katılımcı; her görev katılımcıların en az
%80'i tarafından yardımsız tamamlanmalı ve tüm denemelerde yardımsız tamamlanma oranı en az %80 olmalı.
"""
from __future__ import annotations

import argparse
import csv
import io
import statistics
import sys
from collections import defaultdict
from pathlib import Path

RESULTS = ("yardimsiz", "yardimli", "basarisiz")
MIN_PARTICIPANTS = 5
TASK_THRESHOLD = 0.80
OVERALL_THRESHOLD = 0.80
TASKS = {
    "G1": "Arızalı makineyi bul",
    "G2": "Dünkü enerji maliyetini bul",
    "G3": "Bir alarmı onayla",
    "G4": "PRS-01'in son bir saatteki en yüksek gücünü bul",
    "G5": "Bu vardiyada OEE'si en düşük hattı bul",
}


def read_rows(text: str) -> list[dict]:
    dialect = csv.Sniffer().sniff(text.splitlines()[0], delimiters=";,")
    rows = []
    for i, r in enumerate(csv.DictReader(io.StringIO(text), dialect=dialect), start=2):
        r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
        if not r.get("katilimci"):
            continue
        if r["sonuc"] not in RESULTS:
            raise ValueError(f"{i}. satır: sonuc {RESULTS} değerlerinden biri olmalı, '{r['sonuc']}' bulundu")
        rows.append({"katilimci": r["katilimci"], "gorev": r["gorev"].upper(), "sonuc": r["sonuc"],
                     "sure_s": float(r["sure_s"].replace(",", ".")) if r.get("sure_s") else None,
                     "hata": int(r["hata"]) if r.get("hata") else 0,
                     "seq": int(r["seq"]) if r.get("seq") else None})
    return rows


def evaluate(rows: list[dict]) -> dict:
    participants = sorted({r["katilimci"] for r in rows})
    by_task: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_task[r["gorev"]].append(r)
    tasks = []
    for task in sorted(by_task):
        rs = by_task[task]
        ok = sum(r["sonuc"] == "yardimsiz" for r in rs)
        times = [r["sure_s"] for r in rs if r["sure_s"] is not None and r["sonuc"] != "basarisiz"]
        seqs = [r["seq"] for r in rs if r["seq"] is not None]
        tasks.append({"gorev": task, "ad": TASKS.get(task, ""), "deneme": len(rs), "yardimsiz": ok,
                      "yardimli": sum(r["sonuc"] == "yardimli" for r in rs),
                      "basarisiz": sum(r["sonuc"] == "basarisiz" for r in rs),
                      "oran": ok / len(rs), "sure_medyan": statistics.median(times) if times else None,
                      "hata_ort": statistics.fmean(r["hata"] for r in rs), "seq_ort": statistics.fmean(seqs) if seqs else None})
    overall = sum(r["sonuc"] == "yardimsiz" for r in rows) / len(rows) if rows else 0.0
    reasons = []
    if len(participants) < MIN_PARTICIPANTS:
        reasons.append(f"katılımcı sayısı {len(participants)} (en az {MIN_PARTICIPANTS})")
    reasons += [f"{t['gorev']} yardımsız oranı %{100 * t['oran']:.0f}" for t in tasks if t["oran"] < TASK_THRESHOLD]
    if overall < OVERALL_THRESHOLD:
        reasons.append(f"genel yardımsız oran %{100 * overall:.0f}")
    return {"katilimci": participants, "gorevler": tasks, "genel_oran": overall, "basarili": not reasons,
            "nedenler": reasons}


def markdown(res: dict) -> str:
    n = lambda v, d=0: "–" if v is None else f"{v:.{d}f}".replace(".", ",")  # noqa: E731
    out = [f"# H5 kullanılabilirlik denemesi sonucu", "",
           f"Katılımcı: {len(res['katilimci'])} ({', '.join(res['katilimci'])}). "
           f"Genel yardımsız tamamlanma: %{n(100 * res['genel_oran'])}.", "",
           "| Görev | | Yardımsız | Yardımlı | Başarısız | Yardımsız oranı | Süre (medyan) | Hata (ort.) | Kolaylık (1–7) |",
           "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for t in res["gorevler"]:
        out.append(f"| {t['gorev']} | {t['ad']} | {t['yardimsiz']} | {t['yardimli']} | {t['basarisiz']} | "
                   f"%{n(100 * t['oran'])} | {n(t['sure_medyan'])} sn | {n(t['hata_ort'], 1)} | {n(t['seq_ort'], 1)} |")
    out += ["", ("**H5 karşılandı.**" if res["basarili"] else "**H5 karşılanmadı:** " + "; ".join(res["nedenler"]) + "."),
            "", f"Ölçüt: en az {MIN_PARTICIPANTS} katılımcı; her görevde ve genelde yardımsız tamamlanma ≥ %80."]
    return "\n".join(out) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv")
    ap.add_argument("--cikti", help="Markdown çıktısının yazılacağı dosya")
    args = ap.parse_args()
    text = Path(args.csv).read_text(encoding="utf-8-sig")
    md = markdown(evaluate(read_rows(text)))
    if args.cikti:
        Path(args.cikti).write_text(md, encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
