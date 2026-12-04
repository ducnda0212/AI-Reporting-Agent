"""Công cụ phan_tich_pmo: số liệu điều hành do CODE tính (không để V-LLM tự đếm), để Trợ lý nêu điểm cần chú ý.

Chỉ dùng cột có sẵn trong bảng: tiến độ, trạng thái, hạn, người phụ trách. Việc "có vấn đề" hay không do ra_soat_van_de đọc chữ; ở đây chỉ gom
những điều tính được chắc chắn: phân bố tiến độ, dự án sắp / quá hạn, ngày hạn dồn, người gánh nhiều dự án chậm hoặc có nguy cơ chậm.
Tên người trả về đã che (nơi gọi gỡ che khi trả lời).
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date

from . import qa

LATE, RISK, OK = 'chậm tiến độ', 'có nguy cơ chậm', 'đúng tiến độ'
SOON_DAYS = 14


def _active(r: dict) -> bool:
    return not qa.is_finished(r)


def _tier(r: dict) -> str:
    p = qa._norm(r.get('progress') or '')
    return LATE if p.startswith('cham') else RISK if 'nguy co' in p else OK if p.startswith('dung') else 'chưa rõ'


def overview(rows: list[dict], m, today: date) -> dict:
    by_tier: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        by_tier[_tier(r) if _active(r) else 'đã xong / huỷ'].append(r['code'])
    soon, over, by_day = [], [], defaultdict(list)
    for r in rows:
        d = qa._date(r.get('end') or '') if _active(r) else None
        if not d:
            continue
        n = (d - today).days
        item = {'ma': r['code'], 'ten': r['name'], 'han': d.strftime('%d/%m/%Y'), 'con_ngay': n}
        (over if n < 0 else soon if n <= SOON_DAYS else []).append(item)
        by_day[d].append(r['code'])
    people: dict[str, dict] = defaultdict(lambda: {'ma': [], 'cham_hoac_nguy_co': 0})
    for r in rows:
        if not _active(r):
            continue
        for name in qa._people(r.get('pic')):   # ô Phụ trách có thể ghi nhiều người (PO, Tech lead): tính tải cho từng người
            p = people[m.mask(name)]
            p['ma'].append(r['code'])
            p['cham_hoac_nguy_co'] += _tier(r) in (LATE, RISK)
    crowd = sorted(({'nguoi': w, 'so_du_an': len(p['ma']), 'so_du_an_cham_hoac_nguy_co': p['cham_hoac_nguy_co'], 'ma': p['ma']} for w, p in people.items() if len(p['ma']) >= 2),
                   key=lambda x: (-x['so_du_an_cham_hoac_nguy_co'], -x['so_du_an'], x['nguoi']))
    return {
        'hom_nay': today.strftime('%d/%m/%Y'), 'tong_du_an': len(rows),
        'theo_tien_do': {k: {'so': len(v), 'ma': v} for k, v in by_tier.items()},
        'qua_han': sorted(over, key=lambda x: x['con_ngay']),
        f'den_han_trong_{SOON_DAYS}_ngay': sorted(soon, key=lambda x: x['con_ngay']),
        'ngay_han_don': [{'ngay': d.strftime('%d/%m/%Y'), 'ma': v} for d, v in sorted(by_day.items()) if len(v) >= 2],
        'nguoi_phu_trach_nhieu_du_an': crowd,
        'ghi_chu': 'Chỉ là số liệu từ các cột tiến độ / trạng thái / hạn / phụ trách. Dự án nào "có vấn đề" thì phải gọi ra_soat_van_de.',
    }


def xu_ly_theo_tieu_chi(rows: list[dict], m, today: date, ma: list[str], assess=None) -> dict:
    """Mỗi dự án: loại vấn đề (C1–C10), Priority và hành động chuẩn THEO BỘ TIÊU CHÍ CHUNG của công ty (risk.assess: AI phân loại + trích số,
    code tính điểm và tra ma trận). Không lấy cách xử lý từ nguồn ngoài; chưa chắc thì trả confidence thấp để Trợ lý nói rõ."""
    from .. import risk
    from . import insight
    assess = assess or risk.assess
    by = {r['code']: r for r in rows}
    out, errs = [], []
    jobs = []   # (code, evidence, ctx) của các dự án cần chấm
    for code in dict.fromkeys(ma or []):
        r = by.get(code)
        if not r:
            errs.append(f'không có dự án {code}')
            continue
        d = qa._date(r.get('end') or '') if _active(r) else None
        evidence = insight._evidence(r, m)
        if not evidence:
            out.append({'ma': code, 'ket_luan': 'báo cáo tuần này không ghi vấn đề hay rủi ro, không có gì để đánh giá'})
            continue
        ctx = {'code': code, 'today': today.strftime('%d/%m/%Y'), 'dueDate': d.strftime('%d/%m/%Y') if d else '', 'daysToDue': (d - today).days if d else None}
        jobs.append((code, evidence, ctx))

    def one(job):
        try:
            return job[0], assess(job[1], job[2]), None
        except Exception as e:   # noqa: BLE001 - một dự án lỗi không làm hỏng cả câu trả lời
            return job[0], None, f'{job[0]}: {type(e).__name__}'

    if len(jobs) > 1:   # mỗi lần chấm là một lượt gọi V-LLM: chạy song song thay vì lần lượt (tối đa 5 dự án)
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=min(len(jobs), 5)) as ex:
            done = list(ex.map(one, jobs))
    else:
        done = [one(j) for j in jobs]
    for code, res, err in done:
        if err:
            errs.append(err)
            continue
        c, sc = res['case'], res['score']
        out.append({'ma': code, 'loai_van_de': f"{c['category']} {risk.CATEGORIES.get(c['category'], '')}".strip(), 'loai_rid': c['kind'],
                    'impact': sc['impact'], 'urgency': sc['urgency'], 'priority': sc['priority'], 'canh_bao': sc['color'],
                    'hanh_dong_chuan': res['standardAction'], 'hanh_dong_cu_the': [a['text'] for a in c['actions']][:3],
                    'dieu_kien_dong': c['closeWhen'], 'do_chac_chan': c['confidence'], 'chua_chac': c['uncertainty'] or None,
                    'thieu_thong_tin': c['missingInfo'] or None, 'nguon': 'Bộ tiêu chí chung ' + res.get('criteria', '')})
    return {'du_an': out, 'loi': errs or None,
            'ghi_chu': 'Hành động chuẩn lấy từ Ma trận action của Bộ tiêu chí chung. Nếu do_chac_chan = low hoặc có thieu_thong_tin thì nói rõ chỗ chưa chắc.'}


# ---------- so sánh các tuần ----------
_WEEK_NO = re.compile(r'(?i)tu[aầ]n\s*0*(\d{1,2})')
_PREV_LINE = re.compile(r'(?m)^\s*Tuần\s*(\d{1,2})\s*[–-]\s*(.*)$')
_PREV_FIELD = re.compile(r'(?:^|;\s*)(đã làm|kế hoạch|vấn đề):\s*')
_FIELD_KEY = {'đã làm': 'da_lam', 'kế hoạch': 'ke_hoach', 'vấn đề': 'van_de'}
CLIP = 220


def week_number(week: str) -> int | None:
    """Số tuần đang xem đọc từ nhãn "Tuần 04/11 · 23–30/11" -> 4 (số đứng ngay sau chữ Tuần là số thứ tự tuần trong kỳ)."""
    m = _WEEK_NO.search(str(week or ''))
    return int(m.group(1)) if m and 1 <= int(m.group(1)) <= 12 else None


def _by_week(r: dict, current: int | None) -> dict[int, dict[str, str]]:
    """Nội dung báo cáo từng tuần của một dự án: tuần đang xem lấy từ cột đã làm / kế hoạch / vấn đề, các tuần còn lại tách từ cột "Các tuần trước"."""
    out: dict[int, dict[str, str]] = {}
    for n, body in _PREV_LINE.findall(str(r.get('prev') or '')):
        parts = _PREV_FIELD.split(body.strip())
        rec = {v: '' for v in _FIELD_KEY.values()}
        for i in range(1, len(parts) - 1, 2):
            rec[_FIELD_KEY[parts[i]]] = parts[i + 1].strip().rstrip(';').strip()
        out[int(n)] = rec
    if current:
        out[current] = {'da_lam': str(r.get('done') or '').strip(), 'ke_hoach': str(r.get('plan') or '').strip(), 'van_de': str(r.get('issue') or '').strip()}
    return out


def _clip(s: str) -> str:
    s = re.sub(r'\s+', ' ', s or '').strip()
    return s if len(s) <= CLIP else s[:CLIP - 1] + '…'


def so_sanh_tuan(rows: list[dict], m, week: str, tuan_a: int | None = None, tuan_b: int | None = None, ma: list[str] | None = None) -> dict:
    """So sánh báo cáo các tuần trong cùng file (tối đa 4 tuần): CODE đếm, AI chỉ diễn đạt.
    Mặc định so tuần đang xem (tuan_b) với tuần liền trước (tuan_a). "Có ghi vấn đề" = ô Vấn đề, rủi ro của tuần đó không trống (mức nghiêm trọng thì
    phải gọi ra_soat_van_de). Trả xu hướng cả các tuần, danh sách dự án mới có vấn đề / hết vấn đề / vẫn còn / chưa báo cáo, và nội dung hai tuần của các dự án được hỏi."""
    cur = week_number(week)
    per = {r['code']: _by_week(r, cur) for r in rows}
    weeks = sorted({n for v in per.values() for n in v})
    if not weeks:
        return {'loi': 'bảng không có nội dung các tuần để so sánh'}
    b = tuan_b or cur or weeks[-1]
    a = tuan_a or max([n for n in weeks if n < b], default=0)
    if b not in weeks or a not in weeks or a == b:
        return {'loi': f'không có đủ dữ liệu để so tuần {a or "?"} với tuần {b}', 'cac_tuan_co_du_lieu': weeks}

    def has(code: str, n: int, key: str) -> bool:
        return bool((per[code].get(n) or {}).get(key))

    def reported(code: str, n: int) -> bool:
        return any((per[code].get(n) or {}).values())
    def prev_of(n: int) -> int | None:
        return max([w for w in weeks if w < n], default=None)

    def appeared(c: str, n: int) -> bool:   # dự án "mọc lên" ở tuần n: có báo cáo tuần n mà tuần liền trước (có dữ liệu) chưa có
        p = prev_of(n)
        return p is not None and reported(c, n) and not reported(c, p)
    trend = [{'tuan': n, 'so_du_an_co_bao_cao': sum(reported(c, n) for c in per), 'so_du_an_co_ghi_van_de': sum(has(c, n, 'van_de') for c in per),
              'so_du_an_moi_xuat_hien': sum(appeared(c, n) for c in per)} for n in weeks]
    new = [c for c in per if has(c, b, 'van_de') and not has(c, a, 'van_de')]
    gone = [c for c in per if has(c, a, 'van_de') and not has(c, b, 'van_de')]
    both = [c for c in per if has(c, a, 'van_de') and has(c, b, 'van_de')]
    silent = [c for c in per if reported(c, a) and not reported(c, b)]
    fresh = [c for c in per if reported(c, b) and not reported(c, a)]   # dự án mới xuất hiện ở tuần b so với tuần a
    res = {'tuan_a': a, 'tuan_b': b, 'xu_huong_cac_tuan': trend,
           'moi_phat_sinh_van_de': new, 'het_ghi_van_de': gone, 'van_con_ghi_van_de': both, 'tuan_b_chua_bao_cao_du_an_da_co_o_tuan_a': silent, 'du_an_moi_xuat_hien': fresh,
           'ghi_chu': 'Có ghi vấn đề = ô Vấn đề, rủi ro của tuần đó không trống, chưa phải mức nghiêm trọng; muốn biết mức độ thì gọi ra_soat_van_de. Tuần nào không có số liệu thì nói rõ là không có.'}
    codes = [c for c in dict.fromkeys(ma or []) if c in per]
    if codes:
        res['chi_tiet'] = [{'ma': c, f'tuan_{a}': {k: _clip(m.mask(v)) for k, v in (per[c].get(a) or {}).items() if v},
                            f'tuan_{b}': {k: _clip(m.mask(v)) for k, v in (per[c].get(b) or {}).items() if v}} for c in codes]
    return res
