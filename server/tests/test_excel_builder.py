import json
import re
import zipfile
from datetime import datetime

import openpyxl

from server.app.models.version import ReportVersion
from server.app.modules.reporting.excel_builder import _safe_excel_value, build_excel_from_version, sanitize_export_filename

SHEET = "Mẫu_báo_cáo.xlsx"


def _ver(wk="w3", snap=None, raw_notes=None, fmt=None, wrap=None, hidden=None, month="2026_11"):
    return ReportVersion(
        id=f"ver_{month}_{wk}_v1", session_id="s1", cycle_id=f"{month}_{wk}", cycle_month=month,
        wk=wk, version_no=1, locked_by="Khuê", at_label="26/11 12:00", note="", file_name="g.csv",
        snap_json=json.dumps(snap or {}), raw_notes_json=json.dumps(raw_notes or {}),
        fmt_json=json.dumps(fmt or {}), wrap_json=json.dumps(wrap or {}),
        hidden_json=json.dumps(hidden or {}), stats_json="{}", changes_json="[]", edits_json="[]",
    )


def _ws(v, **kw):
    wb = openpyxl.load_workbook(build_excel_from_version(v, **kw)[0])
    assert wb.sheetnames == [SHEET]
    return wb[SHEET]


def test_only_current_week_true_writes_current_block_default_writes_all():
    snap = {"I.A.4.3|ma": "I.A.4.3", "I.A.4.3|ht": "Done W3", "I.A.4.3|w1vd": "W1 issue"}
    v = _ver(wk="w3", snap=snap, hidden={"x": True, "mang": True})
    ws1 = _ws(v, only_current_week=True, ex_cols="vis")
    assert ws1["AR3"].value == "Done W3" and ws1["AN3"].value is None
    assert ws1.column_dimensions["X"].hidden is True and ws1.column_dimensions["A"].hidden is True
    assert ws1.column_dimensions["B"].hidden is not True

    ws2 = _ws(v, ex_cols="all")  # default only_current_week=False
    assert ws2["AN3"].value == "W1 issue" and ws2["AR3"].value == "Done W3"
    assert ws2.column_dimensions["X"].hidden is not True


def test_raw_notes_dates_styles_and_new_code():
    snap = {
        "I.C.1.2|ma": "I.C.1.2", "I.C.1.2|start": "01/06/2026", "I.C.1.2|end": "31/12/2026",
        "I.C.1.2|note": "Note A · B · I sửa tay (Jira: OPEN)", "I.C.1.2|ht": "Text W3",
        "I.Z.9.1|ma": "I.Z.9.1", "I.Z.9.1|mang": "New Group", "I.Z.9.1|viec": "New Project",
    }
    v = _ver(wk="w3", snap=snap, raw_notes={"I.C.1.2": "Note A · B"},
             fmt={"I.C.1.2|ht": {"b": True, "color": "#B91C1C"}}, wrap={"I.C.1.2|ht": True})
    ws = _ws(v, append_override_note=False)
    assert ws.cell(3, 2).value == "I.C.1.2" and ws.cell(3, 14).value == "Note A · B"
    assert isinstance(ws.cell(3, 7).value, datetime) and ws.cell(3, 7).value.strftime("%Y-%m-%d") == "2026-06-01"
    assert ws.cell(3, 7).number_format == "d/m/yyyy"
    assert ws.cell(3, 44).font.bold is True and ws.cell(3, 44).font.color.rgb == "00B91C1C"
    assert ws.cell(3, 44).alignment.wrap_text is True
    assert [ws.cell(4, c).value for c in (1, 2, 3)] == ["New Group", "I.Z.9.1", "New Project"]
    assert _ws(v, append_override_note=True).cell(3, 14).value == "Note A · B · I sửa tay (Jira: OPEN)"


def test_week_labels_follow_cycle_month():
    ws = _ws(_ver(wk="w1", month="2026_12", snap={"a.b.c|ma": "a.b.c"}))
    assert ws["AL1"].value == "Tuần 01/12 (từ 01/12 - 06/12/2026)"
    assert ws["AO1"].value == "Tuần 02/12 (từ 07/12 - 14/12/2026)"
    assert ws["AU1"].value == "Tuần 04/12 (từ 23/12 - 30/12/2026)"
    assert {str(r) for r in ws.merged_cells.ranges} >= {"AL1:AN1", "AO1:AQ1", "AR1:AT1", "AU1:AW1"}
    assert _ws(_ver(wk="w3", snap={"a.b.c|ma": "a.b.c"}))["AL1"].value == "Tuần 01/11 (từ 31/10 - 06/11/2026)"


def test_few_rows_trim_template_and_mang_written_once_per_group():
    snap = {"I.A.4.1|ma": "I.A.4.1", "I.A.4.1|mang": "I.A.4", "I.A.4.2|ma": "I.A.4.2", "I.A.4.2|mang": "I.A.4",
            "I.B.1.1|ma": "I.B.1.1", "I.B.1.1|mang": "I.B.1"}
    p = build_excel_from_version(_ver(snap=snap))[0]
    ws = openpyxl.load_workbook(p)[SHEET]
    assert ws.max_row == 5
    assert [ws.cell(r, 1).value for r in (3, 4, 5)] == ["I.A.4", None, "I.B.1"]
    assert ws.cell(4, 1).border.left.style == ws.cell(3, 1).border.left.style == "thin"
    assert not [r for r in ws.row_dimensions if r > 5 and ws.row_dimensions[r].height]
    xml = zipfile.ZipFile(p).read("xl/worksheets/sheet1.xml").decode()
    assert not re.search(r'<row r="(?:[6-9]|[1-9]\d)"', xml)  # no leftover empty template rows
    cols = sorted((int(a), int(b)) for a, b in re.findall(r'<col min="(\d+)" max="(\d+)"', xml))
    assert all(b1 < a2 for (_, b1), (a2, _) in zip(cols, cols[1:]))  # no overlapping <col> ranges


def test_split_group_is_regrouped_in_first_appearance_order():
    snap = {"m1|ma": "m1", "m1|mang": "A", "m2|ma": "m2", "m2|mang": "B", "m3|ma": "m3", "m3|mang": "A"}
    ws = _ws(_ver(snap=snap))
    assert [ws.cell(r, 2).value for r in (3, 4, 5)] == ["m1", "m3", "m2"]
    assert [ws.cell(r, 1).value for r in (3, 4, 5)] == ["A", None, "B"]


def test_many_rows_extend_with_row3_style():
    snap = {f"I.A.{i}.1|ma": f"I.A.{i}.1" for i in range(75)}
    ws = _ws(_ver(snap=snap))
    assert ws.max_row == 77 and ws.cell(77, 2).value == "I.A.74.1"
    assert ws.cell(77, 3).border.left.style == ws.cell(3, 3).border.left.style == "thin"


def test_no_rows_clears_template_body():
    ws = _ws(_ver(snap={}))
    assert ws.max_row == 2 and ws["B2"].value == "Mã DA"


def test_duplicate_ma_rows_export_separately():
    snap = {"x.x.x|ma": "x.x.x", "x.x.x|viec": "A", "x.x.x#2|ma": "x.x.x", "x.x.x#2|viec": "B",
            "x.x.x#3|viec": "C"}  # no |ma key: the raw code comes from the snapshot key
    ws = _ws(_ver(snap=snap), append_override_note=False)
    assert [(ws.cell(r, 2).value, ws.cell(r, 3).value) for r in (3, 4, 5)] == [("x.x.x", "A"), ("x.x.x", "B"), ("x.x.x", "C")]


def test_formula_injection_escaped_dates_kept():
    bad = ["=1+1", "+cmd", "-2+3", "@SUM(A1)", "\t=1", " =x"]
    assert [_safe_excel_value(s) for s in bad] == ["'=1+1", "'+cmd", "'-2+3", "'@SUM(A1)", "'\t=1", "' =x"]
    assert _safe_excel_value("") == "" and _safe_excel_value("ok") == "ok" and _safe_excel_value(5) == 5
    snap = {"m|ma": "m", "m|viec": "=1+1", "m|mang": "@SUM(A1)", "m|note": "-2+3", "m|start": "01/06/2026"}
    ws = _ws(_ver(snap=snap), append_override_note=True)
    assert (ws["C3"].value, ws["A3"].value, ws["N3"].value) == ("'=1+1", "'@SUM(A1)", "'-2+3")
    assert ws["C3"].data_type == "s" and isinstance(ws["G3"].value, datetime)


def test_auto_fit_widths_and_heights():
    snap = {"m1|ma": "m1", "m1|muctieu": "x" * 200, "m1|ht": "a\nb\nc\nd\ne",
            "m2|ma": "m2", "m2|viec": "Ngắn"}
    ws = _ws(_ver(snap=snap))
    assert ws.column_dimensions["D"].width >= 35 and ws["D3"].alignment.wrap_text is True
    assert ws.column_dimensions["B"].width <= 20
    assert ws.row_dimensions[3].height > 51.6 and ws.row_dimensions[4].height == 51.6  # never below the template row height
    assert ws["AR3"].alignment.wrap_text is True


def test_filename_sanitized():
    assert sanitize_export_filename("../..\\evil/x", "d.xlsx") == "x.xlsx"
    assert sanitize_export_filename("", "d.xlsx") == "d.xlsx"
    assert sanitize_export_filename("a.xlsx", "d.xlsx") == "a.xlsx"


def test_excel_preserves_template_styles_merges_validations_over_70_rows():
    ws = _ws(_ver(snap={f"I.A.{i}.1|ma": f"I.A.{i}.1" for i in range(75)}))
    assert {str(r) for r in ws.merged_cells.ranges} >= {"AL1:AN1", "AO1:AQ1", "AR1:AT1", "AU1:AW1"}
    assert ws["C3"].font.name == "Times New Roman" and ws["C70"].font.name == "Arial"
    for r in (3, 70, 71, 77):
        assert (ws[f"E{r}"].alignment.horizontal, ws[f"E{r}"].alignment.vertical, ws[f"E{r}"].alignment.wrap_text) == ("left", "top", True)
    assert ws["C71"].font.name == ws["C77"].font.name == "Arial"  # extra rows continue the template's last body row
    assert {str(d.sqref) for d in ws.data_validations.dataValidation} == {"I3:I77", "J3:J77"}
    assert abs(ws.column_dimensions["C"].width - 22.6) < 0.1 and abs(ws.column_dimensions["D"].width - 39.9) < 0.1  # template widths stay


def test_excel_vis_mode_blanks_hidden_column_values():
    snap = {"m|ma": "m", "m|kpi": "secret KPI", "m|viec": "Visible"}
    ws = _ws(_ver(snap=snap, hidden={"kpi": True}), ex_cols="vis")
    assert ws["E3"].value is None and ws.column_dimensions["E"].hidden is True and ws["C3"].value == "Visible"
    ws_all = _ws(_ver(snap=snap, hidden={"kpi": True}), ex_cols="all")
    assert ws_all["E3"].value == "secret KPI" and ws_all.column_dimensions["E"].hidden is not True


def test_excel_only_current_week_blanks_other_week_blocks():
    snap = {"m|ma": "m", "m|w1ht": "W1", "m|w2ht": "W2", "m|ht": "W3", "m|w4ht": "W4"}
    ws = _ws(_ver(wk="w2", snap=snap), only_current_week=True)
    assert [ws[c].value for c in ("AL3", "AO3", "AR3", "AU3")] == [None, "W2", None, None]
