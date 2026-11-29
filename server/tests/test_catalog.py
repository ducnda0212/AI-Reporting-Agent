from pathlib import Path
import openpyxl
from server.app.modules.mapping.catalog import SHEET, TEMPLATE_NAME, load_catalog


def test_default_blank_template_returns_empty_catalog():
    assert TEMPLATE_NAME == "report_template.xlsx"
    assert SHEET == "Mẫu_báo_cáo.xlsx"
    assert load_catalog() == {}


def test_load_catalog_reads_from_row_3_when_custom_workbook_has_entries(tmp_path: Path):
    p = tmp_path / "custom.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = SHEET
    ws.cell(1, 38, "Tuần 01/11")
    ws.cell(2, 1, "Mảng việc")
    ws.cell(2, 2, "Mã DA")
    ws.cell(3, 1, "I.A.4.Tối ưu Food & Express")
    ws.cell(3, 2, "I.A.4.1")
    ws.cell(4, 2, "I.A.4.2")
    wb.save(p)
    cat = load_catalog(p)
    assert set(cat) == {"I.A.4.1", "I.A.4.2"}
    assert cat["I.A.4.2"] == {"mang_viec": "I.A.4.Tối ưu Food & Express", "template_row": 4}
