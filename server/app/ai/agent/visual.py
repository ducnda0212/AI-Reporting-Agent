"""Dựng "khối insight" cho panel bên phải của Trợ lý AI.

Chat mode chỉ trả về chữ; số liệu nằm trong kết quả các công cụ. Module này đọc đúng các kết quả đó (do code tính, không do V-LLM
nghĩ ra) và dựng ra các khối dữ liệu có cấu trúc. V-LLM chỉ được chọn KIỂU HIỂN THỊ (tham số hien_thi) khi người dùng nói rõ muốn xem
dạng nào; còn lại code chọn dạng hợp với dữ liệu. Người dùng đổi dạng sau đó ngay trên giao diện (mỗi khối mang sẵn các dạng nó vẽ được).

Khối: {'loai', 'tieu_de', 'ly_do', 'mac_dinh', 'views', ...dữ liệu theo loại}
  phan_bo   muc[{nhan, so, tone}], tong              views tron | cot | bang
  xep_hang  muc[{nhan, so, tone}], tong              views cot | bang
  han       muc[{ma, ten, han, con_ngay, tien_do}]    views dong_thoi_gian | bang
  danh_sach cot[{k, nhan}], hang[{ma, ten, o}]        views the | bang
  van_de    muc[{ma, ten, muc_do, nguyen_nhan, tom_tat, tien_do}], nhom[], dem{}   views the | bang
  uu_tien   muc[{ma, priority, loai, canh_bao, hanh_dong, do_chac_chan}]           views the | bang
  xu_huong  tuan[{tuan, co_bao_cao, co_van_de, moi?}], thay_doi{moi,het,con,chua_bao_cao,xuat_hien}                       views cot | bang
  ma_tran   hang[str], cot[str], o[[int]] (khối lượng theo người: cột xếp chồng)   views cot | bang
  dien_bien ma, tuan[{tuan, da_lam, ke_hoach, van_de}]  views the
  the_so    the[{nhan, gia_tri, phu}]                  views the
"""
from __future__ import annotations

import json
import re
from typing import Callable

from .. import risk
from . import qa

MAX_BLOCKS = 4
MAX_BYTES = 24000
MAX_ROWS = 40
MIN_LIST = 3   # danh sách ngắn hơn thì chữ trong câu trả lời đã đủ, không mở panel (trừ khi người dùng đòi một dạng cụ thể)

DEFAULT_VIEW = {'phan_bo': 'tron', 'xep_hang': 'cot', 'han': 'dong_thoi_gian', 'danh_sach': 'the', 'van_de': 'the',
                'uu_tien': 'the', 'xu_huong': 'cot', 'ma_tran': 'cot', 'the_so': 'the', 'dien_bien': 'the'}
VIEWS = {'phan_bo': ['tron', 'cot', 'bang'], 'xep_hang': ['cot', 'bang'], 'han': ['dong_thoi_gian'], 'danh_sach': ['the', 'bang'],
         'van_de': ['the', 'bang'], 'uu_tien': ['the'], 'xu_huong': ['cot', 'bang'], 'ma_tran': ['cot', 'bang'], 'the_so': ['the'], 'dien_bien': ['the']}
ASK_TO_VIEW = {'the': 'the', 'tron': 'tron', 'cot': 'cot', 'nhom': 'cot', 'han': 'dong_thoi_gian', 'ma_tran': 'ma_tran', 'bang': 'bang'}
STATUS_COLS = {'tien_do', 'trang_thai', 'rui_ro', 'uu_tien', 'tien_do_jira'}


def tone(label: str) -> str:
    """Màu theo nghĩa của nhãn: ok (xanh), warn (cam), bad (đỏ), mute (xám), '' (không rõ)."""
    t = qa._norm(str(label or ''))
    if t.startswith('cham') or t in ('cao', 'high', 'nghiem trong', 'critical', 'p1'):
        return 'bad'
    if 'nguy co' in t or t in ('trung binh', 'medium', 'p2'):
        return 'warn'
    if t.startswith('dung') or t in ('thap', 'low', 'p4'):
        return 'ok'
    if t.startswith(('da xong', 'xong', 'huy', 'done', 'hoan thanh', 'chua co', 'chua ro')):
        return 'mute'
    return ''


def _block(loai: str, tieu_de: str, ly_do: str, want: str | None = None, **data) -> dict:
    views = VIEWS[loai]
    pick = ASK_TO_VIEW.get(want or '')
    return {'loai': loai, 'tieu_de': tieu_de, 'ly_do': ly_do, 'mac_dinh': pick if pick in views else DEFAULT_VIEW[loai], 'views': views, **data}


def _top(counts: dict, n: int = 12) -> list[dict]:
    items = [(str(k), int(v)) for k, v in counts.items()]
    head, tail = items[:n], items[n:]
    out = [{'nhan': k, 'so': v, 'tone': tone(k)} for k, v in head]
    if tail:
        out.append({'nhan': f'Khác ({len(tail)} nhóm)', 'so': sum(v for _, v in tail), 'tone': 'mute'})
    return out


def _from_query(args: dict, res: dict, want: str | None) -> list[dict]:
    if not res or res.get('loi') or not res.get('so_luong'):
        return []
    gb = args.get('nhom_theo') or ''
    label = str(res.get('nhom_theo') or '')
    if res.get('dem') and len(res['dem']) >= 2:
        muc = _top(res['dem'])
        total = sum(x['so'] for x in muc)
        if gb in STATUS_COLS:
            return [_block('phan_bo', f'Số dự án theo {label.lower()}', f'So tỷ lệ các nhóm trên tổng {total} dự án.', want, muc=muc, tong=total)]
        return [_block('xep_hang', f'Số dự án theo {label.lower()}', 'So số lượng giữa các nhóm, xếp từ nhiều đến ít.', want, muc=muc, tong=total)]
    du_an = res.get('du_an') or []
    if len(du_an) >= MIN_LIST or (du_an and want):
        cols = [c for c in dict.fromkeys(args.get('cot_xem') or []) if c in qa_cols() and c not in ('ma', 'ten')][:6] or ['tien_do', 'han']
        cols = [c for c in cols if any(c in x for x in du_an)]
        nhan = qa_cols()
        hang = [{'ma': str(x.get('ma') or ''), 'ten': str(x.get('ten') or ''), 'o': {c: _cell(x.get(c)) for c in cols}} for x in du_an[:MAX_ROWS]]
        b = _block('danh_sach', f'{res["so_luong"]} dự án khớp điều kiện', 'Gom thành thẻ dự án để đọc nhanh, đổi sang bảng để so các cột.', want,
                   cot=[{'k': c, 'nhan': nhan[c]} for c in cols], hang=hang, tong=res['so_luong'])
        if len(hang) > 12 and not ASK_TO_VIEW.get(want or ''):
            b['mac_dinh'] = 'bang'
        return [b]
    if want:
        return [_block('the_so', 'Con số chính', 'Đưa con số chính lên đầu để đọc ngay.', want,
                       the=[{'nhan': 'Số dự án khớp', 'gia_tri': res['so_luong'], 'phu': f'trên {res.get("tong", "?")} dự án · {res.get("ty_le_phan_tram", 0)}%'}])]
    return []


def qa_cols() -> dict:
    from . import chat   # nhãn cột lấy từ chat.COLS để không lệch (import muộn: chat nhập module này)
    return {k: v[1] for k, v in chat.COLS.items()}


def _cell(v) -> str | int | float | None:
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else (None if v in (None, '') else str(v))


def _focus(question: str) -> set[str] | None:
    """Câu hỏi nhắm vào mảng nào của phan_tich_pmo: han / nguoi / tien_do; None = tình hình chung (hiện cả ba)."""
    q = qa._norm(question)
    want: set[str] = set()
    if re.search(r'\bhan\b|den han|qua han|sap het han|deadline', q):
        want.add('han')
    if re.search(r'qua tai|phu trach|ganh|nhieu du an|nguoi nao|ai dang|ai co', q):
        want.add('nguoi')
    if re.search(r'tien do|dung tien do|cham|nguy co|phan bo|co cau', q):
        want.add('tien_do')
    return want or None


def _from_overview(res: dict, question: str, want: str | None) -> list[dict]:
    if not res or res.get('loi'):
        return []
    focus = _focus(question)
    ask = ASK_TO_VIEW.get(want or '')
    if ask == 'dong_thoi_gian':
        focus = {'han'}
    elif ask in ('tron', 'cot'):
        focus = {'tien_do'}
    elif ask == 'ma_tran':
        focus = {'nguoi'}
    out: list[dict] = []
    tier = res.get('theo_tien_do') or {}
    if tier and (focus is None or 'tien_do' in focus):
        muc = [{'nhan': k.capitalize() if k[:1].islower() else k, 'so': v['so'], 'tone': tone(k), 'ma': v['ma'][:30]} for k, v in tier.items() if v.get('so')]
        if len(muc) >= 2:
            out.append(_block('phan_bo', 'Tiến độ các dự án', f'So tỷ lệ các nhóm trên tổng {res.get("tong_du_an") or sum(x["so"] for x in muc)} dự án.', want, muc=muc, tong=res.get('tong_du_an') or sum(x['so'] for x in muc)))
    items = [*(res.get('qua_han') or []), *next((v for k, v in res.items() if k.startswith('den_han_trong_')), [])]
    if items and (focus is None or 'han' in focus):
        out.append(_block('han', 'Hạn sắp tới và quá hạn', 'Hạn chót cần đặt trên trục thời gian để thấy khoảng cách tới hôm nay.', want,
                          muc=[{'ma': x['ma'], 'ten': x.get('ten') or '', 'han': x['han'], 'con_ngay': x['con_ngay']} for x in items[:MAX_ROWS]],
                          hom_nay=res.get('hom_nay') or '', ngay_don=res.get('ngay_han_don') or []))
    crowd = res.get('nguoi_phu_trach_nhieu_du_an') or []
    if len(crowd) >= 2 and (focus is None or 'nguoi' in focus):
        crowd = crowd[:10]
        out.append(_block('ma_tran', 'Khối lượng theo người phụ trách', 'So khối lượng giữa nhiều người, tách phần có rủi ro.', want,
                          hang=[x['nguoi'] for x in crowd], cot=['Chậm / nguy cơ', 'Còn lại'],
                          o=[[x['so_du_an_cham_hoac_nguy_co'], x['so_du_an'] - x['so_du_an_cham_hoac_nguy_co']] for x in crowd],
                          ma=[x['ma'] for x in crowd]))
    return out


def _from_review(res: dict, want: str | None) -> list[dict]:
    if not res or res.get('loi') or not res.get('co_van_de'):
        return []
    muc = [{k: str(x.get(k) or '') for k in ('ma', 'ten', 'muc_do', 'nguyen_nhan', 'tom_tat', 'tien_do')} for x in res['co_van_de'][:MAX_ROWS]]
    nhom = [{'ten': g['ten'], 'ma': g['ma'], 'so_du_an': g['so_du_an'], 'so_nghiem_trong': g['so_nghiem_trong']} for g in (res.get('nhom') or [])[:8]]
    dem = {'tong_xet': res.get('so_du_an_xet'), 'co_van_de': res.get('so_co_van_de'), 'nghiem_trong': res.get('so_nghiem_trong'), 'nho': res.get('so_nho')}
    return [_block('van_de', 'Dự án có vấn đề trong tuần', 'Xếp theo mức độ, mỗi dự án kèm nguyên nhân gốc.', want, muc=muc, nhom=nhom, dem=dem)]


def _grid() -> list[list[str]]:
    """Lưới 4x4 mức ưu tiên: hàng = tác động 4 → 1, cột = độ cấp bách 1 → 4, theo ngưỡng của bộ tiêu chí."""
    p = risk.C['priority']
    return [['P1' if i * u >= p[0] else 'P2' if i * u >= p[1] else 'P3' if i * u >= p[2] else 'P4' for u in range(1, 5)] for i in range(4, 0, -1)]


def _from_criteria(res: dict, want: str | None) -> list[dict]:
    items = (res or {}).get('du_an') or []
    if not items:
        return []
    muc = [{'ma': str(x['ma']), 'priority': str(x.get('priority') or ''), 'loai': str(x.get('loai_van_de') or ''), 'canh_bao': str(x.get('canh_bao') or ''),
            'hanh_dong': str(x.get('hanh_dong_chuan') or ''), 'do_chac_chan': str(x.get('do_chac_chan') or ''),
            'impact': x['impact'] if isinstance(x.get('impact'), int) else None, 'urgency': x['urgency'] if isinstance(x.get('urgency'), int) else None} for x in items]
    return [_block('uu_tien', 'Mức ưu tiên và hành động chuẩn', 'Đặt dự án vào ô tác động × độ cấp bách của bộ tiêu chí, kèm thẻ chi tiết.', want, muc=muc, luoi=_grid())]


def _from_weeks(res: dict, want: str | None) -> list[dict]:
    trend = (res or {}).get('xu_huong_cac_tuan') or []
    if not trend:
        return []
    out = _weeks_block(res, want)
    out += _journey(res, want)
    return out


def _journey(res: dict, want: str | None) -> list[dict]:
    a, b = res.get('tuan_a'), res.get('tuan_b')
    out = []
    for x in (res.get('chi_tiet') or [])[:2]:
        tuan = [{'tuan': n, **{k: str(v.get(k) or '') for k in ('da_lam', 'ke_hoach', 'van_de')}} for n in (a, b) if isinstance(n, int) and isinstance(v := x.get(f'tuan_{n}'), dict)]
        if tuan and any(t['da_lam'] or t['ke_hoach'] or t['van_de'] for t in tuan):
            out.append(_block('dien_bien', 'Diễn biến một dự án', 'Đọc diễn biến nhiều tuần của một dự án theo thứ tự thời gian.', want, ma=str(x.get('ma') or ''), tuan=tuan))
    return out


def from_comment(res: dict) -> list[dict]:
    """Khối cho nhận xét PMO (soan_nhan_xet): thẻ số, phân bố tiến độ, dự án cần chú ý (kèm lý do), phân bố mức rủi ro khi có từ 2 mức."""
    if not res or res.get('kieu') != 'nhan_xet' or not res.get('tong'):
        return []
    out = [_block('the_so', 'Con số chính của tuần', 'Đưa các con số của nhận xét lên đầu để đọc ngay.', None, the=[
        {'nhan': 'Đúng tiến độ', 'gia_tri': f"{res.get('ty_le_dung_tien_do', 0)}%", 'phu': f"trên {res['tong']} dự án"},
        {'nhan': 'Chậm tiến độ', 'gia_tri': res.get('so_cham', 0), 'phu': f"{res.get('so_nguy_co_cham', 0)} dự án có nguy cơ chậm"},
        {'nhan': 'Quá hạn', 'gia_tri': res.get('so_qua_han', 0), 'phu': f"{res.get('so_sap_han', 0)} dự án đến hạn trong {res.get('so_ngay_sap_han', 14)} ngày"},
    ])]
    tier = res.get('theo_tien_do') or {}
    if len(tier) >= 2:
        muc = _top(tier)
        out.append(_block('phan_bo', 'Tiến độ các dự án', f"So tỷ lệ các nhóm trên tổng {res['tong']} dự án.", None, muc=muc, tong=sum(x['so'] for x in muc)))
    items = res.get('du_an_chu_y') or []
    if items:
        hang = [{'ma': str(x.get('code') or ''), 'ten': str(x.get('name') or ''),
                 'o': {'tien_do': _cell(x.get('tien_do')), 'han': _cell(x.get('han')), 'ly_do': ', '.join(x.get('ly_do') or []) or None}} for x in items[:MAX_ROWS]]
        more = res.get('con_lai_chu_y') or 0
        out.append(_block('danh_sach', f'{len(items) + more} dự án cần chú ý', 'Dự án chậm, quá hạn hoặc rủi ro cao, kèm lý do.', None,
                          cot=[{'k': 'tien_do', 'nhan': 'Tiến độ'}, {'k': 'han', 'nhan': 'Hạn'}, {'k': 'ly_do', 'nhan': 'Lý do chú ý'}], hang=hang, tong=len(items) + more))
    risk_ = res.get('theo_muc_do_rui_ro') or {}
    if len(risk_) >= 2:
        muc = _top(risk_)
        out.append(_block('phan_bo', 'Mức độ rủi ro', 'Ô chưa đánh giá không có nghĩa là không có rủi ro.', None, muc=muc, tong=sum(x['so'] for x in muc)))
    return out[:MAX_BLOCKS]


def _weeks_block(res: dict, want: str | None) -> list[dict]:
    trend = res.get('xu_huong_cac_tuan') or []
    return [_block('xu_huong', f'Các tuần: tuần {res.get("tuan_a")} so với tuần {res.get("tuan_b")}', 'So số lượng giữa các tuần liền kề.', want,
                   tuan=[{'tuan': x['tuan'], 'co_bao_cao': x['so_du_an_co_bao_cao'], 'co_van_de': x['so_du_an_co_ghi_van_de'],
                          **({'moi': x['so_du_an_moi_xuat_hien']} if 'so_du_an_moi_xuat_hien' in x else {})} for x in trend],
                   thay_doi={'moi': res.get('moi_phat_sinh_van_de') or [], 'het': res.get('het_ghi_van_de') or [], 'con': res.get('van_con_ghi_van_de') or [],
                             'chua_bao_cao': res.get('tuan_b_chua_bao_cao_du_an_da_co_o_tuan_a') or [], 'xuat_hien': res.get('du_an_moi_xuat_hien') or []},
                   tuan_a=res.get('tuan_a'), tuan_b=res.get('tuan_b'))]


def _walk(v, fn: Callable[[str], str]):
    if isinstance(v, str):
        return fn(v)
    if isinstance(v, list):
        return [_walk(x, fn) for x in v]
    if isinstance(v, dict):
        return {k: _walk(x, fn) for k, x in v.items()}
    return v


def hinh(calls: list[tuple[str, dict, dict]], question: str = '', unmask: Callable[[str], str] | None = None) -> list[dict]:
    """calls: (tên công cụ, tham số, kết quả) theo thứ tự gọi. Trả danh sách khối (rỗng = câu trả lời chữ là đủ)."""
    want = next((a.get('hien_thi') for _, a, _ in reversed(calls) if isinstance(a, dict) and a.get('hien_thi') in ASK_TO_VIEW), None)
    made: dict[tuple[str, str], dict] = {}
    for name, args, res in calls:
        args = args if isinstance(args, dict) else {}
        res = res if isinstance(res, dict) else {}
        try:
            if name == 'truy_van_bang':
                blocks = _from_query(args, res, want)
            elif name == 'phan_tich_pmo':
                blocks = _from_overview(res, question, want)
            elif name == 'ra_soat_van_de':
                blocks = _from_review(res, want)
            elif name == 'xu_ly_theo_tieu_chi':
                blocks = _from_criteria(res, want)
            elif name == 'so_sanh_tuan':
                blocks = _from_weeks(res, want)
            else:
                blocks = []
        except Exception:   # noqa: BLE001 - dựng hình lỗi thì chỉ mất panel, không làm hỏng câu trả lời
            blocks = []
        for b in blocks:
            key = (b['loai'], b['tieu_de'])
            made.pop(key, None)   # gọi lại cùng loại thì lấy lần sau, và đưa xuống cuối
            made[key] = b
    out = list(made.values())[-MAX_BLOCKS:]
    if unmask:
        out = _walk(out, unmask)
    while out and len(json.dumps(out, ensure_ascii=False)) > MAX_BYTES:
        out.pop()
    return out
