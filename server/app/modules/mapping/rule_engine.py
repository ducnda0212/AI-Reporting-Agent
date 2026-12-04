"""Jira issue -> 49-column ReportRow (sheet Dev_Mapping_chi_tiet), shaped like the client `Row`.

Columns N, T, U, X, Y, AB, AC, AD, AE, AH, AK (and most org columns) are manual / AI-suggested and stay empty
unless the mapping points them at a Jira column.
"""
import re
from datetime import date

from server.app.modules.mapping.normalizer import (
    PHASE_NAMES, normalize_phase, normalize_progress, normalize_status, parse_jira_date, phase_number,
)
from server.app.modules.mapping.resolved import resolve_mapping
from server.app.modules.mapping.wiki_parser import (
    free_milestones, free_progress, parse_milestones, parse_progress_report, parse_risk_notes, progress_entries,
    sanitize_jira_markup,
)
from server.app.schemas.row import JiraPeople, ReportRow, WeekReportEntry

CODE_RE = re.compile(r"^\s*((?:[IVX]+\.[A-Z0-9]+|x\.x)(?:\.(?:[A-Z0-9]+|x))+)\s+(.*)$", re.S)
PHASE_COLUMNS = ("Custom field (AI Lifecycle)", "Custom field (Phase)")
DEV_COLUMNS = ("Custom field (Dev-BE)", "Custom field (Dev-FE)", "Custom field (Developer)", "Custom field (Developers)")
PRD_COLUMN = re.compile(r"Custom field \(PRD( \(URL\))?\)(_\d+)?")
URL_RE = re.compile(r"https?://[^\s\]|)]+")
LABELS_COLUMN = re.compile(r"Labels(_\d+)?")
COMMENT_COLUMN = re.compile(r"Comment(_\d+)?")  # Jira xuất nhiều cột "Comment"; bộ đọc file đánh số lại thành Comment_0, Comment_1...
TECH_LEAD_COLUMNS = ("Custom field (Tech lead)", "Custom field (Tech Lead )", "Custom field (Tech Lead)")
PIC_COLUMNS = ("Assignee", "Custom field (PO)", *TECH_LEAD_COLUMNS)
TEAM_COLUMNS = ("Team Name", "Custom field (Team Name)")
DATE_FIELDS = ("start", "end")
CODE_ONLY_RE = re.compile(r"\s*((?:[IVX]+\.[A-Z0-9]+|x\.x)(?:\.(?:[A-Z0-9]+|x))+)\s*")
_GROUP_CODE = re.compile(r"^(?:[IVX]+\.[A-Z0-9]+|x\.x)(?:\.\d+)*")
# Columns computed by a built-in parser from their default Jira column; re-pointing one at any other column reads that
# column verbatim, while keeping the default still runs the parser.
SMART_SOURCES = {
    "ma": "Summary", "viec": "Summary", "muctieu": "Description", "milestone": "Description",
    "swe": "Custom field (Dev-BE)", "link": "Custom field (PRD)",
    **{f: "Custom field (Progress Report)" for f in (
        "w1ht", "w1kh", "w1vd", "w2ht", "w2kh", "w2vd", "ht", "kh", "vd", "w4ht", "w4kh", "w4vd")},
}


def extract_project_code_and_name(summary: str) -> tuple[str | None, str]:
    m = CODE_RE.match(summary or "")
    return (m.group(1), m.group(2).strip()) if m else (None, (summary or "").strip())


def issue_code(issue: dict, mp) -> str | None:
    """DA code of an issue, read from the column the mapping points `ma` at (default Summary; it keys the row, so it
    cannot be cleared)."""
    col = (mp.sources.get("ma") or ("Summary",))[0]
    code, _ = extract_project_code_and_name(issue.get(col, ""))
    if code is None and (m := CODE_ONLY_RE.fullmatch(issue.get(col, "") or "")):
        return m.group(1)
    return code


EXCEL_ERRORS = frozenset({"#NAME?", "#VALUE!", "#REF!", "#DIV/0!", "#N/A", "#NUM!"})  # formula errors leaked into a Jira export


def _get(issue: dict, *cols: str) -> str:
    vals = (str(issue.get(c) or "").strip() for c in cols)
    return next((v for v in vals if v and v not in EXCEL_ERRORS), "")


def _people(issue: dict, cols: tuple[str, ...]) -> str:
    """Every distinct name of the given columns in order; a cell may list several names separated by , or ;."""
    names = [n.strip() for c in cols for n in re.split(r"[,;]", _get(issue, c)) if n.strip()]
    return ", ".join(dict.fromkeys(names))


def _comments(issue: dict) -> str:
    """Mọi cột comment (Comment, Comment_0, Comment_1, ...) theo thứ tự cột, mỗi comment một dòng. Cột "Custom field (Comments)" đứng trước."""
    parts = [str(issue.get("Custom field (Comments)") or "").strip()]
    parts += [str(v or "").strip() for k, v in issue.items() if COMMENT_COLUMN.fullmatch(k)]
    return "\n".join(p for p in parts if p)


def _fmt(d: date | None) -> str:
    return f"{d:%d/%m/%Y}" if d else ""


def _kpi(text: str) -> str:
    """KPI wiki table `|STT|KPI|Chỉ số chính|...|` -> one "STT. KPI: Chỉ số chính" line per row; plain text is just cleaned."""
    if not text.lstrip().startswith("||"):
        return sanitize_jira_markup(text)
    lines = []
    for line in text.split(chr(10)):
        if line.startswith("||") or not line.startswith("|"):
            continue
        c = [sanitize_jira_markup(x) for x in line.strip().strip("|").split("|")]
        if len(c) >= 2 and c[1]:
            lines.append(f"{c[0]}. {c[1]}" + (f": {c[2]}" if len(c) >= 3 and c[2] else ""))
    return chr(10).join(lines)


def _paragraphs(text: str) -> str:
    """Keep the line breaks of a cleaned goal text, "- item" lines become "• item", blank lines go."""
    return chr(10).join(re.sub(r"^[-*][ 	]+", "• ", ln) for ln in (x.strip() for x in text.splitlines()) if ln)


def _goal(issue: dict) -> str:
    """Rule D: Description before MILESTONES? (line breaks and bullets kept) -> Goals -> Business Goal."""
    desc = issue.get("Description") or ""
    if re.search(r"MILESTONES?", desc, re.I) and (goal := _paragraphs(parse_milestones(desc)[0])):
        return goal
    return _paragraphs(sanitize_jira_markup(_get(issue, "Custom field (Goals)", "Custom field (Business Goal)", "Description")))


def _developers(issue: dict) -> str:
    names: list[str] = []
    for col in DEV_COLUMNS:
        names += [n.strip() for n in (issue.get(col) or "").split(",") if n.strip()]
    return "\n".join(dict.fromkeys(names))


def _prd_link(issue: dict) -> str:
    cols = sorted((c for c in issue if PRD_COLUMN.fullmatch(c)), key=lambda c: "(URL)" in c)  # PRD first, then PRD (URL)
    for col in cols:
        if m := URL_RE.search(issue.get(col) or ""):
            return m.group(0)
    return ""


# Go-Live / operating step: delivered (Jira keeps Status "Monitoring" -> "Đang thực hiện"), a past due date is the hand-over, not a delay
LIVE_STEP = re.compile(r"go[\s-]?live|đưa vào vận hành|vận hành, giám sát|tối ưu liên tục", re.I)


def _tt1(status: str, progress: str, due: date | None, ref: date | None, step: str = "") -> str:
    """TRẠNG THÁI 1 (AA): status combined with timing (Due date vs the report date) and Tiến độ."""
    if not status:
        return ""
    if status in ("Hủy", "Tạm dừng"):
        return status
    late = progress == "Chậm tiến độ"
    overdue = bool(due and ref and due < ref) and not LIVE_STEP.search(step or "")
    if status == "Chưa thực hiện":
        return "Chưa thực hiện Chậm tiến độ" if overdue else "Trong kế hoạch"
    if status == "Đã hoàn thành":
        return "Đã hoàn thành " + ("Chậm tiến độ" if late else "Đúng tiến độ")
    late = late or overdue
    if not late and not progress:
        return ""
    return "Đang thực hiện " + ("Chậm tiến độ" if late else "Đúng tiến độ")


def _stages(step: int) -> list[str]:
    return ["done" if k < step - 2 else "doing" if k < step else "todo" for k in range(12)]


def _clean(fid: str, text: str, mp, day_first: bool = False) -> str:
    """Value of a column read straight from the Jira column the mapping points at."""
    if fid in DATE_FIELDS:
        return _fmt(parse_jira_date(text, day_first))
    if fid == "tt":
        return normalize_status(text, mp.status)
    if fid == "td":
        return normalize_progress(text, mp.progress)
    if fid == "buoc":
        return normalize_phase(text, mp.phase, mp.bucket)
    if fid == "buocso":
        return f"Bước {n}" if (n := phase_number(text, mp.bucket)) else ""
    if fid == "kpi":
        return _kpi(text)
    if fid in ("muctieu", "milestone", "output"):
        return sanitize_jira_markup(text)
    return text


def map_jira_issue_to_row(
    issue: dict, catalog_entry: dict | None, week_boundaries: list[dict], i: int, mapping_config=None,
    ref_date: date | None = None, fallback_code: str = "", missing_parent: bool = False,
    epic_info: dict | None = None, day_first: bool = False,
) -> ReportRow:
    """`mapping_config`: MappingConfig / ResolvedMapping / None (= the Phase-1 PMO defaults).
    `fallback_code`: `ma` of a ticket without a DA code. `missing_parent`: its parent is not in the file -> "<group> - mới".
    `day_first`: the file's date columns read D/M/Y. `epic_info`: the Epic ticket (or {"Summary": name}) whose Summary / Epic Name / ID Epic name the workstream."""
    mp = resolve_mapping(mapping_config)
    src = mp.cols
    code = issue_code(issue, mp)
    ma = code or fallback_code or issue.get("Issue key", "")
    viec = extract_project_code_and_name(issue.get("Summary", ""))[1]
    _, milestone = parse_milestones(issue.get("Description"))
    year = (due_year := parse_jira_date(_get(issue, "Due date"), day_first)) and due_year.year or (ref_date.year if ref_date else date.today().year)
    comments_raw = _comments(issue)
    if not re.search(r"MILESTONES?", issue.get("Description") or "", re.I):
        # Không có "MILESTONES:": thử đoạn "Lịch trình/Thời gian triển khai" hoặc comment nêu mốc (chỉ khi có ngày cụ thể)
        milestone = free_milestones(issue.get("Description"), comments_raw, year)

    raw_phase = _get(issue, *src("buocso", PHASE_COLUMNS))
    step = phase_number(raw_phase, mp.bucket)
    due = parse_jira_date(_get(issue, *src("end", ("Due date",))), day_first)
    status = normalize_status(_get(issue, *src("tt", ("Status", "Status category"))), mp.status)
    progress = normalize_progress(_get(issue, *src("td", ("Custom field (Progress)",))), mp.progress)

    weekly = parse_progress_report(issue.get("Custom field (Progress Report)"), week_boundaries)
    risks = parse_risk_notes(issue.get("Custom field (Risk Notes)"), week_boundaries)
    blocks: dict[str, str] = {}
    for w in (1, 2, 3, 4):
        p = weekly.get(w, {})
        blocks[f"w{w}ht" if w != 3 else "ht"] = p.get("completed", "")
        blocks[f"w{w}kh" if w != 3 else "kh"] = p.get("plan", "")
        blocks[f"w{w}vd" if w != 3 else "vd"] = "\n".join(x for x in (p.get("blockers", ""), risks.get(w, "")) if x)

    entries = progress_entries(issue.get("Custom field (Progress Report)"), week_boundaries)
    # Tiến độ tuần viết ngoài bảng (văn xuôi, hoặc "Cập nhật tiến độ tuần N" trong comment): chỉ điền tuần bảng chưa có
    for w, e in free_progress(issue.get("Custom field (Progress Report)"), comments_raw, week_boundaries, set(weekly), year,
                                 parse_jira_date(issue.get("Updated"), day_first)).items():
        tag = f"[{e['date']}] " if e["date"] else ""
        weekly[w] = {"completed": tag + e["done"], "plan": (tag + e["plan"]) if e["plan"] else "", "blockers": ""}
        blocks[f"w{w}ht" if w != 3 else "ht"] = weekly[w]["completed"]
        blocks[f"w{w}kh" if w != 3 else "kh"] = weekly[w]["plan"]
        entries.append({"date": e["date"], "week": w, "done": e["done"], "plan": e["plan"], "blockers": ""})
    pr = [WeekReportEntry(date=e["date"], done=e["done"], plan=e["plan"]) for e in sorted(entries, key=lambda e: e["date"])]
    prw = {f"w{e['week']}": WeekReportEntry(date=e["date"], done=e["done"], plan=e["plan"])
           for e in sorted(entries, key=lambda e: e["date"]) if e["week"] in (1, 2, 3, 4)}

    # Workstream: parent Epic first, then the template catalog; group key from the Epic's ID, else the DA-code prefix / team
    epic = epic_info or {}
    epic_name = _get(epic, "Summary", "Custom field (Epic Name)")
    g = _get(epic, "Custom field (ID Epic)") or (code.rsplit(".", 1)[0] if code else (
        _get(issue, *TEAM_COLUMNS, "Custom field (Team)", "Custom field (Department)") or "Chưa phân mảng"))
    mang = epic_name or (catalog_entry or {}).get("mang_viec") or ""
    # blank column A in the template makes rows inherit the previous workstream; ignore a catalog name of another group
    if not epic_name and (not mang or ((m := _GROUP_CODE.match(mang)) and m.group() != g)):
        mang = g
    if missing_parent:
        mang = g = f"{g} - mới"
    v: dict[str, str] = {
        "mang": mang,
        "ma": ma, "viec": viec, "muctieu": _goal(issue),
        "kpi": _kpi(_get(issue, *src("kpi", ("Custom field (KPI/Outcome)",)))),
        "pic": _people(issue, src("pic", PIC_COLUMNS)),
        "start": _fmt(parse_jira_date(_get(issue, *src("start", ("Custom field (Start date)",))), day_first)),
        "end": _fmt(due), "tt": status, "td": progress, "milestone": milestone,
        "buocso": f"Bước {step}" if step else "",
        "buoc": normalize_phase(raw_phase, mp.phase, mp.bucket),
        "gdk": "",  # GĐK QLTT is typed by hand unless a mapping points it at a Jira column
        "phong": _get(issue, *src("phong", TEAM_COLUMNS)),
        "loai": "",  # typed by hand unless a mapping points it at a Jira column
        "market": _get(issue, *src("market", ("Custom field (Location/Department)",))),
        "bo": _get(issue, *src("bo", ("Custom field (Business Owner)",))),
        "po": _get(issue, *src("po", ("Custom field (PO)", "Custom field (Product manager)"))),
        "swe": _developers(issue),
        "prio": _get(issue, *src("prio", ("Priority", "Custom field (Priority)"))),
        "tt1": _tt1(status, progress, due, ref_date, normalize_phase(raw_phase, mp.phase, mp.bucket)),
        "link": _prd_link(issue), **blocks,
    }
    # A column the mapping points at another Jira column takes that column's cleaned text over the built-in parser;
    # an empty source (cleared / hand-filled) leaves it blank.
    for fid, cols in mp.sources.items():
        if fid == "ma" or fid not in ReportRow.model_fields:
            continue
        if not cols:
            v[fid] = ""
        elif cols != (SMART_SOURCES.get(fid),):
            v[fid] = _people(issue, cols) if fid == "pic" else _clean(fid, _get(issue, *cols), mp, day_first)
    if mp.sources.get("mang") and v["mang"]:  # a mapped workstream column also names the group (blank cell: Method 3)
        g = v["mang"]

    poff = _get(issue, "Custom field (PO)")
    return ReportRow(
        i=i, key=issue.get("Issue key", ""), g=g,
        tplRow=(catalog_entry or {}).get("template_row") or 0,
        rawStatus=_get(issue, "Status"), rawProgress=_get(issue, "Custom field (Progress)"), rawPhase=raw_phase,
        labels=", ".join(val.strip() for k, val in issue.items() if LABELS_COLUMN.fullmatch(k) and (val or "").strip()),
        jira=JiraPeople(pic=_get(issue, "Assignee"), po=poff, gdk=_get(issue, *TEAM_COLUMNS)),
        tl=_people(issue, src("tl", TECH_LEAD_COLUMNS)), poField=poff, riskNotes=_get(issue, "Custom field (Risk Notes)"),
        pr=pr, prw=prw, comment=sanitize_jira_markup(_comments(issue)),
        updated=_fmt(parse_jira_date(issue.get("Updated"), day_first)),
        done=step, total=len(PHASE_NAMES), stages=_stages(step), **v,
    )
