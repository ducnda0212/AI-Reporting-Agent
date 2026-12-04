"""Bước 3 của luồng "mẫu báo cáo khác": chạy đầy đủ, xuất file, kho lưu cách chuyển, trợ lý nối cột (V-LLM giả)."""
import csv
import io
import json

import openpyxl
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from server.app.ai import convert_assist
from server.app.core.database import get_db
from server.app.models import convert as _convert_model  # noqa: F401  (register table)
from server.app.models.base import Base
from server.app.modules.mapping.convert_router import router
from test_generic_mapping_step2 import SRC, _tpl_bytes

FILES = lambda: {"source_file": ("a.csv", SRC.encode(), "text/csv"), "template_file": ("m.xlsx", _tpl_bytes(), "application/octet-stream")}  # noqa: E731
MAPPING = [
    {"target": "Mã dự án", "source": "Mã CV", "transform": {"kind": "copy"}},
    {"target": "Hạn hoàn thành", "source": "Hạn", "transform": {"kind": "date"}},
    {"target": "Ngân sách", "source": None, "transform": {"kind": "empty"}},
]


@pytest.fixture()
def client():
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(eng)
    Session = sessionmaker(bind=eng)
    app = FastAPI()
    app.include_router(router)

    def _db():
        with Session() as s:
            yield s
    app.dependency_overrides[get_db] = _db
    return TestClient(app)


def test_run_returns_counts_and_first_rows(client):
    r = client.post("/api/v1/convert/run", files={"source_file": FILES()["source_file"]}, data={"mapping": json.dumps(MAPPING)})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["targets"] == ["Mã dự án", "Hạn hoàn thành", "Ngân sách"] and j["rows_out"] == 3
    assert j["rows"][0] == ["DA01", "14/03/2026", ""] and len(j["rows"]) == 3 and j["truncated"] is False


def test_export_xlsx_and_csv(client):
    f = {"source_file": FILES()["source_file"]}
    x = client.post("/api/v1/convert/export", files=f, data={"mapping": json.dumps(MAPPING), "fmt": "xlsx", "name": "Báo cáo T11"})
    assert x.status_code == 200 and "attachment" in x.headers["content-disposition"]
    ws = openpyxl.load_workbook(io.BytesIO(x.content)).active
    assert [c.value for c in ws[1]] == ["Mã dự án", "Hạn hoàn thành", "Ngân sách"] and ws["B2"].value == "14/03/2026" and ws.max_row == 4
    c = client.post("/api/v1/convert/export", files={"source_file": FILES()["source_file"]}, data={"mapping": json.dumps(MAPPING), "fmt": "csv"})
    assert c.content.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(c.content.decode("utf-8-sig"))))
    assert rows[0][0] == "Mã dự án" and rows[1][:2] == ["DA01", "14/03/2026"]
    assert client.post("/api/v1/convert/export", files={"source_file": FILES()["source_file"]}, data={"mapping": json.dumps(MAPPING), "fmt": "pdf"}).status_code == 422


def test_export_uses_the_table_the_user_edited(client):
    table = {"head": ["Mã dự án", "Ghi chú"], "rows": [["DA01", "sửa tay"], ["DA02", ""]]}
    r = client.post("/api/v1/convert/export", data={"table": json.dumps(table), "fmt": "csv"})
    assert r.status_code == 200
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert rows == [["Mã dự án", "Ghi chú"], ["DA01", "sửa tay"], ["DA02", ""]]
    assert client.post("/api/v1/convert/export", data={"fmt": "csv"}).status_code == 422  # không có bảng cũng không có file
    assert client.post("/api/v1/convert/export", data={"table": "{bad", "fmt": "csv"}).status_code == 422


def _two_sheet_template():
    """Sheet đầu là trang ghi chú (2 cột), sheet sau mới là mẫu thật: bộ đọc phải tự chọn đúng sheet."""
    wb = openpyxl.Workbook()
    wb.active.title = "Ghi chú"
    wb.active.append(["Trạng thái", "Bản gộp, chờ PMO duyệt. Gộp từ v0.1 và bản A"])
    wb.active.append(["IN PROGRESS", ""])
    ws = wb.create_sheet("Mẫu báo cáo")
    ws.append(["Mã dự án", "Tên dự án", "Người phụ trách", "Hạn hoàn thành", "Tình trạng", "Khối", "Ghi chú tuần", "Ngân sách"])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_sheets_listing_and_auto_pick_of_the_real_table(client):
    data = _two_sheet_template()
    r = client.post("/api/v1/convert/sheets", files={"file": ("m.xlsx", data, "application/octet-stream")})
    assert r.status_code == 200
    sh = r.json()["sheets"]
    assert [s["name"] for s in sh] == ["Ghi chú", "Mẫu báo cáo"] and [s["best"] for s in sh] == [False, True]
    csv_r = client.post("/api/v1/convert/sheets", files={"file": ("a.csv", SRC.encode(), "text/csv")}).json()["sheets"]
    assert len(csv_r) == 1 and csv_r[0]["best"]
    # analyze không chỉ định sheet: lấy đủ 8 cột của mẫu thật, không phải 2 cột của trang ghi chú
    a = client.post("/api/v1/convert/analyze", files={"source_file": FILES()["source_file"], "template_file": ("m.xlsx", data, "application/octet-stream")}).json()
    assert len(a["template_columns"]) == 8 and a["template_columns"][0] == "Mã dự án"
    # chọn tay sheet 0 thì đúng là trang ghi chú
    a0 = client.post("/api/v1/convert/analyze", files={"source_file": FILES()["source_file"], "template_file": ("m.xlsx", data, "application/octet-stream")}, data={"template_sheet": "0"}).json()
    assert a0["template_columns"][0] == "Trạng thái"


def test_saved_mappings_crud_and_overwrite(client):
    body = {"name": "Jira → Mẫu tuần", "fingerprint": "abc", "source_columns": ["A"], "template_columns": ["B"], "mapping": MAPPING}
    a = client.post("/api/v1/convert/saved", json=body).json()
    b = client.post("/api/v1/convert/saved", json={**body, "mapping": MAPPING[:1]}).json()
    assert a["id"] == b["id"]  # cùng tên + cùng bố cục file: ghi đè, không nhân đôi
    lst = client.get("/api/v1/convert/saved").json()
    assert len(lst) == 1 and len(lst[0]["mapping"]) == 1 and lst[0]["use_count"] == 0
    u = client.post(f"/api/v1/convert/saved/{a['id']}/use").json()
    assert u["use_count"] == 1 and u["last_used_at"]
    assert client.delete(f"/api/v1/convert/saved/{a['id']}").status_code == 204
    assert client.get("/api/v1/convert/saved").json() == [] and client.delete(f"/api/v1/convert/saved/{a['id']}").status_code == 404


def test_assist_mock_mode_uses_rules_for_unlinked_columns(client, monkeypatch):
    monkeypatch.setattr(convert_assist.settings, "mode", "mock")
    r = client.post("/api/v1/convert/assist", files=FILES(), data={"mapping": json.dumps([{"target": "Tình trạng", "source": None, "transform": {"kind": "empty"}}])})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["mode"] == "mock" and "AI_MODE=vllm" in j["reply"]
    assert any(c["target"] == "Tình trạng" and c["source"] == "Tình trạng" for c in j["changes"])


def _fake_llm(monkeypatch, data, sink=None):
    monkeypatch.setattr(convert_assist.settings, "mode", "vllm")
    monkeypatch.setattr(convert_assist.settings, "api_key", "k")
    monkeypatch.setattr(convert_assist.settings, "base_url", "http://x/v1")

    def chat_json(messages, schema, **kw):
        if sink is not None:
            sink.append(messages)
        return {"data": data, "content": json.dumps(data)}
    monkeypatch.setattr(convert_assist.client, "chat_json", chat_json)


def test_assist_vllm_validates_and_previews_and_masks(client, monkeypatch):
    sent = []
    _fake_llm(monkeypatch, {"reply": "Mình đọc thấy Hạn là ngày.", "changes": [
        {"target": "Hạn hoàn thành", "source": "Hạn", "kind": "date", "table": [], "fmt": "%d.%m.%Y", "reason": "Giá trị dạng 2026-03-14"},
        {"target": "Tình trạng", "source": "Tình trạng", "kind": "value_map", "table": [{"from": "In Progress", "to": "Đang làm"}, {"from": "Done", "to": "Đã xong"}], "fmt": "", "reason": "Trạng thái Jira"},
        {"target": "Cột không có", "source": "Hạn", "kind": "copy", "table": [], "fmt": "", "reason": "bịa"},
        {"target": "Mã dự án", "source": "Cột AI bịa ra", "kind": "copy", "table": [], "fmt": "", "reason": "bịa"},
        {"target": "Khối", "source": "Phòng ban", "kind": "email_to_name", "table": [], "fmt": "", "reason": "phép không cho phép"},
        {"target": "Ngân sách", "source": "", "kind": "copy", "table": [], "fmt": "", "reason": "không có nguồn"},
    ]}, sent)
    r = client.post("/api/v1/convert/assist", files=FILES(), data={"mapping": json.dumps(MAPPING), "message": "Đề xuất giúp mình", "history": json.dumps([{"role": "user", "text": "chào an.nv@vin.vn"}])})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["mode"] == "vllm" and j["reply"].startswith("Mình đọc thấy")
    by = {c["target"]: c for c in j["changes"]}
    assert set(by) == {"Hạn hoàn thành", "Tình trạng"}  # tên bịa, phép không cho phép, đề xuất trùng cái đang có (Ngân sách để trống) đều bị loại
    assert by["Hạn hoàn thành"]["after"] == "14.03.2026" and by["Hạn hoàn thành"]["transform"]["fmt"] == "%d.%m.%Y"
    assert by["Tình trạng"]["transform"]["table"]["Done"] == "Đã xong" and by["Tình trạng"]["after"] == "Đang làm"
    prompt = json.dumps(sent[0], ensure_ascii=False)
    assert "an.nv@vin.vn" not in prompt and "binh.tt@vin.vn" not in prompt and "[email]" in prompt  # email không rời khỏi máy chủ
    assert "In Progress" in prompt and "cot_nguon" in prompt and "cho_phep" in prompt  # AI được đọc giá trị mẫu và danh sách cho phép


def test_assist_unmasks_person_names_in_reply(client, monkeypatch):
    sent = []
    _fake_llm(monkeypatch, {"reply": "Cột này là tên người.", "changes": []}, sent)
    r = client.post("/api/v1/convert/assist", files=FILES(), data={"mapping": "[]"})
    assert r.status_code == 200 and r.json()["changes"] == []


def test_assist_ai_failure_is_502_with_code(client, monkeypatch):
    from server.app.ai.llm import VllmError
    monkeypatch.setattr(convert_assist.settings, "mode", "vllm")
    monkeypatch.setattr(convert_assist.settings, "api_key", "k")
    monkeypatch.setattr(convert_assist.settings, "base_url", "http://x/v1")
    monkeypatch.setattr(convert_assist.client, "chat_json", lambda *a, **k: (_ for _ in ()).throw(VllmError("hết thời gian chờ")))
    r = client.post("/api/v1/convert/assist", files=FILES(), data={"mapping": "[]"})
    assert r.status_code == 502 and r.json()["detail"]["code"] == "E_AI_UNAVAILABLE"
