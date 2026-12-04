"""Trợ lý cho bảng BẤT KỲ (mẫu báo cáo riêng của người dùng), không giả định cột nào có sẵn.

Khác Agent PMO (`agent/`): ở đây chỉ có tên cột và các dòng chữ. V-LLM đọc ý rồi gọi công cụ; code lọc / đếm / cộng trên TOÀN BỘ bảng
và tự chọn ô cần sửa. Không ghi gì: lệnh sửa chỉ trả đề xuất để giao diện hiện bản xem trước.
"""
from __future__ import annotations

import json
import re
import unicodedata

from .llm import VllmError, client
from .masking import Masker
from .settings import settings

MAX_ROWS = 2000
MAX_COLS = 80
MAX_CELL = 1000
MAX_STEPS = 6
TABLE_MAX_CHARS = 40000  # phần bảng gửi kèm; lớn hơn thì chỉ gửi các dòng đầu, công cụ vẫn tra được cả bảng
RESULT_MAX_ROWS = 60
MAX_EDITS = 500

OPS = ['=', '!=', 'co_chua', 'khong_chua', 'trong', 'khong_trong', '<', '<=', '>', '>=']
_COND = {'type': 'object', 'properties': {
    'cot': {'type': 'string', 'description': 'mã cột (C1, C2…)'},
    'phep': {'type': 'string', 'enum': OPS, 'description': '"< <= > >=" so sánh số hoặc ngày dd/mm/yyyy'},
    'gia_tri': {'type': 'string'}}, 'required': ['cot', 'phep']}
_CONDS = {'type': 'array', 'items': _COND, 'description': 'tất cả phải đúng (AND). Bỏ trống = cả bảng'}

TOOLS = [
    {'name': 'tra_bang', 'description': 'Tra cả bảng: lọc, xem cột, đếm theo nhóm, tính tổng / trung bình / nhỏ nhất / lớn nhất, sắp xếp. Dùng cho MỌI con số và danh sách theo điều kiện.',
     'parameters': {'type': 'object', 'properties': {
         'dieu_kien': _CONDS,
         'cot_xem': {'type': 'array', 'items': {'type': 'string'}},
         'nhom_theo': {'type': 'string'},
         'tinh_cot': {'type': 'string', 'description': 'cột số cần tính tổng / trung bình / min / max (theo nhóm nếu có nhom_theo)'},
         'sap_xep': {'type': 'string'}, 'giam_dan': {'type': 'boolean'}, 'gioi_han': {'type': 'integer'}}}},
    {'name': 'sua_bang', 'description': 'Đề xuất đặt một giá trị vào một cột của các dòng. Chỉ gọi khi người dùng yêu cầu THAY ĐỔI bảng. Chọn dòng bằng dieu_kien hoặc dong (số dòng).',
     'parameters': {'type': 'object', 'properties': {
         'cot': {'type': 'string'}, 'gia_tri': {'type': 'string', 'description': 'giá trị mới; chuỗi rỗng = xoá ô'},
         'dieu_kien': _CONDS, 'dong': {'type': 'array', 'items': {'type': 'integer'}},
         'tat_ca': {'type': 'boolean', 'description': 'true CHỈ khi người dùng nói rõ muốn đổi mọi dòng'}}, 'required': ['cot', 'gia_tri']}},
    {'name': 'soan_tung_dong', 'description': 'Đề xuất nội dung RIÊNG cho từng dòng ở một cột (soạn nháp, tóm tắt, phân loại, đánh giá dựa trên các cột khác của chính dòng đó). Đọc đủ nội dung dòng trước khi soạn.',
     'parameters': {'type': 'object', 'properties': {
         'cot': {'type': 'string'},
         'o': {'type': 'array', 'items': {'type': 'object', 'properties': {'dong': {'type': 'integer'}, 'gia_tri': {'type': 'string'}}, 'required': ['dong', 'gia_tri']}}},
         'required': ['cot', 'o']}},
    {'name': 'an_hien_cot', 'description': 'Ẩn hoặc hiện cột trên màn hình (không đổi dữ liệu).',
     'parameters': {'type': 'object', 'properties': {
         'an': {'type': 'array', 'items': {'type': 'string'}}, 'hien': {'type': 'array', 'items': {'type': 'string'}}, 'hien_tat_ca': {'type': 'boolean'}}}},
]

SYSTEM = """Bạn là trợ lý bảng tính, trả lời về đúng bảng ở dưới. Bảng này là mẫu riêng của người dùng: chỉ dựa vào tên cột và dữ liệu đang có, không giả định đây là báo cáo dự án.
- MỌI con số (bao nhiêu, tổng, trung bình, nhiều nhất) và danh sách theo điều kiện: gọi tra_bang, không tự đếm hay tự cộng.
- Người dùng muốn sửa / điền / xoá ô: cùng một giá trị cho nhiều dòng thì gọi sua_bang; mỗi dòng một nội dung (soạn nháp, tóm tắt, phân loại) thì gọi soan_tung_dong, chỉ dựa trên dữ liệu của dòng đó, dòng không đủ thông tin thì bỏ qua. Không tự nhận là đã sửa: bảng chỉ đổi khi người dùng bấm Áp dụng.
- Ẩn / hiện cột: gọi an_hien_cot.
- Trả lời tiếng Việt, ngắn, câu đầu là kết luận. Liệt kê thì mỗi dòng bắt đầu bằng "- ". Không markdown đậm, không bảng, không JSON.
- Nhắc tới dòng thì ghi "dòng N" kèm giá trị cột đầu. Bảng không có dữ liệu để trả lời thì nói rõ là không có.
- Câu mơ hồ thì hỏi lại một câu ngắn. Câu ngoài phạm vi bảng thì nói lịch sự rằng bạn chỉ hỗ trợ về bảng này.
- Hỏi về một mã / tên cụ thể ("tên chiến dịch của mã X", "X do ai phụ trách"): xem phần "dong_khop" ở cuối câu hỏi (code đã tìm sẵn các dòng chứa chữ đó, bỏ qua hoa thường, dấu chấm, gạch, khoảng trắng); không có thì gọi tra_bang với phép co_chua.
- Người dùng gõ sai nhẹ ("KM26. WKD", "km26 wkd") vẫn là mã KM26-WKD: hiểu theo ý, đừng báo lỗi.
- Câu trả lời cuối luôn là câu tiếng Việt cho người đọc. KHÔNG BAO GIỜ trả JSON, mã lỗi hay chữ tiếng Anh kiểu "error", "invalid"."""

_PERSON_COL = re.compile(r'(?<![a-z])(pic|owner|assignee|nguoi|ho ten|ho va ten|nhan vien|phu trach|full ?name|lead|manager|engineer|researcher|gdk|tp)(?![a-z])')


def _norm(s: str) -> str:
    s = unicodedata.normalize('NFD', str(s or '').lower().replace('đ', 'd'))
    return re.sub(r'\s+', ' ', ''.join(c for c in s if unicodedata.category(c) != 'Mn')).strip()


def _number(s: str) -> float | None:
    """Đọc số kiểu Việt ("1.200,5") lẫn kiểu Anh ("1,200.5"), bỏ đơn vị phần trăm / tiền."""
    t = re.sub(r'(?i)\s|%|vnd|đ|usd|\$', '', str(s or ''))
    if re.fullmatch(r'[+-]?\d{1,3}(\.\d{3})+(,\d+)?', t):
        t = t.replace('.', '').replace(',', '.')
    elif re.fullmatch(r'[+-]?\d{1,3}(,\d{3})+(\.\d+)?', t):
        t = t.replace(',', '')
    elif re.fullmatch(r'[+-]?\d+,\d+', t):
        t = t.replace(',', '.')
    return float(t) if re.fullmatch(r'[+-]?\d+(\.\d+)?', t) else None


def _date(s: str) -> float | None:
    m = re.fullmatch(r'\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*', str(s or ''))
    if m:
        return int(m.group(3)) * 10000 + int(m.group(2)) * 100 + int(m.group(1))
    m = re.match(r'\s*(\d{4})-(\d{2})-(\d{2})', str(s or ''))
    return int(m.group(1)) * 10000 + int(m.group(2)) * 100 + int(m.group(3)) if m else None


def _key(s: str) -> str:
    """Chỉ giữ chữ và số: "KM26. WKD" == "km26-wkd"."""
    return re.sub(r'[^a-z0-9]', '', _norm(s))


def _col(ref, columns: list[str]) -> int | None:
    t = str(ref or '').strip()
    m = re.fullmatch(r'[Cc](\d+)', t)
    if m and 1 <= int(m.group(1)) <= len(columns):
        return int(m.group(1)) - 1
    n = _norm(t)
    hit = next((i for i, c in enumerate(columns) if n and _norm(c) == n), None)
    if hit is None and n:  # "Tên chiến dịch" khi cột là "Tên chiến dịch (VN)"
        k = _key(t)
        hit = next((i for i, c in enumerate(columns) if k and len(k) >= 4 and (_key(c).startswith(k) or k.startswith(_key(c)))), None)
    return hit


def _match(row: list[str], cond: dict, columns: list[str]) -> bool:
    i, op, raw = _col(cond.get('cot'), columns), cond.get('phep'), str(cond.get('gia_tri') or '')
    v = row[i].strip()
    if op == 'trong':
        return not v
    if op == 'khong_trong':
        return bool(v)
    if op in ('<', '<=', '>', '>='):
        a, b = _date(v), _date(raw)
        if a is None or b is None:
            a, b = _number(v), _number(raw)
        if a is None or b is None:
            return False
        return {'<': a < b, '<=': a <= b, '>': a > b, '>=': a >= b}[op]
    a, b = _norm(v), _norm(raw)
    ka, kb = _key(v), _key(raw)
    if op in ('co_chua', 'khong_chua'):
        return (bool(b) and (b in a or (len(kb) >= 3 and kb in ka))) == (op == 'co_chua')
    return (a == b or (bool(kb) and ka == kb)) == (op == '=')


def _select(conds, rows: list[list[str]], columns: list[str]) -> tuple[list[int], str]:
    """Chỉ số các dòng khớp. Điều kiện sai cột / sai phép thì báo lỗi, không lặng lẽ bỏ qua (bỏ qua sẽ chọn thừa dòng)."""
    conds = conds or []
    if not isinstance(conds, list):
        return [], 'dieu_kien phải là danh sách'
    for c in conds:
        if not isinstance(c, dict) or _col(c.get('cot'), columns) is None or c.get('phep') not in OPS:
            return [], f'điều kiện không hợp lệ: {c}'
    return [i for i, r in enumerate(rows) if all(_match(r, c, columns) for c in conds)], ''


def query(args: dict, rows: list[list[str]], columns: list[str], m: Masker) -> dict:
    sel, err = _select(args.get('dieu_kien'), rows, columns)
    if err:
        return {'loi': err}
    out: dict = {'so_dong': len(sel), 'tong_dong': len(rows)}
    gb = _col(args.get('nhom_theo'), columns)
    calc = _col(args.get('tinh_cot'), columns)

    def stats(ids: list[int]) -> dict:
        nums = [n for n in (_number(rows[i][calc]) for i in ids) if n is not None]
        if not nums:
            return {'so_o_co_so': 0}
        clean = lambda x: int(x) if x == int(x) else round(x, 2)  # noqa: E731
        return {'so_o_co_so': len(nums), 'tong': clean(sum(nums)), 'trung_binh': clean(sum(nums) / len(nums)), 'nho_nhat': clean(min(nums)), 'lon_nhat': clean(max(nums))}

    if gb is not None:
        groups: dict[str, list[int]] = {}
        for i in sel:
            groups.setdefault(m.mask(rows[i][gb].strip()) or 'Chưa có', []).append(i)
        top = sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:40]
        out['nhom'] = {k: ({'so_dong': len(v), **stats(v)} if calc is not None else len(v)) for k, v in top}
    elif calc is not None:
        out['tinh'] = stats(sel)
    sk = _col(args.get('sap_xep'), columns)
    if sk is not None:
        def key(i: int):
            v = rows[i][sk]
            d, n = _date(v), _number(v)
            return (0, d) if d is not None else (1, n) if n is not None else (2, _norm(v))
        filled = sorted((i for i in sel if rows[i][sk].strip()), key=key, reverse=bool(args.get('giam_dan')))
        sel = filled + [i for i in sel if not rows[i][sk].strip()]  # ô trống luôn ở cuối
    lim = args.get('gioi_han')
    n = min(len(sel), lim if isinstance(lim, int) and 0 < lim <= RESULT_MAX_ROWS else RESULT_MAX_ROWS)
    show = [c for c in dict.fromkeys(_col(x, columns) for x in (args.get('cot_xem') or [])) if c is not None][:8]
    if gb is None or show:
        show = list(dict.fromkeys([0, *show]))
        out['dong'] = [{'dong': i + 1, **{columns[c]: m.mask(rows[i][c])[:300] for c in show}} for i in sel[:n]]
        if len(sel) > n:
            out['con_lai'] = len(sel) - n
    return out


def edit(args: dict, rows: list[list[str]], columns: list[str], m: Masker) -> tuple[list[dict], str]:
    col = _col(args.get('cot'), columns)
    if col is None:
        return [], f"không có cột {args.get('cot')}"
    value = str(m.unmask(str(args.get('gia_tri') or ''))).strip()[:MAX_CELL]
    if '[email' in value.lower() or re.search(r'xxx', value):
        return [], 'không điền được email / số điện thoại qua Trợ lý (đã bị che trước khi gửi AI); hãy sửa trực tiếp trên bảng'
    nums = [x for x in (args.get('dong') or []) if isinstance(x, int) and not isinstance(x, bool)]
    conds = args.get('dieu_kien') or []
    if not nums and not conds and args.get('tat_ca') is not True:
        return [], 'chưa rõ sửa dòng nào: đưa dong, dieu_kien, hoặc tat_ca=true nếu người dùng muốn đổi mọi dòng'
    sel, err = _select(conds, rows, columns)
    if err:
        return [], err
    if nums:
        sel = [i for i in sel if i + 1 in set(nums)]
    return [{'row': i, 'col': col, 'from': rows[i][col], 'to': value} for i in sel if rows[i][col].strip() != value][:MAX_EDITS], ''


def draft(args: dict, rows: list[list[str]], columns: list[str], m: Masker) -> tuple[list[dict], str]:
    col = _col(args.get('cot'), columns)
    if col is None:
        return [], f"không có cột {args.get('cot')}"
    out = []
    for x in args.get('o') or []:
        n = x.get('dong') if isinstance(x, dict) else None
        if not isinstance(n, int) or not 1 <= n <= len(rows):
            continue
        value = str(m.unmask(str(x.get('gia_tri') or ''))).strip()[:MAX_CELL]
        if value and '[email' not in value.lower() and 'xxx' not in value and rows[n - 1][col].strip() != value:
            out.append({'row': n - 1, 'col': col, 'from': rows[n - 1][col], 'to': value})
    return out[:MAX_EDITS], ''


def view_change(args: dict, columns: list[str]) -> dict:
    ids = lambda key: [i for i in (_col(c, columns) for c in (args.get(key) or [])) if i is not None]  # noqa: E731
    return {'hide': ids('an'), 'show': ids('hien'), 'showAll': args.get('hien_tat_ca') is True}


_QUOTED = re.compile(r'"([^"]{2,60})"|“([^”]{2,60})”')


def _tokens(question: str) -> list[str]:
    """Các cụm trong câu hỏi có thể là giá trị ô: trong ngoặc kép, hoặc 1-3 từ liền nhau có chữ số / chữ in hoa (mã: "KM26. WKD")."""
    out: list[str] = [next(g for g in m.groups() if g) for m in _QUOTED.finditer(question or '')]
    words = [w.strip(',;:?!()') for w in (question or '').split()]
    for n in (3, 2, 1):
        for i in range(len(words) - n + 1):
            p = ' '.join(words[i:i + n])
            if re.search(r'\d', p) or re.search(r'[A-Z]{2,}', p):
                out.append(p)
    seen, res = set(), []
    for t in out:
        k = _key(t)
        if len(k) >= 3 and k not in seen:
            seen.add(k)
            res.append(t)
    return res[:12]


def find_rows(question: str, rows: list[list[str]], columns: list[str]) -> list[int]:
    """Dòng có ô khớp một cụm trong câu hỏi (bằng hẳn trước, chứa sau). Dùng để gợi ý cho AI và để trả lời khi AI lạc."""
    keys = [_key(t) for t in _tokens(question)]
    if not keys:
        return []
    exact = [i for i, r in enumerate(rows) if any(_key(v) == k for v in r for k in keys)]
    if exact:
        return exact[:5]
    return [i for i, r in enumerate(rows) if any(len(k) >= 5 and k in _key(v) for v in r for k in keys)][:5]


def _row_view(i: int, rows: list[list[str]], columns: list[str], m: Masker) -> dict:
    return {'dong': i + 1, **{columns[c]: m.mask(rows[i][c])[:300] for c in range(len(columns)) if rows[i][c].strip()}}


def asked_columns(question: str, columns: list[str]) -> list[int]:
    q = _norm(question)
    return sorted({i for i, c in enumerate(columns) if len(_norm(c)) >= 3 and _norm(c) in q}, key=lambda i: -len(columns[i]))


def bad_answer(text: str) -> bool:
    """AI trả JSON / mã lỗi thay vì câu trả lời."""
    t = (text or '').strip()
    if t.startswith(('{', '[')) and t.endswith(('}', ']')):
        return True
    return bool(re.search(r'"(error|code)"\s*:|\b[A-Z]{3,}_[A-Z_]{3,}\b', t))


def fallback_answer(question: str, rows: list[list[str]], columns: list[str]) -> str:
    """Trả lời bằng code khi AI không trả được: đọc thẳng các dòng khớp."""
    hit = find_rows(question, rows, columns)
    if not hit:
        return ''
    want = [c for c in asked_columns(question, columns) if c != 0]
    lines = []
    for i in hit:
        if want:
            lines.append(f'- dòng {i + 1} ({rows[i][0]}): ' + '; '.join(f'{columns[c]}: {rows[i][c] or "(trống)"}' for c in want))
        else:
            lines.append(f'- dòng {i + 1}: ' + '; '.join(f'{columns[c]}: {rows[i][c]}' for c in range(len(columns)) if rows[i][c].strip())[:600])
    if len(hit) == 1 and len(want) == 1:
        c, i = want[0], hit[0]
        return f'{columns[c]} của {rows[i][0]} là {rows[i][c] or "(đang trống)"} (dòng {i + 1}).'
    return f'Tìm thấy {len(hit)} dòng khớp:\n' + '\n'.join(lines)


def table_text(rows: list[list[str]], columns: list[str], m: Masker) -> str:
    head = 'Các cột: ' + '; '.join(f'C{i + 1} = {c}' for i, c in enumerate(columns))
    body, size = [], 0
    for i, r in enumerate(rows):
        line = f'{i + 1} | ' + ' | '.join(re.sub(r'\s+', ' ', m.mask(v))[:160] or '-' for v in r)
        if size + len(line) > TABLE_MAX_CHARS:
            break
        body.append(line)
        size += len(line) + 1
    note = f'Bảng có {len(rows)} dòng, {len(columns)} cột.' + (f' Dưới đây chỉ hiện {len(body)} dòng đầu; dùng tra_bang để tra cả bảng.' if len(body) < len(rows) else '')
    return '\n'.join([note, head, 'số dòng | ' + ' | '.join(f'C{i + 1}' for i in range(len(columns))), *body])


def clean(columns, rows) -> tuple[list[str], list[list[str]]]:
    cols = [str(c or '').strip()[:120] or f'Cột {i + 1}' for i, c in enumerate(columns[:MAX_COLS])]
    out = []
    for r in rows[:MAX_ROWS]:
        cells = r if isinstance(r, list) else []
        out.append([str(cells[i] if i < len(cells) and cells[i] is not None else '')[:MAX_CELL] for i in range(len(cols))])
    return cols, out


def ask(question: str, columns: list, rows: list, history: list | None = None) -> dict:
    """Trả {'answer', 'edits', 'model'}; `loi` khi chưa có V-LLM. Lỗi gọi V-LLM thì ném VllmError."""
    columns, rows = clean(columns, rows)
    if settings.mode != 'vllm':
        fb = fallback_answer(question, rows, columns)   # tra mã cụ thể thì code tự trả lời được
        if fb:
            return {'answer': fb, 'edits': [], 'view': None, 'model': 'code'}
        return {'answer': '', 'edits': [], 'model': 'mock', 'loi': 'Trợ lý cho mẫu riêng cần V-LLM; máy chủ đang chạy chế độ mock.'}
    m = Masker(settings.mask_names)
    m.add(*(r[i] for i, c in enumerate(columns) if _PERSON_COL.search(_norm(c)) for r in rows))
    msgs = [{'role': 'system', 'content': SYSTEM + '\n\n' + table_text(rows, columns, m)}]
    for h in (history or [])[-6:]:
        if isinstance(h, dict):
            msgs.append({'role': 'user', 'content': m.mask(str(h.get('q') or ''))[:600]})
            prev = str(h.get('a') or '')
            prev = '(lần trước trả lời lỗi, bỏ qua)' if bad_answer(prev) else prev   # không để AI chép lại câu lỗi cũ
            msgs.append({'role': 'assistant', 'content': m.mask(prev)[:1500] or '(đã trả lời)'})
    hit = find_rows(question, rows, columns)
    extra = ('\n\n' + json.dumps({'dong_khop': [_row_view(i, rows, columns, m) for i in hit]}, ensure_ascii=False)[:4000]) if hit else ''
    msgs.append({'role': 'user', 'content': m.mask(question)[:800] + extra})
    nudged = False
    edits: dict[tuple[int, int], dict] = {}
    view: dict | None = None
    for _ in range(MAX_STEPS):
        r = client.chat_tools(msgs, TOOLS, max_tokens=3000, model=settings.agent_model, tool_choice='auto')
        if not r['tool_calls']:
            ans = re.sub(r'\*\*(.+?)\*\*', r'\1', m.unmask(str(r['content'] or '').strip()))
            if bad_answer(ans):
                if not nudged:  # một lần nhắc lại cho AI tự sửa
                    nudged = True
                    msgs += [{'role': 'assistant', 'content': r['content']},
                             {'role': 'user', 'content': 'Đó không phải câu trả lời cho người dùng. Đọc lại dong_khop / gọi tra_bang rồi trả lời bằng một câu tiếng Việt, không JSON, không mã lỗi.'}]
                    continue
                ans = fallback_answer(question, rows, columns) or 'Mình chưa tìm ra câu trả lời trong bảng cho câu này. Bạn thử ghi rõ tên cột hoặc giá trị cần tìm nhé.'
            if not ans and not edits and not view:
                fb = fallback_answer(question, rows, columns)
                if fb:
                    return {'answer': fb, 'edits': [], 'view': None, 'model': 'code'}
                raise VllmError('V-LLM không trả lời', 0, '')
            return {'answer': ans, 'edits': list(edits.values()), 'view': view, 'model': r.get('model') or settings.agent_model}
        call = r['tool_calls'][0]
        name, args = call['name'], call['arguments'] if isinstance(call['arguments'], dict) else {}
        msgs.append({'role': 'assistant', 'content': r['content'] or None, 'tool_calls': [{'id': call['id'], 'type': 'function',
                     'function': {'name': name, 'arguments': json.dumps(args, ensure_ascii=False)}}]})
        if name == 'tra_bang':
            res = query(args, rows, columns, m)
        elif name == 'an_hien_cot':
            view = view_change(args, columns)
            res = {'ok': True} if view['hide'] or view['show'] or view['showAll'] else {'loi': 'không nhận ra cột nào'}
        elif name in ('sua_bang', 'soan_tung_dong'):
            found, err = (edit if name == 'sua_bang' else draft)(args, rows, columns, m)
            edits.update({(e['row'], e['col']): e for e in found})
            res = {'loi': err} if err else {'so_o_de_xuat': len(found), 'luu_y': 'mới là đề xuất, chờ người dùng bấm Áp dụng'}
        else:
            res = {'loi': f'không có công cụ {name}'}
        msgs.append({'role': 'tool', 'tool_call_id': call['id'], 'content': json.dumps(res, ensure_ascii=False)[:12000]})
    if edits or view:
        return {'answer': '', 'edits': list(edits.values()), 'view': view, 'model': settings.agent_model}
    fb = fallback_answer(question, rows, columns)
    if fb:
        return {'answer': fb, 'edits': [], 'view': None, 'model': 'code'}
    raise VllmError('V-LLM gọi công cụ quá nhiều lần mà chưa trả lời', 0, '')
