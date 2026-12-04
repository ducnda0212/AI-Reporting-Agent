"""Bước 10: phiếu dọc được xoay thành bảng ngang; trợ lý nhớ nhật ký (AI đã làm gì, người dùng sửa gì), biết ô người dùng đang chọn,
và chạy như một agent: gọi công cụ (xem cột, xem ô, tìm chữ, chạy thử) rồi mới trả đề xuất."""
import io
import json

import openpyxl

from server.app.ai import convert_assist
from server.app.modules.mapping.generic_reader import read_generic_meta
from server.app.modules.mapping.template_reader import read_template
from test_generic_mapping_step2 import _client
from test_generic_mapping_step9 import CUR, HEAD, RECS, _ch, _fake, _tpl

FORM = [["PHIẾU CẬP NHẬT DỰ ÁN TUẦN"], ["Trường thông tin", "Nội dung cập nhật"], ["Mã dự án", "GSM-AI-2026-09"],
        ["Tên sáng kiến", "Tự động hóa đối soát"], ["PIC", "Trần Quốc Bảo (bao.tq@gsm-demo.local)"], ["Ngày cập nhật", "2026-12-03"],
        ["Trạng thái chung", "In Progress"], ["Tiến độ theo tuần", "[W1] Chốt yêu cầu; [W2] Làm API; [W3] Tích hợp"]]
TPL_B = [["BẢNG TỔNG HỢP"], ["Mã dự án", "Họ tên PIC", "Email PIC", "Ngày cập nhật", "Tuần 1", "Tuần 2", "Tuần 4"]]


def _xlsx(*sheets):
    wb = openpyxl.Workbook()
    for i, rows in enumerate(sheets):
        ws = wb.active if i == 0 else wb.create_sheet(f"S{i}")
        for r in rows:
            ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_vertical_form_is_pivoted_into_one_row():
    t, meta = read_generic_meta(_xlsx(FORM), "a.xlsx")
    assert t.headers == ["Mã dự án", "Tên sáng kiến", "PIC", "Ngày cập nhật", "Trạng thái chung", "Tiến độ theo tuần"]
    assert len(t.records) == 1 and t.records[0]["PIC"].startswith("Trần Quốc Bảo")
    assert meta.form["records"] == 1 and meta.form["key_header"] == "Trường thông tin | Nội dung cập nhật"


def test_several_form_sheets_become_several_rows():
    other = [r if r[0] != "Mã dự án" else ["Mã dự án", "GSM-AI-2026-10"] for r in FORM]
    t, meta = read_generic_meta(_xlsx(FORM, other), "a.xlsx")
    assert [r["Mã dự án"] for r in t.records] == ["GSM-AI-2026-09", "GSM-AI-2026-10"] and meta.form["sheets"] == 2


def test_normal_tables_and_templates_are_not_pivoted():
    two_cols = [["Tên", "Email"]] + [[f"Người {i}", f"u{i}@x.vn"] for i in range(8)]
    t, meta = read_generic_meta(_xlsx(two_cols), "a.xlsx")
    assert t.headers == ["Tên", "Email"] and not meta.form
    tpl = read_template(_xlsx(FORM), "m.xlsx")  # mẫu báo cáo không bao giờ xoay
    assert tpl.names[0] == "Trường thông tin"


def test_pivoted_form_converts_with_weeks_and_email_in_brackets():
    c = _client()
    r = c.post("/api/v1/convert/analyze", files={"source_file": ("a.xlsx", _xlsx(FORM), "application/octet-stream"),
                                                 "template_file": ("m.xlsx", _xlsx(TPL_B), "application/octet-stream")})
    assert r.status_code == 200, r.text
    res = r.json()
    assert any(w["code"] == "VERTICAL_FORM" for w in res["source_profile"]["warnings"])
    by = {p["target"]: p for p in res["proposals"]}
    assert by["Email PIC"]["transform"] == {**by["Email PIC"]["transform"], "rule": "tach-theo-ngoac", "args": {"vi_tri": "2"}}
    assert by["Tuần 2"]["source"] == "Tiến độ theo tuần" and by["Tuần 2"]["transform"]["args"] == {"ky": "W2"}
    mapping = [{"target": p["target"], "source": p["source"], "transform": p["transform"]} for p in res["proposals"]]
    out = c.post("/api/v1/convert/run", files={"source_file": ("a.xlsx", _xlsx(FORM), "application/octet-stream")}, data={"mapping": json.dumps(mapping)}).json()
    row = dict(zip(out["targets"], out["rows"][0]))
    assert row["Email PIC"] == "bao.tq@gsm-demo.local" and row["Họ tên PIC"] == "Trần Quốc Bảo"
    assert (row["Tuần 1"], row["Tuần 2"], row["Tuần 4"]) == ("Chốt yêu cầu", "Làm API", "")


JOURNAL = [{"cot": "Mã chuẩn hóa", "ai_dau": {"nguon": "Mã phiếu gốc", "cach": "bỏ phần trong ngoặc", "chac": 82, "ly_do": "dạng Mã (Mức)"},
            "trang_thai": "edited", "su_kien": [{"viec": "Trợ lý đề xuất bỏ GSM-, bạn đã hoàn tác"}]},
           {"cot": "Không có cột này", "trang_thai": "ai"}]


def test_journal_and_focus_reach_the_prompt(monkeypatch):
    sent = []
    _fake(monkeypatch, [{"goi": [], "reply": "ok", "changes": []}], sent)
    convert_assist.assist(HEAD, RECS, _tpl(), CUR, "Xử lý giúp các cột mẫu AI chưa chắc", [], JOURNAL, {"cot": "Mã chuẩn hóa", "dong": 2})
    p = json.loads(sent[0][-1]["content"])
    row = next(d for d in p["dang_noi"] if d["cot_mau"] == "Mã chuẩn hóa")
    assert row["trang_thai"] == "người dùng đã tự chọn" and row["ai_luc_dau"]["chac"] == "82" and "hoàn tác" in row["da_xay_ra"][0]
    assert p["dang_chon"] == {"cot_mau": "Mã chuẩn hóa", "cot_nguon": "Mã phiếu gốc", "dong": 2, "nguon": "GSM-HN-APP-2026-0142 (Thường)", "dang_ra": "GSM-HN-APP-2026-0142"}
    assert "dang_chon" in sent[0][0]["content"] and "xem_cot" in sent[0][0]["content"]


def test_agent_looks_up_then_answers_and_tools_are_reported(monkeypatch):
    sent = []
    look = {"goi": [{"tool": "xem_cot", "cot": "Mã chuẩn hóa", "dong": 0, "tim": "", "thu": {}}, {"tool": "tim", "cot": "", "dong": 0, "tim": "GSM-", "thu": {}},
                    {"tool": "xem_o", "cot": "Mã chuẩn hóa", "dong": 3, "tim": "", "thu": {}}], "reply": "", "changes": []}
    good = _ch([{"op": "regex", "pattern": "^[^(]+"}, {"op": "trim"}, {"op": "replace", "find": "GSM-", "repl": ""}])
    _fake(monkeypatch, [look, {"goi": [], "reply": "Đã bỏ GSM-.", "changes": [good]}, {"goi": [], "reply": "Đúng rồi.", "changes": [dict(good)]}], sent)
    out = convert_assist.assist(HEAD, RECS, _tpl(), CUR, "bỏ chữ GSM")
    tools = json.loads(sent[1][-1]["content"])["ket_qua_cong_cu"]
    assert tools[0]["vi_du_hien_tai"][4:] == [] and len(tools[0]["vi_du_hien_tai"]) == 4   # 5 ví dụ tối đa, file có 4 dòng
    assert tools[1]["so_o"] == 4 and tools[2]["dang_ra"] == "GSM-HN-APP-2026-0143"
    assert out["changes"][0]["after"] == "HN-APP-2026-0141" and out["tools"] == ["Xem cột Mã chuẩn hóa", "Tìm “GSM-”", "Xem dòng 3"]
    assert len(sent) == 3  # chưa chạy thử nên code vẫn cho xem kết quả thật một lần


def test_tried_proposal_skips_the_check_round(monkeypatch):
    sent = []
    good = _ch([{"op": "regex", "pattern": "^[^(]+"}, {"op": "trim"}, {"op": "replace", "find": "GSM-", "repl": ""}])
    _fake(monkeypatch, [{"goi": [{"tool": "chay_thu", "cot": "", "dong": 0, "tim": "", "thu": dict(good, steps=[dict(s) for s in good["steps"]])}], "reply": "", "changes": []},
                        {"goi": [], "reply": "Đã bỏ GSM-: GSM-HN-APP-2026-0141 (Khẩn) → HN-APP-2026-0141.", "changes": [good]}], sent)
    out = convert_assist.assist(HEAD, RECS, _tpl(), CUR, "bỏ chữ GSM")
    tried = json.loads(sent[1][-1]["content"])["ket_qua_cong_cu"][0]
    assert tried["vi_du"][0]["ra"] == "HN-APP-2026-0141" and tried["dong_canh_bao"] == 0
    assert len(sent) == 2 and out["changes"][0]["after"] == "HN-APP-2026-0141" and out["tools"] == ["Chạy thử Mã chuẩn hóa"]


def test_agent_stops_at_the_budget_and_later_errors_keep_the_first_answer(monkeypatch):
    sent = []
    loop = {"goi": [{"tool": "xem_cot", "cot": "Tiêu đề", "dong": 0, "tim": "", "thu": {}}], "reply": "", "changes": []}
    _fake(monkeypatch, [loop, loop, loop, {"goi": [], "reply": "Hết lượt.", "changes": []}], sent)
    out = convert_assist.assist(HEAD, RECS, _tpl(), CUR, "cột tiêu đề lấy từ đâu?")
    assert len(sent) == 4 and out["reply"].startswith("Hết lượt") and json.loads(sent[3][-1]["content"])["con_luot"] == 0

    def boom(messages, schema, **kw):
        if len(calls) == 1:
            raise convert_assist.VllmError("hỏng", 502, "")
        calls.append(1)
        return {"data": {"goi": [], "reply": "Đã bỏ GSM-.", "changes": [_ch([{"op": "replace", "find": "GSM-", "repl": ""}])]}}
    calls = []
    monkeypatch.setattr(convert_assist.client, "chat_json", boom)
    out = convert_assist.assist(HEAD, RECS, _tpl(), CUR, "bỏ chữ GSM")
    assert out["changes"][0]["after"].startswith("HN-APP")


def test_assist_route_accepts_journal_and_focus(monkeypatch):
    seen = {}
    monkeypatch.setattr(convert_assist, "assist", lambda *a: (seen.update(j=a[6], f=a[7]), {"mode": "mock", "reply": "ok", "changes": [], "tools": ["Xem cột A"]})[1])
    src = "Mã phiếu gốc,Tiêu đề\nGSM-1 (Khẩn),Lỗi\n".encode()
    r = _client().post("/api/v1/convert/assist", files={"source_file": ("a.csv", src, "text/csv"), "template_file": ("m.xlsx", _xlsx([["Mã chuẩn hóa"]]), "application/octet-stream")},
                       data={"mapping": "[]", "message": "bỏ chữ này", "journal": json.dumps(JOURNAL), "focus": json.dumps({"cot": "Mã chuẩn hóa"})})
    assert r.status_code == 200, r.text
    assert r.json()["tools"] == ["Xem cột A"] and seen["j"][0]["cot"] == "Mã chuẩn hóa" and seen["f"] == {"cot": "Mã chuẩn hóa"}
