"""Propose "template column <- file column" links for ANY source file and report template.
Step 2 = no LLM: exact name -> synonym groups -> fuzzy name -> value/type evidence. Code decides and explains;
the user approves. Output also carries a before->after preview built with transforms.py."""
import re
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from server.app.modules.mapping import transforms as T
from server.app.modules.mapping.fingerprint import norm_col
from server.app.modules.mapping.template_reader import TemplateColumn, TemplateSchema

OK_AT, WARN_AT = 0.85, 0.5
SAMPLE_ROWS = 3
_EMAIL = re.compile(r"^[\w.+-]+@[\w-]+\.[\w.-]+$")
_DMY = re.compile(r"^\d{2}/\d{2}/\d{4}$")

# (weight, normalised names). A shared group = same meaning; weight < OK_AT when the group is loose.
GROUPS: list[tuple[float, set[str]]] = [
    (0.88, {"ma", "ma da", "ma du an", "ma cv", "ma cong viec", "project code", "project id", "project key", "issue key", "key", "id", "code"}),
    (0.88, {"ten", "ten du an", "ten cong viec", "project name", "summary", "tieu de", "title", "name", "ten dau viec"}),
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


def _tokens(n: str) -> set[str]:
    return set(n.split())


def _name_score(tgt: str, src: str) -> tuple[float, str]:
    a, b = norm_col(tgt), norm_col(src)
    if not a or not b:
        return 0.0, ""
    if a == b:
        return 1.0, "Trùng tên cột"
    ga, gb = _group_id(a), _group_id(b)
    if ga is not None and ga == gb:
        return GROUPS[ga][0], f"Tên cùng nghĩa ({src} ≈ {tgt})"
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


def _frac(vals: list[str], pred) -> float:
    return sum(1 for v in vals if pred(v)) / len(vals) if vals else 0.0


def _code_frac(vals: list[str]) -> float:
    rx = re.compile(T.DEFAULT_CODE_RE)
    return _frac(vals, lambda v: bool(rx.match(v)))


def _value_evidence(col: TemplateColumn, tgt_n: str, src_vals: list[str]) -> tuple[float, str, dict]:
    """(score, reason, transform) from the cell values alone. 0 when there is no evidence."""
    if not src_vals:
        return 0.0, "", {"kind": "copy"}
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
    if col.kind == "date":
        f = _frac(src_vals, _is_date)
        if f >= 0.9:
            return 0.6, "Cùng kiểu ngày", {"kind": "date"} if _frac(src_vals, _DMY.match) < 0.9 else {"kind": "copy"}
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


def _preview(rows: list[dict], src: str | None, tf: dict) -> list[dict]:
    if src is None:
        return []
    out = []
    for r in rows[:SAMPLE_ROWS]:
        before = (r.get(src) or "").strip()
        res = T.apply(tf["kind"], [before], tf)
        out.append({"before": before, "after": res.value, "warning": res.warning})
    return out


def analyze(src_headers: list[str], src_records: list[dict], tpl: TemplateSchema) -> list[Proposal]:
    props = []
    for col in tpl.columns:
        cands = [c for c in (_score(col, h, src_records) for h in src_headers) if c]
        cands.sort(key=lambda c: -c.score)
        best = cands[0] if cands else None
        if best and best.score >= WARN_AT:
            level = "ok" if best.score >= OK_AT else "wn"
            preview = _preview(src_records, best.source, best.transform)
            reason = best.reason
            if level == "ok" and any(c["warning"] for c in preview):  # sure about the column, not about how to convert it
                level, reason = "wn", reason + "; cần kiểm tra cách đổi giá trị"
            # an almost-tie means the machine should not pretend to be sure
            if level == "ok" and len(cands) > 1 and cands[1].score >= best.score - 0.03 and cands[1].source != best.source:
                level = "wn"
            props.append(Proposal(col.name, level, best.score, best.source, best.transform, reason,
                                  [{"source": c.source, "score": c.score, "reason": c.reason, "transform": c.transform} for c in cands[:3]], preview))
        else:
            props.append(Proposal(col.name, "bd", best.score if best else 0.0, None, {"kind": "empty"},
                                  "Chưa thấy cột nào hợp trong file" if not best else f"Gợi ý yếu: {best.source}",
                                  [{"source": c.source, "score": c.score, "reason": c.reason, "transform": c.transform} for c in cands[:3]], []))
    return props


def summary(props: list[Proposal]) -> dict[str, int]:
    c = Counter(p.level for p in props)
    return {"ok": c["ok"], "wn": c["wn"], "bd": c["bd"], "total": len(props)}
