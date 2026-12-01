import json
import re
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from server.app.core.config import settings
from server.app.models.session import IngestSession, SessionDraft
from server.app.models.version import ReportVersion
from server.app.modules.ingestion.cycles import cycle_for_date, weeks_for_cycle
from server.app.modules.mapping.seed import default_columns
from server.app.modules.reporting.excel_builder import _raw_ma
from server.app.schemas.reporting import (
    LockReportRequest, ReviseVersionRequest, VerEditEntry, VersionHistoryEntry, VersionOut, VersionPatchRequest, VersionStats,
)

# Client `EDIT_RE` (lib/versions.ts): which audit-log actions count as an edit of the locked report.
EDIT_RE = re.compile(r"^(Sửa|Duyệt|Điền|Hoàn tác|Bỏ nháp|Ghép|Gọi AI|Nhờ AI|Agent|Thêm|Xoá|Xóa|Gửi yêu cầu|Đồng ý|Quy đổi)")


def _column_labels() -> dict[str, str]:
    """field id -> "F PIC" (column letter + name), the label the client shows in a version's changes."""
    return {c["field_id"]: f"{c['col_letter']} {c['name']}" for c in default_columns() if c["field_id"] != "x"}


def active_cycle_month() -> str:
    return (settings.DEFAULT_CYCLE_ID or cycle_for_date(date.today()))[:7]


def _diff(old: dict, new: dict) -> list[list[str | None]]:
    labels = _column_labels()
    out: list[list[str | None]] = []
    for key in dict.fromkeys([*new, *old]):
        snap_ma, _, fid = key.partition("|")
        if fid in labels and (old.get(key) or None) != (new.get(key) or None):
            out.append([new.get(f"{snap_ma}|ma") or old.get(f"{snap_ma}|ma") or _raw_ma(snap_ma), labels[fid], old.get(key), new.get(key)])
    return out


def _draft_edits(draft: SessionDraft) -> list[VerEditEntry]:
    logs = json.loads(draft.audit_logs_json)
    return [VerEditEntry(**{k: e.get(k, "") for k in ("t", "day", "a", "o", "d")})
            for e in logs if e.get("seq", 0) > draft.lock_seq and EDIT_RE.match(e.get("a", ""))]


def lock_report(db: Session, req: LockReportRequest) -> VersionOut:
    if db.get(IngestSession, req.session_id) is None:
        raise LookupError("E_SESSION_NOT_FOUND")
    by = req.by.strip()
    if not by:
        raise ValueError("E_LOCK_BY_REQUIRED")
    try:
        weeks_for_cycle(req.cycle_id)
    except ValueError:
        raise ValueError("E_CYCLE_INVALID") from None
    month = req.cycle_id[:7]
    dump = lambda x: json.dumps(x, ensure_ascii=False)  # noqa: E731
    for _ in range(3):  # two simultaneous locks pick the same number: the loser re-reads the latest version and retries
        top = _latest(db, month, req.wk, alive=False)  # số bản không dùng lại, kể cả bản đã xoá
        prev = _latest(db, month, req.wk)  # so sánh với bản còn dùng mới nhất (kể cả bản sửa 2.1)
        draft = db.get(SessionDraft, req.session_id)
        edits = req.edits if req.edits is not None else (_draft_edits(draft) if draft else [])
        stats = req.stats or VersionStats(rows=len({k.partition("|")[0] for k in req.snap}))
        no = (top.version_no if top else 0) + 1
        now = datetime.now()
        version = ReportVersion(
            id=f"ver_{month}_{req.wk}_v{no}", session_id=req.session_id, cycle_id=req.cycle_id, cycle_month=month,
            wk=req.wk, version_no=no, locked_by=by, locked_at=now, at_label=f"{now:%d/%m %H:%M}", note=req.note,
            file_name=req.file_name, snap_json=dump(req.snap), raw_notes_json=dump(req.raw_notes), fmt_json=dump(req.fmt),
            wrap_json=dump(req.wrap), hidden_json=dump(req.hidden), stats_json=dump(stats.model_dump()),
            changes_json=dump(_diff(json.loads(prev.snap_json) if prev else {}, req.snap)),
            edits_json=dump([e.model_dump() for e in edits]),
        )
        db.add(version)
        if draft:
            draft.lock_by, draft.lock_seq = by, req.log_seq
        try:
            db.commit()
            return version_to_out(version)
        except IntegrityError:
            db.rollback()
    raise ValueError("E_LOCK_CONFLICT")


def _latest(db: Session, month: str, wk: str, alive: bool = True) -> ReportVersion | None:
    """Bản mới nhất của một tuần: số bản lớn nhất, rồi bản sửa mới nhất. `alive`: bỏ bản đã xoá."""
    q = select(ReportVersion).where(ReportVersion.cycle_month == month, ReportVersion.wk == wk)
    if alive:
        q = q.where(ReportVersion.deleted_at.is_(None))
    return db.scalars(q.order_by(ReportVersion.version_no.desc(), ReportVersion.rev_no.desc())).first()


def get_version(db: Session, version_id: str) -> ReportVersion:
    version = db.get(ReportVersion, version_id)
    if version is None:
        raise LookupError("E_VERSION_NOT_FOUND")
    return version


TRASH_DAYS = 30  # bản đã xoá còn khôi phục được trong ngần này ngày


def _official_ids(rows: list[ReportVersion]) -> tuple[set[str], set[str]]:
    """Mỗi tuần (tháng + tuần) một bản chính thức: bản người dùng chọn, không có thì bản còn dùng mới nhất. Trả (chính thức, do chọn tay)."""
    by_week: dict[tuple[str, str], list[ReportVersion]] = {}
    for v in rows:
        if v.deleted_at is None:
            by_week.setdefault((v.cycle_month, v.wk), []).append(v)
    official, pinned = set(), set()
    for vs in by_week.values():
        pick = next((v for v in vs if v.official), None)
        if pick is not None:
            pinned.add(pick.id)
        else:
            pick = max(vs, key=lambda v: (v.version_no, v.rev_no or 0))
        official.add(pick.id)
    return official, pinned


def list_versions(db: Session, cycle_month: str | None = None, wk: str | None = None, include_deleted: bool = False) -> list[VersionOut]:
    """Newest first. No `cycle_month` = the active cycle's month; "all" = every month. `include_deleted`: kèm bản đã xoá (còn trong 30 ngày)."""
    month = cycle_month or active_cycle_month()
    q = select(ReportVersion)
    if month != "all":
        q = q.where(ReportVersion.cycle_month == month)
    if wk:
        q = q.where(ReportVersion.wk == wk)
    rows = list(db.scalars(q.order_by(ReportVersion.cycle_month.desc(), ReportVersion.wk.desc(), ReportVersion.version_no.desc(),
                                      ReportVersion.rev_no.desc())))
    official, pinned = _official_ids(rows)  # chính thức tính theo từng tuần, lọc theo tuần vẫn đủ các bản của tuần đó
    cutoff = datetime.now() - timedelta(days=TRASH_DAYS)
    keep = [v for v in rows if v.deleted_at is None or (include_deleted and v.deleted_at >= cutoff)]
    return [version_to_out(v, v.id in official, v.id in pinned) for v in keep]


def _who(by: str) -> str:
    who = (by or "").strip()
    if not who:
        raise ValueError("E_LOCK_BY_REQUIRED")
    return who[:60]


def _note(v: ReportVersion, by: str, action: str, detail: str = "") -> None:
    hist = json.loads(v.history_json or "[]")
    hist.append(VersionHistoryEntry(at=f"{datetime.now():%d/%m %H:%M}", by=by, a=action, d=detail).model_dump())
    v.history_json = json.dumps(hist[-50:], ensure_ascii=False)


def _clean_tags(tags: list[str]) -> list[str]:
    out: list[str] = []
    for t in tags:
        t = " ".join(str(t or "").split())[:24]
        if t and t.lower() not in {x.lower() for x in out}:
            out.append(t)
    return out[:8]


def _alive(db: Session, version_id: str) -> ReportVersion:
    v = get_version(db, version_id)
    if v.deleted_at is not None:
        raise ValueError("E_VERSION_DELETED")
    return v


def patch_version(db: Session, version_id: str, req: VersionPatchRequest) -> ReportVersion:
    """Sửa tên / ghi chú / nhãn của bản; mỗi thay đổi ghi vào lịch sử của bản. Nội dung ô không đổi."""
    v, by = _alive(db, version_id), _who(req.by)
    if req.title is not None and (title := " ".join(req.title.split())) != (v.title or ""):
        _note(v, by, "Đổi tên", f"{v.title or 'Bản ' + _vname(v)} → {title or 'Bản ' + _vname(v)}")
        v.title = title
    if req.note is not None and (note := req.note.strip()) != (v.note or ""):
        _note(v, by, "Sửa ghi chú", note[:80])
        v.note = note
    if req.tags is not None and (tags := _clean_tags(req.tags)) != json.loads(v.tags_json or "[]"):
        _note(v, by, "Sửa nhãn", ", ".join(tags) or "bỏ hết nhãn")
        v.tags_json = json.dumps(tags, ensure_ascii=False)
    db.commit()
    return v


def set_official(db: Session, version_id: str, by: str) -> ReportVersion:
    """Đặt làm bản chính thức của tuần (dùng cho xu hướng); các bản khác cùng tuần thôi chính thức."""
    v, who = _alive(db, version_id), _who(by)
    for o in db.scalars(select(ReportVersion).where(ReportVersion.cycle_month == v.cycle_month, ReportVersion.wk == v.wk,
                                                    ReportVersion.official.is_(True))):
        o.official = False
    v.official = True
    _note(v, who, "Đặt làm bản chính thức")
    db.commit()
    return v


def delete_version(db: Session, version_id: str, by: str) -> ReportVersion:
    """Xoá mềm: ẩn khỏi danh sách, khôi phục được trong TRASH_DAYS ngày. File đã xuất không bị xoá."""
    v, who = _alive(db, version_id), _who(by)
    v.deleted_at, v.official = datetime.now(), False
    _note(v, who, "Xoá")
    db.commit()
    return v


def restore_version(db: Session, version_id: str, by: str) -> ReportVersion:
    v, who = get_version(db, version_id), _who(by)
    if v.deleted_at is not None:
        v.deleted_at = None
        _note(v, who, "Khôi phục")
        db.commit()
    return v


def revise_version(db: Session, version_id: str, req: ReviseVersionRequest) -> ReportVersion:
    """Sửa nội dung bản đã chốt: lưu thành bản sửa cùng số (Bản 2 → 2.1, 2.2), bản gốc giữ nguyên để đối chiếu."""
    base, by = _alive(db, version_id), _who(req.by)
    dump = lambda x: json.dumps(x, ensure_ascii=False)  # noqa: E731
    for _ in range(3):
        top = db.scalars(select(ReportVersion).where(ReportVersion.cycle_month == base.cycle_month, ReportVersion.wk == base.wk,
                                                     ReportVersion.version_no == base.version_no)
                         .order_by(ReportVersion.rev_no.desc())).first()
        rev = (top.rev_no or 0) + 1
        now = datetime.now()
        v = ReportVersion(
            id=f"ver_{base.cycle_month}_{base.wk}_v{base.version_no}_r{rev}", session_id=base.session_id, cycle_id=base.cycle_id,
            cycle_month=base.cycle_month, wk=base.wk, version_no=base.version_no, rev_no=rev, parent_id=base.id, locked_by=by,
            locked_at=now, at_label=f"{now:%d/%m %H:%M}", note=req.note.strip() or f"Sửa nội dung từ Bản {_vname(base)}",
            file_name=base.file_name, snap_json=dump(req.snap), raw_notes_json=dump(req.raw_notes), fmt_json=dump(req.fmt),
            wrap_json=dump(req.wrap), hidden_json=dump(req.hidden),
            stats_json=dump((req.stats or VersionStats(rows=len({k.partition("|")[0] for k in req.snap}))).model_dump()),
            changes_json=dump(_diff(json.loads(base.snap_json), req.snap)), edits_json=dump([e.model_dump() for e in req.edits]),
            title=base.title or "", tags_json=base.tags_json or "[]", history_json="[]",
        )
        _note(v, by, "Tạo bản sửa", f"từ Bản {_vname(base)}")
        db.add(v)
        try:
            db.commit()
            return v
        except IntegrityError:
            db.rollback()
    raise ValueError("E_LOCK_CONFLICT")


def _vname(v: ReportVersion) -> str:
    return f"{v.version_no}.{v.rev_no}" if v.rev_no else str(v.version_no)


def version_to_out(v: ReportVersion, official: bool = False, pinned: bool = False) -> VersionOut:
    return VersionOut(
        id=v.id, session_id=v.session_id, cycle_id=v.cycle_id, wk=v.wk, v=v.version_no, by=v.locked_by, at=v.at_label,
        note=v.note, exported=v.exported_file, fileName=v.file_name, stats=json.loads(v.stats_json),
        changes=json.loads(v.changes_json), snap=json.loads(v.snap_json), fmt=json.loads(v.fmt_json),
        wrap=json.loads(v.wrap_json), hidden=json.loads(v.hidden_json), edits=json.loads(v.edits_json),
        title=v.title or "", tags=json.loads(v.tags_json or "[]"), official=official, pinned=pinned,
        deleted=v.deleted_at is not None, rev=v.rev_no or 0, parent_id=v.parent_id, history=json.loads(v.history_json or "[]"),
    )
