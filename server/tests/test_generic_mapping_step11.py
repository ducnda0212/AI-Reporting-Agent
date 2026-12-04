"""Bước 11: gắn nhãn nhiều nhánh (calc → case với {x}) và cột "AI đọc hiểu" (phân loại / tóm tắt chữ tự do từng dòng)."""
import json

import pytest

from server.app.ai import convert_assist, convert_read, row_ai
from server.app.modules.mapping.convert_run import AI_PREVIEW_ROWS, run, run_full
from server.app.modules.mapping.rules.engine import RuleError, run_pipeline

HEAD = ["Mã", "Điểm A", "Điểm B", "Điểm C", "Bình luận"]
RECS = [{"Mã": "FB-1", "Điểm A": "5", "Điểm B": "5", "Điểm C": "4", "Bình luận": "Tài xế thân thiện, xe sạch, ứng dụng nhanh. Rất hài lòng."},
        {"Mã": "FB-2", "Điểm A": "3", "Điểm B": "4", "Điểm C": "5", "Bình luận": "Ứng dụng bị treo khi thanh toán, trừ tiền hai lần chưa hoàn."},
        {"Mã": "FB-3", "Điểm A": "2", "Điểm B": "2", "Điểm C": "3", "Bình luận": ""}]
CASE = [{"op": "calc", "expr": "({0}+{1}+{2})/3"}, {"op": "case", "cases": "{x} >= 4.5 => Hài lòng cao; {x} >= 3.5 => Bình thường", "other": "Cần xử lý gấp"}]


def test_case_uses_previous_step_value():
    assert [run_pipeline(CASE, [r["Điểm A"], r["Điểm B"], r["Điểm C"]]).value for r in RECS] == ["Hài lòng cao", "Bình thường", "Cần xử lý gấp"]
    assert run_pipeline(CASE, ["", "4", "5"]).value == ""
    assert run_pipeline([{"op": "case", "cases": [["{0} > 10", "Lớn"]], "other": "Nhỏ"}], ["12"]).value == "Lớn"
    with pytest.raises(RuleError):
        run_pipeline([{"op": "case", "cases": "{x} >= 1 => A; __import__('os') => B"}], ["2"])


class Fake:
    def __init__(self):
        self.calls = []

    def chat_json(self, messages, schema, **kw):
        body = json.loads(messages[-1]["content"])
        self.calls.append(body)
        if schema is row_ai.LABEL_SCHEMA:
            return {"data": {"nhan": ["Tài xế", "Ứng dụng", "Khác"]}}
        return {"data": {"ket_qua": [{"dong": d["dong"], "gia_tri": ("ung dung" if "Ứng dụng bị" in d["noi_dung"] else "Tài xế; Lạ")
                                      if body["viec"] == "phan_loai" else d["noi_dung"][:20]} for d in body["dong"]]}}


@pytest.fixture
def live(monkeypatch):
    fake = Fake()
    monkeypatch.setattr(row_ai, "client", fake)
    monkeypatch.setattr(row_ai.settings, "mode", "vllm", raising=False)
    monkeypatch.setattr(row_ai.settings, "problems", lambda: [])
    row_ai.clear_cache()
    yield fake
    row_ai.clear_cache()


def test_ai_column_batches_keeps_labels_and_caches(live):
    m = [{"target": "Nhóm vấn đề", "source": "Bình luận", "transform": {"kind": "ai", "task": "phan_loai", "labels": ["Tài xế", "Ứng dụng"]}}]
    out = run_full(HEAD, RECS, m)
    assert [r[0] for r in out["rows"]] == ["Tài xế", "Ứng dụng"]   # nhãn lạ bị bỏ, chữ thường đổi về đúng nhãn; dòng không có bình luận để trống
    assert len(live.calls) == 1 and [d["dong"] for d in live.calls[0]["dong"]] == [1, 2]
    run_full(HEAD, RECS, m)
    assert len(live.calls) == 1   # lần sau lấy lại kết quả đã nhớ


def test_ai_column_without_labels_asks_for_a_label_set_once(live):
    m = [{"target": "Chủ đề (AI)", "source": "Bình luận", "transform": {"kind": "ai", "task": "phan_loai"}}]
    run_full(HEAD, RECS, m)
    assert "mau_dong" in live.calls[0] and live.calls[1]["nhan"] == ["Tài xế", "Ứng dụng", "Khác"]


def test_dry_run_reads_only_the_first_rows(live):
    recs = [dict(RECS[0], **{"Bình luận": f"Phản hồi số {i} về tài xế đến trễ và ứng dụng chậm"}) for i in range(AI_PREVIEW_ROWS + 5)]
    st = run(HEAD, recs, [{"target": "T", "source": "Bình luận", "transform": {"kind": "ai", "task": "tom_tat"}}])["columns"][0]
    assert st["ai_partial"] == AI_PREVIEW_ROWS and st["filled"] == AI_PREVIEW_ROWS


def test_mock_mode_guesses_with_keywords_and_warns(monkeypatch):
    monkeypatch.setattr(row_ai.settings, "mode", "mock", raising=False)
    got = row_ai.run_column({"task": "phan_loai", "labels": ["Tài xế", "Ứng dụng"]}, [[RECS[1]["Bình luận"]]])
    assert got[0][0] == "Ứng dụng" and "V-LLM" in got[0][1]


def test_read_transform_and_assist_accept_ai_kind():
    tf = convert_read._transform({"kind": "ai", "args": [{"name": "task", "value": "phan_loai"}, {"name": "nhan", "value": "Tài xế; Ứng dụng"},
                                                          {"name": "nhieu_nhan", "value": "có"}]}, [], convert_read.Masker(False))
    assert tf == {"kind": "ai", "task": "phan_loai", "labels": ["Tài xế", "Ứng dụng"], "guide": "", "many": True}
    assert convert_read.multi_ok(tf)
    assert "ai" in convert_assist.KINDS and "case" in convert_assist.SYSTEM and "kind \"ai\"" in convert_assist.SYSTEM
