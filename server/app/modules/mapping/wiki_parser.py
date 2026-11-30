"""Jira wiki markup: sanitizing, Progress Report / Risk Notes tables, milestones."""
import re
from datetime import date

_PIPE = "\x00"  # stands in for a '|' inside [title|url] so it is not read as a cell border
_DATE_ROW = re.compile(r"\|\{\{(\d{4}-\d{2}-\d{2})\}\}\|")
_BLOCKER = re.compile(r"(?:^|\n)[ \t]*(?:#[ \t]*)?\*?(?:Blockers?|Risks?)[ \t]*:\*?", re.I)
_PROGRESS_PART = re.compile(r"(?im)^[ 	]*(?:#[ 	]*)?\*?Tiến độ[ 	]*:\*?")
_MILESTONE = re.compile(r"MILESTONES?[ \t]*:?", re.I)
_TAGS = re.compile(r"\{(?:color(?::[^}]*)?|panel(?::[^}]*)?|code(?::[^}]*)?|noformat)\}")
_LINK = re.compile(r"\[([^\[\]|]*)\|([^\[\]]*)\]")


def _protect_links(text: str) -> str:
    return re.sub(r"\[[^\[\]]*\]", lambda m: m.group(0).replace("|", _PIPE), text)


def _link(m: re.Match) -> str:
    title, target = m.group(1).strip(), m.group(2).strip()
    if target.lower() == "smart-link" or not title:
        return title or target
    return title


def sanitize_jira_markup(text: str | None) -> str:
    if not text:
        return ""
    t = text.replace("\r\n", "\n").replace("\r", "\n").replace(_PIPE, "|")
    t = re.sub(r"-{1,2}>", "→", t).replace(">=", "≥").replace("<=", "≤")  # arrows and comparators -> typographic symbols
    t = re.sub(r"ApprovalsCFValue\{[^}]*\}", "", t)
    t = _TAGS.sub("", t)
    t = _LINK.sub(_link, t)
    t = re.sub(r"\[([A-Z][A-Z0-9]*-\d+)\]", r"\1", t)
    t = re.sub(r"\{\{([^}]*)\}\}", r"\1", t)
    t = re.sub(r"\*(\S(?:[^*\n]*\S)?)\*", r"\1", t)  # bold; "* item" bullets are untouched
    t = re.sub(r"(?m)^[ \t]*[#*][ \t]+", "- ", t)
    return "\n".join(line.rstrip() for line in t.split("\n")).strip()


def _week_of(d: date, weeks: list[dict]) -> int | None:
    return next((w["week"] for w in weeks if w["start"] <= d <= w["end"]), None)


def progress_entries(wiki_table_str: str | None, week_boundaries: list[dict]) -> list[dict]:
    """Every dated Progress Report row: {date, week (None when outside the cycle), done, plan, blockers}, sanitized."""
    if not wiki_table_str:
        return []
    parts = _DATE_ROW.split(_protect_links(wiki_table_str.replace("\r\n", "\n")))
    out = []
    for iso, body in zip(parts[1::2], parts[2::2]):
        cells = body.strip().rstrip("|").split("|")
        main, plan = cells[0], "\n".join(cells[1:])  # extra pipes (corrupt cells) stay in the plan
        m = _BLOCKER.search(main)
        completed, blockers = (main[: m.start()], main[m.end():]) if m else (main, "")
        if p := _PROGRESS_PART.search(completed):  # rule AL: prefer the part after "Tiến độ:"
            completed = completed[p.end():]
        try:
            day = date.fromisoformat(iso)
        except ValueError:  # e.g. 2026-02-30: skip the line instead of failing the whole upload
            continue
        out.append({
            "date": iso, "week": _week_of(day, week_boundaries),
            "done": sanitize_jira_markup(completed), "plan": sanitize_jira_markup(plan),
            "blockers": sanitize_jira_markup(blockers),
        })
    return out


def parse_progress_report(wiki_table_str: str | None, week_boundaries: list[dict]) -> dict[int, dict[str, str]]:
    buckets: dict[int, dict[str, list[str]]] = {}
    for e in progress_entries(wiki_table_str, week_boundaries):
        if e["week"] is None:
            continue
        b = buckets.setdefault(e["week"], {"completed": [], "plan": [], "blockers": []})
        for key, val in (("completed", e["done"]), ("plan", e["plan"]), ("blockers", e["blockers"])):
            if val:
                b[key].append(f"[{e['date']}] {val}")
    return {wk: {k: "\n".join(v) for k, v in b.items()} for wk, b in sorted(buckets.items())}


def parse_risk_notes(wiki_table_str: str | None, week_boundaries: list[dict]) -> dict[int, str]:
    """Risk Notes rows `|STT|Date|Mô tả|Todo|PIC|Deadline|` grouped by report week."""
    out: dict[int, list[str]] = {}
    for line in _protect_links(wiki_table_str or "").split("\n"):
        if not line.startswith("|") or line.startswith("||"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", cells[1]):
            continue
        try:
            wk = _week_of(date.fromisoformat(cells[1]), week_boundaries)
        except ValueError:
            continue
        if wk is None:
            continue
        desc = sanitize_jira_markup(cells[2])
        todo = sanitize_jira_markup(cells[3]) if len(cells) > 3 else ""
        out.setdefault(wk, []).append(f"{desc} (Đề xuất: {todo})" if todo else desc)
    return {wk: "\n".join(v) for wk, v in sorted(out.items())}


def parse_milestones(description_str: str | None) -> tuple[str, str]:
    """Return (goal, milestone_text): goal precedes `MILESTONE(S):`, milestones follow it."""
    desc = (description_str or "").replace("\r\n", "\n")
    m = _MILESTONE.search(desc)
    if not m:
        return sanitize_jira_markup(desc), ""
    goal = re.sub(r"\n?[ \t]*\d+\.[ \t]*$", "", desc[: m.start()].rstrip())  # drop heading number "4."
    return sanitize_jira_markup(goal), sanitize_jira_markup(desc[m.end():])
# ---------------------------------------------------------------------------------------------------------------------
# Fallback cho nội dung viết tự do (không theo mẫu): chỉ chạy khi mẫu chuẩn không có gì.
# Quy tắc cố định bằng code (có ngày mới trích; không đoán), để người dùng rà lại trước khi chốt báo cáo.
# ---------------------------------------------------------------------------------------------------------------------
_DMY = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?:/(\d{4}))?(?![\d/])")
_MS_HEAD = re.compile(r"(lịch trình|các mốc|mốc (?:quan trọng|dự kiến|thời gian|chính)|thời gian triển khai|timeline|kế hoạch triển khai)", re.I)
_PREP_TAIL = re.compile(r"\s*(?:vào\s+ngày|vào|ngày|từ|trước|đến|hạn|trong)\s*$", re.I)
_COMMENT_HEAD = re.compile(r"^\s*[^;\n]*;[^;\n]*;\s*")        # "29/Nov/26 12:55 AM;<id người>;nội dung"
_ROLE_TAG = re.compile(r"^\s*\[[^\]]*\]\s*")                   # "[PO - Tên]" ở đầu comment
_BULLET = re.compile(r"^\s*(?:[-*•]|#)\s+")
_NO_ISSUE = re.compile(r"((?:Hiện\s+)?không\s+có\s+(?:vấn\s+đề|rủi\s+ro|vướng\s+mắc)[^.\n]*\.?)\s*$", re.I)
_PLAN_SPLIT = re.compile(r"Kế hoạch(?:\s+(?:tuần\s+(?:tới|sau|này)|tiếp\s+theo))?\s*:", re.I)
_WEEK_PR = re.compile(r"^\s*Tuần\s*(\d)\b[^:\n]*:\s*", re.I)
_WEEK_CM = re.compile(r"cập nhật tiến độ\s+tuần\s*(\d)\b[^:\n]*:\s*", re.I)


def _iso(d: int, m: int, y: int) -> str | None:
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return None


def _label(text: str) -> str:
    t = re.sub(r"^[\s:;,.\-–—]+|[\s:;,.\-–—]+$", "", text)
    t = re.sub(r"^(?:và|rồi)\s+", "", t, flags=re.I)
    t = re.sub(r"[\s,;.]+(?:và|rồi)$", "", t, flags=re.I)
    t = re.sub(r"^[\s:;,.\-–—]+|[\s:;,.\-–—]+$", "", t)
    return (t[:1].upper() + t[1:]) if t else ""


def _dated_line(line: str, year: int) -> list[tuple[str, str]]:
    """Một dòng có ngày dd/mm[/yyyy] -> [(ISO, nội dung)]. Hai kiểu: "15/10: Xong..." (ngày trước) và "...vào ngày 30/11" (ngày sau)."""
    text = _BULLET.sub("", line.strip())
    ms = list(_DMY.finditer(text))
    if not ms:
        return []
    head = text[: ms[0].start()]
    if ":" in head and _MS_HEAD.search(head.split(":", 1)[0]):   # bỏ tiêu đề "Lịch trình và các mốc dự kiến:"
        text = text[len(head.split(":", 1)[0]) + 1:]
        ms = list(_DMY.finditer(text))
        head = text[: ms[0].start()] if ms else ""
    elif ":" in head and not _PREP_TAIL.search(head):             # câu dẫn "…theo dõi: 01/12 …"
        text = text[head.rindex(":") + 1:]
        ms = list(_DMY.finditer(text))
        head = text[: ms[0].start()] if ms else ""
    out: list[tuple[str, str]] = []
    text_first = bool(_PREP_TAIL.search(head)) and bool(head.strip())
    for k, m in enumerate(ms):
        iso = _iso(int(m.group(1)), int(m.group(2)), int(m.group(3) or year))
        if iso is None:
            continue
        if text_first:
            start = ms[k - 1].end() if k else 0
            label = _PREP_TAIL.sub("", text[start: m.start()])
        else:
            label = text[m.end(): ms[k + 1].start() if k + 1 < len(ms) else len(text)]
        label = _label(re.sub(r"\s*(?:vào\s+ngày|ngày|từ|trước|đến)\s*$", "", label, flags=re.I) if not text_first else label)
        if label:
            out.append((iso, label))
    return out


def free_milestones(description: str | None, comments: str | None, year: int) -> str:
    """Mốc viết tự do khi Description không có "MILESTONES:". Nguồn: đoạn "Lịch trình/Các mốc/Thời gian triển khai" trong
    Description; không có thì comment nhắc "mốc" kèm từ 2 ngày trở lên. Trả "YYYY-MM-DD nội dung" mỗi dòng, hoặc ""."""
    items: list[tuple[str, str]] = []
    lines = sanitize_jira_markup(description).split("\n")
    for i, ln in enumerate(lines):
        if not _MS_HEAD.search(ln[:60]):
            continue
        block = [ln]
        for nxt in lines[i + 1:]:
            if not nxt.strip() or re.match(r"^\s*\d+\.\s", nxt):
                break
            block.append(nxt)
        for b in block:
            items += _dated_line(b, year)
        if items:
            break
    if not items:
        for ln in (comments or "").split("\n"):
            body = _ROLE_TAG.sub("", _COMMENT_HEAD.sub("", ln, count=1))
            if re.search(r"mốc", body, re.I) and len(_DMY.findall(body)) >= 2:
                items = _dated_line(body, year)
                if len(items) >= 2:
                    break
    return "\n".join(f"{iso} {label}" for iso, label in sorted(dict.fromkeys(items)))


def _week_text(body: str) -> tuple[str, str]:
    """Văn bản một tuần -> (đã làm, kế hoạch). Câu "không có vấn đề…" ở cuối được giữ trong phần đã làm."""
    done, plan = body, ""
    if (m := _PLAN_SPLIT.search(body)):
        done, plan = body[: m.start()], body[m.end():]
    tail = ""
    if plan and (n := _NO_ISSUE.search(plan)):
        plan, tail = plan[: n.start()], n.group(1)
    done = " ".join(x.strip() for x in (done, tail) if x.strip())
    plan = plan.strip()
    return (done[:1].upper() + done[1:]), (f"- {plan[:1].upper()}{plan[1:]}" if plan else "")


def _stamp(wk: int, week_boundaries: list[dict], updated: date | None) -> str:
    """Ngày gắn vào tiến độ trích tự do: ngày cập nhật issue nếu rơi trong tuần đó, không thì ngày cuối tuần."""
    w = next((x for x in week_boundaries if x["week"] == wk), None)
    if w is None:
        return ""
    return (updated if updated and w["start"] <= updated <= w["end"] else w["end"]).isoformat()


def free_progress(progress_report: str | None, comments: str | None, week_boundaries: list[dict], have: set[int],
                  year: int, updated: date | None = None) -> dict[int, dict]:
    """Tiến độ tuần viết ngoài bảng: (a) Progress Report là văn xuôi "Tuần N (..): ... Kế hoạch tuần tới: ...";
    (b) comment "Cập nhật tiến độ tuần N: ...". Chỉ điền tuần mà bảng chưa có. {tuần: {date, done, plan}}."""
    out: dict[int, dict] = {}
    valid = {w["week"] for w in week_boundaries}
    text = sanitize_jira_markup(progress_report)
    if text and not _DATE_ROW.search(progress_report or "") and (m := _WEEK_PR.match(text)):
        wk = int(m.group(1))
        if wk in valid and wk not in have:
            done, plan = _week_text(text[m.end():].replace("\n", " "))
            if done:
                out[wk] = {"date": _stamp(wk, week_boundaries, updated), "done": done, "plan": plan}
    for ln in (comments or "").split("\n"):
        body = _ROLE_TAG.sub("", _COMMENT_HEAD.sub("", ln, count=1))
        m = _WEEK_CM.search(body)
        if not m:
            continue
        wk = int(m.group(1))
        if wk not in valid or wk in have or wk in out:
            continue
        done, plan = _week_text(body[m.end():])
        if done:
            out[wk] = {"date": _stamp(wk, week_boundaries, updated), "done": done, "plan": plan}
    return out

