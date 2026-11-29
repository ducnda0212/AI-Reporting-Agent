"""Rà soát vấn đề từng dự án (công cụ ra_soat_van_de của chế độ chat).

Vì sao có: hỏi "những dự án nào có vấn đề / nghiêm trọng / gom nhóm" thì V-LLM phải đọc ĐỦ MỌI dự án. Đọc một bảng dài một lượt thì mô hình
vừa phải hay bỏ sót (thử trên bộ 14 dự án: thiếu 6-8 dự án mỗi câu). Ở đây việc được chia nhỏ:
  1. mỗi dự án một lần gọi V-LLM ngắn: "dự án này tuần này có vấn đề / rủi ro không, nghiêm trọng hay nhỏ, nguyên nhân gốc là gì";
  2. CODE gom kết quả: danh sách, đếm, xếp theo mức độ (không để AI tự đếm hay tự quên dự án);
  3. gom nhóm theo nguyên nhân gốc: một lần gọi V-LLM trên các dòng tóm tắt ngắn, code kiểm lại (mã phải có thật, mỗi dự án một nhóm,
     nhóm dưới 2 dự án thành "riêng"), rồi tự xếp hạng theo số dự án.
Tên người đã được che trước khi gửi; kết quả giữ nhãn đã che (nơi gọi sẽ gỡ che khi trả lời).
Một dự án gọi lỗi thì không bị coi là "không có vấn đề": nó nằm trong khong_ro để V-LLM đọc bằng doc_du_an.
"""
from __future__ import annotations

import hashlib
import re
from concurrent.futures import ThreadPoolExecutor

from . import qa

WORKERS = 4
EVIDENCE_CHARS = {'issue': 900, 'done': 700, 'comment': 1000}
_CACHE: dict[str, dict] = {}
_CACHE_MAX = 400

PROJECT_SCHEMA = {'type': 'object', 'properties': {
    'co_van_de': {'type': 'boolean', 'description': 'có vấn đề hoặc rủi ro thật sự trong tuần này'},
    'muc_do': {'type': 'string', 'enum': ['nghiem_trong', 'nho', 'khong']},
    'nguyen_nhan': {'type': 'string', 'description': 'nguyên nhân gốc, 3-10 chữ, gọi đúng tên sự kiện / hệ thống / bên liên quan có trong chữ'},
    'tom_tat': {'type': 'string', 'description': 'một câu: vấn đề gì, hậu quả gì; chỉ dùng chữ và số có trong nội dung'}},
    'required': ['co_van_de', 'muc_do', 'nguyen_nhan', 'tom_tat']}

PROJECT_SYSTEM = """Bạn rà soát MỘT dự án trong báo cáo tuần của PMO. Chỉ dựa vào nội dung được đưa, không suy đoán.
Có vấn đề hoặc rủi ro khi trong tuần này có điều gì đang cản trở, đe dọa hoặc làm chệch dự án — dù nó nằm ở cột vấn đề, ở comment hay ở phần "đã làm",
dù cột rủi ro trống hay tiến độ ghi "Đúng tiến độ". Nếu các nơi đó chỉ ghi "không có vấn đề", "ổn định", "đúng kế hoạch" thì co_van_de = false, muc_do = "khong".
Không tính điều đã xảy ra ở các tuần trước hoặc đã được xử lý xong.
Comment kèm ngày [ngày/tháng]. Phải ĐỌC HIỂU từng ý để phân loại: vấn đề (đang cản trở), rủi ro (có thể gây trễ, chưa xử lý), giải pháp / việc đang làm, nhắc việc hoặc đề xuất, thông tin tiến độ bình thường.
Nhắc việc, đề xuất, giải pháp đã có, hoặc phối hợp thông thường KHÔNG phải là vấn đề; chỉ tính khi có điều đang cản trở hoặc đe dọa mốc mà chưa được xử lý.
muc_do:
- nghiem_trong: có thể làm trễ hoặc mất mốc, dừng / đóng băng công việc, vượt ngân sách, sự cố hệ thống hoặc dữ liệu, thiếu người chủ chốt,
  hoặc đang chờ bên ngoài mà chưa có ngày xử lý — kể cả khi bài viết không dùng chữ "nghiêm trọng".
- nho: ảnh hưởng nhỏ, không đổi mốc, đã tự xử lý được hoặc đội đang xử lý trong thời gian ngắn.
nguyen_nhan: gọi đúng tên cụ thể có trong chữ (tên chiến dịch, hệ thống, bên phụ thuộc, loại thiếu hụt), không nói chung chung như "gặp khó khăn".
Tên người đã được thay bằng nhãn [Người N]; giữ nguyên nhãn đó nếu cần nhắc tới."""

GROUP_SCHEMA = {'type': 'object', 'properties': {
    'nhom': {'type': 'array', 'items': {'type': 'object', 'properties': {
        'ten': {'type': 'string'}, 'ma': {'type': 'array', 'items': {'type': 'string'}}}, 'required': ['ten', 'ma']}}},
    'required': ['nhom']}

GROUP_SYSTEM = """Dưới đây là các dự án đang có vấn đề, mỗi dòng: mã | mức độ | nguyên nhân gốc | tóm tắt.
Gom các dự án cùng MỘT nguyên nhân gốc (cùng một sự kiện, cùng một phụ thuộc, cùng một nguồn lực bị thiếu) thành một nhóm.
Đọc cả cột tóm tắt chứ không chỉ cột nguyên nhân: hai dự án bị cùng một sự kiện ảnh hưởng thì vào cùng nhóm dù cách gọi nguyên nhân khác nhau.
Cùng nhắc tới một sự kiện / chiến dịch / hệ thống / bên phụ thuộc có tên riêng thì LUÔN cùng một nhóm, kể cả khi hậu quả mỗi dự án khác nhau (trễ mốc, đóng băng, vượt ngân sách…): không tách một nguyên nhân thành hai nhóm; ưu tiên ít nhóm lớn hơn nhiều nhóm nhỏ.
Mỗi dự án chỉ ở tối đa một nhóm. Nhóm phải có ít nhất 2 dự án; dự án có vấn đề riêng thì để ngoài, đừng ép vào nhóm. Chỉ dùng mã có trong danh sách."""


def _evidence(r: dict, m) -> str:
    from . import chat   # tránh vòng nhập khẩu khi nạp mô-đun
    def one(label: str, text: str, n: int) -> str:
        t = re.sub(r'\s+', ' ', m.mask(str(text or ''))).strip()
        return f'{label}: {t[:n]}' if t else ''
    parts = [one('Vấn đề, rủi ro và đề xuất', r.get('issue'), EVIDENCE_CHARS['issue']),
             one('Mức độ rủi ro ghi trong bảng', r.get('risk'), 40),
             one('Đã làm tuần này', r.get('done'), EVIDENCE_CHARS['done']),
             one('Comment', chat.comment_text(r.get('comment', '')), EVIDENCE_CHARS['comment'])]
    return '\n'.join(p for p in parts if p)


def _nums(s: str) -> set[str]:
    return {re.sub(r'\D', '', x) for x in re.findall(r'\d[\d.,/]*', s)} - {''}


def _clean_summary(summary: str, evidence: str) -> str:
    """Tóm tắt mà có con số không có trong nội dung thì bỏ, lấy câu đầu của nội dung thay vào (AI hay tự thêm số)."""
    s = re.sub(r'\s+', ' ', str(summary or '')).strip()
    if s and _nums(s) <= _nums(evidence):
        return s[:260]
    body = re.sub(r'^[^:]+:\s*', '', evidence.split('\n')[0]) if evidence else ''
    return body[:200]


def _judge(r: dict, m, client, model: str | None) -> dict:
    ev = _evidence(r, m)
    if not ev.strip(' \n'):
        return {'co_van_de': False, 'muc_do': 'khong', 'nguyen_nhan': '', 'tom_tat': ''}
    key = hashlib.sha1(f'{model}|{r["code"]}|{ev}'.encode('utf-8')).hexdigest()
    if key in _CACHE:
        return _CACHE[key]
    msgs = [{'role': 'system', 'content': PROJECT_SYSTEM},
            {'role': 'user', 'content': f'Dự án {r["code"]} — {m.mask(r.get("name") or "")}. Trạng thái: {r.get("status") or "-"}; tiến độ ghi trong bảng: {r.get("progress") or "-"}.\n{ev}'}]
    d = client.chat_json(msgs, PROJECT_SCHEMA, max_tokens=300, model=model, temperature=0)['data']
    has = bool(d.get('co_van_de')) and d.get('muc_do') in ('nghiem_trong', 'nho')
    out = {'co_van_de': has, 'muc_do': d['muc_do'] if has else 'khong',
           'nguyen_nhan': re.sub(r'\s+', ' ', str(d.get('nguyen_nhan') or '')).strip()[:80] if has else '',
           'tom_tat': _clean_summary(d.get('tom_tat'), ev) if has else ''}
    if len(_CACHE) >= _CACHE_MAX:
        _CACHE.clear()
    _CACHE[key] = out
    return out


def _group(items: list[dict], client, model: str | None) -> tuple[list[dict], list[str]]:
    """Gom nhóm theo nguyên nhân gốc. Trả (các nhóm đã xếp hạng, mã đứng riêng)."""
    codes = [x['ma'] for x in items]
    if len(items) < 2:
        return [], codes
    lines = '\n'.join(f'{x["ma"]} | {"nghiêm trọng" if x["muc_do"] == "nghiêm trọng" else "nhỏ"} | {x["nguyen_nhan"]} | {x["tom_tat"]}' for x in items)
    res = client.chat_json([{'role': 'system', 'content': GROUP_SYSTEM}, {'role': 'user', 'content': lines}], GROUP_SCHEMA,
                           max_tokens=900, model=model, temperature=0)['data']
    sev = {x['ma']: x['muc_do'] == 'nghiêm trọng' for x in items}
    seen: set[str] = set()
    groups: list[dict] = []
    for g in res.get('nhom') or []:
        if not isinstance(g, dict):
            continue
        ma = [c for c in dict.fromkeys(str(c).strip() for c in (g.get('ma') or [])) if c in sev and c not in seen]
        if len(ma) < 2:
            continue
        seen.update(ma)
        groups.append({'ten': re.sub(r'\s+', ' ', str(g.get('ten') or '')).strip()[:100] or 'Nhóm vấn đề chung', 'ma': ma,
                       'so_du_an': len(ma), 'so_nghiem_trong': sum(sev[c] for c in ma),
                       'nghiem_trong_ma': [c for c in ma if sev[c]], 'nho_ma': [c for c in ma if not sev[c]]})   # dự án nhỏ nằm chung nhóm vẫn là NHỎ
    groups.sort(key=lambda g: (-g['so_du_an'], -g['so_nghiem_trong']))
    for i, g in enumerate(groups, 1):
        g['hang'] = i
    return groups, [c for c in codes if c not in seen]


def review(rows: list[dict], m, client, model: str | None = None, codes: list[str] | None = None, group: bool = False,
           muc_do: str = 'tat_ca', liet_ke_sach: bool = True) -> dict:
    """Rà từng dự án (song song), rồi code gom kết quả. `codes`: chỉ rà các dự án này; bỏ trống = cả bảng."""
    pick = [r for r in rows if not codes or r['code'] in set(codes)]
    verdict: dict[str, dict | None] = {}

    def run(r: dict):
        try:
            return _judge(r, m, client, model)
        except Exception:   # một dự án lỗi không làm hỏng cả bảng; nó được báo riêng để đọc bằng doc_du_an
            return None
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for r, v in zip(pick, ex.map(run, pick)):
            verdict[r['code']] = v
    bad = [c for c, v in verdict.items() if v is None]
    items = [{'ma': r['code'], 'ten': (r.get('name') or '')[:80], 'muc_do': 'nghiêm trọng' if verdict[r['code']]['muc_do'] == 'nghiem_trong' else 'nhỏ',
              'nguyen_nhan': verdict[r['code']]['nguyen_nhan'], 'tom_tat': verdict[r['code']]['tom_tat'], 'tien_do': r.get('progress') or ''}
             for r in pick if verdict[r['code']] and verdict[r['code']]['co_van_de']]
    items.sort(key=lambda x: 0 if x['muc_do'] == 'nghiêm trọng' else 1)   # sort ổn định: giữ thứ tự bảng trong cùng mức
    out: dict = {'so_du_an_xet': len(pick), 'so_co_van_de': len(items),
                 'so_nghiem_trong': sum(x['muc_do'] == 'nghiêm trọng' for x in items), 'so_nho': sum(x['muc_do'] == 'nhỏ' for x in items),
                 'nghiem_trong_ma': [x['ma'] for x in items if x['muc_do'] == 'nghiêm trọng'], 'nho_ma': [x['ma'] for x in items if x['muc_do'] != 'nghiêm trọng'],
                 'co_van_de': items, 'khong_co_van_de': [r['code'] for r in pick if verdict[r['code']] and not verdict[r['code']]['co_van_de']]}
    if muc_do in ('nghiem_trong', 'nho'):   # hỏi riêng một mức: chỉ trả đúng các dự án ở mức đó (số đếm các mức khác vẫn có), để lời viết không lẫn dự án khác
        want = muc_do == 'nghiem_trong'
        items = [x for x in items if (x['muc_do'] == 'nghiêm trọng') == want]
        out['co_van_de'] = items
        out.pop('nho_ma' if want else 'nghiem_trong_ma', None)
        out['ghi_chu_loc'] = 'Đã lọc theo mức ' + ('NGHIÊM TRỌNG' if want else 'NHỎ') + ': chỉ nêu các dự án trong co_van_de; số dự án ở mức còn lại chỉ có thể nói bằng số, không nêu mã.'
    if not liet_ke_sach:   # không đưa mã các dự án sạch ra nếu người dùng không hỏi tới chúng
        out['so_khong_co_van_de'] = len(out.pop('khong_co_van_de'))
    if bad:
        out['khong_ro'] = bad
        out['ghi_chu'] = 'Các dự án trong khong_ro chưa rà được (V-LLM lỗi): đọc từng dự án bằng doc_du_an trước khi kết luận.'
    if group:
        try:
            groups, alone = _group(items, client, model)
            out['nhom'], out['rieng'] = groups, alone
        except Exception:
            out['ghi_chu_nhom'] = 'Chưa gom nhóm được (V-LLM lỗi): tự gom theo cột nguyen_nhan và tom_tat.'
    return out
