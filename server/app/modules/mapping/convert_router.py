"""Generic "any file -> any report template" endpoints (runs next to the Jira->PMO 49-column pipeline, never through it)."""
import csv
import io
import json
import os
import queue
import threading
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from server.app.ai import convert_assist
from server.app.ai.llm import VllmError

from server.app.core.config import settings
from server.app.core.database import get_db
from server.app.core.errors import api_error
from server.app.modules.mapping import ai_matcher
from server.app.ai import convert_read
from server.app.models.convert import SavedConvert
from server.app.modules.mapping.convert_run import MappingError, export_rows, run as run_mapping, run_full
from server.app.modules.mapping.csv_cleaner import InvalidSchemaError
from server.app.modules.mapping.fingerprint import fingerprint
from server.app.modules.mapping.generic_reader import list_sheets, read_generic, read_generic_meta
from server.app.modules.mapping.profile import profile_table
from server.app.modules.mapping.rules import RuleError, all_rules, get_rule, parse_rule, user_rules_dir, validate_rule
from server.app.modules.mapping.rules.engine import PRIMITIVE_DOC
from server.app.modules.mapping.tabular_reader import CSV_EXT, XLSX_EXT, UnsupportedFormatError
from server.app.modules.mapping.template_reader import read_template
from server.app.schemas.convert import AnalyzeResponse, AssistResponse, MappingItem, PreviewResponse, RunResponse, SavedIn, SavedOut

router = APIRouter(prefix="/api/v1/convert", tags=["convert"])
ALLOWED_EXT = CSV_EXT | XLSX_EXT
MAX_BYTES = settings.MAX_UPLOAD_MB * 1024 * 1024


async def _read(f: UploadFile, label: str) -> bytes:
    ext = os.path.splitext(f.filename or "")[1].lower()
    if ext not in ALLOWED_EXT:
        raise api_error(422, "E_FILE_UNSUPPORTED_FORMAT", f"{label}: chỉ hỗ trợ .csv, .tsv, .xlsx, .xlsm")
    data = await f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise api_error(413, "E_FILE_TOO_LARGE", f"{label}: file quá lớn")
    if not data:
        raise api_error(422, "E_FILE_INVALID_SCHEMA", f"{label}: file rỗng")
    return data


def _load(src_b: bytes, src_name: str | None, src_sheet: int, tpl_b: bytes, tpl_name: str | None, tpl_sheet: int):
    label = "File dữ liệu"
    try:
        src, src_meta = read_generic_meta(src_b, src_name, src_sheet)
        label = "Mẫu báo cáo"
        tpl = read_template(tpl_b, tpl_name, tpl_sheet)
    except UnsupportedFormatError as e:
        raise api_error(422, "E_FILE_UNSUPPORTED_FORMAT", f"{label}: " + str(e).partition(": ")[2])
    except InvalidSchemaError as e:
        raise api_error(422, "E_FILE_INVALID_SCHEMA", f"{label}: " + str(e).partition(": ")[2])
    return src, src_meta, tpl


def _analysis(src, src_meta, tpl, emit=lambda _e: None) -> dict:
    """Phân tích hai file theo từng bước. `emit` nhận sự kiện tiến độ ({e: step|match|...}) ngay khi có, để luồng /analyze/stream báo cho giao diện."""
    steps = lambda i, status, **kw: emit({"e": "step", "i": i, "status": status, **kw})  # noqa: E731
    steps(0, "end", src_rows=len(src.records), src_cols=len(src.headers), tpl_rows=tpl.sample_rows, tpl_cols=len(tpl.names))
    steps(1, "start")
    source_profile = profile_table(src.headers, src.records, src_meta)
    steps(1, "end", warnings=len(source_profile["warnings"]))
    steps(2, "start")
    props = ai_matcher.analyze(src.headers, src.records, tpl)
    steps(2, "end", aligned=sum(1 for p in props if "ví dụ của mẫu" in p.reason))
    ai_info = {"mode": "rule", "batches": 0, "answered": 0, "total": len(tpl.columns), "errors": []}
    steps(3, "start", ai=convert_read.ai_ready())
    if convert_read.ai_ready():
        # AI đọc giá trị từng cột rồi nối; bộ luật ở trên là ý kiến thứ hai và là dự phòng khi V-LLM lỗi
        props, ai_info = convert_read.read_and_map(src.headers, src.records, tpl, props, emit)
    else:
        for p in props:
            emit(convert_read.match_event(p))
    steps(3, "end")
    steps(4, "start")
    return {
        "fingerprint": fingerprint(src.headers, tpl.names), "source_columns": src.headers, "source_rows": len(src.records),
        "template_columns": tpl.names, "summary": ai_matcher.summary(props),
        "proposals": [p.__dict__ for p in props],
        "source_profile": source_profile, "template_profile": tpl.profile, "ai": ai_info,
    }


@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze(source_file: UploadFile = File(...), template_file: UploadFile = File(...),
                  source_sheet: int = Form(-1), template_sheet: int = Form(-1)):
    """Read both files and propose a column link for every template column. Nothing is stored or written."""
    src_b, tpl_b = await _read(source_file, "File dữ liệu"), await _read(template_file, "Mẫu báo cáo")
    src, src_meta, tpl = _load(src_b, source_file.filename, source_sheet, tpl_b, template_file.filename, template_sheet)
    return await run_in_threadpool(_analysis, src, src_meta, tpl)


@router.post("/analyze/stream")
async def analyze_stream(source_file: UploadFile = File(...), template_file: UploadFile = File(...),
                         source_sheet: int = Form(-1), template_sheet: int = Form(-1)):
    """Giống /analyze nhưng trả về từng dòng JSON (NDJSON) ngay khi có: bước đang chạy, từng cặp "cột mẫu <- cột nguồn" vừa được quyết,
    và dòng cuối {"e":"done","result":...} là kết quả đầy đủ như /analyze. Lỗi đọc file vẫn trả mã HTTP như /analyze (chưa bắt đầu luồng)."""
    src_b, tpl_b = await _read(source_file, "File dữ liệu"), await _read(template_file, "Mẫu báo cáo")
    src, src_meta, tpl = _load(src_b, source_file.filename, source_sheet, tpl_b, template_file.filename, template_sheet)
    q: queue.Queue = queue.Queue()

    def work() -> None:
        try:
            res = _analysis(src, src_meta, tpl, q.put)
            q.put({"e": "step", "i": 4, "status": "end"})
            q.put({"e": "done", "result": AnalyzeResponse.model_validate(res).model_dump(mode="json")})
        except VllmError as e:
            q.put({"e": "error", "message": str(e)})
        except Exception as e:  # noqa: BLE001 - báo cho giao diện thay vì cắt ngang luồng
            q.put({"e": "error", "message": f"Lỗi khi phân tích: {e}"})
        finally:
            q.put(None)

    threading.Thread(target=work, daemon=True).start()

    async def gen():
        while True:
            ev = await run_in_threadpool(q.get)
            if ev is None:
                return
            yield json.dumps(ev, ensure_ascii=False) + "\n"

    return StreamingResponse(gen(), media_type="application/x-ndjson", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/sheets")
async def sheets(file: UploadFile = File(...)):
    """Sheets of an uploaded file with the most table-like one marked `best` (a notes sheet in front must not be taken for the data)."""
    data = await _read(file, "File")
    try:
        return {"sheets": list_sheets(data, file.filename)}
    except InvalidSchemaError as e:
        raise api_error(422, "E_FILE_INVALID_SCHEMA", str(e).partition(": ")[2])


_MAPPING = TypeAdapter(list[MappingItem])


def _items(mapping: str) -> list[dict]:
    try:
        return [i.model_dump() for i in _MAPPING.validate_python(json.loads(mapping))]
    except (ValueError, ValidationError):
        raise api_error(422, "E_MAPPING_INVALID", "Cấu hình nối cột không hợp lệ")


async def _apply(source_file: UploadFile, mapping: str, source_sheet: int, fn):
    """Read the source file, then `fn(headers, records, items)`; file and mapping problems become 422 with a Vietnamese message."""
    data = await _read(source_file, "File dữ liệu")
    items = _items(mapping)
    try:
        src = read_generic(data, source_file.filename, source_sheet)
        return fn(src.headers, src.records, items)
    except UnsupportedFormatError as e:
        raise api_error(422, "E_FILE_UNSUPPORTED_FORMAT", str(e).partition(": ")[2])
    except (InvalidSchemaError, MappingError) as e:
        code, _, msg = str(e).partition(": ")
        raise api_error(422, code if code.startswith("E_") else "E_FILE_INVALID_SCHEMA", msg or str(e))


@router.post("/preview", response_model=PreviewResponse)
async def preview(source_file: UploadFile = File(...), mapping: str = Form(...), source_sheet: int = Form(-1)):
    """Quick dry run: apply the mapping the user has right now to the source rows. Stateless, nothing is stored."""
    return await _apply(source_file, mapping, source_sheet, run_mapping)


@router.post("/run", response_model=RunResponse)
async def run_all(source_file: UploadFile = File(...), mapping: str = Form(...), source_sheet: int = Form(-1)):
    """Full conversion result for the "run & save" screen: the same counts as preview plus the first converted rows."""
    return await _apply(source_file, mapping, source_sheet, run_full)


@router.post("/export")
async def export(source_file: UploadFile | None = File(None), mapping: str = Form("[]"), source_sheet: int = Form(-1),
                 fmt: str = Form("xlsx"), name: str = Form("bao-cao"), table: str = Form("")):
    """Download the converted table as .xlsx or .csv. `table` = {"head": [...], "rows": [[...]]} is the spreadsheet screen as the user
    left it (with hand edits); without it the table is computed from source_file + mapping. Nothing is stored."""
    if fmt not in ("xlsx", "csv"):
        raise api_error(422, "E_EXPORT_FORMAT", "Chỉ xuất được .xlsx hoặc .csv")
    if table:
        try:
            t = json.loads(table)
            head, rows = [str(h) for h in t["head"]], [[str(c) for c in r] for r in t["rows"]]
        except (ValueError, KeyError, TypeError):
            raise api_error(422, "E_EXPORT_TABLE", "Bảng gửi lên không hợp lệ")
    else:
        if source_file is None:
            raise api_error(422, "E_EXPORT_TABLE", "Thiếu file dữ liệu hoặc bảng cần xuất")
        head, rows = await _apply(source_file, mapping, source_sheet, export_rows)
    safe = "".join(c for c in name if c.isalnum() or c in " -_").strip()[:80] or "bao-cao"
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(head)
        w.writerows([[("'" + c) if _risky(c) else c for c in r] for r in rows])  # chống chèn công thức khi mở CSV bằng Excel
        body, mime = ("\ufeff" + buf.getvalue()).encode("utf-8"), "text/csv; charset=utf-8"  # BOM: Excel shows Vietnamese correctly
    else:
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.title = "Báo cáo"
        ws.append(head)
        for i, r in enumerate(rows, start=2):
            for j, c in enumerate(r, start=1):
                _put(ws.cell(row=i, column=j), c)
        out = io.BytesIO()
        wb.save(out)
        body, mime = out.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    fname = f"{safe}.{fmt}"
    from urllib.parse import quote
    return Response(body, media_type=mime, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fname)}", "X-Exported-Filename": quote(fname)})


_NUM_CELL = __import__("re").compile(r"^-?(0|[1-9]\d{0,14})(\.\d+)?$")


def _risky(v: str) -> bool:
    """Ô văn bản mở đầu bằng = + - @ (hoặc tab/xuống dòng) mà không phải số: Excel sẽ hiểu là công thức (chèn công thức, Rule-04)."""
    return bool(v) and v[0] in "=+-@\t\r" and not _NUM_CELL.match(v)


def _put(cell, v: str) -> None:
    """Số thuần ghi thành ô số (để cộng, lọc, định dạng % được); văn bản dễ bị hiểu là công thức ghi thành chữ có dấu nháy đầu ô."""
    if v and _NUM_CELL.match(v):
        cell.value = float(v) if "." in v else int(v)
    elif _risky(v):
        cell.value = v
        cell.data_type = "s"
        cell.quotePrefix = True
    else:
        cell.value = v


@router.post("/assist", response_model=AssistResponse)
async def assist(source_file: UploadFile = File(...), template_file: UploadFile = File(...), mapping: str = Form(...), message: str = Form(""),
                 history: str = Form("[]"), source_sheet: int = Form(-1), template_sheet: int = Form(-1),
                 journal: str = Form("[]"), focus: str = Form("")):
    """The AI assistant: V-LLM reads the values of every column and proposes links. Proposals only; the user accepts them."""
    src_b, tpl_b = await _read(source_file, "File dữ liệu"), await _read(template_file, "Mẫu báo cáo")
    items = _items(mapping)
    try:
        hist = json.loads(history)
    except ValueError:
        hist = []
    try:
        jour = json.loads(journal)
    except ValueError:
        jour = []
    try:
        foc = json.loads(focus) if focus else None
    except ValueError:
        foc = None
    try:
        src = read_generic(src_b, source_file.filename, source_sheet)
        tpl = read_template(tpl_b, template_file.filename, template_sheet)
    except UnsupportedFormatError as e:
        raise api_error(422, "E_FILE_UNSUPPORTED_FORMAT", str(e).partition(": ")[2])
    except InvalidSchemaError as e:
        raise api_error(422, "E_FILE_INVALID_SCHEMA", str(e).partition(": ")[2])
    try:
        return await run_in_threadpool(convert_assist.assist, src.headers, src.records, tpl, items, message, hist if isinstance(hist, list) else [],
                                     jour if isinstance(jour, list) else [], foc if isinstance(foc, dict) else None)
    except VllmError as e:
        raise api_error(502, "E_AI_UNAVAILABLE", str(e) or "Không gọi được V-LLM")


@router.get("/rules")
def rules_list():
    """Kho rule chuyển đổi (.md): rule có sẵn + rule đã duyệt trong STORAGE_DIR/rules. Giao diện dùng để chọn rule và dựng form tham số."""
    return {"rules": [r.public() for r in all_rules().values()], "primitives": PRIMITIVE_DOC}


class RuleIn(BaseModel):
    md: str = Field(min_length=10, max_length=20000)
    save: bool = False


@router.post("/rules/check")
def rules_check(body: RuleIn):
    """Kiểm một rule .md (do người hoặc AI viết): đọc được không, primitive có thật không, ví dụ có chạy đúng không.
    save=true và rule đạt thì lưu vào STORAGE_DIR/rules/<rule_id>.md (không được trùng rule có sẵn)."""
    try:
        rule = parse_rule(body.md)
    except RuleError as e:
        return {"ok": False, "errors": [str(e)], "rule": None, "saved": False}
    errors = validate_rule(rule)
    if not errors and rule.rule_id in all_rules(include_drafts=True) and get_rule(rule.rule_id).builtin:
        errors = [f"rule_id “{rule.rule_id}” trùng rule có sẵn, hãy đặt tên khác"]
    saved = False
    if body.save and not errors:
        d = user_rules_dir()
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{rule.rule_id}.md").write_text(body.md, encoding="utf-8")
        saved = True
    return {"ok": not errors, "errors": errors, "rule": rule.public(), "saved": saved}


def _saved_out(r: SavedConvert) -> dict:
    return {"id": r.id, "name": r.name, "fingerprint": r.fingerprint, "source_columns": json.loads(r.source_columns_json),
            "template_columns": json.loads(r.template_columns_json), "mapping": json.loads(r.mapping_json), "use_count": r.use_count,
            "created_at": r.created_at.isoformat(timespec="seconds"), "last_used_at": r.last_used_at.isoformat(timespec="seconds") if r.last_used_at else None}


@router.get("/saved", response_model=list[SavedOut])
def saved_list(db: Session = Depends(get_db)):
    """Saved ways to convert, newest use first. The client matches `fingerprint` against the files it just analysed."""
    rows = db.scalars(select(SavedConvert).order_by(SavedConvert.last_used_at.desc().nullslast(), SavedConvert.created_at.desc()).limit(50)).all()
    return [_saved_out(r) for r in rows]


@router.post("/saved", response_model=SavedOut)
def saved_create(body: SavedIn, db: Session = Depends(get_db)):
    """Save (or overwrite, same name + same file layout) a reviewed mapping."""
    row = db.scalars(select(SavedConvert).where(SavedConvert.fingerprint == body.fingerprint, SavedConvert.name == body.name.strip())).first()
    if row is None:
        row = SavedConvert(id="cv_" + uuid.uuid4().hex[:12], name=body.name.strip(), fingerprint=body.fingerprint, use_count=0)
        db.add(row)
    row.source_columns_json = json.dumps(body.source_columns, ensure_ascii=False)
    row.template_columns_json = json.dumps(body.template_columns, ensure_ascii=False)
    row.mapping_json = json.dumps([m.model_dump() for m in body.mapping], ensure_ascii=False)
    db.commit()
    from server.app.ai import column_knowledge
    column_knowledge.remember_mapping([m.model_dump(exclude_none=True) for m in body.mapping])  # cách làm đã duyệt: lần sau AI tái dùng
    return _saved_out(row)


@router.post("/saved/{saved_id}/use", response_model=SavedOut)
def saved_use(saved_id: str, db: Session = Depends(get_db)):
    row = db.get(SavedConvert, saved_id)
    if row is None:
        raise api_error(404, "E_NOT_FOUND", "Không thấy cách chuyển này")
    row.use_count, row.last_used_at = (row.use_count or 0) + 1, datetime.now()
    db.commit()
    return _saved_out(row)


@router.delete("/saved/{saved_id}", status_code=204)
def saved_delete(saved_id: str, db: Session = Depends(get_db)):
    row = db.get(SavedConvert, saved_id)
    if row is None:
        raise api_error(404, "E_NOT_FOUND", "Không thấy cách chuyển này")
    db.delete(row)
    db.commit()
