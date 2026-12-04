"""Dự án đã Go-Live / đang vận hành (Jira để Status "Monitoring", quy về "Đang thực hiện") không bị tính là quá hạn."""
from datetime import date

import pytest

from server.app.ai.agent import pmo_insight
from server.app.ai.agent import qa as agent
from server.app.ai.settings import settings

LIVE = 'Đưa vào vận hành (Go-Live)'
ROWS = [
    {'code': 'I.C.1.3', 'name': 'Tái phân bổ xe rỗng', 'group': 'Ride', 'status': 'Đang thực hiện', 'progress': 'Đúng tiến độ', 'risk': 'Thấp',
     'pic': 'A', 'end': '20/11/2026', 'step': 'Vận hành, giám sát và tối ưu liên tục', 'pending': False},
    {'code': 'I.C.1.6', 'name': 'Phát cuốc sân bay', 'group': 'Ride', 'status': 'Đang thực hiện', 'progress': 'Đúng tiến độ', 'risk': 'Thấp',
     'pic': 'B', 'end': '28/11/2026', 'step': LIVE, 'pending': False},
    {'code': 'I.A.4.2', 'name': 'Gợi ý món', 'group': 'Food', 'status': 'Đang thực hiện', 'progress': 'Chậm tiến độ', 'risk': 'Cao',
     'pic': 'C', 'end': '25/11/2026', 'step': 'Thiết kế giao diện (UI/UX)', 'pending': False},
]


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setattr(settings, 'mode', 'mock')
    monkeypatch.setattr(agent, '_today', lambda: date(2026, 11, 30))


def test_live_step_is_finished():
    assert agent.is_live(ROWS[0]) and agent.is_live(ROWS[1]) and not agent.is_live(ROWS[2])
    assert agent.is_finished({'status': 'Done', 'step': ''}) and not agent.is_finished(ROWS[2])


def test_overdue_list_skips_go_live_projects(setup):
    out = agent.ask('Dự án nào quá hạn?', ROWS)
    assert out['codes'] == ['I.A.4.2']
    assert out['facts']['da_go_live_khong_tinh_qua_han'] == ['I.C.1.3', 'I.C.1.6']


def test_one_project_says_it_is_live(setup):
    extra = agent._project_extra(ROWS[1])
    assert 'Go-Live' in extra['da_go_live']
    assert 'da_go_live' not in agent._project_extra(ROWS[2])


def test_overview_does_not_count_live_as_running():
    assert not pmo_insight._active(ROWS[0]) and pmo_insight._active(ROWS[2])


def test_week_label_gives_the_report_today():
    assert agent.week_end('Tuần 04/11 · 23–30/11', date(2026, 12, 1)) == date(2026, 11, 30)
    assert agent.week_end('Tuần 01/11 · 31/10–06/11', date(2026, 12, 1)) == date(2026, 11, 6)
    assert agent.week_end('Tuần 04/12 · 23–30/12', date(2027, 1, 3)) == date(2026, 12, 30)
    assert agent.week_end('', date(2026, 12, 1)) is None


def test_past_week_counts_overdue_at_its_end(monkeypatch):
    monkeypatch.setattr(settings, 'mode', 'mock')
    rows = [{**ROWS[2], 'end': '05/12/2026'}]   # hạn 05/12: hôm nay 01/12 đã sang tháng 12, nhưng báo cáo tuần 4 tháng 11 thì chưa quá hạn
    out = agent.ask('Dự án nào quá hạn?', rows, week='Tuần 04/11 · 23–30/11')
    assert out['codes'] == []


def test_tt1_of_a_live_project_is_not_late():
    from server.app.modules.mapping.rule_engine import _tt1
    ref, due = date(2026, 11, 30), date(2026, 11, 20)
    assert _tt1('Đang thực hiện', 'Đúng tiến độ', due, ref, '12. Vận hành, giám sát và tối ưu liên tục') == 'Đang thực hiện Đúng tiến độ'
    assert _tt1('Đang thực hiện', 'Đúng tiến độ', due, ref, '9. Kiểm thử chất lượng (SIT/UAT/A-B Test)') == 'Đang thực hiện Chậm tiến độ'
