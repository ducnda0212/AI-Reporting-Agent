"""Công cụ phan_tich_pmo: số liệu điều hành do CODE tính (không để V-LLM tự đếm), để Trợ lý nêu điểm cần chú ý.

Chỉ dùng cột có sẵn trong bảng: tiến độ, trạng thái, hạn, người phụ trách. Việc "có vấn đề" hay không do ra_soat_van_de đọc chữ; ở đây chỉ gom
những điều tính được chắc chắn: phân bố tiến độ, dự án sắp / quá hạn, ngày hạn dồn, người gánh nhiều dự án chậm hoặc có nguy cơ chậm.
Tên người trả về đã che (nơi gọi gỡ che khi trả lời).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date

from . import qa

LATE, RISK, OK = 'chậm tiến độ', 'có nguy cơ chậm', 'đúng tiến độ'
SOON_DAYS = 14


def _active(r: dict) -> bool:
    return qa._norm(r.get('status') or '') not in qa.FINISHED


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
        who = m.mask(str(r.get('pic') or '').strip())
        if who and _active(r):
            p = people[who]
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
