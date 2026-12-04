"""Bảng mẫu riêng (cột bất kỳ). Hai bảng RIÊNG, không đụng tới phiên Jira, bản nháp hay bản chốt của báo cáo PMO."""
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from server.app.models.base import Base


class CustomTable(Base):
    """Bản đang làm của một bảng mẫu riêng."""
    __tablename__ = "custom_tables"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    series: Mapped[str] = mapped_column(String, index=True)  # sha1 bộ cột: các bảng cùng mẫu dùng chung một dãy phiên bản
    file_name: Mapped[str] = mapped_column(String, default="")
    columns_json: Mapped[str] = mapped_column(Text)
    rows_json: Mapped[str] = mapped_column(Text)
    state_json: Mapped[str] = mapped_column(Text, default="{}")  # ô sửa tay, định dạng, cột ẩn, nhật ký… do giao diện giữ
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)


class CustomVersion(Base):
    """Bản đã chốt của một mẫu riêng: nội dung không đổi sau khi chốt."""
    __tablename__ = "custom_versions"
    __table_args__ = (UniqueConstraint("series", "version_no"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    series: Mapped[str] = mapped_column(String, index=True)
    table_id: Mapped[str] = mapped_column(String)
    version_no: Mapped[int] = mapped_column(Integer)
    locked_by: Mapped[str] = mapped_column(String)
    locked_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    note: Mapped[str] = mapped_column(Text, default="")
    file_name: Mapped[str] = mapped_column(String, default="")
    columns_json: Mapped[str] = mapped_column(Text)
    rows_json: Mapped[str] = mapped_column(Text)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # xoá mềm
