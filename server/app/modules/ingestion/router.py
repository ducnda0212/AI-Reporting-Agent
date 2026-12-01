from datetime import date
import json
import os

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import ValidationError
from sqlalchemy import func
from sqlalchemy.orm import Session

from server.app.core.config import settings
from server.app.core.database import get_db
from server.app.core.errors import api_error, from_service_error
from server.app.models.file import UploadedFile
from server.app.models.session import IngestSession, SessionDraft
from server.app.modules.ingestion.cycles import active_cycle, current_week, cycle_for_date, cycle_for_records, weeks_for_cycle, week_name
from server.app.modules.ingestion.file_handler import save_and_fingerprint
from server.app.modules.ingestion.service import latest_session, run_pipeline, save_session
from server.app.modules.mapping.csv_cleaner import InvalidSchemaError
from server.app.modules.mapping.recalculate import _merge_draft, draft_overrides
from server.app.modules.mapping.service import mapping_or_default
from server.app.modules.mapping.tabular_reader import CSV_EXT, XLSX_EXT, UnsupportedFormatError, read_tabular
from server.app.schemas.cycle import ActiveCycle
from server.app.schemas.ingest import ImportFileMeta, IngestResponse, WarningIssue

router = APIRouter(prefix="/api/v1/ingest", tags=["ingest"])


def _today() -> date:
    return date.today()


cycles_router = APIRouter(prefix="/api/v1/cycles", tags=["cycles"])
ALLOWED_EXT = CSV_EXT | XLSX_EXT
HISTORY_LIMIT = 10


_err = api_error


def _check_cycle(cycle_id: str) -> None:
    try:
        weeks_for_cycle(cycle_id)
    except ValueError:
        raise _err(422, "E_CYCLE_INVALID", f"cycle_id không hợp lệ: {cycle_id!r} (vd 2026_11_w4)")


AUTO_CYCLE = "auto"


def _file_cycle(content: bytes, filename: str, sheet_index: int) -> str:
    """cycle_id="auto": kỳ theo ngày Updated mới nhất trong file; file không có cột đó (hoặc đọc lỗi, để bước sau báo) thì theo hôm nay."""
    try:
        tab = read_tabular(content, filename, sheet_index=sheet_index)
        found = cycle_for_records(tab.headers, tab.records)
    except (InvalidSchemaError, UnsupportedFormatError, ValueError):
        found = None
    return found or cycle_for_date(_today())


def _mapping(db: Session, mapping_id: str | None):
    try:
        return mapping_or_default(db, mapping_id)
    except LookupError as e:
        raise from_service_error(e, 404)


def _process(content: bytes, filename: str, cycle_id: str, baseline: IngestSession | None, mapping=None, sheet_index: int = 0,
             baseline_draft: SessionDraft | None = None):
    try:
        out = run_pipeline(content, filename, cycle_id, baseline, mapping, sheet_index=sheet_index,
                           base_overrides=draft_overrides(baseline_draft))
        if baseline_draft is not None:  # hand-entered columns, AI text and reasons of the cycle's working copy come along
            _merge_draft(out[0], baseline_draft)
        return out
    except UnsupportedFormatError as e:
        raise from_service_error(e, 422)
    except InvalidSchemaError as e:
        raise _err(422, "E_FILE_INVALID_SCHEMA", str(e).removeprefix("E_FILE_INVALID_SCHEMA: "))


@router.post("/upload", response_model=IngestResponse)
async def upload(
    file: UploadFile = File(...),
    cycle_id: str = Form(...),
    force_reload: bool = Form(False),
    mapping_id: str | None = Form(None),  # None = system default mapping
    sheet_index: int = Form(0),
    db: Session = Depends(get_db),
):
    if os.path.splitext(file.filename or "")[1].lower() not in ALLOWED_EXT:
        raise _err(422, "E_FILE_UNSUPPORTED_FORMAT", "Chỉ hỗ trợ .csv, .tsv, .xlsx, .xlsm")
    if cycle_id != AUTO_CYCLE:
        _check_cycle(cycle_id)
    mapping = _mapping(db, mapping_id)
    content = await file.read(settings.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    if len(content) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise _err(413, "E_FILE_TOO_LARGE", f"File vượt {settings.MAX_UPLOAD_MB}MB")
    if cycle_id == AUTO_CYCLE:  # giao diện không chọn kỳ: lấy theo dữ liệu trong file, không theo đồng hồ máy
        cycle_id = _file_cycle(content, file.filename or "", sheet_index)

    newest_id = db.query(func.max(UploadedFile.id)).scalar() or 0
    record, is_duplicate = save_and_fingerprint(content, file.filename, cycle_id, db, force_reload)
    if is_duplicate:
        cached_resp = None
        for cached in db.query(IngestSession).filter_by(file_id=record.id).order_by(IngestSession.created_at.desc()):
            try:
                resp = IngestResponse.model_validate_json(cached.response_json)
            except ValidationError:  # stored before the response contract changed: skip it
                continue
            if (resp.file_stats.sheet_index == sheet_index and resp.applied_mapping.id == (mapping.id if mapping else "")
                    and (mapping is None or mapping.updated_at <= cached.created_at)):  # an edited mapping invalidates the cache
                cached_resp = resp
                break
        if cached_resp is not None:
            note = WarningIssue(
                code="W_DUPLICATE_FILE", key=record.original_name,
                message=f"File này đã được nạp trước đó vào lúc {record.uploaded_at:%H:%M %d/%m} bởi {record.uploaded_by}",
            )
            return cached_resp.model_copy(update={"is_duplicate_file": True, "warnings": [*cached_resp.warnings, note],
                                                  "cycle_id": cached_resp.cycle_id or cached.cycle_id})

    baseline = latest_session(db, cycle_id)
    try:
        response, source_rows, headers = _process(
            content, file.filename, cycle_id, baseline, mapping, sheet_index, db.get(SessionDraft, baseline.id) if baseline else None)
    except HTTPException:
        if record.id > newest_id:  # a rejected file leaves neither its copy on disk nor a "parsed" record
            os.remove(record.stored_path) if os.path.exists(record.stored_path) else None
            db.delete(record)
            db.commit()
        raise
    save_session(db, cycle_id, record.id, response, source_rows, headers, baseline.id if baseline else None)
    record.row_count, record.col_count, record.status = response.file_stats.total_rows, len(headers), "parsed"
    db.commit()
    return response


@router.get("/history", response_model=list[ImportFileMeta])
def history(db: Session = Depends(get_db)):
    """Newest uploads first; sessions stored under an older response contract are skipped."""
    out = []
    q = (db.query(IngestSession, UploadedFile).join(UploadedFile, UploadedFile.id == IngestSession.file_id)
         .order_by(IngestSession.created_at.desc()).limit(HISTORY_LIMIT * 3))
    for sess, f in q:
        try:
            stats = json.loads(sess.response_json)["file_stats"]
            cols = stats["total_cols"]
        except (KeyError, ValueError):
            continue
        weeks = weeks_for_cycle(sess.cycle_id)
        wk = next(w for w in weeks if w["week"] == current_week(sess.cycle_id))
        out.append(ImportFileMeta(
            session_id=sess.id, name=f.original_name, wk=week_name(sess.cycle_id, wk), at=f"{sess.created_at:%d/%m %H:%M}",
            by=f.uploaded_by, issues=stats["total_rows"], cols=cols, prj=stats["matched_projects"],
        ))
    return out[:HISTORY_LIMIT]


@cycles_router.get("/active", response_model=ActiveCycle)
def active(cycle_id: str | None = None):
    """Kỳ đang mở. `cycle_id` (kỳ của phiên/file đang mở) thắng ngày hôm nay: file tháng 11 vẫn mở đúng tuần 4 tháng 11 khi đã sang tháng 12."""
    if cycle_id:
        _check_cycle(cycle_id)
        return active_cycle(cycle_id)
    if settings.DEFAULT_CYCLE_ID:
        return active_cycle(settings.DEFAULT_CYCLE_ID)
    today = _today()
    return active_cycle(cycle_for_date(today), today)
