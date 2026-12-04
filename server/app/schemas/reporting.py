from typing import Literal

from pydantic import Field

from server.app.schemas.common import ApiModel

WeekKey = Literal["w1", "w2", "w3", "w4"]


class VerEditEntry(ApiModel):
    t: str = ""
    day: str = ""
    a: str = ""
    o: str = ""
    d: str = ""


class VersionStats(ApiModel):
    rows: int = 0
    hand: int = 0
    ai: int = 0


class LockReportRequest(ApiModel):
    session_id: str
    cycle_id: str
    wk: WeekKey
    by: str
    note: str = ""
    file_name: str = ""
    snap: dict[str, str | None] = Field(default_factory=dict)  # "ma|field" -> value
    raw_notes: dict[str, str] = Field(default_factory=dict)  # ma -> note without the manual-edit suffix
    fmt: dict[str, dict] = Field(default_factory=dict)
    wrap: dict[str, bool] = Field(default_factory=dict)
    hidden: dict[str, bool] = Field(default_factory=dict)
    stats: VersionStats | None = None
    edits: list[VerEditEntry] | None = None  # None = derive from the session draft's audit log
    log_seq: int = 0


class VersionHistoryEntry(ApiModel):
    at: str = ""
    by: str = ""
    a: str = ""  # việc: "Đổi tên", "Sửa ghi chú", "Sửa nhãn", "Đặt làm bản chính thức", "Xoá", "Khôi phục", "Tạo bản sửa"
    d: str = ""  # chi tiết: "cũ → mới"


class VersionPatchRequest(ApiModel):
    """Sửa thông tin của bản (không đổi nội dung ô). Trường None = giữ nguyên."""
    by: str
    title: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=2000)
    tags: list[str] | None = None


class VersionActionRequest(ApiModel):
    by: str


class ReviseVersionRequest(ApiModel):
    """Sửa nội dung một bản đã chốt: lưu thành bản sửa (Bản 2 → 2.1), bản gốc giữ nguyên."""
    by: str
    note: str = ""
    snap: dict[str, str | None] = Field(default_factory=dict)
    raw_notes: dict[str, str] = Field(default_factory=dict)
    fmt: dict[str, dict] = Field(default_factory=dict)
    wrap: dict[str, bool] = Field(default_factory=dict)
    hidden: dict[str, bool] = Field(default_factory=dict)
    stats: VersionStats | None = None
    edits: list[VerEditEntry] = Field(default_factory=list)


class ExportExcelRequest(ApiModel):
    version_id: str
    file_name: str = ""
    ex_cols: Literal["vis", "all"] = "vis"
    hidden: dict[str, bool] | None = None  # None = the hidden columns saved with the version
    only_current_week: bool = False
    append_override_note: bool = True
    commit_export: bool = True  # False: just build the file (Desktop asks where to save first), POST confirm-export once saved
    is_edit_wk: bool = False  # editing an older week: the export is not logged on the current week's draft


class ConfirmExportRequest(ApiModel):
    file_name: str = ""
    is_edit_wk: bool = False


class VersionOut(ApiModel):
    """Client `VersionItem`."""
    id: str
    session_id: str
    cycle_id: str
    wk: WeekKey
    v: int
    by: str
    at: str
    note: str = ""
    exported: str | None = None
    fileName: str = ""
    mine: bool = True
    stats: VersionStats = Field(default_factory=VersionStats)
    changes: list[list[str | None]] = Field(default_factory=list)
    snap: dict[str, str | None] = Field(default_factory=dict)
    fmt: dict[str, dict] = Field(default_factory=dict)
    wrap: dict[str, bool] = Field(default_factory=dict)
    hidden: dict[str, bool] = Field(default_factory=dict)
    edits: list[VerEditEntry] = Field(default_factory=list)
    title: str = ""
    tags: list[str] = Field(default_factory=list)
    official: bool = False  # bản chính thức của tuần (chọn tay, hoặc bản mới nhất khi chưa chọn): dùng để vẽ xu hướng
    pinned: bool = False  # chính thức do người dùng chọn (không phải mặc định)
    deleted: bool = False
    rev: int = 0
    parent_id: str | None = None
    history: list[VersionHistoryEntry] = Field(default_factory=list)
