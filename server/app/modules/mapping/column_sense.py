"""Code ĐỌC HIỂU cấu trúc từng cột trước khi AI nối (playbook B0–B2), và đoán cột mẫu cần gì (lấy nguyên, tách, gộp, tính, quy đổi).

Hai việc, đều thuần, đo được, không gọi mạng:
1. `column_card(tên, giá trị)`: "thẻ cột nguồn" — kiểu, cách viết (định dạng ngày, tiền có đơn vị, mã có hình dạng gì), nhãn trong ô
   ("[Mô tả]:", "KPI:"), dấu ngăn chia ô thành các phần cố định ("Miền Bắc | Đặt xe 4 bánh" = 2 phần) kèm giá trị của từng phần.
   Thẻ này đi vào gói gửi AI (AI đọc 2–4 ô đầy đủ + thẻ là hiểu được cách viết của cả cột) và là đầu vào cho bộ so khớp dự phòng.
2. `target_intent(cột mẫu)`: cột mẫu là kết quả tính (số ngày trễ, còn lại, tỷ lệ), gộp nhiều người (đội ngũ), hay một phần của ô.
   `extra_candidates` biến các điều đó thành ứng viên có phép đổi cụ thể (rule tinh-toan, gop-nhieu-cot, tach-theo-nhan, quy-doi-danh-muc,
   chuan-hoa-so, tach-theo-dau) để bộ so khớp bằng luật vẫn làm được khi không có V-LLM, và để AI có sẵn gợi ý đã chạy thử.
"""
from __future__ import annotations

import re
from collections import Counter

from server.app.modules.mapping import transforms as T
from server.app.modules.mapping.fingerprint import norm_col
from server.app.modules.mapping.profile import kind_of
from server.app.modules.mapping.rules.engine import fold, label_marks, parse_any_date, parse_number

DELIMS = (" | ", "|", " - ", " – ", " / ", "; ", ";", ", ")
_MONEY = re.compile(r"^\(?[-+]?\d{1,3}([.,]\d{3})+([.,]\d+)?\)?\s*(đ|vnđ|vnd|₫|usd|\$)?$|^[-+]?\d+\s*(đ|vnđ|vnd|₫|usd|\$)$", re.I)
_PERSON_HEAD = re.compile(r"assignee|reporter|owner|\bpic\b|người|nguoi|phụ trách|phu trach|lead|manager|reviewer|nhân sự|nhan su|hỗ trợ|ho tro|qa\b", re.I)
_NAME_WORD = re.compile(r"^[A-ZÀ-ỸĐ][a-zà-ỹđ]+$")
_VI_CHARS = re.compile(r"[ăâđêôơưàảãáạằẳẵắặầẩẫấậèẻẽéẹềểễếệìỉĩíịòỏõóọồổỗốộờởỡớợùủũúụừửữứựỳỷỹýỵ]", re.I)


def _vals(rows: list[dict], col: str) -> list[str]:
    return [v for v in ((r.get(col) or "").strip() for r in rows) if v]


def looks_person_list(vals: list[str]) -> bool:
    """Ô là tên người (1 hoặc vài tên ngăn bằng , ;): mỗi tên 2–5 từ viết hoa chữ đầu."""
    if not vals:
        return False
    ok = 0
    for v in vals:
        names = [n.strip() for n in re.split(r"[,;]", v) if n.strip()]
        if names and all(2 <= len(n.split()) <= 5 and all(_NAME_WORD.match(w) for w in n.split()) for n in names):
            ok += 1
    return ok / len(vals) >= 0.8


def _shape(v: str) -> str:
    return re.sub(r"\d+", "9", re.sub(r"[^\W\d_]+", "A", v.strip()))


def _date_format(vals: list[str]) -> str | None:
    for fmt, rx in (("YYYY-MM-DD", r"^\d{4}-\d{2}-\d{2}$"), ("DD/MM/YYYY", r"^\d{2}/\d{2}/\d{4}$"), ("YYYY-MM-DD HH:MM", r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}")):
        if vals and sum(1 for v in vals if re.match(rx, v)) / len(vals) >= 0.9:
            return fmt
    return None


def _parts(vals: list[str], depth: int = 0, skip: str = "") -> dict | None:
    """Dấu ngăn chia ô thành SỐ PHẦN CỐ ĐỊNH ở ≥80% ô (khác với câu văn có dấu phẩy): trả dấu, số phần, giá trị mẫu của từng phần."""
    best = None
    for d in DELIMS:
        if skip and (d.strip() == skip.strip()):
            continue
        counts = Counter(len(v.split(d)) for v in vals if d in v)
        hit = sum(counts.values())
        if not vals or hit / len(vals) < 0.8:
            continue
        n, same = counts.most_common(1)[0]
        if n < 2 or n > 6 or same / len(vals) < 0.8:
            continue
        pieces = [[p.strip() for p in v.split(d)] for v in vals if len(v.split(d)) == n]
        if any(sum(len(p) for p in ps) / len(ps) > 60 for ps in zip(*pieces)):
            continue  # phần quá dài: là câu văn có dấu ngăn, không phải cấu trúc
        phan = []
        for i, ps in enumerate(zip(*pieces)):
            ph = {"thu": i + 1, "gia_tri": list(dict.fromkeys(ps))[:6], "kieu": kind_of(list(ps))}
            if depth == 0:
                sub = _parts(list(ps), depth=1, skip=d)
                if sub:
                    ph["chia_tiep"] = sub  # phần này lại chia tiếp: "KM26-MDX - Mùa Đông Xanh" theo " - "
            phan.append(ph)
        cand = {"dau": d, "so_phan": n, "phan": phan}
        if best is None or len(d.strip()) > len(best["dau"].strip()) or (d.startswith(" ") and not best["dau"].startswith(" ")):
            best = cand  # ưu tiên dấu có khoảng trắng (" - ") để không cắt nhầm "KM26-MDX"
        if d.strip() in ("|", "-", "–", "/"):
            break
    return best


def column_card(header: str, vals_all: list[str]) -> dict:
    """Thẻ cột nguồn: kiểu và CÁCH VIẾT của giá trị, đo trên toàn cột (không gửi AI cả cột, chỉ gửi thẻ + vài ô đầy đủ)."""
    vals = [v.strip() for v in vals_all if v and v.strip()]
    card: dict = {"kieu": kind_of(vals)}
    if not vals:
        return card
    if card["kieu"] == "date":
        card["dinh_dang_ngay"] = _date_format(vals) or "nhiều dạng"
    elif sum(1 for v in vals if _MONEY.match(v)) / len(vals) >= 0.8:
        card["kieu"] = "tien"
        card["don_vi"] = Counter((re.search(r"(đ|vnđ|vnd|₫|usd|\$)\s*$", v, re.I) or [None, ""])[1] or "" for v in vals).most_common(1)[0][0] or None
    elif looks_person_list(vals) or (_PERSON_HEAD.search(header) and looks_person_list(vals[: max(1, len(vals))])):
        card["kieu"] = "nguoi"
        if any(re.search(r"[,;]", v) for v in vals):
            card["nhieu_nguoi_trong_o"] = True
    labs: Counter = Counter()
    for v in vals:
        for lab in dict.fromkeys(fold(m[2]) for m in label_marks(v)):
            labs[lab] += 1
    named = {}
    for v in vals:
        for m in label_marks(v):
            named.setdefault(fold(m[2]), m[2])
    labels = [[named[k], n] for k, n in labs.most_common(10) if n >= 2 or len(vals) == 1]
    if len(labels) >= 2:
        card["nhan_trong_o"] = labels  # [nhãn, số ô có nhãn]
        card["kieu"] = "van_ban_co_nhan"
        missing = [lab for lab, n in labels if n < len(vals)]
        if missing:
            card["nhan_thieu_o_mot_so_dong"] = missing
    elif card["kieu"] in ("text", "code", "list"):
        parts = _parts(vals)
        if parts:
            card["chia_phan"] = parts
        m = Counter(re.search(r"\(([^()]{1,20})\)\s*$", v).group(1) for v in vals if re.search(r"\(([^()]{1,20})\)\s*$", v))
        tail = bool(m and sum(m.values()) / len(vals) >= 0.8)
        if tail:
            card["duoi_ngoac"] = [k for k, _ in m.most_common(5)]  # "(Khẩn)", "(Thường)" ở cuối ô
        heads = [re.sub(r"\s*\([^()]{1,20}\)\s*$", "", v) if tail else v for v in vals]
        shapes = Counter(_shape(v) for v in heads)
        top, n = shapes.most_common(1)[0]
        if n / len(vals) >= 0.8 and len(top) <= 40 and " " not in top:
            card["hinh_dang"] = top + (" (A)" if tail else "")  # mọi ô cùng một dạng mã: A-A-A-9-9 (A)
            card["vi_du_ma"] = heads[0]
    if card["kieu"] not in ("date", "tien", "van_ban_co_nhan"):
        letters = [v for v in vals if re.search(r"[A-Za-zÀ-ỹ]", v)]
        if len(letters) >= 2:
            up = sum(1 for v in letters if v == v.upper()) / len(letters)
            lo = sum(1 for v in letters if v == v.lower()) / len(letters)
            if up >= 0.8:
                card["kieu_chu"] = "viết HOA toàn bộ"
            elif lo >= 0.8 and not any("@" in v for v in letters):
                card["kieu_chu"] = "viết thường toàn bộ"
        digs = [re.sub(r"\D", "", v) for v in vals]
        if sum(1 for v, d in zip(vals, digs) if re.fullmatch(r"[+\d][\d\s.\-()]+", v) and 9 <= len(d) <= 12) / len(vals) >= 0.8:
            card["kieu"] = "so_dien_thoai"
            if len({_phone_shape(v) for v in vals}) > 1:
                card["so_dien_thoai_nhieu_kieu"] = "cùng một cột nhưng viết khác nhau (dấu cách, dấu gạch, +84…)"
        elif sum(1 for v in vals if re.fullmatch(r"[\w.+-]+@[\w-]+\.[\w.-]+", v)) / len(vals) >= 0.8:
            card["kieu"] = "email"
            if any(v != v.lower() for v in vals):
                card["kieu_chu"] = "có chữ hoa (email chuẩn viết thường)"
    avg = sum(map(len, vals)) / len(vals)
    if avg > 80:
        card["do_dai_tb"] = round(avg)
    return card


def _phone_shape(v: str) -> str:
    return re.sub(r"\d", "9", v.strip())


# ---------------- cột mẫu cần gì ----------------

_W = lambda *ws: re.compile(r"(^| )(" + "|".join(ws) + r")( |$)")  # noqa: E731
_DAYS = _W("so ngay", "ngay tre", "tre", "tre han", "qua han", "cham", "lech", "con lai", "days", "overdue", "delay", "remaining")
_REMAIN = _W("con lai", "remaining", "con", "du")
_RATIO = _W("ty le", "ti le", "phan tram", "ratio", "rate", "pct", "percent")
_TEAM = _W("doi ngu", "nhom", "team", "thanh vien", "cac nguoi", "nguoi lien quan", "members", "ekip", "to")
_DEADLINE = _W("han", "sla", "deadline", "due", "ket thuc", "het han", "han chot", "end")
_ACTUAL = _W("xong", "hoan thanh", "xu ly xong", "thuc te", "done", "resolved", "closed", "dong", "finish", "completed")
_START = _W("bat dau", "tiep nhan", "tao", "start", "created", "mo")
_APPROVED = _W("duyet", "duoc duyet", "ke hoach", "budget", "ngan sach", "phan bo", "planned")
_SPENT = _W("da chi", "giai ngan", "thuc chi", "spent", "chi tieu", "su dung", "actual")


def target_intent(name: str) -> dict:
    n = norm_col(name)
    out = {}
    if _RATIO.search(n) or "%" in name:
        out["tinh"] = "ty_le"
    elif _DAYS.search(n) and ("ngay" in n or "day" in n or "han" in n):
        out["tinh"] = "so_ngay_con_lai" if _REMAIN.search(n) and not _W("tre", "qua han", "cham").search(n) else "so_ngay_tre"
    elif _REMAIN.search(n) and not _W("ngay").search(n):
        out["tinh"] = "con_lai"
    if _TEAM.search(n):
        out["gop_nguoi"] = True
    return out


def _cands_mod():
    from server.app.modules.mapping.ai_matcher import Candidate  # vòng import: ai_matcher dùng module này
    return Candidate


def _date_cols(headers, rows) -> list[str]:
    return [h for h in headers if (v := _vals(rows, h)) and sum(1 for x in v if parse_any_date(x)) / len(v) >= 0.9]


def _money_cols(headers, rows) -> list[str]:
    out = []
    for h in headers:
        v = _vals(rows, h)
        if v and sum(1 for x in v if parse_number(x) is not None) / len(v) >= 0.9 and not _date_cols([h], rows):
            out.append(h)
    return out


def _pick(cols: list[str], rx, avoid: set[str] = frozenset()) -> str | None:
    hits = [c for c in cols if rx.search(norm_col(c)) and c not in avoid]
    return hits[0] if hits else None


DEFAULT_LOOKUP_KEYS = None


def _lookup_keys() -> set[str]:
    global DEFAULT_LOOKUP_KEYS
    if DEFAULT_LOOKUP_KEYS is None:
        from server.app.modules.mapping.rules import get_rule
        from server.app.modules.mapping.rules.engine import parse_table
        r = get_rule("quy-doi-danh-muc")
        dflt = next((p["default"] for p in r.params if p["name"] == "bang"), "") if r else ""
        DEFAULT_LOOKUP_KEYS = {fold(k) for k in parse_table(dflt)}
    return DEFAULT_LOOKUP_KEYS


def lookup_fit(vals: list[str]) -> float:
    """Tỉ lệ giá trị khác nhau của cột nằm trong từ điển trạng thái / mức độ chuẩn (Open, In Progress, Critical…)."""
    d = list(dict.fromkeys(fold(v) for v in vals if v))
    return sum(1 for v in d if v in _lookup_keys()) / len(d) if d else 0.0


def extra_candidates(col, headers: list[str], rows: list[dict]) -> list:
    """Ứng viên có phép đổi cụ thể mà so tên + giá trị đơn thuần không thấy: tính, gộp người, tiền, quy đổi danh mục."""
    Candidate = _cands_mod()
    intent = target_intent(col.name)
    out = []
    n = norm_col(col.name)
    dates = _date_cols(headers, rows)
    if intent.get("tinh") in ("so_ngay_tre", "so_ngay_con_lai") and dates:
        dl = _pick(dates, _DEADLINE)
        if intent["tinh"] == "so_ngay_tre":
            act = _pick(dates, _ACTUAL, {dl} if dl else set())
            if dl and act:
                out.append(Candidate(act, 0.78, f"Cột mẫu là số ngày trễ: lấy “{act}” trừ “{dl}” (hiệu hai ngày, dòng chưa có ngày thì để trống)",
                                     {"kind": "rule", "rule": "tinh-toan", "args": {"bieu_thuc": "{0} - {1}"}, "_sources": [act, dl]}))
        elif dl:
            out.append(Candidate(dl, 0.72, f"Cột mẫu là số ngày còn lại: lấy “{dl}” trừ hôm nay",
                                 {"kind": "rule", "rule": "tinh-toan", "args": {"bieu_thuc": "{0} - today"}}))
    money = _money_cols(headers, rows)
    if intent.get("tinh") in ("con_lai", "ty_le") and len(money) >= 2:
        ap, sp = _pick(money, _APPROVED, set()), None
        sp = _pick(money, _SPENT, {ap} if ap else set())
        if ap and sp:
            expr = "{0} - {1}" if intent["tinh"] == "con_lai" else "{1} / {0}"
            what = "còn lại = duyệt − đã chi" if intent["tinh"] == "con_lai" else "tỷ lệ = đã chi / duyệt (số thập phân, chia 0 ra 0)"
            out.append(Candidate(ap, 0.78, f"Cột mẫu là {what}: tính từ “{ap}” và “{sp}”",
                                 {"kind": "rule", "rule": "tinh-toan", "args": {"bieu_thuc": expr}, "_sources": [ap, sp]}))
    if intent.get("gop_nguoi"):
        people = [h for h in headers if _PERSON_HEAD.search(h) and looks_person_list(_vals(rows, h))]
        if len(people) >= 2:
            ex = [e for e in getattr(col, "examples", []) or [] if e]
            listed = any(re.search(r"\S\s*[,;]\s*\S", e) for e in ex)  # ví dụ của mẫu là danh sách nhiều tên
            sep = next((m.group(0).strip() + " " for e in ex if (m := re.search(r"\s*[,;]\s*", e))), ", ")
            out.append(Candidate(people[0], 0.9 if listed else 0.8,
                                 f"Cột mẫu là một nhóm người: gộp {', '.join(people)} (bỏ ô trống và tên lặp)" + ("; ví dụ của mẫu là danh sách nhiều tên" if listed else ""),
                                 {"kind": "rule", "rule": "gop-nhieu-cot", "args": {"dau": sep}, "_sources": people}))
    for h in headers:
        v = _vals(rows, h)
        if not v or intent.get("tinh"):  # cột mẫu là kết quả tính: không lấy nguyên một cột tiền
            continue
        hn = norm_col(h)
        shared = set(hn.split()) & set(n.split()) - {"so", "cua", "va", "ngay", "da", "vnd", "tien"}
        same_name = hn == n or hn in n or n in hn or len(shared) >= 2 \
            or bool(_SPENT.search(hn) and _SPENT.search(n)) or bool(_APPROVED.search(hn) and _APPROVED.search(n) and not _SPENT.search(n))
        if same_name and sum(1 for x in v if _MONEY.match(x)) / len(v) >= 0.8:
            out.append(Candidate(h, 0.8, f"“{h}” là tiền có đơn vị/dấu ngăn nghìn ({v[0]}): đổi thành số thuần",
                                 {"kind": "rule", "rule": "chuan-hoa-so", "args": {}}))
    return out + shape_candidates(col, headers, rows) + week_label_candidates(col, headers, rows) + datepart_candidates(col, headers, rows) + namepart_candidates(col, headers, rows) + join_hint_candidates(col, headers, rows) + prefix_candidates(col, headers, rows) + reading_candidates(col, headers, rows)


_PCT = re.compile(r"^-?\d+([.,]\d+)?\s*%$")
_PAREN = re.compile(r"^[^()]+?\s*\([^()]+\)\s*$")
_PHONE_W = re.compile(r"(^| )(sdt|dien thoai|so dien thoai|phone|mobile|hotline|tel)( |$)")
_STOP = {"so", "cua", "va", "kh", "ngay", "da", "vnd", "tien", "ma"}


_READ_NAME = re.compile(r"(\(ai\)|\bai\b|tom tat|phan loai|nhom van de|van de chinh|chu de|cam xuc|sentiment|summary|category|topic|nhan xet|y chinh|danh gia chung)")
_SCORE_NAME = re.compile(r"(diem|score|rating|sao|muc do hai long)")


def free_text_cols(headers: list[str], rows: list[dict]) -> list[str]:
    """Cột chữ tự do (bình luận, phản hồi, mô tả): ô dài, hầu hết khác nhau, nhiều từ."""
    out = []
    for h in headers:
        v = _vals(rows, h)
        if len(v) < 2:
            continue
        avg = sum(len(x) for x in v) / len(v)
        words = sum(len(x.split()) for x in v) / len(v)
        if avg >= 30 and words >= 6 and len(set(v)) >= 0.8 * len(v) and kind_of(v) == "text":
            out.append(h)
    return out


def reading_candidates(col, headers: list[str], rows: list[dict]) -> list:
    """Cột mẫu cần AI ĐỌC chữ tự do (phân loại vấn đề, tóm tắt phản hồi, cột "(AI)"): ứng viên kiểu ai trên cột bình luận dài nhất."""
    n = fold(col.name)
    if not _READ_NAME.search(n) or _SCORE_NAME.search(n) and "(ai)" not in n:
        return []
    if re.search(r"(hai long|satisf)", n) and any(_SCORE_NAME.search(fold(h)) and kind_of(_vals(rows, h)) == "number" for h in headers):
        return []  # mức hài lòng mà nguồn có cột điểm: tính trung bình + gắn nhãn theo ngưỡng, không cần AI đọc chữ
    texts = free_text_cols(headers, rows)
    if not texts:
        return []
    Candidate = _cands_mod()
    best = max(texts, key=lambda h: sum(len(x) for x in _vals(rows, h)))
    task = "tom_tat" if re.search(r"(tom tat|summary|y chinh|nhan xet)", n) else "phan_loai"
    labels = list(getattr(col, "allowed", None) or [])
    if task == "phan_loai" and not labels:
        ex = [e for e in getattr(col, "examples", []) or [] if e and len(e) <= 40]
        labels = list(dict.fromkeys(x.strip() for e in ex for x in re.split(r"\s*;\s*", e) if x.strip()))
    what = "tóm tắt" if task == "tom_tat" else "phân loại"
    return [Candidate(best, 0.62, f"Cột mẫu cần {what} nội dung: AI đọc chữ trong “{best}” từng dòng",
                      {"kind": "ai", "task": task, "labels": labels[:12], "target": col.name})]


def header_hints(name: str) -> list[str]:
    """Điều tên cột mẫu đã nói sẵn trong ngoặc: đơn vị, dạng ngày, danh sách nhãn được phép. Gửi cho AI như gợi ý đọc tiêu đề."""
    out = []
    for g in re.findall(r"\(([^()]*)\)", name or ""):
        g = g.strip()
        if re.fullmatch(r"(?i)(vnđ|vnd|đ|₫|usd|triệu|tỷ|nghìn|k)", g):
            out.append(f"Số thuần, đơn vị “{g}” đã nằm ở tên cột nên không viết kèm trong ô")
        elif re.search(r"(?i)\b(Qn|Wnn)\b", g) or re.fullmatch(r"(?i)(mm/yyyy|yyyy-mm|Tnn|nn)", g):
            out.append(f"Kỳ ghi đúng dạng {g} (n/nn = số, yyyy = năm)")
        elif re.search(r"(?i)\b(dd|mm|yy|yyyy)\b", g):
            out.append(f"Ngày ghi đúng dạng {g}")
        elif "/" in g and 2 <= len(g.split("/")) <= 8 and all(0 < len(x.strip()) <= 30 for x in g.split("/")):
            out.append("Chỉ được là một trong các nhãn: " + ", ".join(x.strip() for x in g.split("/")))
    return out


def shape_candidates(col, headers: list[str], rows: list[dict]) -> list:
    """Đổi dạng nhỏ mà tên + giá trị đơn thuần không thấy: số điện thoại, email viết thường, tên viết hoa, phần trước/trong ngoặc."""
    Candidate = _cands_mod()
    out = []
    n = norm_col(col.name)
    toks = set(n.split()) - _STOP
    for h in headers:
        v = _vals(rows, h)
        if not v:
            continue
        hn = norm_col(h)
        related = hn == n or hn in n or n in hn or bool(set(hn.split()) & toks)
        if _PHONE_W.search(n) and _PHONE_W.search(hn):
            digs = [re.sub(r"\D", "", x) for x in v]
            if sum(1 for d in digs if 9 <= len(d) <= 12) / len(v) >= 0.8 and any(re.search(r"\D", x) for x in v):
                out.append(Candidate(h, 0.88, f"“{h}” viết nhiều kiểu ({v[0]}); đưa về 10 số bắt đầu bằng 0", {"kind": "rule", "rule": "chuan-hoa-sdt", "args": {}}))
        if ("email" in n or re.search(r"(^| )mail( |$)", n)) and related and any(x != x.lower() for x in v):
            out.append(Candidate(h, 0.86, f"“{h}” có chữ hoa ({v[0]}); email chuẩn viết thường", {"kind": "rule", "rule": "chuan-hoa-chu", "args": {"kieu": "thuong"}}))
        letters = [x for x in v if re.search(r"[A-Za-zÀ-ỹ]", x)]
        if _NAME_W.search(n) and related and letters and sum(1 for x in letters if x == x.upper()) / len(letters) >= 0.8 \
                and not (_CODE_W.search(hn) or any(ch.isdigit() for ch in v[0])):
            out.append(Candidate(h, 0.86, f"“{h}” viết hoa toàn bộ ({v[0].strip()}); tên người chuẩn viết hoa chữ cái đầu", {"kind": "rule", "rule": "chuan-hoa-chu", "args": {"kieu": "viet_hoa_dau_tu"}}))
        if sum(1 for x in v if _PAREN.match(x)) / len(v) >= 0.8 and not _CODE_W.search(hn):
            inside = {w for x in v for w in norm_col(re.search(r"\(([^()]+)\)", x).group(1)).split()}
            if ("email" in n or re.search(r"(^| )mail( |$)", n)) and all("@" in re.search(r"\(([^()]+)\)", x).group(1) for x in v):
                out.append(Candidate(h, 0.9, f"“{h}” dạng “Tên (email)” ({v[0]}); email nằm trong ngoặc",
                                     {"kind": "rule", "rule": "tach-theo-ngoac", "args": {"vi_tri": "2"}}))
            elif _NAME_W.search(n) or _PERSON_HEAD.search(col.name):
                out.append(Candidate(h, 0.88 if _PERSON_HEAD.search(h) else 0.7, f"“{h}” dạng “Tên (Chi tiết)” ({v[0]}); lấy phần trước ngoặc",
                                     {"kind": "rule", "rule": "tach-theo-ngoac", "args": {"vi_tri": "1"}}))
            elif toks & inside:
                out.append(Candidate(h, 0.86, f"“{h}” dạng “Tên (Chi tiết)” ({v[0]}); phần trong ngoặc trùng nghĩa cột mẫu",
                                     {"kind": "rule", "rule": "tach-theo-ngoac", "args": {"vi_tri": "2"}}))
    return out


# ---------- cột tự sinh, quý/tháng/tuần từ ngày, tách họ tên ----------
_STT = {"stt", "so thu tu", "tt", "no", "#"}
_TODAY = re.compile(r"^(ngay (lap|xuat|in)( bao cao)?|ngay bao cao|ngay xuat bao cao)$")
_DATE_FMT = {"dd/mm/yyyy": "%d/%m/%Y", "yyyy-mm-dd": "%Y-%m-%d", "dd-mm-yyyy": "%d-%m-%Y", "mm/dd/yyyy": "%m/%d/%Y", "dd/mm/yy": "%d/%m/%y"}


def auto_transform(col) -> dict | None:
    """Cột mẫu mà dữ liệu nguồn không có và không thể có: STT (số thứ tự dòng), ngày lập báo cáo (hôm nay)."""
    n = norm_col(re.sub(r"\([^)]*\)", " ", col.name))
    if n in _STT:
        return {"kind": "auto", "what": "stt"}
    if _TODAY.match(n):
        fmt = "%d/%m/%Y"
        for g in re.findall(r"\(([^()]*)\)", col.name):
            if g.strip().lower() in _DATE_FMT:
                fmt = _DATE_FMT[g.strip().lower()]
        ex = next((e for e in getattr(col, "examples", []) or [] if e), "")
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", ex):
            fmt = "%Y-%m-%d"
        return {"kind": "auto", "what": "today", "fmt": fmt}
    return None


def target_date_fmt(col) -> str | None:
    """Dạng ngày mẫu muốn: ghi trong ngoặc ở tên cột (dd/mm/yyyy, yyyy-mm-dd…) hoặc suy từ dòng ví dụ."""
    for g in re.findall(r"\(([^()]*)\)", col.name):
        if g.strip().lower() in _DATE_FMT:
            return _DATE_FMT[g.strip().lower()]
    for e in getattr(col, "examples", []) or []:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", e or ""):
            return "%Y-%m-%d"
        if re.fullmatch(r"\d{2}/\d{2}/\d{4}", e or ""):
            return "%d/%m/%Y"
        if re.fullmatch(r"\d{2}-\d{2}-\d{4}", e or ""):
            return "%d-%m-%Y"
    return None


_PERIOD_WORDS = (("quy", "quarter"), ("thang", "month"), ("tuan", "week"))
_PERIOD_EX = {
    "quarter": [(r"Q\d\s*/\s*\d{4}", "Q<q>/<y>"), (r"Q\d\s*-\s*\d{4}", "Q<q>-<y>"), (r"\d{4}\s*-\s*Q\d", "<y>-Q<q>"), (r"Quý \d\s*/\s*\d{4}", "Quý <q>/<y>"),
                (r"Quý \d\s*-\s*\d{4}", "Quý <q>-<y>"), (r"Quý \d", "Quý <q>"), (r"Q\d", "Q<q>"), (r"\d", "<q>")],
    "month": [(r"\d{1,2}\s*/\s*\d{4}", "<mm>/<y>"), (r"\d{4}\s*-\s*\d{2}", "<y>-<mm>"), (r"Tháng \d+", "Tháng <m>"), (r"T\d+", "T<m>"), (r"\d{2}", "<mm>"), (r"\d{1,2}", "<m>")],
    "week": [(r"W\d+", "W<w>"), (r"Tuần \d+", "Tuần <w>"), (r"\d+", "<w>")],
}


def _period_template(part: str, examples: list[str]) -> str | None:
    ex = next((e.strip() for e in examples or [] if e and e.strip()), "")
    for pat, tpl in _PERIOD_EX[part]:
        if ex and re.fullmatch(pat, ex):
            if part == "month" and tpl == "<mm>" and not ex.startswith("0") and len(ex) == 2 and int(ex) > 9:
                return "<m>"
            return tpl
    return None


_WEEK_COL = re.compile(r"^(tuan|week|w|ky|ky tuan)\s*(\d{1,2})$")
_WEEK_TAG = re.compile(r"(?i)(\[\s*W\s*\d{1,2}\s*\]|\bTuần\s*\d{1,2}\s*:)")


def week_label_candidates(col, headers: list[str], rows: list[dict]) -> list:
    """Cột mẫu "Tuần 1".."Tuần n" và nguồn có ô nhật ký gắn nhãn kỳ ([W1] … ; [W2] … hoặc "Tuần 1: …"): lấy đúng phần của kỳ đó (Rule-08)."""
    Candidate = _cands_mod()
    m = _WEEK_COL.match(norm_col(col.name))
    if not m:
        return []
    out = []
    for h in headers:
        v = _vals(rows, h)
        if v and sum(1 for x in v if len(_WEEK_TAG.findall(x)) >= 2) / len(v) >= 0.6:
            out.append(Candidate(h, 0.98, f"“{h}” là nhật ký gắn nhãn kỳ ({v[0][:40]}…); lấy phần của kỳ W{int(m.group(2))}",
                                 {"kind": "rule", "rule": "phan-bo-theo-tuan", "args": {"ky": f"W{int(m.group(2))}"}}))
    return out


def datepart_candidates(col, headers: list[str], rows: list[dict]) -> list:
    """Cột mẫu là quý/tháng/tuần của một cột ngày trong nguồn."""
    Candidate = _cands_mod()
    n = norm_col(col.name)
    if re.search(r"(^| )(ngay|date)( |$)", n) or _WEEK_COL.match(n):
        return []
    part = next((p for w, p in _PERIOD_WORDS if re.search(rf"(^| ){w}( |$)", n)), None)
    if not part:
        return []
    tpl = _period_template(part, getattr(col, "examples", []) or [])
    if tpl is None:  # dạng ghi ngay trong tên cột: "Quý (Qn/yyyy)", "Tháng (mm/yyyy)", "Tuần (Wnn)"
        for g in re.findall(r"\(([^()]*)\)", col.name):
            if re.search(r"(?i)Qn|Wnn|yyyy|mm|nn", g) and not re.search(r"(?i)dd", g):
                tpl = re.sub(r"(?i)yyyy", "<y>", g.strip())
                tpl = re.sub(r"Qn", "Q<q>", tpl); tpl = re.sub(r"Wnn", "W<w>", tpl)
                tpl = re.sub(r"(?i)mm", "<mm>", tpl); tpl = re.sub(r"Tnn", "T<m>", tpl)
                if tpl == "nn" or tpl == "n":
                    tpl = {"quarter": "<q>", "month": "<m>", "week": "<w>"}[part]
                break
    if tpl is None:
        tpl = {"quarter": "Q<q>", "month": "<m>", "week": "W<w>"}[part]
    toks = set(n.split()) - _STOP - {w for w, _ in _PERIOD_WORDS}
    out = []
    for h in headers:
        v = _vals(rows, h)
        if not v or sum(1 for x in v if parse_any_date(x)) / len(v) < 0.8 or all(re.fullmatch(r"\d+(\.\d+)?", x) for x in v):
            continue
        related = bool(set(norm_col(h).split()) & toks)
        out.append(Candidate(h, 0.9 if related else 0.7, f"Lấy {'quý' if part == 'quarter' else 'tháng' if part == 'month' else 'tuần'} từ ngày “{h}” ({v[0]})",
                             {"kind": "pipeline", "steps": [{"op": "datepart", "part": part, "template": tpl}]}))
    return out


def namepart_candidates(col, headers: list[str], rows: list[dict]) -> list:
    """Cột mẫu là Họ / Tên đệm / Tên, nguồn có cột họ tên đầy đủ."""
    Candidate = _cands_mod()
    n = norm_col(col.name)
    part = {"ho": "ho", "ten": "ten", "ten dem": "dem", "dem": "dem", "ho dem": "ho_dem", "ho va dem": "ho_dem", "ho va ten dem": "ho_dem"}.get(n)
    if not part:
        return []
    out = []
    for h in headers:
        v = _vals(rows, h)
        hn = norm_col(h)
        if not v or any(ch.isdigit() for x in v for ch in x) or sum(1 for x in v if len(x.split()) >= 2) / len(v) < 0.9:
            continue
        full = bool(re.search(r"(^| )(ho ten|ho va ten|full name|fullname|ten day du|ten khach hang|ten nguoi)( |$)", hn)) or hn in ("ten", "name")
        if full:
            out.append(Candidate(h, 0.9, f"“{h}” là họ tên đầy đủ ({v[0]}); lấy phần {col.name.lower()}", {"kind": "pipeline", "steps": [{"op": "namepart", "part": part}]}))
    return out


def join_hint_candidates(col, headers: list[str], rows: list[dict]) -> list:
    """Tên cột mẫu ghi cách ghép trong ngoặc, vd "Chiến dịch (Mã - Tên)": ghép hai cột nguồn tương ứng bằng dấu đó."""
    Candidate = _cands_mod()
    m = re.search(r"\(([^()]+?)\s*([-–+&/])\s*([^()]+)\)", col.name)
    if not m:
        return []
    segs, sep = [m.group(1).strip(), m.group(3).strip()], m.group(2)
    base = set(norm_col(re.sub(r"\([^)]*\)", " ", col.name)).split()) - _STOP
    pick = []
    for sg in segs:
        st = set(norm_col(sg).split())
        scored = sorted(((len(set(norm_col(h).split()) & base), h) for h in headers
                         if _vals(rows, h) and st <= set(norm_col(h).split())), key=lambda x: (-x[0], x[1]))
        if not scored or (len(scored) > 1 and scored[0][0] == scored[1][0]):
            return []
        pick.append(scored[0][1])
    if pick[0] == pick[1]:
        return []
    return [Candidate(pick[0], 0.86, f"Tên cột mẫu ghi “{m.group(0)[1:-1]}”: ghép “{pick[0]}” và “{pick[1]}” bằng “ {sep} ”",
                      {"kind": "join", "sep": f" {sep} ", "_sources": pick})]


def _shape_of(v: str) -> str:
    return re.sub(r"[A-Za-zÀ-ỹ]", "a", re.sub(r"\d", "9", v))


def prefix_candidates(col, headers: list[str], rows: list[dict]) -> list:
    """Các ví dụ của mẫu cùng bắt đầu bằng một chữ cố định (vd "KM26-") rồi tới giá trị có hình dạng như một cột nguồn: thêm chữ cố định đó."""
    Candidate = _cands_mod()
    ex = [e.strip() for e in getattr(col, "examples", []) or [] if e and e.strip()]
    if len(ex) < 2 or getattr(col, "allowed", None):
        return []
    pre = ex[0]
    for e in ex[1:]:
        k = 0
        while k < min(len(pre), len(e)) and pre[k] == e[k]:
            k += 1
        pre = pre[:k]
    while pre and pre[-1].isalnum():  # lùi về ranh giới (dấu - / khoảng trắng) để không cắt giữa số
        pre = pre[:-1]
    if len(pre) < 2:
        return []
    rest = [e[len(pre):] for e in ex]
    toks = set(norm_col(col.name).split()) - _STOP
    out = []
    for h in headers:
        v = _vals(rows, h)
        if not v or any(e in set(v) for e in ex) or {_shape_of(x) for x in v} != {_shape_of(x) for x in rest}:
            continue
        related = bool(set(norm_col(h).split()) & toks) or norm_col(h) in norm_col(col.name)
        out.append(Candidate(h, 0.88 if related else 0.7, f"Ví dụ mẫu đều bắt đầu bằng “{pre}” rồi tới giá trị như “{h}” ({v[0]}): thêm “{pre}” phía trước",
                             {"kind": "pipeline", "steps": [{"op": "template", "text": pre + "{0}"}]}))
    return out


def lookup_transform(col, src_vals: list[str]) -> dict | None:
    """Cột nguồn là nhãn tiếng Anh trong từ điển chuẩn, cột mẫu đặt tên tiếng Việt và không có danh sách riêng: đổi theo từ điển."""
    if col.allowed or not src_vals or not _VI_CHARS.search(col.name):
        return None
    if len(set(src_vals)) > 15 or lookup_fit(src_vals) < 0.6:
        return None
    return {"kind": "rule", "rule": "quy-doi-danh-muc", "args": {}}


_CODE_W = re.compile(r"(^| )(ma|code|id|key|so hieu)( |$)")
_NAME_W = re.compile(r"(^| )(ten|name|tieu de|title)( |$)")


def _seg_names(header: str, n: int) -> list[str]:
    """'Chiến dịch & Kênh' -> ['Chiến dịch', 'Kênh'] nếu tên cột liệt kê đúng n phần theo thứ tự."""
    segs = [x for x in re.split(r"\s*(?:&|\+|/|,|\bvà\b|\band\b)\s*", header) if x.strip()]
    return segs if len(segs) == n else []


def _part_values(rows: list[dict], h: str, d: str, k: int) -> list[str]:
    out = []
    for r in rows:
        ps = [x.strip() for x in (r.get(h) or "").split(d)]
        if len(ps) >= k:
            out.append(ps[k - 1])
    return out


def reformat_candidates(col, headers: list[str], rows: list[dict]) -> list:
    """Ví dụ của mẫu là một dạng viết lại của mã nguồn (ví dụ là kỳ trước nên không trùng dòng nào): học khuôn từ ví dụ (alignment.synth_reformat)."""
    from server.app.modules.mapping.alignment import synth_reformat
    Candidate = _cands_mod()
    ex = [e for e in getattr(col, "examples", []) or [] if e]
    if len(ex) < 2 or getattr(col, "allowed", None) or getattr(col, "kind", "text") != "text":
        return []
    if sum(1 for e in ex if parse_any_date(e) or parse_number(e) is not None) >= len(ex) / 2:
        return []  # ví dụ là ngày / số: phép đổi ngày, chuẩn hóa số lo, không "học khuôn"
    out = []
    for h in headers:
        v = _vals(rows, h)
        if not v or any(e in set(v) for e in ex) or sum(1 for x in v if parse_any_date(x)) / len(v) >= 0.5:
            continue
        sr = synth_reformat(ex, v)
        if sr:
            out.append(Candidate(h, 0.8, sr["reason"], {"kind": "rule", "rule": "doi-dang-ma", "args": {"mau": sr["pattern"], "khuon": sr["template"]}}))
    return out


def part_candidates(col, headers: list[str], rows: list[dict], cards: dict[str, dict]) -> list:
    """Ô chia phần cố định (A | B, có thể chia tiếp "Mã - Tên | Kênh"): mỗi phần là một ứng viên. Điểm cao khi tên cột nguồn liệt kê
    các phần ("Chiến dịch & Kênh") và phần đó trùng nghĩa cột mẫu, hoặc giá trị phần chứa từ của tên cột mẫu; không thì chỉ là gợi ý yếu."""
    Candidate = _cands_mod()
    out = []
    n = norm_col(col.name)
    nt = set(n.split()) - {"cua", "va", "so"}
    for h, c in cards.items():
        p = c.get("chia_phan")
        if not p:
            continue
        segs = _seg_names(h, p["so_phan"])
        ex = [norm_col(e) for e in getattr(col, "examples", []) or [] if e and not getattr(col, "allowed", None)]
        for ph in p["phan"]:
            words = " ".join(norm_col(x) for x in ph["gia_tri"])
            base = 0.45 + (0.1 if len(nt & set(words.split())) >= 2 else 0)  # tiếng Việt: một âm tiết trùng ("hóa") chưa nói gì
            allv = {norm_col(v) for v in _part_values(rows, h, p["dau"], ph["thu"])}
            hit = sum(1 for e in ex if e in allv)
            if len(ex) >= 2 and hit >= 2:
                base = 0.92  # ví dụ của mẫu nằm đúng trong phần này của ô
            elif ex and hit:
                base = max(base, 0.75)
            seg = segs[ph["thu"] - 1] if segs else ""
            if seg and (len(set(norm_col(seg).split()) & nt) >= 2 or set(norm_col(seg).split()) <= nt):
                base = max(base, 0.72)
            label = f"Phần {ph['thu']} của “{h}”" + (f" (“{seg}”)" if seg else "") + f" tách theo “{p['dau'].strip()}”"
            sub = ph.get("chia_tiep")
            whole = base - (0.08 if sub and (_CODE_W.search(n) or _NAME_W.search(n)) else 0)
            out.append(Candidate(h, round(whole, 3), f"{label}: {', '.join(ph['gia_tri'][:3])}",
                                 {"kind": "rule", "rule": "tach-theo-dau", "args": {"dau": p["dau"], "phan": str(ph["thu"])}}))
            if not sub:
                continue
            for sp in sub["phan"]:
                fit = (0.08 if _CODE_W.search(n) and sp["kieu"] == "code" else 0) + (0.08 if _NAME_W.search(n) and sp["kieu"] == "text" else 0)
                if not fit:
                    continue
                out.append(Candidate(h, round(base + fit, 3), f"{label}, rồi tách tiếp theo “{sub['dau'].strip()}” lấy phần {sp['thu']}: {', '.join(sp['gia_tri'][:3])}",
                                     {"kind": "pipeline", "steps": [{"op": "split", "sep": p["dau"], "index": ph["thu"]},
                                                                    {"op": "split", "sep": sub["dau"], "index": sp["thu"]}, {"op": "trim"}]}))
    return out


def date_target(col) -> bool:
    n = norm_col(col.name)
    return col.kind == "date" or bool(re.search(r"(^| )(ngay|han|date|deadline|due)( |$)", n)) and not target_intent(col.name).get("tinh")


__all__ = ["auto_transform", "target_date_fmt", "header_hints", "shape_candidates", "column_card", "target_intent", "extra_candidates", "lookup_transform", "part_candidates", "lookup_fit", "date_target", "T"]
