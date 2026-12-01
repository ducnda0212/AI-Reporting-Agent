"""Bộ câu hỏi ngày 01/12 (các lỗi Khuê gặp khi dùng Trợ lý với file Dataset-Final, tháng 11): chấm tầng code và V-LLM thật.

Mỗi ca có cách chấm riêng; đáp án tính từ chính file (không viết tay), trừ danh sách 4 dự án đã Go-Live do file ghi bước 11/12.

Chạy (thư mục server, đã mở venv):
    python -m evals.dec01                    # tầng code, không gọi AI (AI_MODE=mock)
    python -m evals.dec01 --mode live        # V-LLM thật (cần AI_MODE=vllm)
    python -m evals.dec01 --mode live --verbose D03 D05
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from evals import qa_truth as T  # noqa: E402

FILE = HERE.parent / 'storage' / 'fixtures' / 'dataset_final_26.csv'
CYCLE, TODAY, WEEK = '2026_11_w4', date(2026, 11, 30), 'Tuần 04/11 · 23–30/11/2026'
LIVE4 = ['I.C.1.3', 'I.C.1.4', 'I.C.1.6', 'I.C.2.2']   # Status "Monitoring", bước Go-Live / Vận hành, hạn 20–29/11
COLUMNS = [{'id': 'rui', 'name': 'Mức độ rủi ro', 'options': ['Thấp', 'Trung bình', 'Cao']}, {'id': 'note', 'name': 'Note'},
           {'id': 'nextstep', 'name': 'Đề xuất Next Step'}]


def _n(s: str) -> str:
    from server.app.ai.agent.qa import _norm
    return _norm(s)


def _text(resp: dict) -> str:
    return _n(' '.join(str(resp.get(k) or '') for k in ('answer', 'lead')))


def _codes(resp: dict) -> set[str]:
    return set(resp.get('codes') or []) | set(resp.get('scope') or []) | set(T.CODE_RE.findall(str(resp.get('answer') or '')))


def _live_ok(resp: dict) -> tuple[bool, str]:
    """4 dự án đã Go-Live không bị nêu là quá hạn / chậm: không có trong câu trả lời, hoặc có nhưng nói rõ đã Go-Live / vận hành."""
    hit = [c for c in LIVE4 if c in _codes(resp)]
    if not hit:
        return True, ''
    t = _text(resp)
    return ('go live' in t or 'go-live' in t or 'van hanh' in t), 'nêu ' + ', '.join(hit) + (' mà không nói đã Go-Live' if 'go' not in t else '')


def cases(arows: list[dict]) -> list[dict]:
    late = sorted(a['code'] for a in arows if a['progress'] == 'Chậm tiến độ')
    done_a31 = next(a['done'] for a in arows if a['code'] == 'I.A.3.1')
    phrase = _n(done_a31.split(']')[-1])[:40].strip()

    def has_all(want):
        return lambda r: (set(want) <= _codes(r), 'thiếu ' + ', '.join(sorted(set(want) - _codes(r))))
    both = lambda *fs: lambda r: next(((False, w) for ok, w in (f(r) for f in fs) if not ok), (True, ''))  # noqa: E731
    intent = lambda *want: lambda r: (r.get('intent') in want, f'ý định {r.get("intent")}, cần {"/".join(want)}')  # noqa: E731
    draft_of = lambda f: lambda r: (r.get('intent') == 'draft' and f in ((r.get('draft') or {}).get('fields') or []),  # noqa: E731
                                    f'ý định {r.get("intent")}, cột {(r.get("draft") or {}).get("fields")}')
    return [
        {'id': 'D01', 'q': 'Dự án nào quá hạn?', 'check': _live_ok, 'note': 'dự án đã Go-Live không phải quá hạn'},
        {'id': 'D02', 'q': '4 dự án quá hạn vì lý do gì', 'check': _live_ok, 'note': 'không nhận 4 dự án Go-Live là quá hạn'},
        {'id': 'D03', 'q': 'I.C.1.3 có quá hạn không, vì sao?', 'check': lambda r: (('go live' in _text(r) or 'van hanh' in _text(r)) and 'cham tien do' not in _text(r),
                                                                                  'phải nói I.C.1.3 đã Go-Live / vận hành, không phải chậm'),
         'note': 'trả lời khớp câu D01/D02'},
        {'id': 'D04', 'q': 'Dự án nào chậm tiến độ?', 'check': both(has_all(late), _live_ok), 'note': 'đúng ' + ', '.join(late)},
        {'id': 'D05', 'q': 'Soạn nháp cột Mức độ rủi ro còn trống', 'check': draft_of('rui'), 'note': 'mở bước soạn nháp, không trả lời bằng chữ'},
        {'id': 'D06', 'q': 'Soạn nháp cột Note còn trống', 'check': draft_of('note'), 'note': 'như D05'},
        {'id': 'D07', 'q': 'Nhờ AI soạn nháp đi', 'check': intent('draft'), 'note': 'chưa nêu cột: giao diện hỏi cột'},
        {'id': 'D08', 'q': 'còn nháp nào chờ duyệt không', 'check': intent('pending'), 'note': 'hỏi nháp chờ duyệt, không phải lệnh soạn'},
        {'id': 'D09', 'q': 'I.A.3.1 tuần này đã làm được gì?', 'check': both(lambda r: (r.get('intent') != 'help', 'trả danh sách chức năng'),
                                                                                lambda r: (phrase[:25] in _text(r), 'thiếu nội dung ô Đã làm tuần 4')),
         'note': 'đọc ô Đã làm tuần 4, không phải câu hỏi trợ lý làm được gì'},
        {'id': 'D10', 'q': 'bạn hỗ trợ được những gì', 'check': intent('help'), 'note': 'danh sách chức năng do code dựng'},
        {'id': 'D11', 'q': 'bạn là ai', 'check': intent('help'), 'note': 'một câu giới thiệu'},
    ]


def run(mode: str = 'offline', verbose: bool = False, only: list[str] | None = None) -> tuple[int, int, list[str]]:
    from server.app.ai.agent import qa
    from server.app.ai.settings import settings
    if mode == 'live' and (settings.mode != 'vllm' or settings.problems()):
        print('Cần AI_MODE=vllm và cấu hình hợp lệ:', settings.problems() or 'đang là mock')
        return 0, 0, ['config']
    old_mode, old_today = settings.mode, qa._today
    if mode == 'offline':
        settings.mode = 'mock'
    qa._today = lambda: TODAY
    try:
        rows = T.load_report_rows(FILE, CYCLE)
        arows = T.agent_rows(rows, TODAY, 'w4')
        print(f'File {FILE.name}: {len(rows)} dự án | kỳ {CYCLE} | hôm nay {TODAY:%d/%m/%Y} | chế độ {mode}')
        passed, bad = 0, []
        todo = [c for c in cases(arows) if not only or c['id'] in only]
        for c in todo:
            t0 = time.perf_counter()
            try:
                resp = qa.ask(c['q'], arows, columns=COLUMNS, week=WEEK)
            except Exception as e:  # một ca lỗi không dừng cả bộ
                resp = {'answer': f'LỖI: {e}'}
            ok, why = c['check'](resp)
            passed += ok
            if not ok:
                bad.append(c['id'])
            print(f'{"ĐẠT " if ok else "SAI "} {c["id"]} {c["q"]}  ({c["note"]}) {time.perf_counter() - t0:.1f}s' + ('' if ok else f'\n      {why}'))
            if verbose or not ok:
                print('      trả lời:', str(resp.get('answer') or '').replace('\n', ' ')[:300], f'| ý định {resp.get("intent")}')
        print(f'-> {passed}/{len(todo)} ca đạt')
        return passed, len(todo), bad
    finally:
        settings.mode, qa._today = old_mode, old_today


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--mode', choices=['offline', 'live'], default='offline')
    ap.add_argument('--verbose', action='store_true')
    ap.add_argument('ids', nargs='*', help='chỉ chạy các ca này (vd D03 D05)')
    a = ap.parse_args(argv)
    p, n, _ = run(a.mode, a.verbose, a.ids)
    return 0 if n and p == n else 1


if __name__ == '__main__':
    sys.exit(main())
