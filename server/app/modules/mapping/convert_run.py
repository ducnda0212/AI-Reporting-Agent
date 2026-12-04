"""Run a user-edited mapping over the source rows: a quick dry run (counts + preview) and the full conversion (sample rows, export rows)."""
from server.app.modules.mapping import transforms as T

SAMPLE_ROWS = 3
MAX_EXAMPLES = 3
MAX_ROWS = 5000  # rows returned to the spreadsheet screen (the export is not capped)
AI_PREVIEW_ROWS = 40  # chạy thử / rà soát: cột "AI đọc hiểu" chỉ đọc chừng này dòng đầu; chạy thật và xuất file thì đọc hết


class MappingError(ValueError):
    """A mapping item points at a column the file does not have, or at an unknown transform."""


def _ai_values(tf: dict, srcs: list[str], records: list[dict], limit: int | None) -> list[tuple[str, str | None]]:
    from server.app.ai.row_ai import run_column  # phần AI nằm ở server/app/ai, import muộn để module mapping không phụ thuộc lúc nạp
    n = len(records) if limit is None else min(limit, len(records))
    got = run_column(tf, [[(r.get(s) or "").strip() for s in srcs] for r in records[:n]], srcs)
    return got + [("", None)] * (len(records) - n)


def _convert(headers: list[str], records: list[dict], mapping: list[dict], ai_limit: int | None = None) -> tuple[list[dict], list[list[str]]]:
    """-> (per-column stats, matrix[row][column]) with one converted value per template column."""
    known = set(headers)
    stats, matrix = [], [[""] * len(mapping) for _ in records]
    for j, m in enumerate(mapping):
        tf = dict(m.get("transform") or {"kind": "copy"})
        srcs = [s for s in (m.get("sources") or ([m["source"]] if m.get("source") else [])) if s]  # n:1 = nhiều cột nguồn
        kind = tf.get("kind", "copy")
        if kind not in T.KINDS:
            raise MappingError(f"E_MAPPING_INVALID: không có phép biến đổi '{kind}'")
        for s in srcs:
            if s not in known:
                raise MappingError(f"E_MAPPING_INVALID: file không có cột '{s}'")
        if not srcs and kind not in ("const", "auto"):
            kind = "empty"
        filled, warns, examples, preview = 0, 0, [], []
        ai_vals = _ai_values(tf, srcs, records, ai_limit) if kind == "ai" else None
        for i, r in enumerate(records):
            vals = [(r.get(s) or "").strip() for s in srcs]
            before = " | ".join(vals) if len(vals) > 1 else (vals[0] if vals else "")
            if kind == "auto" and not any(r.values()):
                continue  # dòng nguồn trống hẳn thì không đánh STT / ghi ngày
            res = T.Result(*ai_vals[i]) if ai_vals is not None else T.apply(kind, vals or [""], {**tf, "_row": i} if kind == "auto" else tf)
            matrix[i][j] = res.value
            if res.value:
                filled += 1
            if res.warning:
                warns += 1
                if res.warning not in examples and len(examples) < MAX_EXAMPLES:
                    examples.append(res.warning)
            if i < SAMPLE_ROWS:
                preview.append({"before": before, "after": res.value, "warning": res.warning})
        st = {"target": m["target"], "filled": filled, "warn_count": warns, "warn_examples": examples, "preview": preview}
        if ai_vals is not None and ai_limit is not None and len(records) > ai_limit:
            st["ai_partial"] = ai_limit  # chạy thử mới đọc chừng này dòng đầu
        stats.append(st)
    return stats, matrix


def _summary(records: list, stats: list[dict], matrix: list[list[str]]) -> dict:
    return {"rows_in": len(records), "rows_out": sum(1 for r in matrix if any(r)),
            "warnings_total": sum(s["warn_count"] for s in stats), "columns": stats}


def run(headers: list[str], records: list[dict], mapping: list[dict]) -> dict:
    stats, matrix = _convert(headers, records, mapping, ai_limit=AI_PREVIEW_ROWS)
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
