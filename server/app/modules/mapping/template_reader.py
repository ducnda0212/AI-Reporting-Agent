"""Target report template (CSV/XLSX, one header row) -> TemplateSchema: column names, inferred kinds, allowed values."""
import re
from dataclasses import dataclass, field

from server.app.modules.mapping.generic_reader import read_generic

_DATE_RE = re.compile(r"^\d{1,4}[-/]\d{1,2}[-/]\d{1,4}")
_NUM_RE = re.compile(r"^-?\d+([.,]\d+)?%?$")
MAX_ALLOWED = 8  # a column with more distinct values than this is free text, not a list


@dataclass
class TemplateColumn:
    name: str
    kind: str = "text"  # text | date | number
    allowed: list[str] = field(default_factory=list)  # filled only when the sample rows show a short closed list


@dataclass
class TemplateSchema:
    columns: list[TemplateColumn]
    sample_rows: int

    @property
    def names(self) -> list[str]:
        return [c.name for c in self.columns]


def _kind(values: list[str]) -> str:
    if not values:
        return "text"
    if all(_DATE_RE.match(v) for v in values):
        return "date"
    if all(_NUM_RE.match(v) for v in values):
        return "number"
    return "text"


def read_template(file_bytes: bytes, filename: str, sheet_index: int = -1) -> TemplateSchema:
    """Header names are always kept; kinds/allowed values are inferred only from sample rows the template may contain."""
    t = read_generic(file_bytes, filename, sheet_index)
    cols = []
    for h in t.headers:
        vals = [r.get(h, "").strip() for r in t.records]
        vals = [v for v in vals if v]
        distinct = list(dict.fromkeys(vals))
        kind = _kind(vals)
        # a closed list needs text values that repeat; dates/numbers/all-different notes are not lists
        closed = kind == "text" and len(vals) >= 3 and 1 < len(distinct) <= MAX_ALLOWED and len(distinct) < len(vals)
        cols.append(TemplateColumn(h, kind, distinct if closed else []))
    return TemplateSchema(cols, len(t.records))
