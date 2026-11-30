"""Soạn nháp một cột bất kỳ (draft_col.py): chỉ nhận giá trị hợp lệ, ẩn tên người, không bịa mã dự án."""
import json

from server.app.ai.agent import draft_col
from server.app.ai.llm import VllmError
from server.app.ai.settings import settings

ROWS = [
    {'code': 'I.A.4.1', 'name': 'Tối ưu ghép đơn kép', 'progress': 'Chậm tiến độ', 'pic': 'Nguyễn Văn An', 'done': 'Anh Nguyễn Văn An đang sửa thuật toán', 'issue': 'Quá tải giờ cao điểm'},
    {'code': 'I.A.4.2', 'name': 'Gợi ý món ăn', 'progress': 'Đúng tiến độ', 'pic': 'Trần Thị Bình'},
]


def _vllm(monkeypatch, items, seen=None):
    monkeypatch.setattr(settings, 'mode', 'vllm')
    monkeypatch.setattr(type(settings), 'problems', lambda self: [])

    def fake(msgs, schema, max_tokens=None, model=None, **k):
        if seen is not None:
            seen.append(msgs[-1]['content'])
        return {'model': 'm', 'data': {'items': items}}
    monkeypatch.setattr(draft_col.client, 'chat_json', fake)


def test_free_text_column_masks_names_and_drops_unknown_codes(monkeypatch):
    seen = []
    _vllm(monkeypatch, [{'code': 'I.A.4.1', 'text': 'Chờ họp khối chốt ngưỡng tách đơn', 'why': 'Vấn đề: quá tải'},
                        {'code': 'X.9', 'text': 'bịa', 'why': ''}, {'code': 'I.A.4.2', 'text': '', 'why': 'thiếu dữ liệu'}], seen)
    out = draft_col.draft_column({'id': 'note', 'name': 'Note'}, ROWS)
    assert out['drafts'] == {'I.A.4.1': {'text': 'Chờ họp khối chốt ngưỡng tách đơn', 'why': 'Vấn đề: quá tải'}}
    sent = json.loads(seen[0])
    assert sent['cot'] == 'Note' and 'Nguyễn Văn An' not in seen[0] and '[Người' in seen[0]


def test_option_column_only_accepts_listed_values(monkeypatch):
    _vllm(monkeypatch, [{'code': 'I.A.4.1', 'text': 'tiếp tục', 'why': 'đang chạy'}, {'code': 'I.A.4.2', 'text': 'Huỷ bỏ dự án', 'why': ''}])
    out = draft_col.draft_column({'id': 'nextstep', 'name': 'Đề xuất Next Step', 'options': ['Tiếp tục', 'Tạm dừng', 'Dừng']}, ROWS)
    assert out['drafts'] == {'I.A.4.1': {'text': 'Tiếp tục', 'why': 'đang chạy'}}


def test_needs_vllm_and_reports_errors(monkeypatch):
    monkeypatch.setattr(settings, 'mode', 'mock')
    assert draft_col.draft_column({'id': 'note', 'name': 'Note'}, ROWS)['loi']
    monkeypatch.setattr(settings, 'mode', 'vllm')
    monkeypatch.setattr(type(settings), 'problems', lambda self: [])

    def boom(*a, **k):
        raise VllmError('hỏng', 502)
    monkeypatch.setattr(draft_col.client, 'chat_json', boom)
    out = draft_col.draft_column({'id': 'note', 'name': 'Note'}, ROWS)
    assert out['drafts'] == {} and set(out['errors']) == {'I.A.4.1', 'I.A.4.2'}


def test_draft_tool_carries_columns(monkeypatch):
    from server.app.ai.agent import tools
    t = next(x for x in tools.TOOLS if x['name'] == 'soan_nhap')
    assert 'cot' in t['parameters']['properties']
    d, err = tools._to_d('soan_nhap', {'cot': ['Note', ' '], 'ma': ['I.A.4.1']}, [], 'soạn note cho I.A.4.1', [])
    assert err == '' and d == {'query': 'draft', 'cot': ['Note']}


def test_draft_columns_are_matched_to_ui_fields():
    from server.app.ai.agent import qa
    fields = [{'id': 'rui', 'name': 'Mức độ rủi ro'}, {'id': 'note', 'name': 'Note'}, {'id': 'nextstep', 'name': 'Đề xuất Next Step', 'options': ['Tiếp tục']}]
    assert qa._draft_cols(['mức độ rủi ro', 'next step', 'cột lạ'], fields) == {'fields': ['rui', 'nextstep'], 'cot': ['mức độ rủi ro', 'next step', 'cột lạ'], 'chua_ro': ['cột lạ']}
    assert qa._draft_cols([], fields) is None


def test_draft_col_route(api):
    s, d = api('/api/ai/draft-col', {'field': {'id': 'note', 'name': 'Note'}, 'rows': ROWS})
    assert s == 200 and 'drafts' in d and 'errors' in d
    s, d = api('/api/ai/draft-col', {'rows': ROWS})
    assert s == 400
