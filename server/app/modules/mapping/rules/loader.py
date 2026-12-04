"""Đọc và kiểm một rule viết dạng .md. Một file gồm:

    ---                         <- phần đầu: rule_id, name, version, cardinality (1:1 | 1:n | n:1), author (tay | ai), status
    ## Dùng khi                 <- mô tả bằng lời cho người đọc và cho AI chọn rule
    ## Tham số                  <- bảng | Tên | Bắt buộc | Mặc định | Mô tả |  (người dùng chỉ khai "dấu hiệu nhận biết" ở đây)
    ## Pipeline                 <- khối ```json: danh sách bước, mỗi bước là một primitive; "{ten}" được thay bằng tham số
    ## Ví dụ                    <- bảng | Đầu vào | Tham số | Đầu ra |  dùng làm bài kiểm: rule chỉ hợp lệ khi chạy đúng mọi ví dụ

Trong ô bảng: "\\n" là xuống dòng, "\\|" là dấu |, nhiều ô nguồn (n:1) ngăn bằng "‖", tham số viết 'a=1; b=" - "' (ngoặc kép để giữ khoảng trắng hoặc dấu ;)."""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .engine import RuleError, Step, check_pipeline, run_pipeline

CARDINALITIES = ("1:1", "1:n", "n:1")
MULTI_MARK = "‖"


@dataclass
class Rule:
    rule_id: str
    name: str
    cardinality: str
    when: str
    params: list[dict]
    pipeline: list[dict]
    examples: list[dict]
    version: int = 1
    author: str = "tay"
    status: str = "approved"
    builtin: bool = False
    source_md: str = field(default="", repr=False)

    def public(self) -> dict:
        return {"rule_id": self.rule_id, "name": self.name, "cardinality": self.cardinality, "when": self.when, "params": self.params,
                "examples": self.examples, "version": self.version, "author": self.author, "status": self.status, "builtin": self.builtin}


def _cell(c: str) -> str:
    c = c.strip()
    if len(c) >= 2 and c[0] == c[-1] == "`":
        c = c[1:-1]
    return c.replace("\\|", "|").replace("\\n", "\n")


def _table(block: str) -> list[list[str]]:
    rows = []
    for ln in block.splitlines():
        ln = ln.strip()
        if not ln.startswith("|"):
            continue
        cells = [_cell(c) for c in re.split(r"(?<!\\)\|", ln.strip("|"))]
        if all(re.fullmatch(r":?-{2,}:?", c.strip()) for c in cells if c.strip()):
            continue  # dòng |---|---|
        rows.append(cells)
    return rows[1:]  # bỏ dòng tiêu đề


def _sections(md: str) -> dict[str, str]:
    out, cur = {}, None
    for ln in md.splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", ln)
        if m:
            cur = m.group(1).strip().lower()
            out[cur] = ""
        elif cur is not None:
            out[cur] += ln + "\n"
    return out


def _unq(v: str) -> str:
    v = v.strip()
    return v[1:-1].replace('\\"', '"') if len(v) >= 2 and v[0] == v[-1] == '"' else v


def _args(s: str) -> dict:
    """"a=1; b=x" hoặc có ngoặc kép để giữ khoảng trắng / dấu chấm phẩy: 'dau=" - "; phan=2'."""
    s = s.strip()
    if s in ("", "-", "—"):
        return {}
    return {m.group(1): _unq(m.group(2)) for m in re.finditer(r'(\w+)\s*=\s*("(?:[^"\\]|\\.)*"|[^;]*)', s)}


def parse_rule(md: str, builtin: bool = False) -> Rule:
    m = re.match(r"^\s*---\s*\n(.*?)\n---\s*\n(.*)$", md, re.S)
    if not m:
        raise RuleError("thiếu phần đầu --- … ---")
    head = {}
    for ln in m.group(1).splitlines():
        if ":" in ln:
            k, v = ln.split(":", 1)
            head[k.strip()] = v.split("#", 1)[0].strip()
    rid = head.get("rule_id", "")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,60}", rid):
        raise RuleError("rule_id chỉ gồm chữ thường không dấu, số và dấu gạch ngang")
    card = head.get("cardinality", "1:1")
    if card not in CARDINALITIES:
        raise RuleError(f"cardinality phải là một trong {', '.join(CARDINALITIES)}")
    sec = _sections(m.group(2))
    params = [{"name": r[0], "required": r[1].strip().lower() in ("có", "co", "yes", "x"), "default": _unq(r[2]) if len(r) > 2 else "",
               "desc": r[3] if len(r) > 3 else ""} for r in _table(sec.get("tham số", "")) if r and r[0]]
    code = re.search(r"```(?:json)?\s*\n(.*?)\n```", sec.get("pipeline", ""), re.S)
    if not code:
        raise RuleError("thiếu khối ```json trong phần ## Pipeline")
    try:
        pipeline = json.loads(code.group(1))
    except ValueError as e:
        raise RuleError(f"pipeline không phải JSON hợp lệ: {e}")
    check_pipeline(pipeline)
    examples = [{"input": [x.strip() for x in r[0].split(MULTI_MARK)] if MULTI_MARK in r[0] else [r[0]], "args": _args(r[1]), "output": r[2]}
                for r in _table(sec.get("ví dụ", "")) if len(r) >= 3]
    try:
        version = int(head.get("version", "1"))
    except ValueError:
        version = 1
    return Rule(rid, head.get("name") or rid, card, sec.get("dùng khi", "").strip(), params, pipeline, examples, version,
                head.get("author", "tay"), head.get("status", "approved"), builtin, md)


def run_rule(rule: Rule, args: dict | None, values: list[str]) -> Step:
    a = {p["name"]: p["default"] for p in rule.params}
    a.update({k: v for k, v in (args or {}).items() if v is not None and str(v) != ""})
    missing = [p["name"] for p in rule.params if p["required"] and not str(a.get(p["name"], "")).strip()]
    if missing:
        return Step("", f"rule “{rule.name}” thiếu tham số: {', '.join(missing)}")
    return run_pipeline(rule.pipeline, values, a)


def validate_rule(rule: Rule) -> list[str]:
    """Chạy mọi ví dụ trong file; trả về danh sách lỗi (rỗng = rule đạt). Không có ví dụ cũng là lỗi: rule không kiểm được thì không nhận."""
    if not rule.examples:
        return ["rule cần ít nhất một ví dụ ở phần ## Ví dụ"]
    errs = []
    for i, ex in enumerate(rule.examples, 1):
        try:
            got = run_rule(rule, ex["args"], ex["input"]).value
        except RuleError as e:
            errs.append(f"ví dụ {i}: {e}")
            continue
        if got != ex["output"]:
            errs.append(f"ví dụ {i}: mong “{ex['output']}”, chạy ra “{got}”")
    return errs


def user_rules_dir() -> Path:
    from server.app.core.config import settings
    return Path(settings.STORAGE_DIR) / "rules"


def _load_user() -> list[Rule]:
    d = user_rules_dir()
    out = []
    if d.is_dir():
        for f in sorted(d.glob("*.md")):
            try:
                r = parse_rule(f.read_text(encoding="utf-8"))
            except (RuleError, OSError, UnicodeDecodeError):
                continue  # file hỏng không làm sập cả kho
            if not validate_rule(r):
                out.append(r)
    return out


def all_rules(include_drafts: bool = False) -> dict[str, Rule]:
    from .library import builtin_rules
    rules = dict(builtin_rules())
    for r in _load_user():
        if r.rule_id not in rules and (include_drafts or r.status == "approved"):
            rules[r.rule_id] = r
    return rules


def get_rule(rule_id: str) -> Rule | None:
    return all_rules(include_drafts=True).get(rule_id)
