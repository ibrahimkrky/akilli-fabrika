"""Kalıcı silme: makineye bağlı her tablonun temizlendiğinin şemaya karşı denetimi."""
import re
from pathlib import Path

from api import admin

DB = Path(__file__).resolve().parents[1] / "db"


def _tables_with_column(column: str) -> set[str]:
    found = set()
    for f in sorted(DB.glob("*/*.sql")):
        sql = f.read_text(encoding="utf-8")
        for name, body in re.findall(r"CREATE TABLE (\w+)\s*\((.*?)\n\);", sql, re.S):
            if re.search(rf"^\s*{column}\s", body, re.M):
                found.add(name)
    return found


def _deleted_tables() -> list[str]:
    return [re.match(r"DELETE FROM (\w+)", s).group(1) for s in admin.PURGE_MACHINE_SQL]


def test_makine_silme_makine_kolonu_olan_her_tabloyu_temizler():
    tables = _tables_with_column("machine_id")
    assert {"telemetry", "alarms", "anomaly_scores"} <= tables   # şema ayrıştırması çalışıyor
    assert tables <= set(_deleted_tables())


def test_makine_silme_kpi_kayitlarini_da_temizler_ve_makineyi_en_son_siler():
    sqls = admin.PURGE_MACHINE_SQL
    assert any("kpi_current" in s and "'makine'" in s for s in sqls)
    assert any("kpi_history" in s and "'makine'" in s for s in sqls)
    assert _deleted_tables()[-1] == "machines"   # alarms → machines yabancı anahtarı


def test_kpi_history_kpi_current_ile_ayni_kolonlara_sahip():
    # kpi_history "LIKE kpi_current" ile tanımlı; scope/ref ile silme ikisinde de geçerli
    assert "CREATE TABLE kpi_history (LIKE kpi_current)" in (DB / "init" / "01_schema.sql").read_text(encoding="utf-8")
