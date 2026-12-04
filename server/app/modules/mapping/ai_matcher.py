"""Propose "template column <- file column" links for ANY source file and report template.
Step 2 = no LLM: exact name -> synonym groups -> fuzzy name -> value/type evidence. Code decides and explains;
the user approves. Output also carries a before->after preview built with transforms.py."""
import re
from datetime import datetime
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from server.app.modules.mapping import alignment as AL
from server.app.modules.mapping import column_sense as U
from server.app.modules.mapping import transforms as T
from server.app.modules.mapping.fingerprint import norm_col
from server.app.modules.mapping.profile import CLOSED_MAX as PROFILE_CLOSED_MAX, distribution, kind_of
from server.app.modules.mapping.template_reader import TemplateColumn, TemplateSchema

OK_AT, WARN_AT = 0.85, 0.5
SAMPLE_ROWS = 3
_EMAIL = re.compile(r"^[\w.+-]+@[\w-]+\.[\w.-]+$")
_DMY = re.compile(r"^\d{2}/\d{2}/\d{4}$")

# (weight, normalised names). A shared group = same meaning; weight < OK_AT when the group is loose.
GROUPS: list[tuple[float, set[str]]] = [
    (0.88, {"ma", "ma da", "ma du an", "ma cv", "ma cong viec", "project code", "project id", "project key", "issue key", "key", "id", "code"}),
    (0.88, {"ten", "ten du an", "ten cong viec", "cong viec", "dau viec", "project name", "summary", "tieu de", "title", "name", "ten dau viec", "task"}),
    (0.9, {"nguoi phu trach", "phu trach", "assignee", "owner", "pic", "nguoi thuc hien", "nguoi dam nhiem"}),
    (0.9, {"han", "han hoan thanh", "due date", "due", "deadline", "ngay ket thuc", "ngay het han"}),
    (0.9, {"tinh trang", "trang thai", "status", "state"}),
    (0.88, {"khoi", "phong ban", "don vi", "department", "block", "team", "bo phan"}),
    (0.7, {"ghi chu", "ghi chu tuan", "note", "notes", "cap nhat", "update", "updates", "comment", "mo ta", "description", "kho khan"}),
    (0.9, {"do uu tien", "priority", "muc uu tien"}),
    (0.9, {"ngay bat dau", "start date", "bat dau", "start"}),
    (0.9, {"ngay tao", "created", "created date", "ngay khoi tao"}),
    (0.9, {"ngan sach", "budget", "kinh phi"}),
    (0.9, {"tien do", "progress", "phan tram hoan thanh", "hoan thanh"}),
]
_GROUP_OF: dict[str, list[float]] = {}
for _w, _names in GROUPS:
    for _n in _names:
        _GROUP_OF.setdefault(_n, []).append(_w)


def _group_id(n: str) -> int | None:
    for i, (_, names) in enumerate(GROUPS):
        if n in names:
            return i
    return None


@dataclass
class Candidate:
    source: str
    score: float
    reason: str
    transform: dict = field(default_factory=lambda: {"kind": "copy"})


@dataclass
class Proposal:
    target: str
    level: str  # ok | wn | bd
    score: float
    source: str | None
    transform: dict
    reason: str
    candidates: list[dict]
    preview: list[dict]
    evidence: list[str] = field(default_factory=list)  # số đo đã dùng để kết luận, hiện cho người dùng kiểm
    sources: list[str] = field(default_factory=list)   # n:1: nhiều cột nguồn
    relation: str = "1:1"     # 1:1 | 1:n | n:1 | 0:1 (tầng ô, playbook mục 4)
    category: str = "a"       # B1.5: a có nguồn rõ | b phải tách/gộp | c không có nguồn | d mẫu có sẵn nội dung
    convention: bool = False  # B6: hai ứng viên sát nhau, chọn theo quy ước, cần người xác nhận


def _tokens(n: str) -> set[str]:
    return set(n.split())


_COPY_SUFFIX = re.compile(r"[ _](\d+)$")


def _phrase_in(phrase: str, text: str) -> bool:
    return re.search(r"(^| )" + re.escape(phrase) + r"( |$)", text) is not None


def _name_score(tgt: str, src: str) -> tuple[float, str]:
    a, b = norm_col(tgt), _COPY_SUFFIX.sub("", norm_col(src))  # "Delivery status_0" = bản đánh số của cột trùng tên
    if not a or not b:
        return 0.0, ""
    if a == b:
        return 1.0, "Trùng tên cột"
    ga, gb = _group_id(a), _group_id(b)
    if ga is not None and ga == gb:
        return GROUPS[ga][0], f"Tên cùng nghĩa ({src} ≈ {tgt})"
    # tên nguồn chứa một cụm cùng nghĩa với tên đích ("Delivery status" chứa "status" ≈ "Trạng thái"): chỉ là giả thuyết, chưa đủ chắc
    for g in (ga, gb):
        if g is not None:
            other = b if g == ga else a
            hit = next((n for n in GROUPS[g][1] if len(n) > 2 and _phrase_in(n, other)), None)
            if hit:
                return round(GROUPS[g][0] * 0.85, 3), f"Tên có cụm cùng nghĩa “{hit}” ({src} ~ {tgt})"
    ta, tb = _tokens(a), _tokens(b)
    if ta and tb and (ta <= tb or tb <= ta) and min(len(ta), len(tb)) >= 1 and len(a) > 2 and len(b) > 2:
        return 0.7, f"Tên chứa nhau ({src} ~ {tgt})"
    ratio = SequenceMatcher(None, a, b).ratio()
    jac = len(ta & tb) / len(ta | tb)
    s = max(ratio * 0.8, jac * 0.8)
    return (s, f"Tên gần giống ({src} ~ {tgt})") if s >= 0.4 else (0.0, "")


def _vals(rows: list[dict], col: str) -> list[str]:
    return [v for v in ((r.get(col) or "").strip() for r in rows) if v]


def _is_date(v: str) -> bool:
    return T._parse_date(v) is not None


def _date_tf(col, src_vals: list[str]) -> dict:
    """Ngày nguồn -> dạng ngày mẫu muốn (tên cột/ví dụ nói rõ thì theo đó, mặc định dd/mm/yyyy); đã đúng dạng thì giữ nguyên."""
    fmt = U.target_date_fmt(col) or "%d/%m/%Y"

    def ok(v):
        try:
            return datetime.strptime(v, fmt).strftime(fmt) == v
        except ValueError:
            return False
    return {"kind": "copy"} if _frac(src_vals, ok) >= 0.9 else {"kind": "date", "fmt": fmt}


def _frac(vals: list[str], pred) -> float:
    return sum(1 for v in vals if pred(v)) / len(vals) if vals else 0.0


def _code_frac(vals: list[str]) -> float:
    rx = re.compile(T.DEFAULT_CODE_RE)
    return _frac(vals, lambda v: bool(rx.match(v)))


def _dist_text(dist: list[tuple[str, int]], limit: int = 5) -> str:
    return " · ".join(f"{v} {n}" for v, n in dist[:limit]) + (" …" if len(dist) > limit else "")


def _dist_evidence(col: TemplateColumn, src_vals: list[str]) -> tuple[float, str] | None:
    """Playbook B2-B3: so CẢ vector nhãn của cột nguồn với vector nhãn mẫu đang có (không chỉ nhãn phổ biến nhất). Chỉ có hiệu lực khi mẫu có
    sẵn dòng ví dụ cho một danh sách nhãn đóng; mẫu trống thì không có gì để so và hàm trả None."""
    if not col.dist or not src_vals:
        return None
    a = Counter(v.casefold() for v, n in col.dist for _ in range(n))
    b = Counter(v.strip().casefold() for v in src_vals)
    if len(b) > PROFILE_CLOSED_MAX:  # cột nguồn là văn bản tự do, không phải danh sách nhãn
        return None
    labels = set(a) | set(b)
    jac = len(set(a) & set(b)) / len(labels)
    if jac < 0.6:
        return None
    ta, tb = sum(a.values()), sum(b.values())
    prop = 1 - 0.5 * sum(abs(a[k] / ta - b[k] / tb) for k in labels)
    if a == b and len(a) >= 2:
        return 0.97, f"Phân bố nhãn trùng khít với mẫu ({_dist_text(col.dist)})"
    if jac == 1 and prop >= 0.9:
        return 0.6 + 0.24 * (prop - 0.9) / 0.1, f"Cùng tập nhãn với mẫu, tỉ lệ giống {round(prop * 100)}%"
    if prop >= 0.75:
        return 0.5, f"Gần cùng tập nhãn với mẫu (giống {round(prop * 100)}%)"
    return None


def _value_evidence(col: TemplateColumn, tgt_n: str, src_vals: list[str]) -> tuple[float, str, dict]:
    """(score, reason, transform) from the cell values alone. 0 when there is no evidence."""
    if not src_vals:
        return 0.0, "", {"kind": "copy"}
    d = _dist_evidence(col, src_vals)
    if d:
        return d[0], d[1], {"kind": "copy"}
    if col.allowed:
        allowed = {a.casefold() for a in col.allowed}
        hit = _frac(src_vals, lambda v: v.casefold() in allowed)
        if hit >= 0.6:
            return 0.9 * hit, f"{round(hit * 100)}% giá trị nằm trong danh sách của mẫu", {"kind": "copy"}
        distinct = list(dict.fromkeys(src_vals))
        if len(distinct) <= 12:
            table = {}
            for v in distinct:
                m = SequenceMatcher
                best = max(col.allowed, key=lambda a: m(None, v.casefold(), a.casefold()).ratio())
                if m(None, v.casefold(), best.casefold()).ratio() >= 0.6:
                    table[v] = best
            return 0.45, f"Ít giá trị ({len(distinct)}), có thể đổi theo danh sách của mẫu", {"kind": "value_map", "table": table}
    if col.kind != "date" and any(w in tgt_n.split() for w in ("ngay", "date", "han", "deadline", "due")) and _frac(src_vals, _is_date) >= 0.9:
        # mẫu trống nên không biết kiểu cột, nhưng tên cột mẫu là ngày và giá trị nguồn đều là ngày: chuẩn hóa về một định dạng
        return 0.6, "Giá trị là ngày, chuẩn hóa định dạng", _date_tf(col, src_vals)
    if col.kind == "date":
        f = _frac(src_vals, _is_date)
        if f >= 0.9:
            return 0.6, "Cùng kiểu ngày", _date_tf(col, src_vals)
        return -1.0, "", {"kind": "copy"}
    if col.kind == "number":
        f = _frac(src_vals, lambda v: bool(re.match(r"^-?\d+([.,]\d+)?%?$", v)))
        return (0.55, "Cùng kiểu số", {"kind": "copy"}) if f >= 0.9 else (-1.0, "", {"kind": "copy"})
    if _frac(src_vals, lambda v: bool(_EMAIL.match(v))) >= 0.8 and any(k in tgt_n for k in ("ten", "name", "nguoi", "phu trach")):
        return 0.55, "Giá trị là email, mẫu cần tên người", {"kind": "email_to_name"}
    if _code_frac(src_vals) >= 0.8:
        if any(w in tgt_n.split() for w in ("ma", "code", "id")):
            return 0.6, "Giá trị bắt đầu bằng mã, có thể cắt phần mã", {"kind": "cut_code"}
        if any(w in tgt_n.split() for w in ("ten", "name")):
            return 0.55, "Giá trị có mã ở đầu, phần còn lại là tên", {"kind": "drop_code"}
    return 0.0, "", {"kind": "copy"}


def _score(col: TemplateColumn, src: str, rows: list[dict]) -> Candidate | None:
    tgt_n = norm_col(col.name)
    ns, nr = _name_score(col.name, src)
    vals = _vals(rows, src)
    vs, vr, tf = _value_evidence(col, tgt_n, vals)
    if U.target_intent(col.name).get("tinh") and tf.get("kind") in ("date", "copy") and vs > 0:
        vs *= 0.5  # cột mẫu là kết quả tính (số ngày trễ, còn lại, tỷ lệ): lấy nguyên một cột ngày/số không phải đáp án
        ns *= 0.6
    lk = U.lookup_transform(col, vals) if tf.get("kind") == "copy" else None
    if lk:
        tf, vr = lk, (vr + "; " if vr else "") + "nhãn nguồn nằm trong từ điển trạng thái/mức độ chuẩn: quy đổi sang nhãn tiếng Việt"
    al = AL.align(col.examples, vals) if col.examples and not col.allowed else None  # danh sách nhãn ngắn: so cả phân bố, không gióng từng ví dụ
    if al and al.score >= max(vs, 0):  # ví dụ của mẫu xuất hiện trong ô nguồn: bằng chứng giá trị mạnh nhất, thắng cả tên
        return Candidate(src, round(max(al.score, ns if ns > al.score else 0), 3), al.reason, al.transform)
    if not al and ns > 0 and AL.codelike(col.examples) and vals and AL.shape_overlap(col.examples, vals) == 0:
        ns *= 0.7  # tên giống nhưng hình dạng giá trị khác hẳn các ví dụ của mẫu (PMOGOLD-147 so với I.A.3.1)
        nr += "; nhưng giá trị khác dạng ví dụ của mẫu"
    if vs < 0:  # type clash: a date column never fills from text
        ns *= 0.5
        vs = 0.0
    if ns <= 0 and vs <= 0:
        return None
    if ns >= vs:
        score, reason = ns, nr
        if vs > 0.4 and tf["kind"] != "copy":
            reason += f"; {vr}"
        else:
            tf = {"kind": "copy"} if tf["kind"] in ("cut_code", "drop_code", "email_to_name") and ns >= 0.88 else tf
    else:
        score, reason = vs, vr
    if ns > 0.5 and vs > 0.5:
        score = min(1.0, score + 0.05)
    return Candidate(src, round(min(score, 1.0), 3), reason, tf)


def _preview(rows: list[dict], src: str | None, tf: dict, sources: list[str] | None = None) -> list[dict]:
    srcs = sources or ([src] if src else [])
    if not srcs:
        return []
    out = []
    for r in rows[:SAMPLE_ROWS]:
        vals = [(r.get(s) or "").strip() for s in srcs]
        res = T.apply(tf["kind"], vals, tf)
        out.append({"before": " | ".join(vals) if len(vals) > 1 else vals[0], "after": res.value, "warning": res.warning})
    return out


def _evidence(col: TemplateColumn, src: str | None, rows: list[dict]) -> list[str]:
    """Các số đo đứng sau một đề xuất (kiểu, số ô có dữ liệu, phân bố), để người dùng và LLM kiểm lại thay vì tin lời."""
    if src is None:
        return []
    vals = _vals(rows, src)
    out = [f"Cột nguồn “{src}”: {len(vals)}/{len(rows)} ô có dữ liệu, kiểu {kind_of(vals)}"]
    dist = distribution(vals)
    if vals and 1 < len(dist) <= PROFILE_CLOSED_MAX:
        out.append(f"Phân bố nguồn: {_dist_text(dist)}")
    if col.dist:
        out.append(f"Phân bố mẫu: {_dist_text(col.dist)}")
    return out


# ---------- B1.5 (b): ô nguồn có cấu trúc "Nhãn: nội dung" -> mỗi cột đích tách một phần (1:n) ----------
LABEL_MIN_ROWS = 2


def label_index(headers: list[str], rows: list[dict]) -> dict[str, dict[str, tuple[str, int, int]]]:
    """cột nguồn -> {nhãn đã chuẩn hóa: (nhãn như trong file, số dòng có nhãn, số dòng có dữ liệu)}. Chỉ các cột văn bản có nhãn lặp lại."""
    from server.app.modules.mapping.rules.engine import fold, label_marks, label_of, normalize_text
    out: dict[str, dict[str, tuple[str, int, int]]] = {}
    for h in headers:
        vals = _vals(rows, h)
        if not vals or not any("\n" in v or ":" in v or "[" in v for v in vals):
            continue
        seen: dict[str, list] = {}
        for v in vals:
            labs = {}
            for ln in normalize_text(v).split("\n"):
                lab = label_of(ln)
                if lab and not lab.isdigit() and "[" not in lab:
                    labs.setdefault(fold(lab), lab)
            for _s, _e, lab in label_marks(normalize_text(v)):  # nhãn nằm giữa dòng: "[Mô tả]: … [Tác động]: …"
                if lab and not lab.isdigit():
                    labs.setdefault(fold(lab), lab)
            for k, lab in labs.items():
                seen.setdefault(k, [lab, 0])[1] += 1
        found = {k: (lab, n, len(vals)) for k, (lab, n) in seen.items() if n >= LABEL_MIN_ROWS or (n >= 1 and len(vals) == 1)}
        if len(found) >= 2:  # một nhãn lẻ loi thường là câu văn có dấu ":", không phải cấu trúc
            out[h] = found
    return out


def _label_candidates(col: TemplateColumn, idx: dict[str, dict[str, tuple[str, int, int]]]) -> list[Candidate]:
    out = []
    for src, labels in idx.items():
        for k, (lab, n, filled) in labels.items():
            ns, _ = _name_score(col.name, lab)
            lt, tt = set(norm_col(lab).split()), set(norm_col(col.name).split())
            if ns < 0.85 and lt and lt <= tt and len(norm_col(lab)) > 2:
                ns = 0.86  # "Tác động vận hành" chứa trọn nhãn "Tác động"
            if ns < 0.85:
                continue
            freq = n / filled if filled else 0
            score = (0.9 if ns >= 0.99 else 0.8) - (0.0 if freq >= 0.5 else 0.2)
            out.append(Candidate(src, round(score, 3), f"Cột “{src}” có mục “{lab}:” ở {n}/{filled} dòng → tách phần sau nhãn",
                                 {"kind": "rule", "rule": "tach-theo-nhan", "args": {"nhan": lab}}))
    return out


_COPY = re.compile(r"^(.*)_(\d+)$")


def _merge_copies(best: Candidate, headers: list[str], rows: list[dict]) -> tuple[list[str], str] | None:
    """Playbook B1/bẫy 2: cột trùng tên được đánh số _0, _1… Nếu nhiều bản cùng có dữ liệu và gộp lại phủ nhiều dòng hơn bản tốt nhất,
    đề xuất n:1 "lấy cột đầu tiên có giá trị" thay vì bỏ phí phần dữ liệu nằm ở bản kia."""
    m = _COPY.match(best.source)
    if not m or best.transform.get("kind", "copy") != "copy":
        return None
    sibs = [h for h in headers if _COPY.match(h) and _COPY.match(h).group(1) == m.group(1)]
    filled = [h for h in sibs if _vals(rows, h)]
    if len(filled) < 2:
        return None
    one = len(_vals(rows, best.source))
    union = sum(1 for r in rows if any((r.get(h) or "").strip() for h in filled))
    if union <= one:
        return None
    order = [best.source] + [h for h in filled if h != best.source]
    return order, f"; gộp {len(order)} cột cùng tên “{m.group(1)}” (lấy cột đầu tiên có giá trị, phủ {union}/{len(rows)} dòng thay vì {one})"


def _cand_out(cands: list[Candidate]) -> list[dict]:
    out = []
    for c in cands[:3]:
        tf = dict(c.transform)
        srcs = tf.pop("_sources", None)
        out.append({"source": c.source, "score": c.score, "reason": c.reason, "transform": tf, **({"sources": srcs} if srcs else {})})
    return out


def analyze(src_headers: list[str], src_records: list[dict], tpl: TemplateSchema) -> list[Proposal]:
    """B1 → B6 cho từng cột đích: sinh ứng viên (tên, giá trị, cấu trúc nhãn), chấm điểm, áp ngưỡng; rồi gắn quan hệ và nhóm B1.5."""
    props = []
    idx = label_index(src_headers, src_records)
    cards = {h: U.column_card(h, [(r.get(h) or "") for r in src_records]) for h in src_headers}
    for col in tpl.columns:
        cands = [c for c in (_score(col, h, src_records) for h in src_headers) if c] + _label_candidates(col, idx) \
            + U.extra_candidates(col, src_headers, src_records) + U.part_candidates(col, src_headers, src_records, cards) \
            + U.reformat_candidates(col, src_headers, src_records)
        cands.sort(key=lambda c: -c.score)
        best = cands[0] if cands else None
        auto = U.auto_transform(col)
        if auto and not (best and best.score >= OK_AT and norm_col(best.source) == norm_col(col.name)):
            what = "số thứ tự dòng (1, 2, 3…)" if auto["what"] == "stt" else f"ngày hôm nay ({auto['fmt']})"
            props.append(Proposal(col.name, "ok", 0.9, None, auto, f"Cột tự sinh, nguồn không có: {what}", _cand_out(cands), [],
                                  ["Tên cột mẫu là cột tự sinh, không lấy từ dữ liệu nguồn"]))
            continue
        if best and best.score >= WARN_AT:
            level = "ok" if best.score >= OK_AT else "wn"
            tf = dict(best.transform)
            sources, reason, convention = list(tf.pop("_sources", []) or []), best.reason, False
            merged = None if sources else _merge_copies(best, src_headers, src_records)
            if merged:
                sources, extra = merged
                tf, reason = {"kind": "rule", "rule": "lay-cot-co-gia-tri", "args": {}}, reason + extra
            preview = _preview(src_records, best.source, tf, sources or None)
            if level == "ok" and not tf.get("code_re") and any(c["warning"] for c in preview):  # mã học từ ví dụ mẫu: dòng không có mã để trống là đúng  # sure about the column, not about how to convert it
                level, reason = "wn", reason + "; cần kiểm tra cách đổi giá trị"
            # an almost-tie means the machine should not pretend to be sure (B6: chọn theo quy ước, ghi rõ)
            rival = next((c for c in cands[1:] if c.source != best.source), None)
            if rival and rival.score >= best.score - 0.03 and not merged:
                level, convention = "wn", True
                reason += f"; sát điểm với “{rival.source}” ({round(rival.score * 100)}%), dữ liệu không phân xử được: cần bạn chọn"
            props.append(Proposal(col.name, level, best.score, best.source, tf, reason, _cand_out(cands), preview,
                                  _evidence(col, best.source, src_records), sources, convention=convention))
        elif col.const:
            props.append(Proposal(col.name, "wn", 0.5, None, {"kind": "const", "value": col.const},
                                  f"Mẫu có sẵn “{col.const[:40]}” ở mọi dòng ví dụ và file không có cột tương ứng: giữ nội dung mẫu hay để trống?",
                                  _cand_out(cands), [], [f"Mẫu: {tpl.sample_rows} dòng ví dụ đều là “{col.const[:40]}”"], convention=True))
        else:
            props.append(Proposal(col.name, "bd", best.score if best else 0.0, None, {"kind": "empty"},
                                  "Chưa thấy cột nào hợp trong file" if not best else f"Gợi ý yếu: {best.source}",
                                  _cand_out(cands), [], _evidence(col, best.source, src_records) if best else []))
    _relations(props)
    return props


def _relations(props: list[Proposal]) -> None:
    """Quan hệ tầng ô (playbook 4.1) và nhóm B1.5 cho từng cột đích, tính sau cùng vì 1:n phụ thuộc các cột khác."""
    use = Counter(s for p in props for s in (p.sources or ([p.source] if p.source else [])))
    for p in props:
        srcs = p.sources or ([p.source] if p.source else [])
        kind = p.transform.get("kind", "copy")
        if len(srcs) > 1:
            p.relation = "n:1"
        elif not srcs:
            p.relation = "0:1"
        elif use[srcs[0]] > 1 or kind == "rule" and p.transform.get("rule") in ("tach-theo-nhan", "tach-theo-dau", "lay-muc-danh-so", "lay-theo-mau"):
            p.relation = "1:n"
        else:
            p.relation = "1:1"
        if kind in ("const", "auto"):
            p.category = "d"
        elif not srcs:
            p.category = "c"
        elif len(srcs) > 1 or kind in ("cut_code", "drop_code", "rule"):
            p.category = "b"
        else:
            p.category = "a"


def summary(props: list[Proposal]) -> dict[str, int]:
    c = Counter(p.level for p in props)
    return {"ok": c["ok"], "wn": c["wn"], "bd": c["bd"], "total": len(props)}
