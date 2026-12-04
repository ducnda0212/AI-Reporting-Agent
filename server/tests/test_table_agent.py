"""Trợ lý cho mẫu riêng: code tính số và chọn ô sửa; V-LLM (giả) chỉ đọc ý."""
from server.app.ai import table_agent as t
from server.app.ai.masking import Masker

COLS = ['Mã', 'Người phụ trách', 'Trạng thái', 'Chi phí']
ROWS = [['A1', 'Nguyễn Văn An', 'Xong', '1.200'], ['A2', 'Trần Thị Bình', 'Chờ', '300'], ['A3', '', 'Chờ', '']]
M = Masker(False)


def test_query_counts_and_sums_by_group():
    out = t.query({'nhom_theo': 'C3', 'tinh_cot': 'Chi phí'}, ROWS, COLS, M)
    assert out['nhom']['Chờ'] == {'so_dong': 2, 'so_o_co_so': 1, 'tong': 300, 'trung_binh': 300, 'nho_nhat': 300, 'lon_nhat': 300}
    assert out['nhom']['Xong']['tong'] == 1200


def test_edit_selects_rows_by_condition_and_refuses_unscoped():
    edits, err = t.edit({'cot': 'C3', 'gia_tri': 'Xong', 'dieu_kien': [{'cot': 'C3', 'phep': '=', 'gia_tri': 'cho'}]}, ROWS, COLS, M)
    assert not err and [e['row'] for e in edits] == [1, 2]
    assert t.edit({'cot': 'C3', 'gia_tri': 'Xong'}, ROWS, COLS, M)[1]
    assert t.edit({'cot': 'C3', 'gia_tri': 'x', 'dieu_kien': [{'cot': 'C9', 'phep': '='}]}, ROWS, COLS, M) [0] == []


def test_ask_masks_names_and_returns_edits(monkeypatch):
    seen = []
    replies = [{'content': '', 'tool_calls': [{'id': '1', 'name': 'sua_bang', 'arguments': {'cot': 'C2', 'gia_tri': '[Người 1]', 'dong': [3]}}]},
               {'content': 'Đã soạn cho [Người 1].', 'tool_calls': []}]

    def fake(msgs, *a, **k):
        seen.append(msgs[0]['content'])
        return replies.pop(0)

    monkeypatch.setattr(t, 'settings', type('S', (), {'mode': 'vllm', 'mask_names': True, 'agent_model': 'x'})())
    monkeypatch.setattr(t.client, 'chat_tools', fake)
    out = t.ask('giao dòng 3 cho Nguyễn Văn An', COLS, ROWS)
    assert 'Nguyễn Văn An' not in seen[0]
    assert out['edits'] == [{'row': 2, 'col': 1, 'from': '', 'to': 'Nguyễn Văn An'}]
    assert out['answer'] == 'Đã soạn cho Nguyễn Văn An.'


def test_draft_per_row_and_view_change():
    edits, err = t.draft({'cot': 'C3', 'o': [{'dong': 3, 'gia_tri': 'Mới'}, {'dong': 99, 'gia_tri': 'x'}, {'dong': 1, 'gia_tri': 'Xong'}]}, ROWS, COLS, M)
    assert not err and edits == [{'row': 2, 'col': 2, 'from': 'Chờ', 'to': 'Mới'}]
    assert t.view_change({'an': ['Chi phí', 'không có'], 'hien': ['C2']}, COLS) == {'hide': [3], 'show': [1], 'showAll': False}
