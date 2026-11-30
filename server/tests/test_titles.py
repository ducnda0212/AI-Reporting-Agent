"""Tiêu đề cuộc trò chuyện (titles.py): luật dự phòng, làm sạch chữ V-LLM, không ném lỗi khi V-LLM hỏng."""
from server.app.ai import titles
from server.app.ai.llm import VllmError


def test_rule_title_drops_filler_and_punctuation():
    assert titles.rule_title(['cho tôi biết dự án nào chậm tiến độ tuần này nhé?']) == 'Dự án nào chậm tiến độ tuần này'
    assert titles.rule_title(['  Tóm tắt   tuần này ']) == 'Tóm tắt tuần này'
    assert titles.rule_title(['', '  ']) == 'Cuộc trò chuyện mới'
    long = titles.rule_title(['số lượng dự án ở tuần 4 so với tuần 3 tăng hay giảm và vì sao lại như vậy'])
    assert len(long) <= titles.MAX_LEN and long.endswith('…') and not long[:-1].endswith(' ')


def test_clean_title():
    assert titles.clean_title('Tiêu đề: "dự án chậm tiến độ tuần 4."') == 'Dự án chậm tiến độ tuần 4'
    assert titles.clean_title('<think>xem câu hỏi</think>\n**So sánh báo cáo tuần 3 và 4**\nGiải thích...') == 'So sánh báo cáo tuần 3 và 4'
    assert titles.clean_title('') == ''
    assert titles.clean_title(' '.join(['chữ'] * 30)) == ''   # trả cả đoạn văn: không dùng


def test_make_title_uses_ai_and_masks_email(monkeypatch):
    sent = {}
    def chat(messages, **kw):
        sent['user'] = messages[-1]['content']
        return {'content': '“Rủi ro lớn của I.A.4.1”'}
    monkeypatch.setattr(titles, '_ai_ready', lambda: True)
    monkeypatch.setattr(titles.client, 'chat', chat)
    out = titles.make_title(['I.A.4.1 có rủi ro gì, hỏi lại an@vinai.io', 'còn tuần trước?'])
    assert out == {'title': 'Rủi ro lớn của I.A.4.1', 'source': 'ai'}
    assert 'an@vinai.io' not in sent['user'] and '[email]' in sent['user']


def test_make_title_falls_back_on_error_or_bad_output(monkeypatch):
    monkeypatch.setattr(titles, '_ai_ready', lambda: True)
    def boom(*a, **kw):
        raise VllmError('hỏng', 502)
    monkeypatch.setattr(titles.client, 'chat', boom)
    assert titles.make_title(['tóm tắt tuần này cho tôi']) == {'title': 'Tóm tắt tuần này', 'source': 'rule'}
    monkeypatch.setattr(titles.client, 'chat', lambda *a, **kw: {'content': ''})
    assert titles.make_title(['tóm tắt tuần này'])['source'] == 'rule'
    monkeypatch.setattr(titles, '_ai_ready', lambda: False)
    assert titles.make_title(['tóm tắt tuần này'])['source'] == 'rule'


def test_title_route(api):
    s, d = api('/api/agent/title', {'questions': ['cho tôi xem tóm tắt tuần này nhé']})
    assert s == 200 and d['title'] and d['source'] in ('ai', 'rule')
    s, d = api('/api/agent/title', {'questions': []})
    assert s == 400
