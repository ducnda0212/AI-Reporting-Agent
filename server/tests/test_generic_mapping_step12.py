"""Bước 12: AI tự kiểm kết quả sau khi nối — đọc vài dòng ra thật, sửa chỗ sai nghĩa (qua decide, chạy lại thật) hoặc hạ xuống Nên xem."""
import io
import json

import openpyxl
import pytest

from server.app.ai import convert_read
from server.app.modules.mapping import ai_matcher
from server.app.modules.mapping.template_reader import read_template

HEAD = ["Mã chiến dịch", "Tên chiến dịch", "Phụ trách"]
RECS = [{"Mã chiến dịch": f"KM26-{c}", "Tên chiến dịch": n, "Phụ trách": p}
        for c, n, p in [("MDX", "Mùa Đông Xanh", "Lê Thảo Vy"), ("SBM", "Săn Bay Mùa Lễ", "Nguyễn Hoàng Long"), ("EXP", "Giao Nhanh", "Phạm Gia Hân")]]


def _tpl():
    wb = openpyxl.Workbook()
    wb.active.append(["Mã", "Tên chương trình"])
    b = io.BytesIO()
    wb.save(b)
    return read_template(b.getvalue(), "m.xlsx")


def _item(target, source, **kw):
    return {"target": target, "source": source, "sources": [], "kind": "copy", "rule": "", "args": [], "table": [], "fmt": "", "steps": [],
            "tin_cay": 0.95, "lop": "du_lieu", "ung_vien_khac": "", "ly_do": "khớp", **kw}


def _run(monkeypatch, verdicts):
    sent = []

    def chat_json(messages, schema, **kw):
        body = json.loads(messages[-1]["content"])
        sent.append((schema, body))
        if schema is convert_read.UNDERSTAND_SCHEMA:
            return {"data": {"cot_nguon": [], "cot_mau": []}}
        if schema is convert_read.CHECK_SCHEMA:
            return {"data": {"cot": verdicts}}
        return {"data": {"cot": [_item("Mã", "Mã chiến dịch"), _item("Tên chương trình", "Phụ trách")]}}   # nối nhầm: tên người vào cột tên chương trình
    monkeypatch.setattr(convert_read.client, "chat_json", chat_json)
    monkeypatch.setattr(convert_read, "understand_on", lambda: False)
    tpl = _tpl()
    props, info = convert_read.read_and_map(HEAD, RECS, tpl, ai_matcher.analyze(HEAD, RECS, tpl))
    return {p.target: p for p in props}, info, sent


def test_self_check_sees_real_outputs_and_fixes_wrong_column(monkeypatch):
    fix = {**_item("Tên chương trình", "Tên chiến dịch"), "dat": False, "van_de": "dòng 1 ra «Lê Thảo Vy» là tên người, không phải tên chương trình", "co_sua": True}
    ok = {**_item("Mã", "Mã chiến dịch"), "dat": True, "van_de": "", "co_sua": False}
    by, info, sent = _run(monkeypatch, [ok, fix])
    check = next(b for s, b in sent if s is convert_read.CHECK_SCHEMA)
    col = next(c for c in check["cot"] if c["ten"] == "Tên chương trình")
    assert col["ket_qua"][0]["ra"] == "Lê Thảo Vy" or col["ket_qua"][0]["ra"].startswith("[Người")
    assert by["Tên chương trình"].source == "Tên chiến dịch" and "AI tự kiểm đã sửa" in by["Tên chương trình"].reason
    assert by["Mã"].source == "Mã chiến dịch"
    assert info["self_check"] == {"checked": 2, "fixed": ["Tên chương trình"], "flagged": []}


def test_doubt_without_fix_downgrades_to_review(monkeypatch):
    doubt = {**_item("Tên chương trình", "Phụ trách"), "dat": False, "van_de": "ra tên người", "co_sua": False}
    by, info, _ = _run(monkeypatch, [doubt])
    p = by["Tên chương trình"]
    assert p.level != "ok" and "AI tự kiểm nghi: ra tên người" in p.reason and info["self_check"]["flagged"] == ["Tên chương trình"]


def test_bad_fix_is_not_taken(monkeypatch):
    bad = {**_item("Tên chương trình", "Không có cột này"), "dat": False, "van_de": "sai", "co_sua": True}
    by, info, _ = _run(monkeypatch, [bad])
    assert by["Tên chương trình"].source == "Phụ trách" and info["self_check"]["fixed"] == []


def test_self_check_can_be_turned_off(monkeypatch):
    monkeypatch.setenv("CONVERT_AI_SELFCHECK", "0")
    _by, info, sent = _run(monkeypatch, [])
    assert "self_check" not in info and not any(s is convert_read.CHECK_SCHEMA for s, _b in sent)


def test_complete_sources_finds_other_columns_from_reason():
    from server.app.ai.convert_read import _complete_sources
    heads = ["Mã", "Điểm Ứng dụng", "Điểm Tài xế", "Điểm Xe", "Bình luận"]
    got = _complete_sources("Điểm Ứng dụng", heads, "nguồn có ba điểm đánh giá (Ứng dụng, Tài xế, Xe) nên tính trung bình", 3)
    assert got == ["Điểm Ứng dụng", "Điểm Tài xế", "Điểm Xe"]
    assert _complete_sources("Điểm Ứng dụng", heads, "chỉ nhắc Tài xế", 3) == []   # không đủ cột thì không đoán


def test_row_ai_keeps_short_label_outside_set():
    from server.app.ai import row_ai
    sp = row_ai.spec({"task": "phan_loai", "labels": ["Tài xế", "Xe"], "many": True})
    assert row_ai._keep_label(sp, "Không có vấn đề") == "Không có vấn đề"
    assert row_ai._keep_label(sp, "tai xe; Xe") == "Tài xế; Xe"


def test_complete_sources_falls_back_to_sibling_columns_when_text_names_none():
    from server.app.ai.convert_read import _complete_sources
    heads = ["Mã", "Điểm Ứng dụng", "Điểm Tài xế", "Điểm Xe", "Bình luận"]
    got = _complete_sources("Điểm Ứng dụng", heads, "tính trung bình ba điểm nguồn, ví dụ (5+3+4)/3 = 4.0", 3)
    assert got == ["Điểm Ứng dụng", "Điểm Tài xế", "Điểm Xe"]
    assert _complete_sources("Điểm Ứng dụng", ["Điểm Ứng dụng", "Điểm Xe", "Điểm Tài xế", "Điểm Mua"], "trung bình", 3) == []  # nhiều hơn số cần thì không đoán


def test_complete_sources_numeric_filter_skips_text_siblings():
    from server.app.ai.convert_read import _complete_sources
    heads = ["Người xử lý chính", "Người hỗ trợ"]
    assert _complete_sources("Người xử lý chính", heads, "", 2, numeric={"Người xử lý chính"}) == []
