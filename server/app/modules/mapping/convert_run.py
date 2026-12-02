"""Run a user-edited mapping over the source rows: a quick dry run (counts + preview) and the full conversion (sample rows, export rows)."""
from server.app.modules.mapping import transforms as T

SAMPLE_ROWS = 3
MAX_EXAMPLES = 3
MAX_ROWS = 5000  # rows returned to the spreadsheet screen (the export is not capped)


class MappingError(ValueError):
    """A mapping item points at a column the file does not have, or at an unknown transform."""


def _convert(headers: list[str], records: list[dict], mapping: list[dict]) -> tuple[list[dict], list[list[str]]]:
    """-> (per-column stats, matrix[row][column]) with one converted value per template column."""
    known = set(headers)
    stats, matrix = [], [[""] * len(mapping) for _ in records]
    for j, m in enumerate(mapping):
        src, tf = m.get("source"), dict(m.get("transform") or {"kind": "copy"})
        kind = tf.get("kind", "copy")
        if kind not in T.KINDS:
            raise MappingError(f"E_MAPPING_INVALID: không có phép biến đổi '{kind}'")
        if src is not None and src not in known:
            raise MappingError(f"E_MAPPING_INVALID: file không có cột '{src}'")
        filled, warns, examples, preview = 0, 0, [], []
        for i, r in enumerate(records):
            before = (r.get(src) or "").strip() if src else ""
            res = T.apply("empty" if src is None else kind, [before], tf)
            matrix[i][j] = res.value
            if res.value:
                filled += 1
            if res.warning:
                warns += 1
                if res.warning not in examples and len(examples) < MAX_EXAMPLES:
                    examples.append(res.warning)
            if i < SAMPLE_ROWS:
                preview.append({"before": before, "after": res.value, "warning": res.warning})
        stats.append({"target": m["target"], "filled": filled, "warn_count": warns, "warn_examples": examples, "preview": preview})
    return stats, matrix


def _summary(records: list, stats: list[dict], matrix: list[list[str]]) -> dict:
    return {"rows_in": len(records), "rows_out": sum(1 for r in matrix if any(r)),
            "warnings_total": sum(s["warn_count"] for s in stats), "columns": stats}


def run(headers: list[str], records: list[dict], mapping: list[dict]) -> dict:
    stats, matrix = _convert(headers, records, mapping)
    return _summary(records, stats, matrix)


def run_full(headers: list[str], records: list[dict], mapping: list[dict]) -> dict:
    """Same numbers as `run`, plus the template column names and the converted table (rows with at least one value, up to MAX_ROWS)."""
    stats, matrix = _convert(headers, records, mapping)
    kept = [r for r in matrix if any(r)]
    return {**_summary(records, stats, matrix), "targets": [m["target"] for m in mapping], "rows": kept[:MAX_ROWS], "truncated": len(kept) > MAX_ROWS}


def export_rows(headers: list[str], records: list[dict], mapping: list[dict]) -> tuple[list[str], list[list[str]]]:
    """Template header + every converted row that has at least one value."""
    _, matrix = _convert(headers, records, mapping)
    return [m["target"] for m in mapping], [r for r in matrix if any(r)]
