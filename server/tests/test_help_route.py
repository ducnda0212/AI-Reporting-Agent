"""Hỏi trợ lý làm được gì: code trả danh sách chức năng (không qua V-LLM chat); câu trả lời hứa danh sách mà không liệt kê thì bị kiểm tra bắt lại."""
import pytest

from server.app.ai import agent
from server.app.ai.agent import chat, qa
from server.app.ai.settings import settings

ROWS = [{'code': 'DA01', 'name': 'Dự án A', 'progress': 'Chậm tiến độ'}, {'code': 'DA02', 'name': 'Dự án B', 'progress': 'Đúng tiến độ'}]


@pytest.mark.parametrize('q', ['bạn là AI hỗ trợ được các vấn đề gì cho tôi?', 'bạn làm được gì', 'trợ lý giúp được gì cho mình', 'có những tính năng gì'])
def test_capability_questions(q):
    assert qa.asks_help(q)


def test_not_capability_questions():
    assert not qa.asks_help('dự án nào chậm tiến độ')
    assert not qa.asks_help('DA01 đang gặp vấn đề gì')


def test_help_skips_chat_and_lists_features(monkeypatch):
    monkeypatch.setattr(settings, 'mode', 'vllm')
    monkeypatch.setattr(settings, 'agent_mode', 'chat')
    monkeypatch.setattr(type(settings), 'problems', lambda self: [])
    monkeypatch.setattr(chat, 'run', lambda *a, **k: pytest.fail('hỏi chức năng không cần V-LLM chat'))
    out = agent.ask('bạn là AI hỗ trợ được các vấn đề gì cho tôi?', ROWS)
    assert out['intent'] == 'help' and out['facts'] == {'kieu': 'help'}   # không phải câu chào "ve: who": giao diện vẽ danh sách chức năng
    assert 'làm được 4 việc' in out['answer']
    who = agent.ask('bạn là ai', ROWS)
    assert who['facts'] == {'kieu': 'help', 've': 'who'}


def test_dangling_list_is_a_problem():
    assert chat._dangling_list('Bạn có thể nhờ mình việc nào dưới đây?')
    assert chat._dangling_list('Có 3 dự án chậm gồm:')
    assert not chat._dangling_list('Các việc mình làm được như sau:\n- Xem số liệu\n- Soạn nháp')
    assert not chat._dangling_list('Có 2 dự án chậm tiến độ.')
