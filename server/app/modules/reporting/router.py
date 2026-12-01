import json
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends
from starlette.background import BackgroundTask
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from server.app.core.database import get_db
from server.app.core.errors import from_service_error
from server.app.models.session import SessionDraft
from server.app.models.version import ReportVersion
from server.app.modules.reporting.excel_builder import build_excel_from_version
from server.app.modules.reporting.service import (
    delete_version, get_version, list_versions, lock_report, patch_version, restore_version, revise_version, set_official, version_to_out,
)
from server.app.schemas.reporting import (
    ConfirmExportRequest, ExportExcelRequest, LockReportRequest, ReviseVersionRequest, VersionActionRequest, VersionOut, VersionPatchRequest,
)

router = APIRouter(prefix="/api/v1/reports", tags=["reporting"])
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _file_response(path: Path, name: str, temporary: bool = False) -> FileResponse:
    q = quote(name)
    return FileResponse(path, media_type=XLSX_MIME, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{q}", "X-Exported-Filename": q},
        background=BackgroundTask(path.unlink, missing_ok=True) if temporary else None)


def _log_export(db: Session, v: ReportVersion, name: str) -> None:
    draft = db.get(SessionDraft, v.session_id)
    if draft is None:
        return
    now = datetime.now()
    draft.log_seq += 1
    logs = json.loads(draft.audit_logs_json)
    logs.append({"t": f"{now:%H:%M}", "day": f"{now:%d/%m/%Y}", "seq": draft.log_seq, "a": "Xuất báo cáo", "o": name,
                 "d": f"{v.wk} v{v.version_no}", "r": ""})
    draft.audit_logs_json = json.dumps(logs, ensure_ascii=False)


@router.get("/versions", response_model=list[VersionOut])
def versions(cycle_month: str | None = None, wk: str | None = None, include_deleted: bool = False, db: Session = Depends(get_db)):
    return list_versions(db, cycle_month, wk, include_deleted)


def _month_list(db: Session, v: ReportVersion) -> list[VersionOut]:
    """Sau mỗi thao tác quản lý bản: trả lại cả danh sách của tháng (kèm bản đã xoá) để giao diện thay một lần, cờ chính thức luôn đúng."""
    return list_versions(db, v.cycle_month, None, include_deleted=True)


def _manage(db: Session, fn, *args) -> list[VersionOut]:
    try:
        return _month_list(db, fn(db, *args))
    except LookupError as e:
        raise from_service_error(e, 404)
    except ValueError as e:
        raise from_service_error(e, 422)


@router.patch("/versions/{version_id}", response_model=list[VersionOut])
def edit_version(version_id: str, req: VersionPatchRequest, db: Session = Depends(get_db)):
    """Sửa tên, ghi chú, nhãn của bản (hệ thống, không phải AI)."""
    return _manage(db, patch_version, version_id, req)


@router.post("/versions/{version_id}/official", response_model=list[VersionOut])
def make_official(version_id: str, req: VersionActionRequest, db: Session = Depends(get_db)):
    return _manage(db, set_official, version_id, req.by)


@router.post("/versions/{version_id}/delete", response_model=list[VersionOut])
def remove_version(version_id: str, req: VersionActionRequest, db: Session = Depends(get_db)):
    return _manage(db, delete_version, version_id, req.by)


@router.post("/versions/{version_id}/restore", response_model=list[VersionOut])
def undelete_version(version_id: str, req: VersionActionRequest, db: Session = Depends(get_db)):
    return _manage(db, restore_version, version_id, req.by)


@router.post("/versions/{version_id}/revise", response_model=list[VersionOut])
def revise(version_id: str, req: ReviseVersionRequest, db: Session = Depends(get_db)):
    """Lưu nội dung đã sửa của một bản thành bản sửa (Bản 2.1); bản gốc giữ nguyên."""
    return _manage(db, revise_version, version_id, req)


@router.post("/lock", response_model=VersionOut)
def lock(req: LockReportRequest, db: Session = Depends(get_db)):
    try:
        return lock_report(db, req)
    except LookupError as e:
        raise from_service_error(e, 404)
    except ValueError as e:
        raise from_service_error(e, 422)


def _version_or_404(db: Session, version_id: str) -> ReportVersion:
    try:
        return get_version(db, version_id)
    except LookupError as e:
        raise from_service_error(e, 404)


@router.post("/export-excel")
def export_excel(req: ExportExcelRequest, db: Session = Depends(get_db)):
    v = _version_or_404(db, req.version_id)
    path, name = build_excel_from_version(
        v, req.ex_cols, req.hidden, req.only_current_week, req.append_override_note, req.file_name)
    if not req.commit_export:
        return _file_response(path, name, temporary=True)
    if v.export_path and v.export_path != str(path):  # the previous export of this version is superseded
        Path(v.export_path).unlink(missing_ok=True)
    v.exported_file, v.export_path = name, str(path)
    if not req.is_edit_wk:
        _log_export(db, v, name)
    db.commit()
    return _file_response(path, name)


@router.post("/versions/{version_id}/confirm-export", response_model=VersionOut)
def confirm_export(version_id: str, req: ConfirmExportRequest, db: Session = Depends(get_db)):
    """Desktop: the file was saved where the user chose, so only now the version counts as exported."""
    v = _version_or_404(db, version_id)
    name = req.file_name or v.file_name or f"{v.id}.xlsx"
    if v.export_path:
        Path(v.export_path).unlink(missing_ok=True)
    v.exported_file, v.export_path = name, None
    if not req.is_edit_wk:
        _log_export(db, v, name)
    db.commit()
    return version_to_out(v)


@router.get("/export-excel")
def reexport_excel(version_id: str, db: Session = Depends(get_db)):
    """Re-download the file last exported from a version (rebuilt from its snapshot if it was never exported)."""
    v = _version_or_404(db, version_id)
    if v.export_path and v.exported_file and Path(v.export_path).exists():
        return _file_response(Path(v.export_path), v.exported_file)
    path, name = build_excel_from_version(v)
    v.exported_file, v.export_path = v.exported_file or name, str(path)  # keep the name the user saved the file under
    db.commit()
    return _file_response(path, v.exported_file)
