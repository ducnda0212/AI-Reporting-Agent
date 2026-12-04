"""Bước 9: trợ lý hiểu lời người dùng để SỬA một cột đang nối (giữ phần đúng, thêm bước), có vòng tự kiểm bằng kết quả chạy thử thật."""
import io
import json

import openpyxl

from server.app.ai import convert_assist
from server.app.modules.mapping.template_reader import read_template

HEAD = ["Mã phiếu gốc", "Tiêu đề"]
RECS = [{"Mã phiếu gốc": f"GSM-HN-APP-2026-014{i} ({'Khẩn' if i % 2 else 'Thường'})", "Tiêu đề": f"Lỗi {i}"} for i in range(1, 5)]
CUR = [{"target": "Mã chuẩn hóa", "source": "Mã phiếu gốc", "transform": {"kind": "pipeline", "steps": [{"op": "regex", "pattern": "^[^(]+"}, {"op": "trim"}]}},
       {"target": "Tiêu đề sự cố", "source": "Tiêu đề", "transform": {"kind": "copy"}}]


def _tpl():
    wb = openpyxl.Workbook()
    wb.active.append(["Mã chuẩn hóa", "Tiêu đề sự cố"])
    b = io.BytesIO()
    wb.save(b)
    return read_template(b.getvalue(), "m.xlsx")


def _ch(steps, target="Mã chuẩn hóa"):
    return {"target": target, "source": "Mã phiếu gốc", "sources": [], "kind": "pipeline", "rule": "", "table": [], "fmt": "", "reason": "",
            "args": [], "steps": [{"op": s.pop("op"), "args": [{"name": k, "value": v} for k, v in s.items()]} for s in steps]}


def _fake(monkeypatch, answers, sink):
    monkeypatch.setattr(convert_assist.settings, "mode", "vllm")
    monkeypatch.setattr(convert_assist.settings, "api_key", "k")
    monkeypatch.setattr(convert_assist.settings, "base_url", "http://x/v1")
    it = iter(answers)
    monkeypatch.setattr(convert_assist.client, "chat_json", lambda messages, schema, **kw: (sink.append(messages), {"data": next(it)})[1])


def test_prompt_carries_full_current_transform_and_examples(monkeypatch):
    sent = []
    _fake(monkeypatch, [{"reply": "ok", "changes": []}], sent)
    convert_assist.assist(HEAD, RECS, _tpl(), CUR, "không lấy chữ GSM")
    p = json.loads(sent[0][-1]["content"])
    row = next(d for d in p["dang_noi"] if d["cot_mau"] == "Mã chuẩn hóa")
    assert '"regex"' in row["cach_doi"] and row["vi_du_hien_tai"][0] == {"nguon": "GSM-HN-APP-2026-0141 (Khẩn)", "ra": "GSM-HN-APP-2026-0141"}
    assert "không lấy chữ X" in sent[0][0]["content"] and "replace(find, repl)" in sent[0][0]["content"]


def test_pipeline_to_pipeline_edit_is_applied_not_skipped(monkeypatch):
    sent = []
    good = _ch([{"op": "regex", "pattern": "^[^(]+"}, {"op": "trim"}, {"op": "replace", "find": "GSM-", "repl": ""}])
    _fake(monkeypatch, [{"reply": "Bỏ GSM-.", "changes": [good]}, {"reply": "Đã bỏ GSM-: GSM-HN-APP-2026-0141 (Khẩn) → HN-APP-2026-0141.", "changes": [_ch([{"op": "regex", "pattern": "^[^(]+"}, {"op": "trim"}, {"op": "replace", "find": "GSM-", "repl": ""}])]}], sent)
    out = convert_assist.assist(HEAD, RECS, _tpl(), CUR, "không lấy chữ GSM")
    assert [c["after"] for c in out["changes"]] == ["HN-APP-2026-0141"]  # trước đây cùng kind "pipeline" là bị bỏ qua
    assert len(sent) == 2 and "ket_qua_chay_thu" in sent[1][-1]["content"] and "HN-APP-2026-0141" in sent[1][-1]["content"]


def test_noop_proposal_is_rejected_and_ai_fixes_it_in_the_check_round(monkeypatch):
    sent = []
    noop = _ch([{"op": "take", "index": "0"}, {"op": "regex", "pattern": "^[^(]+"}, {"op": "trim"}])  # nói là bỏ GSM nhưng các bước không làm
    fixed = _ch([{"op": "regex", "pattern": "^[^(]+"}, {"op": "trim"}, {"op": "replace", "find": "GSM-", "repl": ""}])
    _fake(monkeypatch, [{"reply": "Đã thay GSM- bằng chuỗi rỗng.", "changes": [noop]}, {"reply": "Sửa lại: HN-APP-2026-0141.", "changes": [fixed]}], sent)
    out = convert_assist.assist(HEAD, RECS, _tpl(), CUR, "bỏ chữ GSM")
    assert out["changes"][0]["after"] == "HN-APP-2026-0141" and out["reply"].startswith("Sửa lại")
    assert "y hệt hiện tại" in sent[1][-1]["content"]


def test_honest_reply_when_nothing_could_change(monkeypatch):
    sent = []
    noop = _ch([{"op": "take", "index": "0"}, {"op": "regex", "pattern": "^[^(]+"}, {"op": "trim"}])
    _fake(monkeypatch, [{"reply": "Đã bỏ GSM.", "changes": [noop]}, {"reply": "Đã bỏ GSM.", "changes": [noop]}], sent)
    out = convert_assist.assist(HEAD, RECS, _tpl(), CUR, "bỏ chữ GSM")
    assert out["changes"] == [] and "Chưa đổi được" in out["reply"] and "y hệt hiện tại" in out["reply"]


def test_auto_request_skips_the_check_round(monkeypatch):
    sent = []
    _fake(monkeypatch, [{"reply": "ok", "changes": []}], sent)
    convert_assist.assist(HEAD, RECS, _tpl(), CUR, "Xử lý giúp các cột mẫu AI chưa chắc: Mã chuẩn hóa.")
    assert len(sent) == 1
