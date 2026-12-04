"""Lưu bảng mẫu riêng, tự lưu nháp, chốt phiên bản. Mỗi bộ cột là một dãy phiên bản riêng."""
import hashlib
import json
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from server.app.core.database import get_db
from server.app.core.errors import api_error
from server.app.models.custom_table import CustomTable, CustomVersion

router = APIRouter(prefix="/api/v1/tables", tags=["tables"])
MAX_ROWS = 20000
MAX_COLS = 200


class TableIn(BaseModel):
    file_name: str = ""
    columns: list[str] = Field(min_length=1, max_length=MAX_COLS)
    rows: list[list[str]] = Field(max_length=MAX_ROWS)


class DraftIn(BaseModel):
    rows: list[list[str]] = Field(max_length=MAX_ROWS)
    state: dict = Field(default_factory=dict)


class LockIn(BaseModel):
    by: str
    note: str = ""
    rows: list[list[str]] = Field(max_length=MAX_ROWS)  # nội dung đang hiển thị (đã gồm ô sửa tay)


def series_of(columns: list[str]) -> str:
    key = "\x1f".join(" ".join(c.split()).lower() for c in columns)
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def _dump(x) -> str:
    return json.dumps(x, ensure_ascii=False)


def _table(db: Session, table_id: str) -> CustomTable:
    t = db.get(CustomTable, table_id)
    if t is None:
        raise api_error(404, "E_TABLE_NOT_FOUND", "Không tìm thấy bảng này")
    return t


def _versions(db: Session, series: str) -> list[dict]:
    q = select(CustomVersion).where(CustomVersion.series == series, CustomVersion.deleted_at.is_(None))
    return [{"id": v.id, "v": v.version_no, "by": v.locked_by, "at": f"{v.locked_at:%d/%m/%Y %H:%M}", "note": v.note,
             "file_name": v.file_name, "columns": json.loads(v.columns_json), "rows": json.loads(v.rows_json)}
            for v in db.scalars(q.order_by(CustomVersion.version_no.desc()))]


@router.get("")
def recent(db: Session = Depends(get_db)):
    q = select(CustomTable).order_by(CustomTable.updated_at.desc()).limit(10)
    return [{"id": t.id, "file_name": t.file_name, "cols": len(json.loads(t.columns_json)), "rows": len(json.loads(t.rows_json)),
             "at": f"{t.updated_at:%d/%m %H:%M}"} for t in db.scalars(q)]


@router.post("")
def create(data: TableIn, db: Session = Depends(get_db)):
    t = CustomTable(id=f"cust_{uuid.uuid4().hex}", series=series_of(data.columns), file_name=data.file_name,
                    columns_json=_dump(data.columns), rows_json=_dump(data.rows))
    db.add(t)
    db.commit()
    return {"id": t.id}


@router.get("/{table_id}")
def get_table(table_id: str, db: Session = Depends(get_db)):
    t = _table(db, table_id)
    return {"id": t.id, "file_name": t.file_name, "columns": json.loads(t.columns_json), "rows": json.loads(t.rows_json),
            "state": json.loads(t.state_json)}


@router.put("/{table_id}")
def save(table_id: str, data: DraftIn, db: Session = Depends(get_db)):
    t = _table(db, table_id)
    t.rows_json, t.state_json, t.updated_at = _dump(data.rows), _dump(data.state), datetime.now()
    db.commit()
    return {"success": True}


@router.get("/{table_id}/versions")
def versions(table_id: str, db: Session = Depends(get_db)):
    return _versions(db, _table(db, table_id).series)


@router.post("/{table_id}/versions")
def lock(table_id: str, data: LockIn, db: Session = Depends(get_db)):
    t = _table(db, table_id)
    by = data.by.strip()
    if not by:
        raise api_error(422, "E_LOCK_BY_REQUIRED", "Cần nhập tên người chốt bản")
    series = t.series
    for _ in range(3):  # hai người chốt cùng lúc: người sau đọc lại số mới nhất
        top = db.scalar(select(func.max(CustomVersion.version_no)).where(CustomVersion.series == series)) or 0  # số bản không dùng lại
        db.add(CustomVersion(id=f"cver_{uuid.uuid4().hex}", series=series, table_id=table_id, version_no=top + 1, locked_by=by[:60],
                             note=data.note.strip()[:2000], file_name=t.file_name, columns_json=t.columns_json, rows_json=_dump(data.rows)))
        try:
            db.commit()
            return _versions(db, series)
        except IntegrityError:
            db.rollback()
    raise api_error(422, "E_LOCK_CONFLICT", "Có người vừa chốt cùng lúc, thử lại")


@router.delete("/{table_id}/versions/{version_id}")
def remove(table_id: str, version_id: str, db: Session = Depends(get_db)):
    t, v = _table(db, table_id), db.get(CustomVersion, version_id)
    if v is None or v.series != t.series:
        raise api_error(404, "E_VERSION_NOT_FOUND")
    v.deleted_at = datetime.now()
    db.commit()
    return _versions(db, t.series)
