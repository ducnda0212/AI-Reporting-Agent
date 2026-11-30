"""Value normalization (sheet 3_Quy_doi_gia_tri): status, progress, AI lifecycle phase, dates."""
import re
from datetime import date

STATUS_VALUES = ("Chưa thực hiện", "Đang thực hiện", "Đã hoàn thành", "Tạm dừng", "Hủy")
PROGRESS_VALUES = ("Đúng tiến độ", "Chậm tiến độ", "Không theo dõi", "Có rủi ro")
PHASE_NAMES = (  # wording of the Jira "AI Lifecycle" field
    "Xác định bài toán AI & Ý tưởng sản phẩm", "Đặc tả yêu cầu nghiệp vụ", "Thiết kế kiến trúc giải pháp",
    "Thiết kế giao diện (UI/UX)", "Chuẩn bị và xử lý dữ liệu", "Huấn luyện và tinh chỉnh mô hình",
    "Đóng gói mô hình và phát triển API", "Tích hợp phần mềm và ghi log sự kiện", "Kiểm thử chất lượng (SIT/UAT/A-B Test)",
    "Triển khai thử nghiệm (Pilot)", "Đưa vào vận hành (Go-Live)", "Vận hành, giám sát và tối ưu liên tục",
)

# Jira values not listed here (Blocked, typos...) are kept raw and warned about.
# Display-case keys: these are the defaults seeded into MappingConfig; lookup goes through _key().
DEFAULT_STATUS_MAP = {
    "To Do": "Chưa thực hiện", "Open": "Chưa thực hiện", "Backlog": "Chưa thực hiện",
    "In Progress": "Đang thực hiện", "Reopened": "Đang thực hiện",
    "Monitoring": "Đang thực hiện",
    "Done": "Đã hoàn thành", "Closed": "Đã hoàn thành", "Resolved": "Đã hoàn thành",
    "Hold": "Tạm dừng", "On Hold": "Tạm dừng", "Paused": "Tạm dừng", "Waiting": "Tạm dừng", "Pending": "Tạm dừng",
    "Cancelled": "Hủy", "Canceled": "Hủy", "Won't Do": "Hủy",
}
DEFAULT_PROGRESS_MAP = {
    "On Track": "Đúng tiến độ", "Đúng tiến độ": "Đúng tiến độ",
    "Off Track": "Chậm tiến độ", "Delayed": "Chậm tiến độ", "Trễ hạn": "Chậm tiến độ", "Chậm tiến độ": "Chậm tiến độ",
    "Late": "Chậm tiến độ", "Behind": "Chậm tiến độ", "Behind Schedule": "Chậm tiến độ",
    "At Risk": "Có rủi ro", "Rủi ro": "Có rủi ro", "Có rủi ro": "Có rủi ro",
    "Not tracking": "Không theo dõi", "Không theo dõi": "Không theo dõi",
}
DEFAULT_PHASE_MAP = {str(n): f"{n}. {name}" for n, name in enumerate(PHASE_NAMES, 1)}


def _key(val: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[-_]", " ", val)).strip().casefold()


def keyed(table: dict[str, str]) -> dict[str, str]:
    return {_key(k): v for k, v in table.items()}


_STATUS_MAP, _PROGRESS_MAP, _PHASE_MAP = keyed(DEFAULT_STATUS_MAP), keyed(DEFAULT_PROGRESS_MAP), DEFAULT_PHASE_MAP


def _lookup(table: dict[str, str], val: str | None) -> str:
    if not val or not val.strip():
        return ""
    return table.get(_key(val), val.strip())


# `table` (optional) is an already-`keyed()` custom map from a MappingConfig; None = Phase-1 defaults.
def normalize_status(val: str | None, table: dict[str, str] | None = None) -> str:
    return _lookup(table or _STATUS_MAP, val)


def normalize_progress(val: str | None, table: dict[str, str] | None = None) -> str:
    return _lookup(table or _PROGRESS_MAP, val)


def phase_number(val: str | None, bucket: dict[str, int] | None = None) -> int:
    """AI lifecycle step 1..12 of a raw Jira phase (explicit `bucket` entry first, else its leading number); 0 = unknown."""
    if not val or not val.strip() or val.strip().upper() == "TBD":
        return 0
    if bucket and val.strip() in bucket:
        return bucket[val.strip()]
    m = re.match(r"\s*(?:phase|bước|buoc|step)?\s*(\d{1,2})\b", val, re.I)
    return int(m.group(1)) if m and 1 <= int(m.group(1)) <= len(PHASE_NAMES) else 0


def normalize_phase(val: str | None, table: dict[str, str] | None = None, bucket: dict[str, int] | None = None) -> str:
    if not val or not val.strip() or val.strip().upper() == "TBD":
        return ""
    if n := phase_number(val, bucket):
        return (table or _PHASE_MAP).get(str(n), val.strip())
    return val.strip()


_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def _mk(y: int, m: int, d: int) -> date | None:
    try:
        return date(y + 2000 if y < 100 else y, m, d)
    except ValueError:
        return None


def infer_column_day_first(values: list[str]) -> bool:
    """One order for a whole date column: D/M/Y when any first part is > 12, M/D/Y when any second is (Jira default)."""
    for v in values:
        if m := re.match(r"\s*(\d{1,2})/(\d{1,2})/\d{4}", v or ""):
            a, b = int(m.group(1)), int(m.group(2))
            if a > 12:
                return True
            if b > 12:
                return False
    return False


def parse_jira_date(val: str | None, day_first: bool = False) -> date | None:
    """Locale-proof parse of Jira dates; the time part is ignored. `day_first`: a/b/Y is D/M/Y (see infer_column_day_first)."""
    if not val:
        return None
    s = val.strip()
    if m := re.match(r"(\d{4})-(\d{2})-(\d{2})", s):
        return _mk(*map(int, m.groups()))
    if m := re.match(r"(\d{1,2})/([A-Za-z]{3})/(\d{2,4})", s):  # 31/Dec/26 12:00 AM
        mon = _MONTHS.get(m.group(2).lower())
        return _mk(int(m.group(3)), mon, int(m.group(1))) if mon else None
    if m := re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", s):
        a, b, y = map(int, m.groups())
        # shortcut: ambiguous a/b/Y defaults to M/D/Y (Jira export format) unless the column says D/M/Y
        return (_mk(y, b, a) or _mk(y, a, b)) if day_first else (_mk(y, a, b) or _mk(y, b, a))
    return None
