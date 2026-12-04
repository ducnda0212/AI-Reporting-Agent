"""Target report template (CSV/XLSX, one header row) -> TemplateSchema: column names, inferred kinds, allowed values."""
import re
from collections import Counter
from dataclasses import dataclass, field

from server.app.modules.mapping.generic_reader import read_generic_meta
from server.app.modules.mapping.profile import profile_table

_DATE_RE = re.compile(r"^\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?$")  # cả ô là MỘT ngày ("01/11/2026 - 30/11/2026" là khoảng, không phải ngày)
_NUM_RE = re.compile(r"^-?\d+([.,]\d+)?%?$")
EXAMPLES = 8     # số ví dụ giữ lại mỗi cột mẫu
MAX_ALLOWED = 8  # a column with more distinct values than this is free text, not a list


@dataclass
class TemplateColumn:
    name: str
    kind: str = "text"  # text | date | number
    allowed: list[str] = field(default_factory=list)  # filled only when the sample rows show a short closed list
    dist: list[tuple[str, int]] = field(default_factory=list)  # the same list with how often each label appears (playbook: phân bố = dấu vân tay)
    examples: list[str] = field(default_factory=list)  # vài giá trị ví dụ khác nhau của mẫu: dùng để gióng vào ô nguồn và học hình dạng cần cắt
    const: str = ""  # mọi dòng ví dụ của mẫu cùng một nội dung (playbook B1.5 nhóm d: mẫu có sẵn nội dung)


@dataclass
class TemplateSchema:
    columns: list[TemplateColumn]
    sample_rows: int
    profile: dict | None = None  # hồ sơ bảng mẫu (cảnh báo hai đầu), không dùng để chấm điểm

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


def _dropdowns(file_bytes: bytes, names: list[str]) -> dict[str, list[str]]:
    """Danh sách thả xuống (Data Validation kiểu List) của file .xlsx -> {tên cột mẫu: các giá trị cho phép}. Mẫu báo cáo thật hay có sẵn
    ô chọn Trạng thái/Mức độ dù chưa có dòng nào: đó là tập giá trị đích rõ nhất. Lỗi gì thì bỏ qua (chỉ là tín hiệu thêm)."""
    out: dict[str, list[str]] = {}
    try:
        import io

        import openpyxl
        from openpyxl.utils import range_boundaries
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
        for ws in wb.worksheets:
            by_col: dict[int, str] = {}
            for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 12)):
                hit = {c.column: str(c.value).strip() for c in row if c.value is not None and str(c.value).strip() in names}
                if len(hit) > len(by_col):
                    by_col = hit
            if not by_col:
                continue
            for dv in ws.data_validations.dataValidation:
                if dv.type != "list" or not dv.formula1:
                    continue
                f = str(dv.formula1).strip()
                if f.startswith('"') and f.endswith('"'):
                    vals = [v.strip() for v in f.strip('"').split(",") if v.strip()]
                else:
                    ref = f.split("!")[-1].replace("$", "")
                    sheet = wb[f.split("!")[0].strip("'")] if "!" in f and f.split("!")[0].strip("'") in wb.sheetnames else ws
                    try:
                        c1, r1, c2, r2 = range_boundaries(ref)
                    except ValueError:
                        continue
                    vals = [str(c.value).strip() for row in sheet.iter_rows(min_col=c1, min_row=r1, max_col=c2, max_row=r2) for c in row if c.value not in (None, "")]
                if not 1 < len(vals) <= 30:
                    continue
                for rng in str(dv.sqref).split():
                    try:
                        mc, _, xc, _ = range_boundaries(rng)
                    except ValueError:
                        continue
                    for ci in range(mc, xc + 1):
                        if ci in by_col:
                            out.setdefault(by_col[ci], list(dict.fromkeys(vals)))
    except Exception:  # noqa: BLE001
        return out
    return out


def read_template(file_bytes: bytes, filename: str, sheet_index: int = -1) -> TemplateSchema:
    """Header names are always kept; kinds/allowed values are inferred only from sample rows the template may contain."""
    t, meta = read_generic_meta(file_bytes, filename, sheet_index, pivot=False)
    cols = []
    for h in t.headers:
        vals = [r.get(h, "").strip() for r in t.records]
        vals = [v for v in vals if v]
        distinct = list(dict.fromkeys(vals))
        kind = _kind(vals)
        # a closed list needs text values that repeat; dates/numbers/all-different notes are not lists
        closed = kind == "text" and len(vals) >= 3 and 1 < len(distinct) <= MAX_ALLOWED and len(distinct) < len(vals)
        const = distinct[0] if len(vals) >= 2 and len(distinct) == 1 and len(vals) == len(t.records) else ""
        cols.append(TemplateColumn(h, kind, distinct if closed else [], Counter(vals).most_common() if closed else [], const=const, examples=distinct[:EXAMPLES]))
    if filename.lower().endswith((".xlsx", ".xlsm")):
        drop = _dropdowns(file_bytes, t.headers)
        for c in cols:  # ô chọn thả xuống của mẫu thắng danh sách suy ra từ vài dòng ví dụ
            if drop.get(c.name):
                c.allowed, c.dist, c.kind = drop[c.name], [(v, 0) for v in drop[c.name]], "text"
    return TemplateSchema(cols, len(t.records), profile_table(t.headers, t.records, meta, template=True))
