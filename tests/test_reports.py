"""Rapor dışa aktarma (FR-11): Excel ve CSV biçimleri, Türkçe sayı biçimi, vardiya pencereleri ve PDF üretimi."""
import io
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from api.report_render import (Chart, Column, Report, Table, csv_value, display, to_csv, to_json, to_pdf,
                               to_xlsx, tr_number)
from fabrika_common.shifts import parse_shifts, shifts_between

TZ = ZoneInfo("Europe/Istanbul")
T0 = datetime(2026, 12, 4, 21, 0, tzinfo=timezone.utc)      # yerel 05.12.2026 00:00


def sample_report(rows=3) -> Report:
    cols = [Column("bucket", "Zaman", "zaman"), Column("machine_id", "Makine"),
            Column("energy_kwh", "Enerji (kWh)", "sayi", 3), Column("cost", "Maliyet", "tl"),
            Column("share", "Pay", "yuzde"), Column("run_s", "Çalışma", "sure")]
    data = [{"bucket": T0 + timedelta(hours=i), "machine_id": "ENJ-01", "energy_kwh": 1234.5678 + i,
             "cost": 3086.42, "share": 0.4567, "run_s": 5400} for i in range(rows)]
    data.append({"bucket": T0, "machine_id": "=HYPERLINK(\"x\")", "energy_kwh": None, "cost": None,
                 "share": None, "run_s": None})
    return Report(kind="enerji", title="Enerji ve maliyet raporu", start=T0, end=T0 + timedelta(days=1),
                  resolution="1 saat", tz=TZ, created_by="Ayşe Yılmaz", created_at=T0,
                  kpis=[("Toplam enerji", "1.234,6 kWh"), ("Toplam maliyet", "3.086,42 TL")],
                  summary=[Table("Makinelere göre", cols[1:], data)], detail=Table("Ayrıntı", cols, data),
                  chart=Chart("Enerji", ["00:00", "01:00", "02:00"], [1.0, None, 3.5], "kWh"),
                  notes=["Not: ığüşöçİ"])


def test_turkce_sayi_bicimi():
    assert tr_number(1234567.891, 2) == "1.234.567,89"
    assert tr_number(0.5, 1) == "0,5"
    c = Column("x", "x", "yuzde")
    assert display(0.8534, c, TZ) == "%85,3"
    assert display(3086.42, Column("x", "x", "tl"), TZ) == "3.086,42 TL"
    assert display(5400, Column("x", "x", "sure"), TZ) == "1 sa 30 dk"
    assert display(205, Column("x", "x", "sure"), TZ) == "3 dk 25 sn"      # arayüzle aynı
    from api.report_render import _period_text
    assert _period_text(sample_report()) == "05.12.2026 00:00 – 05.12.2026 24:00"
    assert display(T0, Column("x", "x", "zaman"), TZ) == "05.12.2026 00:00"     # yerel saat
    assert display(T0, Column("x", "x", "tarih"), TZ) == "05.12.2026"
    assert display(None, c, TZ) == "–"


def test_csv_excel_bicimi():
    raw = to_csv(sample_report(), excel=True)
    assert raw.startswith(b"\xef\xbb\xbf")                     # UTF-8 BOM: Excel Türkçe karakterleri doğru açar
    lines = raw.decode("utf-8-sig").split("\r\n")
    assert lines[0] == "Zaman;Makine;Enerji (kWh);Maliyet (TL);Pay (%);Çalışma (dk)"
    assert lines[1] == "2026-12-05 00:00;ENJ-01;1234,568;3086,42;45,7;90,0"


def test_csv_standart_bicim_ve_bos_degerler():
    lines = to_csv(sample_report(), excel=False).decode("utf-8").split("\r\n")
    assert lines[0].split(",")[2] == "Enerji (kWh)"
    assert lines[1] == "2026-12-05 00:00,ENJ-01,1234.568,3086.42,45.7,90.0"
    # Boş değer boş hücre; formülle başlayan metin etkisiz hâle getirilir (CSV enjeksiyonu)
    assert lines[4].startswith("2026-12-05 00:00,\"'=HYPERLINK(\"\"x\"\")\",,,,")


def test_csv_formul_korumasi():
    col = Column("m", "m")
    assert csv_value("=1+1", col, TZ, True) == "'=1+1"
    assert csv_value("-5", col, TZ, True) == "'-5"
    assert csv_value(-5.0, Column("n", "n", "sayi", 1), TZ, True) == "-5,0"   # sayılar dokunulmaz


def test_excel_ozet_ve_ayrinti_sayfalari():
    from openpyxl import load_workbook
    raw = to_xlsx(sample_report())
    assert raw[:2] == b"PK"                                    # xlsx bir zip dosyasıdır
    wb = load_workbook(io.BytesIO(raw))
    assert wb.sheetnames == ["Özet", "Ayrıntı"]
    ozet = wb["Özet"]
    assert ozet["A1"].value == "Enerji ve maliyet raporu"
    texts = [c.value for row in ozet.iter_rows() for c in row if c.value is not None]
    assert "Toplam enerji" in texts and "Makinelere göre" in texts and "Not: ığüşöçİ" in texts

    d = wb["Ayrıntı"]
    assert [c.value for c in d[1]] == ["Zaman", "Makine", "Enerji (kWh)", "Maliyet (TL)", "Pay (%)", "Çalışma (dk)"]
    assert d.freeze_panes == "A2" and d.auto_filter.ref == "A1:F5"
    zaman, makine, enerji, maliyet, pay, calisma = d[2]
    # Sayılar ve zamanlar gerçek değer; gösterim biçimi hücre biçiminden gelir
    assert zaman.value == datetime(2026, 12, 5, 0, 0) and zaman.number_format == "dd.mm.yyyy hh:mm"
    assert enerji.value == pytest.approx(1234.5678) and enerji.number_format == "#,##0.000"
    assert maliyet.value == pytest.approx(3086.42) and "TL" in maliyet.number_format
    assert pay.value == pytest.approx(0.4567) and pay.number_format == "0.0%"
    assert calisma.value == pytest.approx(90.0)
    assert makine.value == "ENJ-01"


def test_excel_formul_korumasi_ve_bos_degerler():
    from openpyxl import load_workbook
    d = load_workbook(io.BytesIO(to_xlsx(sample_report())))["Ayrıntı"]
    row = d[5]
    assert row[1].value == '=HYPERLINK("x")' and row[1].data_type == "s"   # metin olarak saklanır, formül değil
    assert [c.value for c in row[2:]] == [None, None, None, None]


def test_json_onizleme_satir_siniri():
    j = to_json(sample_report(rows=300), detail_limit=200)
    assert j["detail"]["total"] == 301 and len(j["detail"]["rows"]) == 200
    assert j["kpis"][0] == {"label": "Toplam enerji", "value": "1.234,6 kWh"}


def test_pdf_uretilir():
    pdf = to_pdf(sample_report(rows=50))
    assert pdf.startswith(b"%PDF") and len(pdf) > 2000
    # Bozuk satır sınırı aşıldığında da üretilir (çok sayfalı)
    r = sample_report(rows=450)
    r.detail_in_pdf = True
    assert to_pdf(r).startswith(b"%PDF")


def test_vardiya_pencereleri():
    shifts = parse_shifts("08:00-16:00,16:00-24:00")
    start = datetime(2026, 12, 1, tzinfo=TZ)
    w = shifts_between(start, start + timedelta(days=2), shifts, TZ)
    assert len(w) == 4
    assert w[0][0].astimezone(TZ) == datetime(2026, 12, 1, 8, tzinfo=TZ)
    assert w[-1][1].astimezone(TZ) == datetime(2026, 12, 3, 0, tzinfo=TZ)
    # Gece yarısını geçen vardiya: önceki günün vardiyası aralıkla kesişiyorsa dahil edilir
    night = parse_shifts("22:00-06:00")
    w = shifts_between(start, start + timedelta(hours=23), night, TZ)
    assert [x[0].astimezone(TZ).day for x in w] == [30, 1]


def test_rapor_yetkisi():
    from api import security as sec
    assert sec.allowed("isletme_yoneticisi", "rapor_al") and sec.allowed("makine_muhendisi", "rapor_al")
    assert not sec.allowed("operator", "rapor_al")


@pytest.mark.parametrize("kind,res,days,ok", [
    ("olcum", "1dk", 2, True), ("olcum", "1dk", 3, False), ("enerji", "saat", 93, True),
    ("enerji", "15dk", 32, False), ("oee", "vardiya", 31, True), ("alarm", "kayit", 94, False),
])
def test_aralik_siniri(kind, res, days, ok):
    from fastapi import HTTPException
    from api.reports import validate
    end = datetime(2026, 12, 5, tzinfo=TZ)
    if ok:
        assert validate(kind, end - timedelta(days=days), end, res)[2] == res
    else:
        with pytest.raises(HTTPException):
            validate(kind, end - timedelta(days=days), end, res)
