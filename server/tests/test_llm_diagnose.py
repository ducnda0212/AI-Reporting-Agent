"""Câu trả lời chậm hơn 30 giây: code kiểm tra các lần gọi V-LLM để nói rõ là lỗi kết nối, quá tải hay chỉ là nhiều lượt gọi."""
import time
from types import SimpleNamespace

from server.app.ai.llm import VllmClient, VllmError


def _client():
    return VllmClient(SimpleNamespace(json_mode='schema', timeout=90.0, auth_url='https://auth/token', api_key='k', auth_kind='key'))


def _call(c, t0, ms, kind='completions', status=200, err=None):
    c.calls.append({'t0': t0, 'ms': ms, 'kind': kind, 'status': status, 'err': err})


def test_connection_failure_is_reported_as_network_problem():
    c, t0 = _client(), time.time() - 40
    _call(c, t0 + 1, 3000, status=None, err='connect')
    d = c.diagnose(t0)
    assert d['loai'] == 'ket_noi' and 'VPN' in d['ket_luan']


def test_timeout_and_certificate_and_overload_are_told_apart():
    c, t0 = _client(), time.time() - 40
    _call(c, t0 + 1, 31000, status=None, err='timeout')
    assert c.diagnose(t0)['loai'] == 'het_gio'
    c2, t1 = _client(), time.time() - 40
    _call(c2, t1 + 1, 200, status=None, err='cert')
    assert c2.diagnose(t1)['loai'] == 'chung_chi'
    c3, t2 = _client(), time.time() - 40
    _call(c3, t2 + 1, 800, status=429)
    _call(c3, t2 + 5, 9000, status=200)
    d = c3.diagnose(t2)
    assert d['loai'] == 'qua_tai' and '429' in d['ket_luan']


def test_many_fast_calls_is_not_a_connection_error():
    c, t0 = _client(), time.time() - 36
    for i in range(6):
        _call(c, t0 + i * 6, 5500)
    d = c.diagnose(t0)
    assert d['loai'] == 'nhieu_luot' and d['so_lan_goi'] == 6 and 'không có lỗi kết nối' in d['ket_luan']


def test_one_slow_call_and_server_side_time():
    c, t0 = _client(), time.time() - 35
    _call(c, t0 + 2, 31000)
    assert c.diagnose(t0)['loai'] == 'model_cham'
    c2, t1 = _client(), time.time() - 35
    _call(c2, t1 + 2, 4000)
    assert c2.diagnose(t1)['loai'] == 'may_chu'


def test_http_wrapper_records_calls(monkeypatch):
    c = _client()
    monkeypatch.setattr(c, '_http_raw', lambda *a, **k: (200, '{}'))
    c._http('POST', 'https://x/v1/chat/completions', {})
    assert c.calls[-1]['kind'] == 'completions' and c.calls[-1]['status'] == 200

    def boom(*a, **k):
        raise VllmError('Không kết nối được V-LLM (timed out).', None, 'timed out')
    monkeypatch.setattr(c, '_http_raw', boom)
    try:
        c._http('POST', 'https://x/v1/chat/completions', {})
    except VllmError:
        pass
    assert c.calls[-1]['err'] == 'timeout'


def test_ask_attaches_diagnosis_only_when_slow(monkeypatch):
    from server.app.ai.agent import qa
    seen = {}
    monkeypatch.setattr(qa, '_ask', lambda *a, **k: seen.update(week=a[6]) or {'answer': 'x', 'timing': {}})
    monkeypatch.setattr(qa.client, 'diagnose', lambda since, until=None: {'loai': 'ket_noi', 'ket_luan': 'không nối được', 'so_lan_goi': 1, 'cham_nhat_ms': 0, 'tong_giay': 41})
    rows = [{'code': 'I.A.1.1', 'name': 'a', 'pic': 'Lê Văn A'}]
    fast = qa.ask('xin chào', rows, week='Tuần 04/11 · 23–30/11')
    assert 'chanDoan' not in fast['timing'] and seen['week'] == 'Tuần 04/11 · 23–30/11'
    real = time.time
    base = real()
    ticks = iter([base, base + 41, base + 41, base + 41])
    monkeypatch.setattr(qa.time, 'time', lambda: next(ticks, base + 41))
    slow = qa.ask('xin chào', rows)
    assert slow['timing']['chanDoan']['loai'] == 'ket_noi'
