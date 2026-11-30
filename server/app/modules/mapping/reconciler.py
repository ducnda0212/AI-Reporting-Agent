"""Jira hierarchy -> report rows: an Epic is a workstream (Mảng việc) and never a row; each Task is one project row;
Subtasks are dropped. A Task under another Task is a row only when it carries its own DA code (not a sub-step of an
ancestor's code, not x.x.x). The Epic found up the parent chain names the row's workstream.
"""
from server.app.modules.mapping.normalizer import infer_column_day_first
from server.app.modules.mapping.resolved import resolve_mapping
from server.app.modules.mapping.rule_engine import issue_code, map_jira_issue_to_row
from server.app.schemas.ingest import OrphanIssue
from server.app.schemas.row import ReportRow


def _ancestor(code: str, codes: set[str]) -> str | None:
    """I.C.1.2.1.1 -> I.C.1.2 (shortest dotted prefix that is a coded project in the file)."""
    parts = code.split(".")
    return next((p for n in range(2, len(parts)) if (p := ".".join(parts[:n])) in codes), None)


def _is_epic(rec: dict) -> bool:
    return (rec.get("Issue Type") or "").strip().casefold() == "epic"


def _is_subtask(rec: dict) -> bool:
    return (rec.get("Issue Type") or "").strip().casefold() in ("subtask", "sub-task")


def _parent(rec: dict) -> str:
    return (rec.get("Parent key") or "").strip()


def reconcile_issues(
    records: list[dict], catalog: dict, week_boundaries: list[dict],
    mapping=None, assignments: dict[str, str] | None = None, ref_date=None,
) -> tuple[list[ReportRow], list[OrphanIssue]]:
    """`mapping`: MappingConfig/None for the rule engine. `assignments` is kept for callers only: nothing is left to
    re-link, so the second value is always []."""
    mapping = resolve_mapping(mapping)  # parse the config once, not per row
    by_key = {k: r for r in records if (k := r.get("Issue key", ""))}
    day_first = infer_column_day_first([r.get(c, "") for r in records for c in ("Due date", "Custom field (Start date)", "Updated")])
    code_of = {rec.get("Issue key", ""): issue_code(rec, mapping) for rec in records}

    def chain(rec: dict) -> list[dict]:
        """Ancestors nearest first; a visited set ends Parent-key cycles."""
        found, seen = [], {rec.get("Issue key", "")}
        while (p := _parent(rec)) in by_key and p not in seen:
            seen.add(p)
            rec = by_key[p]
            found.append(rec)
        return found

    def is_row(rec: dict, code: str | None, ancestors: list[dict]) -> bool:
        if _is_epic(rec) or _is_subtask(rec):
            return False
        p = _parent(rec)
        if p not in by_key or _is_epic(by_key[p]):  # no parent / parent outside the file / parent is its Epic
            return True
        taken = {c for a in ancestors if (c := code_of.get(a.get("Issue key", "")))}
        return bool(code) and code != "x.x.x" and not _ancestor(code, taken)

    rows: list[ReportRow] = []
    for i, rec in enumerate(records):
        ancestors = chain(rec)
        code = code_of[rec.get("Issue key", "")]
        if not is_row(rec, code, ancestors):
            continue
        epic = next((a for a in ancestors if _is_epic(a)), None)
        if epic is None and (ps := (rec.get("Parent summary") or "").strip()) and _parent(rec) not in by_key:
            epic = {"Summary": ps}  # parent Epic filtered out of the file: Jira still tells its name
        row = map_jira_issue_to_row(
            rec, catalog.get(code), week_boundaries, i=len(rows), mapping_config=mapping, ref_date=ref_date,
            fallback_code=rec.get("Issue key", "") or f"ROW-{i + 1}",
            missing_parent=bool(_parent(rec)) and _parent(rec) not in by_key and epic is None, epic_info=epic, day_first=day_first,
        )
        row.isNew = (code not in catalog) if (code and catalog) else False
        rows.append(row)
    return rows, []
