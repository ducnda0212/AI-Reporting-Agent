import io

import openpyxl

from server.app.modules.mapping import transforms as T
from server.app.modules.mapping.fingerprint import diff_columns, fingerprint, similarity
from server.app.modules.mapping.template_reader import read_template


def _xlsx(rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_template_headers_and_inference():
    data = _xlsx([["Mã dự án", "Tình trạng", "Hạn", "Ghi chú"], ["DA01", "Đang làm", "2026-03-14", "x"], ["DA02", "Xong", "2026-03-20", "y z"], ["DA03", "Đang làm", "2026-04-02", "w"]])
    t = read_template(data, "m.xlsx")
    assert t.names == ["Mã dự án", "Tình trạng", "Hạn", "Ghi chú"]
    kinds = {c.name: c.kind for c in t.columns}
    assert kinds["Hạn"] == "date"
    assert t.columns[1].allowed == ["Đang làm", "Xong"]
    assert t.columns[3].allowed == []  # all different: free text, not a list
    assert t.columns[2].allowed == []  # dates are never a list


def test_template_header_only():
    t = read_template("A,B\n".encode(), "m.csv")
    assert t.names == ["A", "B"] and t.sample_rows == 0 and not t.columns[0].allowed


def test_fingerprint_ignores_order_accent_case():
    a = fingerprint(["Mã CV", "Tên"], ["Đích"])
    assert a == fingerprint(["ten", "MA CV"], ["dich"])
    assert a != fingerprint(["Mã CV"], ["Đích"])


def test_similarity_and_diff():
    assert similarity(["a", "b", "c"], ["A", "B", "c"]) == 1.0
    assert 0.4 < similarity(["a", "b", "c"], ["a", "b", "d"]) < 0.6
    d = diff_columns(["a", "b"], ["b", "c"])
    assert d == {"same": ["b"], "added": ["c"], "removed": ["a"]}


def test_code_transforms():
    assert T.apply("cut_code", ["DA01 Cổng thanh toán"]).value == "DA01"
    assert T.apply("drop_code", ["DA01 Cổng thanh toán"]).value == "Cổng thanh toán"
    assert T.apply("drop_code", ["DA01 - Kho"]).value == "Kho"
    r = T.apply("cut_code", ["Không có mã"])
    assert r.value == "" and r.warning


def test_email_map_date_join_empty():
    assert T.apply("email_to_name", ["an.nv@vin.vn"], {"names": {"AN.NV@vin.vn": "Nguyễn Văn An"}}).value == "Nguyễn Văn An"
    r = T.apply("email_to_name", ["x@vin.vn"])
    assert r.value == "x@vin.vn" and r.warning
    assert T.apply("value_map", ["in progress"], {"table": {"In Progress": "Đang làm"}}).value == "Đang làm"
    assert T.apply("value_map", ["Blocked"], {"table": {}}).warning
    assert T.apply("date", ["2026-03-14"]).value == "14/03/2026"
    assert T.apply("date", ["03/14/2026 10:00"]).value == "14/03/2026"
    assert T.apply("date", ["abc"]).warning
    assert T.apply("join", ["Xong 80%", "", "Chờ API"]).value == "Xong 80%; Chờ API"
    assert T.apply("empty", ["x"]).value == "" and T.apply("copy", [" a "]).value == "a"


def test_generic_reader_keeps_non_jira_headers():
    from server.app.modules.mapping.generic_reader import read_generic
    t = read_generic("Key,Tiêu đề,Key\n1,a,2\n\n,,\n3,b,4\n".encode(), "x.csv")
    assert t.headers == ["Key_0", "Tiêu đề", "Key_1"]  # no Jira renaming, duplicates suffixed
    assert len(t.records) == 2 and t.skipped_empty_rows == 1


def test_generic_reader_skips_title_rows_and_xlsx():
    from server.app.modules.mapping.generic_reader import read_generic
    data = _xlsx([["Báo cáo tuần", None, None], [None, None, None], ["Mã", "Tên", "Hạn"], ["DA01", "A", "2026-01-02"]])
    t = read_generic(data, "m.xlsx")  # title line has 1 filled cell vs 3 -> skipped automatically
    assert t.headers == ["Mã", "Tên", "Hạn"] and t.records[0]["Mã"] == "DA01"
    t = read_generic(data, "m.xlsx", header_row=2)
    assert t.headers == ["Mã", "Tên", "Hạn"] and t.records[0]["Mã"] == "DA01"
