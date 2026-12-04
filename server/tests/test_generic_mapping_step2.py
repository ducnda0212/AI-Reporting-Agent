import io

import openpyxl
from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.app.modules.mapping.convert_router import router

SRC = (
    "Mã CV,Tên công việc,Người phụ trách,Hạn,Tình trạng,Phòng ban,Cập nhật,Khó khăn,Ngày tạo,Độ ưu tiên,Nhãn\n"
    "DA01,DA01 Cổng thanh toán,an.nv@vin.vn,2026-03-14,In Progress,Khối KD,Xong 80%,Chờ API,2026-01-02,High,x\n"
    "DA02,DA02 App khách hàng,binh.tt@vin.vn,2026-03-20,Done,Khối KD,Xong,,2026-01-05,Low,\n"
    ",DA03 Kho dữ liệu,chi.lm@vin.vn,2026-04-02,Blocked,Khối VH,Chờ,Thiếu GPU,2026-01-09,High,y\n"
)
TPL = [["Mã dự án", "Tên dự án", "Người phụ trách", "Hạn hoàn thành", "Tình trạng", "Khối", "Ghi chú tuần", "Ngân sách"],
       ["DA00", "Mẫu", "Nguyễn Văn A", "14/03/2026", "Đang làm", "Khối KD", "", ""],
       ["DA00", "Mẫu 2", "Trần Văn B", "20/03/2026", "Đã xong", "Khối VH", "", ""],
       ["DA00", "Mẫu 3", "Lê Văn C", "21/03/2026", "Tạm dừng", "Khối KD", "", ""],
       ["DA00", "Mẫu 4", "Lê Văn D", "22/03/2026", "Đang làm", "Khối VH", "", ""]]


def _tpl_bytes():
    wb = openpyxl.Workbook()
    for r in TPL:
        wb.active.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def _analyze():
    r = _client().post("/api/v1/convert/analyze", files={"source_file": ("a.csv", SRC.encode(), "text/csv"), "template_file": ("m.xlsx", _tpl_bytes(), "application/octet-stream")})
    assert r.status_code == 200, r.text
    return r.json()


def test_analyze_non_jira_pair():
    j = _analyze()
    by = {p["target"]: p for p in j["proposals"]}
    assert j["source_rows"] == 3 and len(j["proposals"]) == 8
    # same column, but emails have no name table yet -> not "ok" until the user supplies/confirms the conversion
    assert by["Người phụ trách"]["source"] == "Người phụ trách" and by["Người phụ trách"]["level"] == "wn"
    assert by["Người phụ trách"]["preview"][0]["warning"]
    assert by["Hạn hoàn thành"]["source"] == "Hạn" and by["Hạn hoàn thành"]["transform"]["kind"] == "date"
    assert by["Hạn hoàn thành"]["preview"][0] == {"before": "2026-03-14", "after": "14/03/2026", "warning": None}
    assert by["Khối"]["source"] == "Phòng ban"
    assert by["Tình trạng"]["transform"]["kind"] in ("value_map", "copy") and by["Tình trạng"]["source"] == "Tình trạng"
    assert by["Ngân sách"]["level"] == "bd" and by["Ngân sách"]["source"] is None
    s = j["summary"]
    assert s["ok"] + s["wn"] + s["bd"] == s["total"] == 8


def test_code_and_name_from_same_column():
    by = {p["target"]: p for p in _analyze()["proposals"]}
    assert by["Tên dự án"]["source"] in ("Tên công việc",)
    assert by["Mã dự án"]["source"] in ("Mã CV", "Tên công việc")  # empty cell in Mã CV is why Tên công việc must stay a candidate
    assert "Tên công việc" in [c["source"] for c in by["Mã dự án"]["candidates"]]


def test_errors():
    c = _client()
    r = c.post("/api/v1/convert/analyze", files={"source_file": ("a.pdf", b"x", "x"), "template_file": ("m.csv", b"A\n", "x")})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "E_FILE_UNSUPPORTED_FORMAT"
    r = c.post("/api/v1/convert/analyze", files={"source_file": ("a.csv", b"", "x"), "template_file": ("m.csv", b"A\n", "x")})
    assert r.status_code == 422


def test_preview_dry_run_counts_and_errors():
    import json
    c = _client()
    files = lambda: {"source_file": ("a.csv", SRC.encode(), "text/csv")}  # noqa: E731
    mapping = [
        {"target": "Hạn hoàn thành", "source": "Hạn", "transform": {"kind": "date"}},
        {"target": "Người phụ trách", "source": "Người phụ trách", "transform": {"kind": "email_to_name"}},
        {"target": "Mã dự án", "source": "Mã CV", "transform": {"kind": "copy"}},
        {"target": "Ngân sách", "source": None, "transform": {"kind": "empty"}},
    ]
    r = c.post("/api/v1/convert/preview", files=files(), data={"mapping": json.dumps(mapping)})
    assert r.status_code == 200, r.text
    j = r.json()
    by = {x["target"]: x for x in j["columns"]}
    assert j["rows_in"] == 3 and j["rows_out"] == 3
    assert by["Hạn hoàn thành"]["filled"] == 3 and by["Hạn hoàn thành"]["preview"][0]["after"] == "14/03/2026"
    assert by["Người phụ trách"]["warn_count"] == 3 and by["Người phụ trách"]["warn_examples"]
    assert by["Mã dự án"]["filled"] == 2  # the third row has an empty Mã CV
    assert by["Ngân sách"]["filled"] == 0 and j["warnings_total"] == 3
    bad = c.post("/api/v1/convert/preview", files=files(), data={"mapping": json.dumps([{"target": "X", "source": "Không có", "transform": {"kind": "copy"}}])})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "E_MAPPING_INVALID"
    assert c.post("/api/v1/convert/preview", files=files(), data={"mapping": "not json"}).status_code == 422
    unk = c.post("/api/v1/convert/preview", files=files(), data={"mapping": json.dumps([{"target": "X", "source": "Hạn", "transform": {"kind": "bay"}}])})
    assert unk.status_code == 422
