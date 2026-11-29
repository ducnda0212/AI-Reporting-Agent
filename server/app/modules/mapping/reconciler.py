"""Method A: every Jira ticket lands somewhere - a report row, or an audit subtask of the row its parent chain leads to.

Roots (one ReportRow each): tickets whose parent is not in the file (a Task/Subtask then gets "<group> - mới"), and
non-Subtasks with a parent but their own DA code (not a sub-step of an ancestor's code, not x.x.x). Everything else
(Subtasks, code-less / x.x.x / sub-step Tasks under a parent in the file) is a subtask of the nearest root above it.
"""
from server.app.modules.mapping.resolved import resolve_mapping
from server.app.modules.mapping.rule_engine import issue_code, map_jira_issue_to_row
from server.app.schemas.ingest import OrphanIssue
from server.app.schemas.row import ReportRow, SubtaskAudit


def _ancestor(code: str, codes: set[str]) -> str | None:
    """I.C.1.2.1.1 -> I.C.1.2 (shortest dotted prefix that is a coded project in the file)."""
    parts = code.split(".")
    return next((p for n in range(2, len(parts)) if (p := ".".join(parts[:n])) in codes), None)


def _is_subtask(rec: dict) -> bool:
    return (rec.get("Issue Type") or "").strip().casefold() in ("subtask", "sub-task")


def _parent(rec: dict) -> str:
    return (rec.get("Parent key") or "").strip()


def reconcile_issues(
    records: list[dict], catalog: dict, week_boundaries: list[dict],
    mapping=None, assignments: dict[str, str] | None = None, ref_date=None,
) -> tuple[list[ReportRow], list[OrphanIssue]]:
    """`mapping`: MappingConfig/None for the rule engine. `assignments` is kept for callers only: Method A leaves no
    orphans to re-link, so the second value is always []."""
    mapping = resolve_mapping(mapping)  # parse the config once, not per row
    by_key = {k: r for r in records if (k := r.get("Issue key", ""))}
    codes = [issue_code(rec, mapping) for rec in records]
    code_of = {rec.get("Issue key", ""): c for rec, c in zip(records, codes)}

    def ancestor_codes(rec: dict) -> set[str]:
        found, seen = set(), {rec.get("Issue key", "")}
        while (p := _parent(rec)) in by_key and p not in seen:  # visited set: Parent-key cycles end the walk
            seen.add(p)
            rec = by_key[p]
            if code_of[p]:
                found.add(code_of[p])
        return found

    def is_root(rec: dict, code: str | None) -> bool:
        if _parent(rec) not in by_key:  # no parent, or its parent is outside the file
            return True
        return not _is_subtask(rec) and bool(code) and code != "x.x.x" and not _ancestor(code, ancestor_codes(rec))

    roots = {i for i, rec in enumerate(records) if is_root(rec, codes[i])}
    index = {rec.get("Issue key"): i for i, rec in enumerate(records)}
    owner: dict[int, int] = {}  # child index -> root index
    for i, rec in enumerate(records):
        if i in roots:
            continue
        cur, seen = rec, {rec.get("Issue key", "")}
        while (j := index[_parent(cur)]) not in roots:
            if _parent(records[j]) in seen:  # Parent-key cycle: the ticket closing it becomes a row, nothing is lost
                roots.add(j)
                break
            seen.add(_parent(cur))
            cur = records[j]
        if j != i:
            owner[i] = j

    rows: list[ReportRow] = []
    row_at: dict[int, ReportRow] = {}
    for i, rec in enumerate(records):
        if i not in roots:
            continue
        code = codes[i]
        p = _parent(rec)
        lost = (rec.get("Issue Type") or "").strip().casefold() != "epic" and (
            _is_subtask(rec) or (bool(p) and p not in by_key))
        row = map_jira_issue_to_row(
            rec, catalog.get(code), week_boundaries, i=len(rows), mapping_config=mapping, ref_date=ref_date,
            fallback_code=rec.get("Issue key", "") or f"ROW-{i + 1}", missing_parent=lost,
        )
        row.isNew = (code not in catalog) if (code and catalog) else False
        rows.append(row)
        row_at[i] = row
    for i, rec in enumerate(records):  # file order keeps subtask order stable
        if i in owner:
            row_at[owner[i]].subtasks.append(SubtaskAudit(
                key=rec.get("Issue key", ""), summary=rec.get("Summary", ""), status=rec.get("Status", ""),
                assignee=rec.get("Assignee", ""),
            ))
    for row in rows:
        row.nChild = len(row.subtasks)
    return rows, []
