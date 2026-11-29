from collections import Counter

from server.app.schemas.ingest import DiffSummary
from server.app.schemas.row import SOURCE_FIELDS, ReportRow


def row_uids(pairs: list[tuple[str, str]]) -> list[str]:
    """Stable id of each (key, ma) row: the Issue key when unique, else "<ma>#<n-th occurrence>" (3 "x.x.x" rows stay apart)."""
    keys, seen = Counter(k for k, _ in pairs), Counter()
    out = []
    for k, ma in pairs:
        seen[ma] += 1
        out.append(k if k and keys[k] == 1 else f"{ma}#{seen[ma]}")
    return out


def _uids(rows: list[ReportRow]) -> list[str]:
    return row_uids([(r.key, r.ma) for r in rows])


def match_prev(prev: list[dict], rows: list[ReportRow]) -> list[dict | None]:
    """Previous (JSON) row of each row: same uid, else the same `ma` when it is unique on both sides (as before uids)."""
    by_uid = dict(zip(row_uids([(r.get("key", ""), r.get("ma", "")) for r in prev]), prev))
    old_ma, new_ma = Counter(r.get("ma", "") for r in prev), Counter(r.ma for r in rows)
    by_ma = {m: r for r in prev if (m := r.get("ma", "")) and old_ma[m] == 1}
    return [by_uid.get(u) or (by_ma.get(r.ma) if new_ma[r.ma] == 1 else None) for u, r in zip(_uids(rows), rows)]


def compute_diff(
    prev_rows: list[ReportRow] | None, new_rows: list[ReportRow], overrides: dict[str, dict[str, str]]
) -> tuple[DiffSummary, list[ReportRow]]:
    """Compare Jira-sourced rows (`prev_rows` must be the previous *source* rows, before overrides).

    Overrides ({row uid, Issue key or ma: fields}) are re-applied on top of `new_rows`. A row is flagged `needs_review` when a
    field the user overrode changed at its Jira source since the previous upload. With a previous upload, a row it
    lacked is `isNew` (the template catalog is empty).
    """
    prev = dict(zip(_uids(prev_rows or []), prev_rows or []))
    new_ids = _uids(new_rows)
    changed: set[str] = set()
    merged: list[ReportRow] = []
    for uid, row in zip(new_ids, new_rows):
        old = prev.get(uid)
        diff_fields = {f for f in SOURCE_FIELDS if old is not None and getattr(old, f) != getattr(row, f)}
        if diff_fields:
            changed.add(uid)
        picked = overrides.get(uid) or overrides.get(row.key) or overrides.get(row.ma) or {}
        ovr = {f: v for f, v in picked.items() if f in SOURCE_FIELDS}
        merged.append(row.model_copy(update={
            **ovr, "ovr": ovr, "needs_review": bool(diff_fields & ovr.keys()),
            "isNew": row.isNew or (prev_rows is not None and old is None),
        }))
    new_set = set(new_ids)
    summary = DiffSummary(
        has_previous_session=prev_rows is not None,
        added_projects=[r.ma for uid, r in zip(new_ids, new_rows) if uid not in prev] if prev_rows is not None else [],
        removed_projects=[r.ma for uid, r in prev.items() if uid not in new_set],
        modified_count=len(changed),
    )
    return summary, merged
