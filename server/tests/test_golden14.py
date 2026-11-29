"""Bộ test 14 dự án có đáp án viết tay (evals/golden14.py): tầng code phải đạt hết, bộ chấm chấm đúng."""
import pytest

from evals import golden14 as G
from server.app.ai.settings import settings


@pytest.fixture(scope='module')
def data():
    return G.load()


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.setattr(settings, 'mode', 'mock')
    from server.app.ai.agent import qa
    monkeypatch.setattr(qa, '_today', lambda: G.TODAY)


def test_code_layer_every_check_passes(data, offline):
    rows, arows = data
    checks = G.check_code(rows, arows) + G.check_edit(rows, 'offline') + G.check_answer(arows)
    assert len(checks) == 16
    bad = [(cid, why) for cid, _n, ok, why in checks if not ok]
    assert not bad, bad


def test_answer_key_counts():
    assert (len(G.SEVERE), len(G.MINOR), len(G.CLEAN), len(G.PROBLEM)) == (10, 2, 2, 12)
    assert sum(len(cs) for _n, cs in G.CLUSTERS) == 9 and G.SINGLE in G.SEVERE and G.SINGLE not in sum((cs for _n, cs in G.CLUSTERS), [])
    assert len(set(G.PROBLEM + G.CLEAN)) == 14 and {c['id'] for c in G.build_cases()} >= {'L04', 'L07', 'L08'}


def test_score_list_questions():
    case = {'kind': 'ma_exact', 'expect': G.PROBLEM, 'forbid': G.CLEAN}
    assert G.score(case, {'answer': 'x', 'codes': G.PROBLEM})[0]
    assert not G.score(case, {'answer': 'x', 'codes': G.PROBLEM[:-1]})[0]                       # thiếu một dự án
    assert not G.score(case, {'answer': 'x', 'codes': G.PROBLEM + ['I.A.6.1']})[0]              # nêu nhầm dự án sạch
    ok = {'answer': 'Có 12 dự án có vấn đề. I.A.6.1 và I.C.1.5 không có vấn đề.', 'codes': G.PROBLEM}
    assert G.score(case, ok)[0]                                                                  # nhắc dự án sạch trong câu phủ định thì không sai


def test_score_phan_loai_and_cum():
    case = {'kind': 'phan_loai'}
    good = 'Nghiêm trọng: ' + ', '.join(G.SEVERE) + '. Không nghiêm trọng: ' + ', '.join(G.MINOR) + '.'
    assert G.score(case, {'answer': good})[0]
    assert not G.score(case, {'answer': 'Nghiêm trọng: ' + ', '.join(G.SEVERE + G.MINOR) + '.'})[0]       # gộp 2 dự án nhỏ vào nghiêm trọng
    c = {'kind': 'cum'}
    txt = ' / '.join(f'Nhóm {k + 1}: ' + ', '.join(cs) for k, (_n, cs) in enumerate(G.CLUSTERS)) + f' / Đơn lẻ: {G.SINGLE}'
    assert G.score(c, {'answer': txt})[0]
    rev = ' / '.join(', '.join(cs) for _n, cs in reversed(G.CLUSTERS)) + f' / {G.SINGLE}'
    assert not G.score(c, {'answer': rev})[0]                                                    # sai thứ tự xếp hạng
    assert not G.score(c, {'answer': f'{G.SINGLE} thuộc nhóm đầu. ' + txt.replace(f'Đơn lẻ: {G.SINGLE}', '')})[0]   # gom I.C.2.1 vào cụm


def test_score_free_text_answers():
    c = next(x for x in G.build_cases() if x['id'] == 'L12')
    assert G.score(c, {'answer': 'Đã chạy xong 92% bộ test, độ chính xác đạt 89%.'})[0]
    assert not G.score(c, {'answer': 'Chưa có cập nhật tuần 4.'})[0]
    c = next(x for x in G.build_cases() if x['id'] == 'L09')
    assert G.score(c, {'answer': 'Mốc: 30/11, 10/12 và 22/12/2026'})[0]
    assert G.score(c, {'answer': '2026-11-30, 2026-12-10, 2026-12-22'})[0]
    c = next(x for x in G.build_cases() if x['id'] == 'L15')
    assert G.score(c, {'answer': 'Dự án đã hoàn thành, không quá hạn.'})[0]
    assert not G.score(c, {'answer': 'Dự án đã hoàn thành nhưng quá hạn.'})[0]
