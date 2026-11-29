"""Công cụ ra_soat_van_de: mỗi dự án một lần đọc, code gom lại (không sót dự án), gom nhóm theo nguyên nhân gốc có kiểm lại."""
import json

import pytest

from server.app.ai.agent import chat, insight, qa
from server.app.ai.llm import VllmError
from server.app.ai.settings import settings

ROWS = qa._clean_rows([
    {'code': 'I.A.1.1', 'name': 'Một', 'status': 'Đang thực hiện', 'progress': 'Đúng tiến độ', 'risk': '', 'pic': 'Bùi Thanh Hằng',
     'issue': '', 'done': 'Chiến dịch Mùa Đông Xanh chiếm hạn mức, đóng băng thí nghiệm 2 tuần.'},
    {'code': 'I.A.1.2', 'name': 'Hai', 'status': 'Đang thực hiện', 'progress': 'Chậm tiến độ', 'risk': 'Cao', 'pic': 'Nguyễn Văn An',
     'issue': 'Mùa Đông Xanh làm nhiễu dữ liệu voucher.', 'done': ''},
    {'code': 'I.A.1.3', 'name': 'Ba', 'status': 'Đang thực hiện', 'progress': 'Đúng tiến độ', 'risk': '', 'pic': 'Lê Minh',
     'issue': '', 'done': 'Hiện không có vấn đề hay rủi ro phát sinh.'},
    {'code': 'I.A.1.4', 'name': 'Bốn', 'status': 'Đang thực hiện', 'progress': 'Đúng tiến độ', 'risk': '', 'pic': 'Trần Hoa',
     'issue': 'Lỗi giao diện nhỏ, sửa trong nửa ngày.', 'done': ''},
    {'code': 'I.A.1.5', 'name': 'Năm', 'status': 'Đang thực hiện', 'progress': 'Đúng tiến độ', 'risk': '', 'pic': 'Phạm Dũng',
     'issue': '', 'done': ''},
])


@pytest.fixture(autouse=True)
def fresh():
    insight._CACHE.clear()


def fake(calls, verdicts, groups=None):
    def chat_json(msgs, schema, max_tokens=None, model=None, **k):
        calls.append(msgs)
        if 'nhom' in schema['properties']:
            return {'data': groups if groups is not None else {'nhom': []}}
        user = msgs[-1]['content']
        code = user.split()[2]
        v = verdicts[code]
        if isinstance(v, Exception):
            raise v
        return {'data': v}
    return chat_json


V = {'I.A.1.1': {'co_van_de': True, 'muc_do': 'nghiem_trong', 'nguyen_nhan': 'Chiến dịch Mùa Đông Xanh', 'tom_tat': 'Đóng băng thí nghiệm 2 tuần vì chiến dịch Mùa Đông Xanh.'},
     'I.A.1.2': {'co_van_de': True, 'muc_do': 'nghiem_trong', 'nguyen_nhan': 'Chiến dịch Mùa Đông Xanh', 'tom_tat': 'Dữ liệu voucher nhiễu, trễ 99 ngày.'},
     'I.A.1.3': {'co_van_de': False, 'muc_do': 'khong', 'nguyen_nhan': '', 'tom_tat': ''},
     'I.A.1.4': {'co_van_de': True, 'muc_do': 'nho', 'nguyen_nhan': 'lỗi giao diện', 'tom_tat': 'Lỗi giao diện nhỏ.'},
     'I.A.1.5': {'co_van_de': True, 'muc_do': 'nho', 'nguyen_nhan': 'x', 'tom_tat': 'không nên được hỏi'}}


def test_every_project_is_read_and_code_builds_the_list_and_counts():
    calls = []
    out = insight.review(ROWS, qa._masker(ROWS), type('C', (), {'chat_json': staticmethod(fake(calls, V))}), 'm')
    assert out['so_du_an_xet'] == 5 and out['so_co_van_de'] == 3 and out['so_nghiem_trong'] == 2 and out['so_nho'] == 1
    assert [x['ma'] for x in out['co_van_de']] == ['I.A.1.1', 'I.A.1.2', 'I.A.1.4']          # nghiêm trọng trước, giữ thứ tự bảng
    assert out['khong_co_van_de'] == ['I.A.1.3', 'I.A.1.5']                               # I.A.1.5 không có chữ nào: không tốn lần gọi, không bị bịa
    assert len(calls) == 4 and not any('I.A.1.5' in c[-1]['content'] for c in calls)
    assert 'Bùi Thanh Hằng' not in json.dumps(calls, ensure_ascii=False)


def test_summary_with_a_number_not_in_the_text_is_replaced_by_the_text():
    out = insight.review(ROWS, qa._masker(ROWS), type('C', (), {'chat_json': staticmethod(fake([], V))}), 'm')
    a2 = next(x for x in out['co_van_de'] if x['ma'] == 'I.A.1.2')
    assert '99' not in a2['tom_tat'] and 'Mùa Đông Xanh' in a2['tom_tat']
    a1 = next(x for x in out['co_van_de'] if x['ma'] == 'I.A.1.1')
    assert '2 tuần' in a1['tom_tat']                                              # số có thật trong nội dung thì giữ


def test_a_failed_project_is_reported_not_treated_as_clean():
    v = dict(V, **{'I.A.1.2': VllmError('hỏng', 500)})
    out = insight.review(ROWS, qa._masker(ROWS), type('C', (), {'chat_json': staticmethod(fake([], v))}), 'm')
    assert out['khong_ro'] == ['I.A.1.2'] and 'I.A.1.2' not in out['khong_co_van_de'] and 'doc_du_an' in out['ghi_chu']


def test_same_evidence_is_not_asked_twice():
    calls = []
    c = type('C', (), {'chat_json': staticmethod(fake(calls, V))})
    insight.review(ROWS, qa._masker(ROWS), c, 'm')
    n = len(calls)
    insight.review(ROWS, qa._masker(ROWS), c, 'm')
    assert len(calls) == n


def test_groups_are_checked_and_ranked_by_code():
    g = {'nhom': [{'ten': 'Riêng lẻ', 'ma': ['I.A.1.4', 'I.A.1.99']},                    # chỉ còn 1 mã thật: không thành nhóm
                  {'ten': 'Mùa Đông Xanh', 'ma': ['I.A.1.1', 'I.A.1.2', 'I.A.1.77', 'I.A.1.1']},  # mã bịa và mã lặp bị bỏ
                  {'ten': 'Trùng', 'ma': ['I.A.1.2', 'I.A.1.4']}]}                         # I.A.1.2 đã ở nhóm trước: chỉ còn I.A.1.4 => bỏ
    out = insight.review(ROWS, qa._masker(ROWS), type('C', (), {'chat_json': staticmethod(fake([], V, g))}), 'm', group=True)
    assert out['nhom'] == [{'ten': 'Mùa Đông Xanh', 'ma': ['I.A.1.1', 'I.A.1.2'], 'so_du_an': 2, 'so_nghiem_trong': 2, 'nghiem_trong_ma': ['I.A.1.1', 'I.A.1.2'], 'nho_ma': [], 'hang': 1}]
    assert out['rieng'] == ['I.A.1.4']


def test_ai_tool_call_in_chat_mode_returns_the_full_review(monkeypatch):
    monkeypatch.setattr(settings, 'mode', 'vllm')
    monkeypatch.setattr(settings, 'agent_mode', 'chat', raising=False)
    seen = []
    script = [('tool', 'ra_soat_van_de', {'gom_nhom': False}), ('text', 'Có 3 dự án có vấn đề: I.A.1.1, I.A.1.2 và I.A.1.4.')]

    def tools(msgs, tl, max_tokens=None, **k):
        seen.append(msgs)
        kind, *rest = script.pop(0)
        if kind == 'tool':
            return {'content': '', 'tool_calls': [{'id': 'c1', 'name': rest[0], 'arguments': rest[1]}], 'finish': 'tool_calls', 'usage': {}, 'model': 'v', 'ms': 1}
        return {'content': rest[0], 'tool_calls': [], 'finish': 'stop', 'usage': {}, 'model': 'v', 'ms': 1}
    monkeypatch.setattr(chat.client, 'chat_tools', tools)
    monkeypatch.setattr(chat.client, 'chat_json', fake([], V))
    t = {}
    out = chat.run('Tuần này dự án nào có vấn đề?', ROWS, t, [])
    assert out['kind'] == 'answer' and out['codes'] == ['I.A.1.1', 'I.A.1.2', 'I.A.1.4'] and not out['warnings']
    res = json.loads(seen[1][-1]['content'])
    assert res['so_co_van_de'] == 3 and [x['ma'] for x in res['co_van_de']] == ['I.A.1.1', 'I.A.1.2', 'I.A.1.4']
    assert any(x['name'] == 'ra_soat_van_de' for x in [*chat.TOOLS]) and 'ra_soat_van_de' in seen[0][0]['content']
