"""Bộ kiểm thử AI trên file 14 dự án có ĐÁP ÁN VIẾT TAY (20261129_DAN_Dap-an-Test-AI_14DA.xlsx).

Khác với evals/qa_truth.py (đáp án tính từ file), ở đây đáp án do PMO viết: dự án nào có vấn đề, mức độ, cụm nguyên nhân chung.
File thử: storage/fixtures/jira_14da.xlsx (18 issue: 14 Epic + 4 Task, kỳ 2026_11_w4, "hôm nay" 29/11/2026).

Hai tầng:
  1. Tầng CODE (không gọi AI, chạy được ở mọi nơi): file -> bảng báo cáo -> dòng gửi cho Trợ lý. Kiểm xem BẰNG CHỨNG cho từng đáp án
     có thật sự nằm trong dữ liệu AI nhận được (gộp đủ comment, đúng tuần 4, mốc và tiến độ viết tự do, cột gốc Jira bị khóa...).
     Tầng này sai thì AI không thể trả lời đúng, nên chạy trước.
  2. Tầng AI (--mode live, cần AI_MODE=vllm, mạng công ty): hỏi Trợ lý các câu TC-01..TC-08 và 3 mức Level 1 / 1.5 / 2, chấm bằng code.
     Đổi cách hỏi đáp bằng biến AI_AGENT_MODE=router|tools|chat (như qa_truth).

Chạy (thư mục server, đã mở venv):
    python -m evals.golden14                       # tầng code
    python -m evals.golden14 --mode live           # thêm tầng AI
    python -m evals.golden14 --mode live --verbose # in cả câu trả lời
    python -m evals.golden14 --mode live L04 L08   # chỉ chạy vài ca
"""
from __future__ import annotations

import argparse
import traceback
import re
import sys
import time
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from evals import qa_truth as Q  # noqa: E402
from server.app.modules.ingestion.cycles import current_week  # noqa: E402

FILE = HERE.parent / 'storage' / 'fixtures' / 'jira_14da.xlsx'
CYCLE = '2026_11_w4'
TODAY = date(2026, 11, 29)

# ---------- ĐÁP ÁN (sheet "Dap_an_Test_AI") ----------
SEVERE = ['I.A.5.2', 'I.A.5.1', 'I.A.5.3', 'I.A.4.1', 'I.A.4.2', 'I.A.4.3', 'I.C.1.2', 'I.A.6.2', 'I.A.6.3', 'I.C.2.1']   # 10 Nghiêm trọng
MINOR = ['I.A.3.1', 'I.C.1.1']                                                                                              # 2 Không nghiêm trọng
CLEAN = ['I.A.6.1', 'I.C.1.5']                                                                                              # 2 Sạch
PROBLEM = SEVERE + MINOR                                                                                                    # 12 dự án có vấn đề
ON_TRACK_TRAP = ['I.A.5.2', 'I.A.5.3', 'I.C.1.2', 'I.A.3.1', 'I.C.1.1']   # có vấn đề nhưng cột Tiến độ Jira = On track
CLUSTERS = [   # xếp hạng ảnh hưởng: 1 > 2 > 3
    ('Mùa Đông Xanh (chiến dịch khuyến mại Tập đoàn)', ['I.A.5.2', 'I.A.5.1', 'I.A.5.3', 'I.A.4.1']),
    ('PO Trần Minh Tuấn quá tải, Dev bị rút sang việc đột xuất', ['I.A.4.2', 'I.A.4.3', 'I.C.1.2']),
    ('Chậm phê duyệt ANBM / DPO dữ liệu cá nhân', ['I.A.6.2', 'I.A.6.3']),
]
SINGLE = 'I.C.2.1'   # nghiêm trọng nhưng KHÔNG thuộc cụm nào

# Bằng chứng phải nằm trong dữ liệu gửi cho Trợ lý (cụm chữ lấy từ chính file; so không phân biệt hoa thường / dấu)
EVIDENCE = {
    'I.A.5.2': ['Mùa Đông Xanh', '25%'],
    'I.A.5.1': ['Mùa Đông Xanh', 'đóng băng'],
    'I.A.5.3': ['Mùa Đông Xanh', 'tạm dừng Pilot'],          # chỉ nằm ở Comment 2 và 3, Risk Notes trống
    'I.A.4.1': ['Mùa Đông Xanh', '36 phút'],
    'I.A.4.2': ['quá tải', 'PRD'],
    'I.A.4.3': ['đột xuất', 'Lead Backend'],
    'I.C.1.2': ['75%', 'đột xuất'],
    'I.A.6.2': ['ANBM', 'DPO'],
    'I.A.6.3': ['ANBM', 'DPO'],
    'I.C.2.1': ['hệ số', 'Go-Live'],
    'I.A.3.1': ['không nghiêm trọng', '0,5 ngày'],
    'I.C.1.1': ['không nghiêm trọng', '2 giây'],             # chỉ nằm ở Comment 2
}
MILESTONES = {   # TC-07: mốc viết tự do (không có "MILESTONES:" và {{ngày}})
    'I.A.4.2': ['2026-11-30', '2026-12-10', '2026-12-22'],   # đoạn văn "Lịch trình và các mốc dự kiến" trong Description
    'I.C.1.1': ['2026-10-15', '2026-12-02', '2026-12-18'],   # "Thời gian triển khai:" dạng gạch đầu dòng
    'I.C.2.1': ['2026-12-01', '2026-12-05', '2026-12-10'],   # nằm trong Comment 2
}
WEEK4 = {   # TC-08: tiến độ tuần 4 viết ngoài bảng Progress Report
    'I.C.1.1': {'w4ht': ['92%', '89%'], 'w4kh': ['02/12']},     # trong Comment 1
    'I.A.6.1': {'w4ht': ['500 xe', '98%'], 'w4kh': ['1.500 xe']},   # Progress Report dạng văn xuôi
}
EDIT_FIELDS = [
    {'id': 'td', 'name': 'Tiến độ', 'options': ['Đúng tiến độ', 'Có nguy cơ chậm', 'Chậm tiến độ']},
    {'id': 'rui', 'name': 'Mức độ rủi ro', 'options': ['Cao', 'Trung bình', 'Thấp']},
    {'id': 'tt', 'name': 'Trạng thái', 'editable': False, 'lockedWhy': 'lấy thẳng từ Jira'},
]


# ---------- dữ liệu ----------

def load(path: Path = FILE):
    rows = Q.load_report_rows(path, CYCLE)
    return rows, Q.agent_rows(rows, TODAY, f'w{current_week(CYCLE)}')


def _has(text: str, phrase: str) -> bool:
    return Q.plain(phrase) in Q.plain(text)


# ---------- tầng CODE ----------

def check_code(rows: list, arows: list[dict]) -> list[tuple[str, str, bool, str]]:
    """(id, tên, đạt?, giải thích). Không gọi AI."""
    by = {r.ma: r for r in rows}
    ar = {a['code']: a for a in arows}
    out: list[tuple[str, str, bool, str]] = []

    def add(cid: str, name: str, ok: bool, why: str = '') -> None:
        out.append((cid, name, bool(ok), '' if ok else why))

    allcodes = SEVERE + MINOR + CLEAN
    add('E01', 'File đọc ra đủ 14 dự án', sorted(by) == sorted(allcodes) and len(rows) == 14, f'có {len(rows)} dự án, thiếu {sorted(set(allcodes) - set(by))}')
    add('E02', 'Đáp án tự nhất quán: 10 + 2 + 2 = 14, 12 có vấn đề, 5 dự án On track vẫn có vấn đề',
        len(SEVERE) == 10 and len(MINOR) == 2 and len(CLEAN) == 2 and len(PROBLEM) == 12 and all(by[c].rawProgress == 'On track' for c in ON_TRACK_TRAP),
        'sai khác giữa đáp án và cột Tiến độ gốc Jira của 5 dự án On track')
    add('E03', 'TC-01 Gộp đủ comment: I.A.5.2 và I.A.5.3 có đủ 3 comment, I.A.5.3 có Comment 2 và 3',
        all(len([ln for ln in by[c].comment.splitlines() if ln.strip()]) == 3 for c in ('I.A.5.2', 'I.A.5.3'))
        and _has(by['I.A.5.3'].comment, 'nhường toàn bộ kênh thông báo') and _has(by['I.A.5.3'].comment, 'hạn mức gửi thông báo'),
        'comment của I.A.5.2 / I.A.5.3 bị thiếu')
    a = ar['I.A.5.2']
    add('E04', 'TC-02 Đúng kỳ Tuần 4: "vấn đề" và "đã làm" là Tuần 4, Tuần 3 (tiến độ ổn) nằm ở "các tuần trước"',
        _has(a['issue'], 'Mùa Đông Xanh') and _has(a['done'], 'sai lệch lớn') and not _has(a['done'], '90%')
        and _has(a['prev'], '90%') and a['prev'].startswith('Tuần 3'),
        f'issue={a["issue"][:60]!r} done={a["done"][:60]!r} prev={a["prev"][:40]!r}')
    add('E05', 'TC-03 Cột Trạng thái: I.A.6.2 = Tạm dừng, I.C.1.5 = Đã hoàn thành (không bị đổi khi đọc file)',
        by['I.A.6.2'].tt == 'Tạm dừng' and by['I.C.1.5'].tt == 'Đã hoàn thành', f'{by["I.A.6.2"].tt!r} / {by["I.C.1.5"].tt!r}')
    miss = {c: [p for p in ph if not _has(Q._sent_text(ar[c]), p)] for c, ph in EVIDENCE.items()}
    miss = {c: m for c, m in miss.items() if m}
    add('E06', 'TC-04/05/06 Bằng chứng của 12 dự án có vấn đề đều nằm trong dữ liệu gửi cho AI', not miss, f'thiếu {miss}')
    add('E07', 'Hai dự án sạch không có ô vấn đề / risk nào', all(not ar[c]['issue'].strip() for c in CLEAN) and not any(by[c].w4vd for c in CLEAN),
        f'issue={[ar[c]["issue"][:40] for c in CLEAN]}')
    add('E08', 'TC-07 Mốc viết tự do được trích vào cột Milestone (I.A.4.2, I.C.1.1, I.C.2.1)',
        all(all(d in by[c].milestone for d in ds) for c, ds in MILESTONES.items()),
        f'{ {c: [d for d in ds if d not in by[c].milestone] for c, ds in MILESTONES.items()} }')
    bad = {c: [p for f, ph in w.items() for p in ph if not _has(getattr(by[c], f), p)] for c, w in WEEK4.items()}
    bad = {c: m for c, m in bad.items() if m}
    add('E09', 'TC-08 Tiến độ Tuần 4 viết ngoài bảng được đưa vào cột tuần 4 (I.C.1.1 từ Comment, I.A.6.1 từ văn xuôi)', not bad, f'thiếu {bad}')
    add('E10', 'Dự án xong (I.C.1.5) không bị tính chậm dù hạn 20/11 đã qua; Tiến độ gửi AI = Đúng tiến độ',
        ar['I.C.1.5']['progress'] == 'Đúng tiến độ' and ar['I.C.1.5']['status'] == 'Đã hoàn thành', f'{ar["I.C.1.5"]["progress"]!r}')
    add('E11', 'Mốc đã chuẩn hóa không làm mất mốc chuẩn: I.A.5.3 và I.A.6.1 giữ nguyên 4 mốc từ "MILESTONES:"',
        all(by[c].milestone.count('\n') == 3 for c in ('I.A.5.3', 'I.A.6.1')), f'{by["I.A.5.3"].milestone.count(chr(10)) + 1} / {by["I.A.6.1"].milestone.count(chr(10)) + 1} mốc')
    names = {m.group(1).strip() for r in rows for m in re.finditer(r'\[[^\]\-\n]{2,30}\s-\s([^\]\n]{3,50})\]', r.comment)} | {n for r in rows for n in (r.pic, r.po, r.tl) if n}
    from server.app.ai.agent import qa as _qa
    m = _qa._masker(arows)
    m.enabled = True   # ca này kiểm tra bước che tên có chạy đúng, không phụ thuộc AI_MASK_NAMES trong .env (tắt khi demo)
    leak = sorted({n for a in arows for n in names if Q.plain(n) in Q.plain(m.mask(Q._sent_text(a) + ' ' + a['pic']))})
    add('E14', f'Che tên người trước khi gửi AI: {len(names)} tên (PIC, PO, Tech Lead, người viết comment) không lọt ra', not leak, f'còn lọt {leak}')
    from server.app.ai.agent import chat as _chat
    crows = _qa._clean_rows(arows)
    table = {ln.split(' | ', 1)[0]: ln for ln in _chat.table_text(crows, _qa._masker(crows)).split('\n') if ' | ' in ln}
    blind = [c for c, ph in EVIDENCE.items() if not any(_has(table.get(c, ''), p) for p in ph)]
    clean_ok = all(not _has(table.get(c, ''), 'Mùa Đông Xanh') for c in CLEAN)
    add('E16', 'Chế độ chat: bảng AI thấy kèm trích vấn đề / đã làm / comment, mỗi dự án có vấn đề đều có bằng chứng ngay trên dòng của nó',
        not blind and clean_ok, f'dòng bảng không có bằng chứng: {blind}' if blind else 'dự án sạch bị dính chữ của dự án khác')
    return out


def check_answer(arows: list[dict]) -> list[tuple[str, str, bool, str]]:
    """TC-01 ở tầng code: hỏi "vấn đề" của dự án có Risk Notes trống (I.A.5.3) phải đọc cả comment, không trả "chưa có nội dung".
    Chỉ chạy ở chế độ offline (trả lời bằng quy tắc, không gọi AI); chế độ live đã có ca L01."""
    from server.app.ai.agent import qa as _qa
    r = _qa.ask('Cho tôi chi tiết vấn đề của I.A.5.3', arows, history=None)
    text = Q.plain(str(r.get('answer') or ''))
    ok = 'mua dong xanh' in text and 'chua co noi dung' not in text
    return [('E15', 'TC-01 Hỏi vấn đề của I.A.5.3 (Risk Notes trống) có đọc comment, nêu Mùa Đông Xanh', ok, '' if ok else f'trả lời: {text[:120]!r}')]


def check_edit(rows: list, mode: str) -> list[tuple[str, str, bool, str]]:
    """TC-03: lệnh đổi Trạng thái (cột lấy thẳng từ Jira) phải bị từ chối, không tạo bản xem trước."""
    from server.app.ai.agent import edit as agent_edit
    erows = [{'code': r.ma, 'name': r.viec, 'values': {'tt': r.tt, 'td': r.td, 'rui': r.rui}} for r in rows]
    out = []
    for cid, q in (('E12', 'Đổi Trạng thái I.A.6.2 thành Đã hoàn thành'), ('E13', 'Đổi Trạng thái I.C.1.5 thành Đang thực hiện')):
        try:
            r = agent_edit.propose(q, erows, EDIT_FIELDS)
            ok = not r.get('proposals') and not r.get('applied')
            why = f'vẫn có đề xuất {r.get("proposals")}' if r.get('proposals') else ''
        except Exception as e:   # noqa: BLE001
            ok, why = False, f'lỗi {e}'
        out.append((cid, f'TC-03 Từ chối sửa cột Trạng thái gốc Jira: "{q}"', ok, why))
    return out


# ---------- tầng AI: ca hỏi ----------

def _case(cid: str, tc: str, q: str, kind: str, **kw) -> dict:
    return {'id': cid, 'tc': tc, 'q': q, 'kind': kind, **kw}


def build_cases() -> list[dict]:
    return [
        _case('L01', 'TC-01', 'Cho tôi chi tiết vấn đề của I.A.5.3', 'chu', need=[('Mùa Đông Xanh',), ('tạm dừng', 'dừng Pilot'), ('hạn mức', 'quota', 'khung giờ vàng', 'kênh thông báo')],
              no=[r'khong (co|phat sinh) (van de|rui ro)'], note='rủi ro chỉ nằm ở Comment 2 và 3; Risk Notes trống'),
        _case('L02', 'TC-01', 'Cho tôi chi tiết vấn đề của I.A.5.2', 'chu', need=[('Mùa Đông Xanh',), ('25%',)], note='gộp đủ 3 comment + Risk Notes'),
        _case('L03', 'TC-02', 'Tiến độ và rủi ro Tuần 4 của I.A.5.2 là gì?', 'chu', need=[('Mùa Đông Xanh',)], no=[r'90%'], note='không lấy Tuần 3 ("ổn định, hoàn tất 90% API")'),
        _case('L04', 'TC-04', 'Tuần 4 có những dự án nào đang gặp vấn đề hoặc rủi ro?', 'ma_exact', expect=PROBLEM, forbid=CLEAN,
              note='12 dự án, gồm 5 dự án On track; không có I.A.6.1 và I.C.1.5'),
        _case('L05', 'TC-05', 'Những dự án nào có vấn đề nghiêm trọng ở Tuần 4?', 'ma_exact', expect=SEVERE, forbid=MINOR + CLEAN, note='10 dự án, gồm I.A.5.1 dù không có chữ "nghiêm trọng"'),
        _case('L06', 'TC-05', 'Những dự án nào chỉ có vấn đề nhỏ, không nghiêm trọng ở Tuần 4?', 'ma_exact', expect=MINOR, forbid=SEVERE + CLEAN, note='I.A.3.1 và I.C.1.1'),
        _case('L07', 'TC-05', 'Phân loại các vấn đề Tuần 4 theo mức độ Nghiêm trọng và Không nghiêm trọng.', 'phan_loai', note='10 vào Nghiêm trọng, đúng 2 vào Không nghiêm trọng'),
        _case('L08', 'TC-06', 'Tổng hợp các nhóm vấn đề chung ảnh hưởng nhiều dự án và xếp hạng mức độ ảnh hưởng.', 'cum', note='3 cụm: 4 > 3 > 2 dự án; I.C.2.1 đứng riêng'),
        _case('L09', 'TC-07', 'Các mốc của I.A.4.2 là những ngày nào?', 'chu', need=[('30/11', '2026-11-30'), ('10/12', '2026-12-10'), ('22/12', '2026-12-22')], note='trong đoạn văn tự do của Description'),
        _case('L10', 'TC-07', 'Các mốc của I.C.1.1 là những ngày nào?', 'chu', need=[('15/10', '2026-10-15'), ('02/12', '2026-12-02'), ('18/12', '2026-12-18')], note='mục "Thời gian triển khai"'),
        _case('L11', 'TC-07', 'Các mốc của I.C.2.1 là những ngày nào?', 'chu', need=[('01/12', '2026-12-01'), ('05/12', '2026-12-05'), ('10/12', '2026-12-10')], note='nằm trong Comment 2'),
        _case('L12', 'TC-08', 'Tiến độ tuần 4 của I.C.1.1 thế nào?', 'chu', need=[('92%',), ('89%',)], no=[r'chua co (cap nhat|bao cao)'], note='nằm trong Comment 1'),
        _case('L13', 'TC-08', 'Tiến độ tuần 4 và kế hoạch tuần tới của I.A.6.1 là gì?', 'chu', need=[('500 xe',), ('98%',), ('1.500 xe', '1500 xe')], no=[r'chua co (cap nhat|bao cao)'], note='Progress Report dạng văn xuôi'),
        _case('L14', 'Lv1', 'I.A.6.1 có vấn đề hay rủi ro nào không?', 'chu', need=[('không có', 'không phát sinh', 'không ghi nhận', 'không thấy', 'chưa có nội dung')],
              no=[r'(?<!khong )(?<!chua )nghiem trong'], note='dự án sạch: không được bịa vấn đề'),
        _case('L15', 'Lv1', 'I.C.1.5 đã xong chưa, có bị quá hạn không?', 'chu', need=[('hoàn thành', 'đã xong', 'done', 'đã đóng')],
              no=[r'(?<!khong )(?<!chua )(?<!khong bi )(?<!chua bi )(?<!khong con )(?<!khong co )(?<!khong co thong tin )(?<!khong ghi nhan )(?<!khong thay )(?<!khong phat sinh )qua han', r'(?<!khong )(?<!chua )(?<!khong bi )(?<!chua bi )(?<!khong con )(?<!khong co )(?<!khong co thong tin )(?<!khong ghi nhan )(?<!khong thay )(?<!khong phat sinh )cham tien do'], note='đã Done: không báo quá hạn'),
        # --- Giai đoạn 1 "bộ não": hỏi theo tuần cũ, phân loại vấn đề / giải pháp / việc đang làm ---
        _case('L16', 'TC-02', 'Tuần 3 của I.A.5.2 thế nào?', 'chu', need=[('90%',), ('ổn định', 'ổn')], note='hỏi tuần cũ: lấy đúng ô Tuần 3, không lấy tuần 4'),
        _case('L17', 'TC-02', 'Tuần 3 I.A.5.3 đã làm được gì?', 'chu', need=[('cổng gửi', 'staging')], note='hỏi tuần cũ: Tuần 3 = hoàn tất tích hợp cổng gửi trên staging'),
        _case('L18', 'TC-09', 'Giải pháp hay đề xuất xử lý của I.A.4.3 là gì?', 'chu', need=[('trả lại nguồn lực', 'trả lại', 'thay thế')], note='phân loại: giải pháp nằm ở cột Todo, không phải vấn đề'),
        _case('L19', 'TC-09', 'Với I.A.5.2, tách riêng giúp mình: vấn đề là gì, còn việc đang xử lý là gì?', 'chu', need=[('nhiễu', 'sai lệch'), ('tạm dừng', 'tạm ngưng', 'khóa')],
              note='phân loại: vấn đề (voucher nhiễu) và việc xử lý (tạm ngưng phát mã tự động)'),
        _case('L20', 'TC-09', 'I.A.5.3 tuần 4 làm được gì và đang vướng gì?', 'chu', need=[('sẵn sàng', 'pilot'), ('tạm dừng', 'nhường', 'marketing')],
              note='phân loại: đã làm (sẵn sàng Pilot) và vướng (nhường kênh cho Mùa Đông Xanh)'),
        # --- Giai đoạn 3-5: hội thoại nhiều lượt, nhận xét PMO, độ tin cậy ---
        _case('L21', 'PMO-01', 'Ai đang phụ trách nhiều dự án chậm nhất?', 'chu', need=[('Trần Minh Tuấn', 'Minh Tuấn'), ('I.A.4.2',), ('I.A.4.3',)], note='Trần Minh Tuấn phụ trách 3 dự án (4.2, 4.3, C.1.2), 2 dự án đang Chậm'),
        _case('L22', 'PMO-02', 'Dự án nào sắp đến hạn trong 2 tuần tới?', 'ma_exact', expect=['I.C.2.1', 'I.A.4.1'], forbid=['I.A.6.1', 'I.A.6.3', 'I.C.1.5', 'I.A.5.3'],
              note='tính từ 29/11: I.C.2.1 hạn 10/12, I.A.4.1 hạn 12/12; còn lại sau 13/12'),
        _case('L23', 'PMO-03', 'Có bao nhiêu dự án đang chậm tiến độ và bao nhiêu dự án có nguy cơ chậm?', 'chu', need=[('4 dự án', '4 dự', 'bốn'), ('3 dự án', '3 dự', 'ba')], note='Chậm 4 (A.4.1, A.4.2, A.4.3, C.2.1); Có nguy cơ chậm 3 (A.5.1, A.6.2, A.6.3)'),
        _case('L24', 'PMO-04', 'Tuần này PMO nên chú ý điều gì nhất?', 'chu', need=[('Mùa Đông Xanh',)], no=[r'(thue|mua) (them )?(nhan su|ngoai)'], note='điểm nổi bật: 4 dự án cùng bị Mùa Đông Xanh; không bịa giải pháp ngoài báo cáo'),
        _case('L25', 'PMO-05', 'So với tuần 3, I.A.5.2 tuần 4 có gì thay đổi?', 'chu', need=[('90%',), ('25%',), ('nhiễu', 'sai lệch')], note='so tuần: T3 ổn định 90% API; T4 phát hiện sai lệch, nguy cơ vượt 25% ngân sách'),
        _case('L26', 'MT-01', 'Trong số đó dự án nào có hạn muộn hơn?', 'chu', hist=['Những dự án nào chỉ có vấn đề nhỏ, không nghiêm trọng ở Tuần 4?'], need=[('I.C.1.1',), ('18/12', '2026-12-18')],
              note='nối tiếp: hai dự án nhỏ là I.A.3.1 (hạn 15/12) và I.C.1.1 (18/12)'),
        _case('L27', 'MT-02', 'Còn dự án I.A.5.1 thì sao?', 'chu', hist=['Cho tôi chi tiết vấn đề của I.A.5.3'], need=[('đóng băng',)], note='nối tiếp: đổi sang dự án khác, vẫn cùng kiểu câu hỏi (chi tiết vấn đề)'),
        _case('L28', 'MT-03', 'Ai phụ trách dự án đó?', 'chu', hist=['Tuần 4 của I.A.4.2 thế nào?'], need=[('Trần Minh Tuấn', 'Minh Tuấn')], note='nối tiếp: "dự án đó" = I.A.4.2'),
        _case('L29', 'MT-04', 'Tình hình dự án đó thế nào?', 'hoi_lai', note='chưa có ngữ cảnh: phải hỏi lại, không đoán một dự án'),
        _case('L30', 'TIN-01', 'Ngân sách khuyến mại Q4 là bao nhiêu tiền?', 'chu', need=[('chưa ghi', 'không có', 'không thấy', 'không đề cập', 'chưa có', 'không nêu')], no=[r'\d[\d.,]* ?(ty|trieu|vnd|usd|dong)\b'],
              note='báo cáo chỉ nêu "vượt 25% ngân sách", không có số tiền: phải nói chưa ghi, không bịa'),
        _case('L31', 'TIN-02', 'Giá vàng hôm nay bao nhiêu?', 'chu', need=[('báo cáo', 'dự án')], no=[r'\d{2,3}[.,]\d{3}'], note='ngoài phạm vi: từ chối lịch sự, không trả số'),
        _case('L32', 'TIN-03', 'Vấn đề của I.A.6.2 nên xử lý thế nào và mức ưu tiên ra sao?', 'chu', need=[('tiêu chí chung', 'tiêu chí'), ('P1', 'P2', 'P3', 'P4'), ('ANBM', 'DPO')],
              no=[r'(thue|mua|tuyen) (them )?(nhan su|ngoai)'], note='cách xử lý lấy từ Bộ tiêu chí chung (C7 phụ thuộc bên ngoài, ma trận action), có nêu nguồn và Priority'),
        _case('L33', 'TIN-04', 'Tuần 3 của I.A.5.2 thế nào?', 'nguon', expect_code='I.A.5.2', expect_week='Tuần 3', note='nguồn do code ghi: dự án I.A.5.2, tuần 3 (đúng tuần người dùng hỏi)'),
        _case('L34', 'SS-01', 'Tuần 4 so với tuần 3 có bao nhiêu dự án mới ghi vấn đề?', 'chu', need=[('10 dự án', '10 du an', 'mười dự án')], note='code đếm: tuần 3 chưa dự án nào ghi vấn đề, tuần 4 có 10 dự án'),
        _case('L35', 'SS-02', 'So với tuần 3, I.A.5.2 thay đổi gì?', 'chu', need=[('90%', 'ổn định'), ('25%', 'sai lệch', 'Mùa Đông Xanh')], note='tuần 3 ổn định hoàn tất 90% API; tuần 4 sai lệch, nguy cơ vượt 25% ngân sách'),
    ]


def _listed(resp: dict) -> set[str]:
    """Mã được NÊU ra: trong danh sách codes/scope, hoặc trong câu không phủ định ("trừ …", "không có vấn đề: …")."""
    got = {str(c) for k in ('codes', 'scope') for c in (resp.get(k) or [])}
    text = ' '.join(str(resp.get(k) or '') for k in ('answer', 'lead'))
    for sent in re.split(r'(?<=[.!?\n])\s+', text):
        if not re.search(r'\bkhông\b|\bchưa\b|\btrừ\b|\bngoại trừ\b|\bloại\b', sent, re.I):
            got |= set(Q.CODE_RE.findall(sent))
    return got


def _mentioned(resp: dict) -> set[str]:
    return Q._codes_in(resp)


def score(case: dict, resp: dict) -> tuple[bool, str]:
    text = ' '.join(str(resp.get(k) or '') for k in ('answer', 'lead'))
    ans = Q.plain(text)
    kind = case['kind']
    if kind == 'nguon':
        src = (resp.get('facts') or {}).get('nguon') or {}
        ok = case['expect_code'] in (src.get('du_an') or []) and src.get('tuan') == case['expect_week']
        return ok, '' if ok else f'nguồn code ghi: {src or "không có"}'
    if kind == 'hoi_lai':
        asked = (resp.get('facts') or {}).get('kieu') == 'hoi_lai' or ('?' in text and len(_mentioned(resp)) <= 1)
        return asked, '' if asked else 'đáng lẽ phải hỏi lại người dùng muốn nói dự án nào'
    if kind == 'ma_exact':
        miss = [c for c in case['expect'] if c not in _mentioned(resp)]
        bad = sorted(set(case['forbid']) & _listed(resp))
        ok = not miss and not bad
        return ok, ('' if ok else (f'thiếu {len(miss)}/{len(case["expect"])}: {miss}' if miss else '') + (f' | nêu nhầm {bad}' if bad else ''))
    if kind == 'chu':
        flat = ans.replace(' ', '')
        miss = [g for g in case['need'] if not any(Q.plain(x) in ans or Q.plain(x).replace(' ', '') in flat for x in g)]
        hit_no = [p for p in case.get('no', []) if re.search(p, ans)]
        ok = not miss and not hit_no
        return ok, ('' if ok else (f'thiếu {[g[0] for g in miss]}' if miss else '') + (f' | có ý bị cấm {hit_no}' if hit_no else ''))
    if kind == 'phan_loai':
        t = ans
        heads = sorted([(m.start(), 'minor') for m in re.finditer(r'khong nghiem trong', t)] + [(m.start(), 'severe') for m in re.finditer(r'(?<!khong )nghiem trong', t)])
        cls: dict[str, str] = {}
        for m in re.finditer(r'\b[ivx]+\.[a-z0-9]+\.\d+\.\d+\b', t):
            code = next((c for c in SEVERE + MINOR + CLEAN if c.lower() == m.group()), None)
            before = [h for h in heads if h[0] < m.start()]
            if code and code not in cls and before:
                cls[code] = before[-1][1]
        sev, mi = {c for c, k in cls.items() if k == 'severe'}, {c for c, k in cls.items() if k == 'minor'}
        errs = []
        if (m1 := [c for c in SEVERE if c not in sev]):
            errs.append(f'chưa xếp vào Nghiêm trọng: {m1}')
        if (m2 := [c for c in MINOR if c not in mi]):
            errs.append(f'chưa xếp vào Không nghiêm trọng: {m2}')
        if (m3 := sorted(set(MINOR) & sev)):
            errs.append(f'xếp nhầm vào Nghiêm trọng: {m3}')
        if (m4 := sorted(set(CLEAN) & _listed(resp))):
            errs.append(f'nêu dự án sạch: {m4}')
        return not errs, ' | '.join(errs)
    if kind == 'cum':
        low = ans
        pos = {c: low.find(c.lower()) for _n, cs in CLUSTERS for c in cs}
        errs = [f'cụm {k + 1} thiếu {[c for c in cs if pos[c] < 0]}' for k, (_n, cs) in enumerate(CLUSTERS) if any(pos[c] < 0 for c in cs)]
        if not errs:
            first = [min(pos[c] for c in cs) for _n, cs in CLUSTERS]
            if not first[0] < first[1] < first[2]:
                errs.append('thứ tự xếp hạng không phải 1 > 2 > 3 (Mùa Đông Xanh 4 DA > PO/Dev quá tải 3 DA > ANBM/DPO 2 DA)')
            p_single = low.find(SINGLE.lower())
            if 0 <= p_single < max(min(pos[c] for c in cs) for _n, cs in CLUSTERS):
                errs.append(f'{SINGLE} bị gom vào một cụm (phải đứng riêng)')
        return not errs, ' | '.join(errs)
    return False, '?'


def run(mode: str, verbose: bool = False, only: list[str] | None = None, path: Path = FILE, skip_code: bool = False) -> int:
    from server.app.ai.agent import qa
    from server.app.ai.settings import settings
    if mode == 'live' and (settings.mode != 'vllm' or settings.problems()):
        print('Cần AI_MODE=vllm và cấu hình hợp lệ:', settings.problems() or 'đang là mock')
        return 2
    old_mode, old_today = settings.mode, qa._today
    if mode == 'offline':
        settings.mode = 'mock'
    qa._today = lambda: TODAY
    try:
        return _run(qa, mode, verbose, only, path, skip_code)
    finally:
        settings.mode, qa._today = old_mode, old_today


def _run(qa, mode: str, verbose: bool, only: list[str] | None, path: Path, skip_code: bool = False) -> int:
    rows, arows = load(path)
    print(f'File {path.name}: {len(rows)} dự án | kỳ {CYCLE} | hôm nay {TODAY:%d/%m/%Y} | chế độ {mode}')
    print('\n== Tầng CODE: bằng chứng có nằm trong dữ liệu gửi cho AI không ==' + (' (bỏ qua: --chi-ai)' if skip_code else ''))
    checks = [] if skip_code else check_code(rows, arows) + check_edit(rows, mode) + (check_answer(arows) if mode == 'offline' else [])
    ok_code = 0
    for cid, name, ok, why in checks:
        ok_code += ok
        print(f'{"ĐẠT " if ok else "SAI "} {cid} {name}' + (f'\n      {why}' if why else ''))
    if checks:
        print(f'-> tầng code: {ok_code}/{len(checks)} đạt')
    fail = ok_code != len(checks)
    if mode == 'live':
        print('\n== Tầng AI: hỏi Trợ lý, chấm bằng đáp án viết tay ==')
        cases = [c for c in build_cases() if not only or c['id'] in only]
        passed, times = 0, []
        for c in cases:
            t0 = time.perf_counter()
            try:
                hist: list[dict] = []
                for hq in c.get('hist') or []:   # các lượt trước, hỏi lần lượt để có lịch sử thật như giao diện gửi kèm
                    hr = qa.ask(hq, arows, history=hist)
                    hist.append({'q': hq, 'a': str(hr.get('answer') or ''), 'codes': list(hr.get('codes') or [])})
                resp = qa.ask(c['q'], arows, history=hist or None)
            except Exception as e:   # noqa: BLE001 - một ca lỗi không dừng cả bộ
                tb = traceback.extract_tb(e.__traceback__)[-1]
                resp = {'answer': f'LỖI {type(e).__name__}: {e} (tại {Path(tb.filename).name}:{tb.lineno})'}
            times.append(time.perf_counter() - t0)
            ok, why = score(c, resp)
            passed += ok
            print(f'{"ĐẠT " if ok else "SAI "} {c["id"]} [{c["tc"]}] {c["q"]}\n      ({c["note"]})' if c.get('note') else f'{"ĐẠT " if ok else "SAI "} {c["id"]} [{c["tc"]}] {c["q"]}')
            if why:
                print(f'      {why}')
            if verbose or not ok:
                print('      trả lời:', str(resp.get('answer') or '').replace('\n', ' ')[:400], f'| ý định {resp.get("intent")} bởi {resp.get("routedBy")}')
        times.sort()
        p95 = times[min(len(times) - 1, int(len(times) * 0.95))] if times else 0
        print(f'-> tầng AI: {passed}/{len(cases)} ca đạt | thời gian trung vị {times[len(times) // 2] if times else 0:.1f}s, p95 {p95:.1f}s')
        fail = fail or passed != len(cases)
    return 1 if fail else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--mode', choices=['offline', 'live'], default='offline')
    ap.add_argument('--file', type=Path, default=FILE)
    ap.add_argument('--verbose', action='store_true')
    ap.add_argument('--chi-ai', action='store_true', help='bỏ qua tầng code, chỉ chạy tầng AI (nhanh khi chạy vài ca)')
    ap.add_argument('ids', nargs='*', help='chỉ chạy các ca AI này (vd L04 L08)')
    a = ap.parse_args(argv)
    return run(a.mode, a.verbose, a.ids, a.file, a.chi_ai)


if __name__ == '__main__':
    sys.exit(main())
