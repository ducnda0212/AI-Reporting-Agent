"""Bước 4: hồ sơ hai đầu (B0) và chấm điểm theo phân bố nhãn (B2-B3) của playbook."""
import io

import openpyxl

from server.app.modules.mapping import ai_matcher
from server.app.modules.mapping.generic_reader import read_generic_meta
from server.app.modules.mapping.profile import kind_of, profile_table
from server.app.modules.mapping.template_reader import read_template
from test_generic_mapping_step2 import _client


def _xlsx(rows):
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_profile_kinds_and_distribution():
    assert kind_of([]) == "empty"
    assert kind_of(["2026-01-02", "2026-02-03"]) == "date"
    assert kind_of(["1", "2.5", "30%"]) == "number"
    assert kind_of(["a@x.vn", "b@y.vn"]) == "email"
    assert kind_of(["On track"] * 3 + ["Late"] * 2) == "list"
    assert kind_of(["alpha", "beta", "gamma", "delta"]) == "text"
    t, meta = read_generic_meta(b"Status,Ghi chu\nOn track,a\nOn track,b\nLate,c\n", "x.csv")
    p = profile_table(t.headers, t.records, meta)
    st = next(c for c in p["cols"] if c["name"] == "Status")
    assert st["kind"] == "list" and st["closed"] and st["top"][0] == ["On track", 2] and st["filled"] == 3


def test_header_not_first_duplicate_and_sparse_warnings():
    data = _xlsx([
        ["BÁO CÁO TUẦN 48", "", "", "", ""],
        ["Mã", "Tên", "Delivery status", "Delivery status", "Hạn"],
        ["A1", "x", "On track", "", "2026-01-01"],
        ["A2", "y", "Late", "", "2026-01-02"],
        ["1. Nhóm A", "", "", "", ""],
        ["A3", "z", "On track", "", "2026-01-03"],
        [None, None, None, None, None],
    ])
    t, meta = read_generic_meta(data, "m.xlsx")
    assert meta.header_row == 1 and meta.title_lines == ["BÁO CÁO TUẦN 48"]
    assert meta.duplicate_names == {"Delivery status": 2} and meta.sparse_rows == 1 and meta.blank_rows == 1
    codes = {w["code"]: w for w in profile_table(t.headers, t.records, meta)["warnings"]}
    assert {"HEADER_NOT_FIRST", "DUP_HEADER_EMPTY_COPY", "SPARSE_ROWS"} <= set(codes)
    assert codes["DUP_HEADER_EMPTY_COPY"]["level"] == "warn" and codes["DUP_HEADER_EMPTY_COPY"]["columns"] == ["Delivery status_0", "Delivery status_1"]


def test_distribution_picks_the_whole_vector_not_the_most_common_label():
    # playbook bẫy 1: cả hai cột nguồn đều có On track = 9; chỉ cột có đủ vector (9,7,2) là đúng
    tpl = ["TRẠNG THÁI 1"] + ["On track"] * 9 + ["At risk"] * 7 + ["Late"] * 2
    delivery = ["On track"] * 9 + ["At risk"] * 7 + ["Late"] * 2
    progress = ["On track"] * 9 + ["At risk"] * 6 + ["Late"] * 3
    schema = read_template(_xlsx([[v] for v in tpl]), "m.xlsx")
    assert schema.columns[0].dist[0] == ("On track", 9)
    recs = [{"Cột A": a, "Cột B": b} for a, b in zip(progress, delivery)]  # tên cột không giúp gì: cố ý vô nghĩa
    props = ai_matcher.analyze(["Cột A", "Cột B"], recs, schema)
    p = props[0]
    assert p.source == "Cột B" and p.level == "ok" and p.score >= 0.95
    assert "trùng khít" in p.reason
    assert any("Phân bố nguồn" in e for e in p.evidence) and any("Phân bố mẫu" in e for e in p.evidence)
    other = next(c for c in p.candidates if c["source"] == "Cột A")
    assert other["score"] < 0.85  # gần giống nhưng không được tin ngang cột đúng


def test_empty_template_gives_no_distribution_evidence():
    schema = read_template(_xlsx([["Trạng thái"]]), "m.xlsx")
    assert schema.columns[0].dist == []
    recs = [{"Cột A": "On track"}] * 4
    assert ai_matcher.analyze(["Cột A"], recs, schema)[0].level == "bd"  # không có phân bố mẫu, không có tên chung: không đoán


def test_analyze_endpoint_returns_profiles_and_evidence():
    src = "Mã,Delivery status,Delivery status\nA1,On track,\nA2,Late,\nA3,On track,\n".encode()
    tpl = _xlsx([["Mã", "Trạng thái"], ["A0", "On track"], ["A0", "On track"], ["A0", "Late"]])
    r = _client().post("/api/v1/convert/analyze", files={"source_file": ("a.csv", src, "text/csv"), "template_file": ("m.xlsx", tpl, "application/octet-stream")})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["source_profile"]["rows"] == 3 and j["template_profile"]["rows"] == 3
    assert any(w["code"] == "DUP_HEADER_EMPTY_COPY" for w in j["source_profile"]["warnings"])
    by = {p["target"]: p for p in j["proposals"]}
    assert by["Trạng thái"]["source"] == "Delivery status_0" and by["Trạng thái"]["evidence"]
