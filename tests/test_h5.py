"""H5 sonuç hesabı (scripts/h5_sonuc.py)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import h5_sonuc as h5  # noqa: E402


def csv_text(results: dict[str, list[str]]) -> str:
    lines = ["katilimci;gorev;sonuc;sure_s;hata;seq"]
    for k, rs in results.items():
        lines += [f"{k};G{i + 1};{r};{30 + i};0;6" for i, r in enumerate(rs)]
    return "\n".join(lines)


def test_bes_katilimci_hepsi_yardimsiz():
    res = h5.evaluate(h5.read_rows(csv_text({f"K{i}": ["yardimsiz"] * 5 for i in range(1, 6)})))
    assert res["basarili"] and res["genel_oran"] == 1


def test_bir_gorevde_iki_yardimli_basarisiz_sayilir():
    data = {f"K{i}": ["yardimsiz"] * 5 for i in range(1, 6)}
    data["K1"][1] = data["K2"][1] = "yardimli"          # G2: 3/5 = %60
    res = h5.evaluate(h5.read_rows(csv_text(data)))
    assert not res["basarili"] and any("G2" in n for n in res["nedenler"])
    assert res["genel_oran"] == pytest.approx(23 / 25)


def test_dort_katilimci_yetmez():
    res = h5.evaluate(h5.read_rows(csv_text({f"K{i}": ["yardimsiz"] * 5 for i in range(1, 5)})))
    assert not res["basarili"] and "katılımcı sayısı 4" in res["nedenler"][0]


def test_virgullu_csv_ve_gecersiz_sonuc():
    rows = h5.read_rows("katilimci,gorev,sonuc,sure_s,hata,seq\nK1,g1,yardimli,12,1,\n")
    assert rows[0]["gorev"] == "G1" and rows[0]["seq"] is None
    with pytest.raises(ValueError):
        h5.read_rows("katilimci;gorev;sonuc;sure_s;hata;seq\nK1;G1;tamam;1;0;5\n")


def test_sablon_okunur():
    rows = h5.read_rows((Path(__file__).resolve().parents[1] / "docs/h5_sonuclar_sablon.csv").read_text(encoding="utf-8"))
    assert len(rows) == 5 and "Markdown" not in h5.markdown(h5.evaluate(rows))
