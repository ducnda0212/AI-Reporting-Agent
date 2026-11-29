"""Bằng chứng AI nhận được trên file 14 dự án (chế độ chat): bảng gửi kèm có comment và "đã làm", hỏi đúng một ô thì trả đủ ô đó,
RAG không vỡ khi thêm đoạn có thuật ngữ hiếm, bộ chấm hiểu câu phủ định "không bị quá hạn"."""
import pytest

from evals import golden14 as G
from server.app.ai import rag
from server.app.ai.agent import chat, qa


@pytest.fixture(scope='module')
def crows():
    _rows, arows = G.load()
    return qa._clean_rows(arows)


def _line(table: str, code: str) -> str:
    return next(x for x in table.split('\n') if x.startswith(code + ' |'))


def test_table_shows_comment_and_done_text_so_ai_can_see_every_problem(crows):
    m = qa._masker(crows)
    t = chat.table_text(crows, m)
    assert 'đã làm tuần đang xem (trích)' in t.split('\n')[1] and 'comment (trích)' in t.split('\n')[1]
    assert 'Mùa Đông Xanh' in _line(t, 'I.A.5.3')             # rủi ro chỉ ghi ở Comment 2 và 3, Risk Notes trống
    assert 'bản đồ nhiệt' in _line(t, 'I.C.1.1')               # vấn đề nhỏ nằm trong tiến độ tuần 4 viết ở Comment
    assert '712020' not in t and '/Nov/' not in t               # bỏ phần đầu thô của comment (giờ, mã tài khoản)
    for name in qa._comment_authors(crows):                    # tên người đã che
        assert name not in t


def test_big_table_gets_shorter_step_by_step_but_keeps_comments_longest(crows, monkeypatch):
    m = qa._masker(crows)
    def head(): return chat.table_text(crows, m).split('\n')[1]
    full = chat.table_text(crows, m)
    assert all(w in head() for w in ('vấn đề tuần đang xem (trích)', 'kế hoạch tuần sau (trích)', 'đã làm tuần đang xem (trích)', 'comment (trích)'))
    monkeypatch.setattr(chat, 'TABLE_MAX_CHARS', len(full) - 50)
    mid = chat.table_text(crows, m)
    assert 'comment (trích)' in head() and 'đã làm tuần đang xem (trích)' in head() and 'kế hoạch tuần sau (trích)' not in head() and len(mid) < len(full)
    monkeypatch.setattr(chat, 'TABLE_MAX_CHARS', len(mid) - 50)
    assert 'comment (trích)' not in head() and 'vấn đề tuần đang xem (trích)' in head()
    monkeypatch.setattr(chat, 'TABLE_MAX_CHARS', len(chat.table_text(crows, m)) - 50)
    assert '(trích)' not in head() and chat.table_text(crows, m).startswith('Bảng có 14 dự án.')


def test_asking_one_field_returns_that_field_even_when_the_ai_wants_a_short_answer(crows):
    m = qa._masker(crows)
    f = qa.compute({'query': 'project', 'field': '', 'value': 'I.C.1.1', 'detail': 'ngan'}, crows, 'Các mốc của I.C.1.1 là những ngày nào?', m, {})
    assert f['truong_hoi'] == ['Milestone'] and {d['truong'] for d in f['doan']} == {'Milestone'}
    assert all(d in ' '.join(x['noi_dung'] for x in f['doan']) for d in ('2026-10-15', '2026-12-02', '2026-12-18'))
    g = qa.compute({'query': 'project', 'field': '', 'value': 'I.C.1.1', 'detail': 'ngan'}, crows, 'I.C.1.1 thế nào?', m, {})
    assert 'doan' not in g and 'truong_hoi' not in g          # câu chung vẫn chỉ trả thẻ ngắn


def test_rare_term_passage_without_fused_score_does_not_crash_the_trace(crows, monkeypatch):
    m = qa._masker(crows)
    marked = 0
    for i in range(len(rag.build_passages(crows))):
        monkeypatch.setattr(rag, '_exact_rare', lambda q, p, i=i: [i])
        timing: dict = {}
        rag.search('Mùa Đông Xanh', crows, m.mask, timing, None)       # trước đây: KeyError(<chỉ số đoạn>) với đoạn chưa có điểm trộn -> "LỖI: 13"
        marked += any(t['hang'] == {'thuat_ngu_hiem': 1} for t in timing['ragTrace'])
    assert marked > 0                                                 # đã thật sự đi qua nhánh từng gây lỗi


def test_scorer_understands_negated_overdue_and_late():
    c = next(x for x in G.build_cases() if x['id'] == 'L15')
    assert G.score(c, {'answer': 'I.C.1.5 đã hoàn thành, không bị quá hạn. Hạn là 20/11/2026.'})[0]
    assert G.score(c, {'answer': 'I.C.1.5 đã hoàn thành, chưa bị quá hạn và không chậm tiến độ.'})[0]
    assert not G.score(c, {'answer': 'I.C.1.5 đã hoàn thành nhưng bị quá hạn 9 ngày.'})[0]
    assert not G.score(c, {'answer': 'I.C.1.5 đã hoàn thành, hiện chậm tiến độ.'})[0]
