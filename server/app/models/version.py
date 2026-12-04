from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from server.app.models.base import Base


class ReportVersion(Base):
    """Immutable locked report: the cell snapshot a PMO signed off for one week (v1, v2... per cycle month + week)."""
    __tablename__ = "report_versions"

    id: Mapped[str] = mapped_column(String, primary_key=True)  # ver_YYYY_MM_wN_vK
    session_id: Mapped[str] = mapped_column(String, index=True)
    cycle_id: Mapped[str] = mapped_column(String, index=True)
    cycle_month: Mapped[str] = mapped_column(String, index=True)  # YYYY_MM: keeps wk|v apart across months
    wk: Mapped[str] = mapped_column(String, index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    locked_by: Mapped[str] = mapped_column(String)
    locked_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    at_label: Mapped[str] = mapped_column(String, default="")
    note: Mapped[str] = mapped_column(Text, default="")
    file_name: Mapped[str] = mapped_column(String, default="")
    exported_file: Mapped[str | None] = mapped_column(String, nullable=True)
    export_path: Mapped[str | None] = mapped_column(String, nullable=True)
    snap_json: Mapped[str] = mapped_column(Text)  # {"ma|field": value}
    raw_notes_json: Mapped[str] = mapped_column(Text, default="{}")  # {ma: note without the "sửa tay" suffix}
    fmt_json: Mapped[str] = mapped_column(Text, default="{}")  # {"ma|field": CellFormat}
    wrap_json: Mapped[str] = mapped_column(Text, default="{}")
    hidden_json: Mapped[str] = mapped_column(Text, default="{}")
    stats_json: Mapped[str] = mapped_column(Text, default="{}")
    changes_json: Mapped[str] = mapped_column(Text, default="[]")  # [[ma, column, old, new]]
    edits_json: Mapped[str] = mapped_column(Text, default="[]")  # [{t, day, a, o, d}]
    # Quản lý bản (hệ thống, không phải AI): tên, nhãn, bản chính thức của tuần, xoá mềm, bản sửa nội dung, lịch sử sửa thông tin
    title: Mapped[str] = mapped_column(String, default="")
    tags_json: Mapped[str] = mapped_column(Text, default="[]")
    official: Mapped[bool] = mapped_column(Boolean, default=False)  # chọn tay; không bản nào chọn thì bản mới nhất của tuần là chính thức
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # xoá mềm: ẩn khỏi danh sách, khôi phục được
    rev_no: Mapped[int] = mapped_column(Integer, default=0)  # 0 = bản chốt; 1, 2… = bản sửa nội dung (Bản 2.1, 2.2)
    parent_id: Mapped[str | None] = mapped_column(String, nullable=True)  # bản sửa: sửa từ bản nào
    history_json: Mapped[str] = mapped_column(Text, default="[]")  # [{at, by, a, d}] sửa tên / ghi chú / nhãn / chính thức / xoá
