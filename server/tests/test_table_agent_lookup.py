"""Trợ lý bảng mẫu riêng: tra mã cụ thể (kể cả gõ sai dấu), không bao giờ trả JSON lỗi cho người dùng."""
from server.app.ai import table_agent

COLS = ["Mã chiến dịch", "Tên chiến dịch", "Kênh triển khai", "Phụ trách"]
ROWS = [["KM26-MDX", "Mùa Đông Xanh 2026", "App + SMS", "Lê Thảo Vy"],
        ["KM26-WKD", "Cuối Tuần Xanh", "In-App Push", "Lê Thảo Vy"],
        ["KM26-NEW", "Chào Thành Viên Mới", "Đa kênh", "Phạm Gia Hân"]]


def test_find_rows_ignores_dots_dashes_and_case():
    assert table_agent.find_rows("Ờ, tên chiến dịch của mã KM26. WKD là gì?", ROWS, COLS) == [1]
    assert table_agent.find_rows("km26 wkd", ROWS, COLS) == [1]
    assert table_agent.find_rows("cột nào trống nhiều?", ROWS, COLS) == []


def test_fallback_answers_the_asked_column():
    assert table_agent.fallback_answer("tên chiến dịch của mã KM26-WKD là gì?", ROWS, COLS) == "Tên chiến dịch của KM26-WKD là Cuối Tuần Xanh (dòng 2)."


def test_match_equal_and_contains_are_fuzzy():
    assert table_agent._match(ROWS[1], {"cot": "C1", "phep": "=", "gia_tri": "KM26. WKD"}, COLS)
    assert table_agent._match(ROWS[1], {"cot": "Mã chiến dịch", "phep": "co_chua", "gia_tri": "wkd"}, COLS)


def _vllm(monkeypatch, replies, sent):
    monkeypatch.setattr(table_agent.settings, "mode", "vllm", raising=False)
    def fake(msgs, tools, **kw):
        sent.append([dict(x) for x in msgs])
        return replies.pop(0)
    monkeypatch.setattr(table_agent.client, "chat_tools", fake)


def test_json_error_answer_is_retried_then_replaced(monkeypatch):
    sent = []
    bad = {"content": '{"error":"The selected row is invalid.","code":"INVALID_ROW"}', "tool_calls": []}
    _vllm(monkeypatch, [dict(bad), dict(bad)], sent)
    out = table_agent.ask("Ờ, tên chiến dịch của mã KM26. WKD là gì?", COLS, ROWS,
                          [{"q": "hỏi trước", "a": '{"error":"x","code":"INVALID_ROW"}'}])
    assert out["answer"] == "Tên chiến dịch của KM26-WKD là Cuối Tuần Xanh (dòng 2)."
    assert len(sent) == 2 and "dong_khop" in sent[0][-1]["content"] and "Cuối Tuần Xanh" in sent[0][-1]["content"]
    assert "lỗi, bỏ qua" in sent[0][2]["content"]


def test_good_answer_after_nudge_is_kept(monkeypatch):
    sent = []
    _vllm(monkeypatch, [{"content": '{"error":"x"}', "tool_calls": []}, {"content": "Tên chiến dịch là Cuối Tuần Xanh.", "tool_calls": []}], sent)
    assert table_agent.ask("tên chiến dịch KM26-WKD?", COLS, ROWS)["answer"] == "Tên chiến dịch là Cuối Tuần Xanh."


def test_mock_mode_still_answers_lookups(monkeypatch):
    monkeypatch.setattr(table_agent.settings, "mode", "mock", raising=False)
    assert "Cuối Tuần Xanh" in table_agent.ask("tên chiến dịch của mã KM26-WKD", COLS, ROWS)["answer"]
    assert table_agent.ask("tóm tắt bảng", COLS, ROWS).get("loi")
