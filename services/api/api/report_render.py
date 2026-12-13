"""Rapor modeli ve dışa aktarma biçimleri (FR-11): Excel, CSV ve PDF. Veritabanına bağlı değildir, birim test edilebilir.

Bir rapor; özet göstergeler, özet tabloları, isteğe bağlı bir grafik ve ayrıntı tablosundan oluşur.
* Excel (xlsx) iki sayfalıdır: "Özet" (dönem, göstergeler, özet tabloları, notlar) ve "Ayrıntı" (her satır bir kayıt).
  Sayılar ve zamanlar hücreye gerçek sayı/tarih olarak yazılır; ondalık ayracı Excel'in kendi dil ayarından gelir.
* CSV yalnızca ayrıntı tablosunu içerir (her satır bir kayıt; tablolama programında işlenmeye uygun).
  'excel' biçimi Türkçe Excel'in doğrudan açtığı biçimdir: UTF-8 BOM, ';' ayraç, ondalık virgül.
  'standart' biçim programlar içindir: ',' ayraç, ondalık nokta.
* PDF; göstergeleri, grafiği ve özet tablolarını içerir. Ayrıntı tablosu yalnızca okunabilir uzunluktaysa eklenir.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

NUMERIC = ("sayi", "tl", "yuzde", "sure")
PDF_MAX_ROWS = 400          # bir PDF tablosunda en fazla satır (tamamı CSV'de)
FONT_CANDIDATES = [
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
]


@dataclass(frozen=True)
class Column:
    key: str
    label: str
    # metin | zaman | tarih | sayi | tl | yuzde (0–1 oranı) | sure (saniye)
    kind: str = "metin"
    digits: int = 1


@dataclass
class Table:
    title: str
    columns: list[Column]
    rows: list[dict]
    note: str | None = None


@dataclass
class Chart:
    title: str
    labels: list[str]
    values: list[float | None]
    unit: str


@dataclass
class Report:
    kind: str
    title: str
    start: datetime
    end: datetime
    resolution: str | None          # kullanıcıya gösterilen çözünürlük adı
    tz: ZoneInfo
    created_by: str
    created_at: datetime
    kpis: list[tuple[str, str]] = field(default_factory=list)
    summary: list[Table] = field(default_factory=list)
    detail: Table | None = None
    detail_in_pdf: bool = False
    chart: Chart | None = None
    notes: list[str] = field(default_factory=list)
    filters: list[tuple[str, str]] = field(default_factory=list)


def tr_number(value: float, digits: int) -> str:
    """1234.5 → '1.234,5'"""
    s = f"{value:,.{digits}f}"
    return s.replace(",", "\u0000").replace(".", ",").replace("\u0000", ".")


def duration_text(seconds: float) -> str:
    s = max(0, round(seconds))
    if s < 60:
        return f"{s} sn"
    if s < 3600:
        # 10 dakikanın altında saniye de yazılır (arayüzle aynı)
        return f"{s // 60} dk {s % 60} sn" if s < 600 and s % 60 else f"{s // 60} dk"
    return f"{s // 3600} sa {(s % 3600) // 60:02d} dk"


def display(value, col: Column, tz: ZoneInfo) -> str:
    """PDF ve ekran için Türkçe gösterim."""
    if value is None or value == "":
        return "–"
    k = col.kind
    if k == "zaman":
        return value.astimezone(tz).strftime("%d.%m.%Y %H:%M")
    if k == "tarih":
        if isinstance(value, datetime):
            value = value.astimezone(tz)
        return value.strftime("%d.%m.%Y") if isinstance(value, date) else str(value)
    if k == "sayi":
        return tr_number(float(value), col.digits)
    if k == "tl":
        return f"{tr_number(float(value), 2)} TL"
    if k == "yuzde":
        return f"%{tr_number(float(value) * 100, 1)}"
    if k == "sure":
        return duration_text(float(value))
    return str(value)


def csv_value(value, col: Column, tz: ZoneInfo, excel: bool):
    if value is None:
        return ""
    k = col.kind
    if k == "zaman":
        return value.astimezone(tz).strftime("%Y-%m-%d %H:%M")
    if k == "tarih":
        if isinstance(value, datetime):
            value = value.astimezone(tz).date()
        return value.isoformat() if isinstance(value, date) else str(value)
    if k in ("sayi", "tl", "yuzde", "sure"):
        v = float(value)
        digits = col.digits
        if k == "tl":
            digits = 2
        elif k == "yuzde":
            v, digits = v * 100, 1
        elif k == "sure":
            v, digits = v / 60, 1          # CSV'de süre dakika cinsinden sayıdır
        text = f"{v:.{digits}f}"
        return text.replace(".", ",") if excel else text
    text = str(value)
    # CSV formül enjeksiyonuna karşı: hücre =, +, -, @ ile başlıyorsa metin olarak işaretle
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def csv_label(col: Column) -> str:
    if col.kind == "yuzde":
        return f"{col.label} (%)"
    if col.kind == "sure":
        return f"{col.label} (dk)"
    if col.kind == "tl":
        return f"{col.label} (TL)"
    return col.label


def to_csv(report: Report, excel: bool = True) -> bytes:
    table = report.detail
    assert table is not None
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";" if excel else ",", lineterminator="\r\n")
    w.writerow([csv_label(c) for c in table.columns])
    for row in table.rows:
        w.writerow([csv_value(row.get(c.key), c, report.tz, excel) for c in table.columns])
    return buf.getvalue().encode("utf-8-sig" if excel else "utf-8")


XLSX_FORMATS = {"zaman": "dd.mm.yyyy hh:mm", "tarih": "dd.mm.yyyy", "tl": '#,##0.00 "TL"', "yuzde": "0.0%",
                "sure": "0.0"}
XLSX_SHEET_ROWS = 1_048_575     # Excel sayfa sınırı (başlık satırı hariç)


def xlsx_value(value, col: Column, tz: ZoneInfo):
    """Hücreye yazılacak değer: sayılar sayı, zamanlar saat dilimsiz yerel tarih (Excel saat dilimi tutmaz)."""
    if value is None or value == "":
        return None
    k = col.kind
    if k == "zaman":
        return value.astimezone(tz).replace(tzinfo=None)
    if k == "tarih":
        if isinstance(value, datetime):
            return value.astimezone(tz).date()
        return value
    if k == "sure":
        return float(value) / 60          # dakika
    if k in NUMERIC:
        return float(value)
    return str(value)


def xlsx_number_format(col: Column) -> str | None:
    if col.kind == "sayi":
        return "#,##0" if col.digits == 0 else "#,##0." + "0" * col.digits
    return XLSX_FORMATS.get(col.kind)


def to_xlsx(report: Report) -> bytes:
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="2A9D8F")
    title_font = Font(bold=True, size=14)
    section_font = Font(bold=True, size=12)

    def put(ws, row, col, value, number_format=None):
        cell = ws.cell(row=row, column=col)
        if isinstance(value, str):
            value = ILLEGAL_CHARACTERS_RE.sub("", value)
            cell.value = value
            cell.data_type = "s"          # '=' ile başlasa da formül olarak yorumlanmaz
        else:
            cell.value = value
        if number_format:
            cell.number_format = number_format
        return cell

    def header(ws, row, columns):
        for j, c in enumerate(columns, 1):
            cell = put(ws, row, j, csv_label(c))
            cell.font, cell.fill = head_font, head_fill
            cell.alignment = Alignment(vertical="center", wrap_text=True)

    def write_table(ws, row, t: Table, limit: int | None = None) -> int:
        header(ws, row, t.columns)
        formats = [xlsx_number_format(c) for c in t.columns]
        for r in t.rows[:limit]:
            row += 1
            for j, c in enumerate(t.columns, 1):
                put(ws, row, j, xlsx_value(r.get(c.key), c, report.tz), formats[j - 1])
        return row

    def fit_widths(ws, minimum=8, maximum=48):
        widths: dict[int, int] = {}
        for r in ws.iter_rows():
            for cell in r:
                if cell.value is None:
                    continue
                v = cell.value
                n = 16 if isinstance(v, (datetime, date)) else len(str(v)) + 2
                widths[cell.column] = max(widths.get(cell.column, 0), n)
        for col, w in widths.items():
            ws.column_dimensions[get_column_letter(col)].width = max(minimum, min(maximum, w))

    wb = Workbook()
    ws = wb.active
    ws.title = "Özet"
    put(ws, 1, 1, report.title).font = title_font
    meta = [("Dönem", f"{_period_text(report)} ({report.tz.key})")]
    if report.resolution:
        meta.append(("Çözünürlük", report.resolution))
    meta += list(report.filters)
    meta.append(("Oluşturan", f"{report.created_by}, {report.created_at.astimezone(report.tz):%d.%m.%Y %H:%M}"))
    row = 2
    for label, value in meta:
        row += 1
        put(ws, row, 1, label).font = Font(bold=True)
        put(ws, row, 2, value)
    if report.kpis:
        row += 2
        put(ws, row, 1, "Özet göstergeler").font = section_font
        for label, value in report.kpis:
            row += 1
            put(ws, row, 1, label)
            put(ws, row, 2, value)
    for t in report.summary:
        row += 2
        put(ws, row, 1, t.title).font = section_font
        row = write_table(ws, row + 1, t)
        if t.note:
            row += 1
            put(ws, row, 1, t.note).font = Font(italic=True, color="6E7180")
    if report.notes:
        row += 2
        for n in report.notes:
            put(ws, row, 1, n).font = Font(italic=True, color="6E7180")
            row += 1
    fit_widths(ws, maximum=40)
    ws.column_dimensions["A"].width = max(ws.column_dimensions["A"].width or 0, 24)

    if report.detail:
        t = report.detail
        wd = wb.create_sheet("Ayrıntı")
        last = write_table(wd, 1, t, XLSX_SHEET_ROWS)
        wd.freeze_panes = "A2"
        wd.auto_filter.ref = f"A1:{get_column_letter(len(t.columns))}{max(last, 1)}"
        fit_widths(wd)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def table_json(t: Table, limit: int) -> dict:
    return {"title": t.title, "note": t.note, "total": len(t.rows),
            "columns": [{"key": c.key, "label": c.label, "kind": c.kind, "digits": c.digits} for c in t.columns],
            "rows": t.rows[:limit]}


def to_json(report: Report, detail_limit: int = 200) -> dict:
    return {
        "kind": report.kind, "title": report.title, "from": report.start, "to": report.end,
        "resolution": report.resolution, "kpis": [{"label": a, "value": b} for a, b in report.kpis],
        "summary": [table_json(t, PDF_MAX_ROWS) for t in report.summary],
        "detail": table_json(report.detail, detail_limit) if report.detail else None,
        "chart": report.chart.__dict__ if report.chart else None,
        "notes": report.notes, "filters": [{"label": a, "value": b} for a, b in report.filters],
    }


_fonts: tuple[str, str] | None = None


def _register_fonts() -> tuple[str, str]:
    """Türkçe karakterleri (ğ, ş, ı, İ) içeren bir TTF yazı tipi; bulunamazsa Helvetica."""
    global _fonts
    if _fonts:
        return _fonts
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    _fonts = ("Helvetica", "Helvetica-Bold")
    for regular, bold in FONT_CANDIDATES:
        if Path(regular).exists() and Path(bold).exists():
            pdfmetrics.registerFont(TTFont("Rapor", regular))
            pdfmetrics.registerFont(TTFont("Rapor-Bold", bold))
            _fonts = ("Rapor", "Rapor-Bold")
            break
    return _fonts


def _period_text(report: Report) -> str:
    s, e = report.start.astimezone(report.tz), report.end.astimezone(report.tz)
    if e.time() == time(0):        # gece yarısında biten aralık: o günün 24:00'ü
        return f"{s:%d.%m.%Y %H:%M} – {(e - timedelta(minutes=1)):%d.%m.%Y} 24:00"
    return f"{s:%d.%m.%Y %H:%M} – {e:%d.%m.%Y %H:%M}"


def column_widths(columns: list[Column], texts: list[list[str]], width: float, font: str, bold: str,
                  size: float = 7.5, pad: float = 14) -> list[float]:
    """Sütun genişlikleri içeriğin gerçek genişliğinden (pad: hücre iç boşluğu 2×6 pt + pay): başlıktaki hiçbir
    sözcük ve hiçbir sayı bölünmez.
    Tablo sayfaya sığmazsa önce kaydırılabilen (metin/zaman) sütunlar daraltılır."""
    from reportlab.pdfbase.pdfmetrics import stringWidth

    need, minimum = [], []
    for i, c in enumerate(columns):
        head = max(stringWidth(w, bold, size) for w in c.label.split()) + pad
        cells = max((stringWidth(row[i], font, size) for row in texts[:300]), default=0) + pad
        if c.kind in NUMERIC:
            need.append(max(head, cells))
            minimum.append(need[-1])
        else:
            longest_word = max((stringWidth(w, font, size) for row in texts[:300] for w in row[i].split()), default=0)
            need.append(max(head, min(cells, 220)))
            minimum.append(max(head, longest_word + pad))
    total = sum(need)
    if total <= width:
        return [w * width / total for w in need]
    flexible = sum(n - m for n, m in zip(need, minimum))
    excess = total - width
    if flexible >= excess:
        return [n - (n - m) * excess / flexible for n, m in zip(need, minimum)]
    return [m * width / sum(minimum) for m in minimum]


def to_pdf(report: Report) -> bytes:
    from reportlab.graphics.charts.barcharts import VerticalBarChart
    from reportlab.graphics.shapes import Drawing, String
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer
    from reportlab.platypus import Table as RLTable
    from reportlab.platypus import TableStyle

    font, bold = _register_fonts()
    accent = colors.HexColor("#2f6fb0")
    grid = colors.HexColor("#d5dbe3")
    muted = colors.HexColor("#5b6675")
    st = {
        "h1": ParagraphStyle("h1", fontName=bold, fontSize=16, leading=20, spaceAfter=2),
        "h2": ParagraphStyle("h2", fontName=bold, fontSize=11, leading=14, spaceBefore=10, spaceAfter=4,
                             textColor=accent, keepWithNext=1),
        "p": ParagraphStyle("p", fontName=font, fontSize=8.5, leading=11),
        "muted": ParagraphStyle("m", fontName=font, fontSize=8, leading=10, textColor=muted),
        "cell": ParagraphStyle("c", fontName=font, fontSize=7.5, leading=9),
        "cellb": ParagraphStyle("cb", fontName=bold, fontSize=7.5, leading=9, textColor=colors.white),
        "cellbr": ParagraphStyle("cbr", fontName=bold, fontSize=7.5, leading=9, textColor=colors.white, alignment=2),
        "kpil": ParagraphStyle("kl", fontName=font, fontSize=7.5, leading=9, textColor=muted),
        "kpiv": ParagraphStyle("kv", fontName=bold, fontSize=12, leading=15),
    }
    page = landscape(A4)
    width = page[0] - 30 * mm

    def esc(text: str) -> str:
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def table_flow(t: Table, max_rows: int = PDF_MAX_ROWS):
        rows = t.rows[:max_rows]
        head = [Paragraph(esc(c.label), st["cellbr" if c.kind in NUMERIC else "cellb"]) for c in t.columns]
        texts = [[display(r.get(c.key), c, report.tz) for c in t.columns] for r in rows]
        # Metin ve zaman hücreleri satır kaydırabilir; sayılar tek satırda, sağa yaslı
        body = [[Paragraph(esc(v), st["cell"]) if c.kind not in NUMERIC else v for v, c in zip(row, t.columns)]
                for row in texts]
        tbl = RLTable([head] + body, colWidths=column_widths(t.columns, texts, width, font, bold), repeatRows=1)
        style = [
            ("FONT", (0, 0), (-1, -1), font, 7.5),
            ("BACKGROUND", (0, 0), (-1, 0), accent),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LINEBELOW", (0, 0), (-1, -1), 0.25, grid),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4f6f9")]),
            ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]
        for i, c in enumerate(t.columns):
            if c.kind in NUMERIC:
                style.append(("ALIGN", (i, 1), (i, -1), "RIGHT"))
        tbl.setStyle(TableStyle(style))
        out = [Paragraph(esc(t.title), st["h2"]), tbl]
        notes = [t.note] if t.note else []
        if len(t.rows) > max_rows:
            notes.append(f"İlk {max_rows} satır gösteriliyor; tüm {len(t.rows)} satır Excel dosyasındadır.")
        if not t.rows:
            notes.append("Bu aralıkta kayıt yok.")
        out += [Paragraph(esc(n), st["muted"]) for n in notes]
        return out

    def chart_flow(c: Chart):
        h = 60 * mm
        d = Drawing(width, h)
        bc = VerticalBarChart()
        # Az çubukta çubuklar aşırı genişlemesin: çubuk başına en fazla 22 mm
        bc.x, bc.y, bc.height = 14 * mm, 10 * mm, h - 16 * mm
        bc.width = min(width - 18 * mm, max(len(c.values) * 22 * mm, 70 * mm))
        bc.data = [[v or 0 for v in c.values]]
        bc.bars[0].fillColor = accent
        bc.bars[0].strokeColor = None
        bc.valueAxis.valueMin = 0
        bc.valueAxis.labels.fontName = font
        bc.valueAxis.labels.fontSize = 7
        bc.valueAxis.labelTextFormat = lambda v: tr_number(v, 0)
        bc.valueAxis.gridStrokeColor = grid
        bc.valueAxis.visibleGrid = True
        step = max(1, len(c.labels) // 24)       # en fazla ~24 etiket
        bc.categoryAxis.categoryNames = [lab if i % step == 0 else "" for i, lab in enumerate(c.labels)]
        bc.categoryAxis.labels.fontName = font
        bc.categoryAxis.labels.fontSize = 6.5
        bc.categoryAxis.labels.angle = 30 if len(c.labels) > 12 else 0
        bc.categoryAxis.labels.dy = -2
        d.add(bc)
        d.add(String(0, h - 4, c.unit, fontName=font, fontSize=7, fillColor=muted))
        return [Paragraph(esc(c.title), st["h2"]), d]

    story = [Paragraph(esc(report.title), st["h1"])]
    meta = [f"Dönem: {_period_text(report)} ({report.tz.key})"]
    if report.resolution:
        meta.append(f"Çözünürlük: {report.resolution}")
    meta += [f"{a}: {b}" for a, b in report.filters]
    meta.append(f"Oluşturan: {report.created_by}, {report.created_at.astimezone(report.tz):%d.%m.%Y %H:%M}")
    story.append(Paragraph(esc(" · ".join(meta)), st["muted"]))
    story.append(Spacer(1, 6))

    if report.kpis:
        cells = [[Paragraph(esc(a), st["kpil"]), Paragraph(esc(b), st["kpiv"])] for a, b in report.kpis]
        kt = RLTable([[c for c in cells]], colWidths=[width / len(cells)] * len(cells))
        kt.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, grid), ("INNERGRID", (0, 0), (-1, -1), 0.5, grid),
                                ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 4),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
        story.append(kt)
    for n in report.notes:
        story.append(Paragraph(esc(n), st["muted"]))
    if report.chart and report.chart.values:
        story.append(KeepTogether(chart_flow(report.chart)))
    for t in report.summary:
        story += table_flow(t)
    if report.detail and report.detail_in_pdf:
        story += table_flow(report.detail)

    def on_page(canvas, doc):
        canvas.saveState()
        canvas.setFont(font, 7)
        canvas.setFillColor(muted)
        canvas.drawString(15 * mm, 8 * mm, f"Akıllı Fabrika İzleme Sistemi · {report.title}")
        canvas.drawRightString(page[0] - 15 * mm, 8 * mm, f"Sayfa {doc.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=page, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=12 * mm,
                            bottomMargin=14 * mm, title=report.title, author="Akıllı Fabrika İzleme Sistemi")
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()
