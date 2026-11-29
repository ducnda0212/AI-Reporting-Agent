"""Đo Agent HIỂU CÁCH NGƯỜI DÙNG NÓI: gọi dự án bằng tên (đủ, thiếu, không dấu), bằng mã, bằng "dự án đó", câu cụt nối tiếp, hỏi tuần.

Chạy (ở thư mục server, đã mở venv, AI_MODE=vllm trong server/.env):
    python -m evals.conversation_eval --mode live --verbose
Mỗi ca lấy một dự án có nội dung các tuần trong file mẫu rồi hỏi về nó theo nhiều cách. Đạt khi câu trả lời nêu ĐÚNG mã dự án đó
và không lan sang quá 3 mã khác (câu hỏi về một dự án mà trả lời cả bảng là sai, đúng như lỗi "tuần 4 khác gì tuần 3" trả số chung).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from server.app.ai.agent import qa  # noqa: E402
from server.app.ai.settings import settings  # noqa: E402
from server.evals.qa_eval import DEFAULT_FIXTURE, TODAY, build_rows, codes_in, fold  # noqa: E402

WEEK = 'Tuần 04/11 · 23–30/11'


def pick(rows: list[dict], n: int) -> list[dict]:
    good = [r for r in rows if r.get('prev') and len(r['name'].split()) >= 4 and r.get('issue')]
    return good[:n]


def cases(rows: list[dict], n: int) -> list[dict]:
    out = []
    for r in pick(rows, n):
        c, nm = r['code'], r['name']
        words = nm.split()
        hist = [{'q': f'{nm} tiến độ thế nào', 'codes': [c], 'a': f'{c} ({nm}) đang được theo dõi.'}]
        out += [
            {'k': 'tên đủ + so tuần', 'q': f'dự án {nm}, tuần 4 khác gì tuần 3', 'h': [], 'code': c},
            {'k': 'tên không dấu', 'q': fold(nm) + ' tuan 4 khac j tuan 3', 'h': [], 'code': c},
            {'k': 'tên thiếu', 'q': ' '.join(words[-3:]) + ' đang vướng gì', 'h': [], 'code': c},   # 3 chữ cuối: đặc trưng hơn "Tối ưu …" mở đầu chung của nhiều dự án
            {'k': 'mã', 'q': f'{c} tuần này khác tuần trước thế nào', 'h': [], 'code': c},
            {'k': '"dự án đó"', 'q': 'dự án đó có vấn đề gì', 'h': hist, 'code': c},
            {'k': 'câu cụt nối tiếp', 'q': 'còn tuần 3 thì sao', 'h': hist, 'code': c},
            {'k': 'hỏi lại cụ thể', 'q': 'tôi muốn biết dự án đó tuần 4 khác gì tuần 3, so sánh', 'h': hist, 'code': c},
        ]
    return out


def run(a) -> int:
    rows = build_rows(json.loads(Path(a.fixture).read_text(encoding='utf-8')))
    qa._today = lambda: TODAY
    if a.mode == 'mock':
        settings.mode = 'mock'
    elif settings.mode != 'vllm':
        print('Chế độ live cần AI_MODE=vllm trong server/.env')
        return 2
    res = []
    for c in cases(rows, a.projects):
        out = qa.ask(c['q'], rows, history=c['h'], week=WEEK)
        got = codes_in(out.get('answer', ''), rows)
        ok = c['code'] in got and len(got - {c['code']}) <= 3
        res.append({**c, 'ok': ok})
        if a.verbose or not ok:
            print(('  ok  ' if ok else '  LỖI ') + f"[{c['k']}] {c['q']} → nêu {sorted(got)[:5]} · cần {c['code']}")
            if not ok:
                print('        trả lời:', (out.get('answer') or '')[:200].replace('\n', ' '))
    by: dict[str, list[bool]] = {}
    for x in res:
        by.setdefault(x['k'], []).append(x['ok'])
    lines = [f'# Đánh giá hiểu hội thoại — {a.mode} — {datetime.now():%d/%m/%Y %H:%M}', '', '| Cách hỏi | Đạt |', '|---|---|']
    lines += [f'| {k} | {sum(v)}/{len(v)} |' for k, v in by.items()]
    tot = sum(x['ok'] for x in res)
    lines.append(f'\nTổng: {tot}/{len(res)} ({100 * tot / max(1, len(res)):.0f}%)')
    text = '\n'.join(lines)
    print('\n' + text)
    d = HERE / 'out'
    d.mkdir(exist_ok=True)
    (d / f'conversation-{a.mode}-{datetime.now():%Y%m%d-%H%M}.md').write_text(text, encoding='utf-8')
    return 0


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--mode', choices=['mock', 'live'], default='live')
    ap.add_argument('--fixture', default=str(DEFAULT_FIXTURE))
    ap.add_argument('--projects', type=int, default=4)
    ap.add_argument('--verbose', action='store_true')
    sys.exit(run(ap.parse_args()))
