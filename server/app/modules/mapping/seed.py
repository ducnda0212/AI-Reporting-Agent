"""Default mapping `map_default_pmo_49col`: mirrors the Phase-1 hardcoded rules, so behavior is unchanged."""
import json
import re

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from server.app.models.mapping import MappingConfig
from server.app.modules.mapping.normalizer import DEFAULT_PHASE_MAP, DEFAULT_PROGRESS_MAP, DEFAULT_STATUS_MAP, _key
from server.app.schemas.row import COLUMN_FIELDS

DEFAULT_MAPPING_ID = "map_default_pmo_49col"
DEFAULT_MAPPING_NAME = "Hệ thống"
_OLD_DEFAULT_NAME = "Mẫu 49 cột chuẩn PMO"

# field_id -> (header, source_type, source_field, fallbacks). jira = copied from the listed columns
# (first non-empty wins) and editable; derived = computed by code (a user-picked Jira column replaces it);
# manual = left for the user/AI (a user-picked Jira column fills it).
_J = "jira"
_SOURCES: dict[str, tuple] = {
    "mang": ("Mảng việc", "derived", "", []),
    "ma": ("Mã DA", "derived", "Summary", []),
    "viec": ("Công việc", "derived", "Summary", []),
    "muctieu": ("Mục tiêu", "derived", "Description", []),
    "kpi": ("KPI", _J, "Custom field (KPI/Outcome)", []),
    "pic": ("PIC", _J, "Assignee", ["Custom field (PO)", "Custom field (Tech lead)", "Custom field (Tech Lead )", "Custom field (Tech Lead)"]),
    "start": ("Ngày bắt đầu", _J, "Custom field (Start date)", []),
    "end": ("Ngày kết thúc", _J, "Due date", []),
    "tt": ("Trạng thái", _J, "Status", ["Status category"]),
    "td": ("Tiến độ", _J, "Custom field (Progress)", []),
    "milestone": ("Milestone", "derived", "Description", []),
    "buocso": ("Bước trong AI Lifecycle", _J, "Custom field (AI Lifecycle)", ["Custom field (Phase)"]),
    "gdk": ("GĐK QLTT", "manual", "", []),
    "phong": ("Phòng chịu trách nhiệm", _J, "Team Name", ["Custom field (Team Name)"]),
    "bo": ("Business Owner", _J, "Custom field (Business Owner)", []),
    "po": ("Product Owner", _J, "Custom field (PO)", ["Custom field (Product manager)"]),
    "swe": ("BE/FE/DevOps (Software Engineer)", "derived", "Custom field (Dev-BE)", []),
    "prio": ("Priority (Final)", _J, "Priority", ["Custom field (Priority)"]),
    "tt1": ("TRẠNG THÁI 1", "derived", "", []),
    "loai": ("Loại dự án", "manual", "", []),
    "link": ("Link Confluence", "derived", "Custom field (PRD)", []),
    "market": ("Market", _J, "Custom field (Location/Department)", []),
    "buoc": ("AI Lifecycle", _J, "Custom field (AI Lifecycle)", ["Custom field (Phase)"]),
}
_REQUIRED = {"pic", "start", "end"}
_WEEK_NAMES = {"ht": "Công việc đã hoàn thành", "kh": "Kế hoạch tuần sau", "vd": "Vấn đề, rủi ro và đề xuất"}
_TEMPLATE_NAMES = {"output": "Output", "note": "Note", "tp": "TP", "aieng": "AI Engineer", "airs": "AI researcher",
                   "mlops": "Data/MLOps Engineer", "caitien": "Cải tiến/Xây mới", "giatri": "Giá trị mang lại",
                   "rui": "Mức độ rủi ro", "action": "Action", "nextstep": "Đề xuất Next Step", "domain": "Domain",
                   "uoctinh": "Ước tính chi tiết giá trị"}


def _week(field: str) -> tuple[str, str] | None:
    """w1ht -> ("ht", "1"); ht/kh/vd = week 3; None for non-week fields."""
    if field in _WEEK_NAMES:
        return field, "3"
    if len(field) == 4 and field[0] == "w" and field[1] in "124" and field[2:] in _WEEK_NAMES:
        return field[2:], field[1]
    return None


def default_columns() -> list[dict]:
    cols = []
    for letter, field in COLUMN_FIELDS.items():
        if field in _SOURCES:
            name, stype, src, fb = _SOURCES[field]
        elif wk := _week(field):
            name, stype, src, fb = f"{_WEEK_NAMES[wk[0]]} W{wk[1]}", "derived", "Custom field (Progress Report)", []
        else:  # manual columns; X is the untitled spacer
            name, stype, src, fb = _TEMPLATE_NAMES.get(field, ""), "manual", "", []
        cols.append({"field_id": field, "col_letter": letter, "name": name, "source_type": stype,
                     "source_field": src, "fallbacks": fb, "required": field in _REQUIRED})
    return cols


def default_value_mappings() -> dict:
    return {"status_map": dict(DEFAULT_STATUS_MAP), "progress_map": dict(DEFAULT_PROGRESS_MAP),
            "phase_map": dict(DEFAULT_PHASE_MAP), "phase_bucket": {}}


# Field ids before the client-contract rename (stored mappings may still carry them).
_LEGACY = {
    "mang_viec": "mang", "ma_da": "ma", "cong_viec": "viec", "muc_tieu": "muctieu", "bat_dau": "start", "ket_thuc": "end",
    "trang_thai": "tt", "tien_do": "td", "ai_lifecycle_phase": "buocso", "gdk_qltt": "gdk", "business_owner": "bo",
    "product_owner": "po", "ai_engineer": "aieng", "ai_researcher": "airs", "data_mlops": "mlops",
    "software_engineer": "swe", "cai_tien": "caitien", "priority": "prio", "trang_thai_1": "tt1", "gia_tri": "giatri",
    "muc_do_rui_ro": "rui", "next_step": "nextstep", "loai_du_an": "loai", "link_confluence": "link",
    "ai_lifecycle": "buoc", "uoc_tinh_gia_tri": "uoctinh", "spacer": "x",
    **{f"{k}_w{w}": (f"w{w}{s}" if w != 3 else s)
       for k, s in (("hoan_thanh", "ht"), ("ke_hoach", "kh"), ("van_de", "vd")) for w in (1, 2, 3, 4)},
}


_DRAFT_COLUMNS = {  # session_drafts columns added in Stage 2: name -> DDL
    "fmt_json": "TEXT NOT NULL DEFAULT '{}'", "wrap_json": "TEXT NOT NULL DEFAULT '{}'",
    "touched_json": "TEXT NOT NULL DEFAULT '{}'", "hidden_json": "TEXT NOT NULL DEFAULT '{}'",
    "pin_viec": "BOOLEAN NOT NULL DEFAULT 1", "ex_cols": "VARCHAR NOT NULL DEFAULT 'vis'",
    "lock_by": "VARCHAR NOT NULL DEFAULT ''", "log_seq": "INTEGER NOT NULL DEFAULT 0",
    "lock_seq": "INTEGER NOT NULL DEFAULT 0",
}


_VERSION_COLUMNS = {  # report_versions columns of the version manager (title, tags, official, soft delete, revisions)
    "title": "VARCHAR NOT NULL DEFAULT ''", "tags_json": "TEXT NOT NULL DEFAULT '[]'", "official": "BOOLEAN NOT NULL DEFAULT 0",
    "deleted_at": "DATETIME", "rev_no": "INTEGER NOT NULL DEFAULT 0", "parent_id": "VARCHAR",
    "history_json": "TEXT NOT NULL DEFAULT '[]'",
}


def migrate_schema(engine: Engine) -> None:
    """create_all never alters an existing table: add the columns introduced after a dev DB was created."""
    insp = inspect(engine)
    wanted = {"ingest_sessions": {"baseline_session_id": "VARCHAR"}, "session_drafts": _DRAFT_COLUMNS, "report_versions": _VERSION_COLUMNS}
    with engine.begin() as conn:
        for table, columns in wanted.items():
            if not insp.has_table(table):
                continue
            have = {c["name"] for c in insp.get_columns(table)}
            for name, ddl in columns.items():
                if name not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


def _upgrade_stored(db: Session) -> None:
    """Rewrite mappings saved under the old field ids; the stale default is regenerated."""
    for cfg in db.query(MappingConfig):
        cols = json.loads(cfg.columns_json)
        if cfg.id == DEFAULT_MAPPING_ID and (cfg.name == _OLD_DEFAULT_NAME
                                             or any(c["field_id"] in ("loai", "market") and c["source_type"] == "constant" for c in cols)):
            cfg.name = DEFAULT_MAPPING_NAME  # the stored default predates the rename / the dropped KHHĐ 2026 + VN constants
            cfg.columns_json = json.dumps(default_columns(), ensure_ascii=False)
            continue
        if not any(c["field_id"] in _LEGACY for c in cols):
            continue
        if cfg.id == DEFAULT_MAPPING_ID:
            cfg.columns_json = json.dumps(default_columns(), ensure_ascii=False)
        else:
            cfg.columns_json = json.dumps([{**c, "field_id": _LEGACY.get(c["field_id"], c["field_id"])} for c in cols],
                                          ensure_ascii=False)
        cfg.value_mappings_json = json.dumps({"phase_bucket": {}, **json.loads(cfg.value_mappings_json)}, ensure_ascii=False)
    db.commit()


def _add_new_default_values(cfg: MappingConfig) -> bool:
    """The stored default mapping was copied from the defaults when the DB was created: add values the defaults learned later
    (e.g. Jira "Late" = Chậm tiến độ). Never changes a value the user already set or mapped differently."""
    vm = json.loads(cfg.value_mappings_json)
    changed = False
    for name, defaults in (("status_map", DEFAULT_STATUS_MAP), ("progress_map", DEFAULT_PROGRESS_MAP)):
        table = dict(vm.get(name) or {})
        have = {_key(k) for k in table}
        for k, v in defaults.items():
            if _key(k) not in have:
                table[k] = v
                changed = True
        vm[name] = table
    prog = vm["progress_map"]
    for k in [k for k, v in prog.items() if v == "Tạm dừng"]:  # "Tạm dừng" is no longer a progress option
        del prog[k]
        changed = True
    if vm.get("phase_map") != DEFAULT_PHASE_MAP:
        old = vm.get("phase_map") or {}
        # only overwrite a phase_map still in the old system format ("7.Name") or empty; keep user edits
        if not old or all(re.fullmatch(r"\d+\.\S.*", v) for v in old.values()):
            vm["phase_map"] = dict(DEFAULT_PHASE_MAP)
            changed = True
    if changed:
        cfg.value_mappings_json = json.dumps(vm, ensure_ascii=False)
    return changed


def _upgrade_phong(cfg: MappingConfig) -> bool:
    cols = json.loads(cfg.columns_json)
    for c in cols:
        if c["field_id"] == "phong" and c["source_field"] == "Custom field (Department)":
            c["source_field"], c["fallbacks"] = "Custom field (Team Name)", ["Custom field (Department)"]
            cfg.columns_json = json.dumps(cols, ensure_ascii=False)
            return True
    return False


_OLD_DEFAULTS = {  # field_id -> (source_type, source_field, fallbacks) of factory defaults that later rules replaced
    "pic": [("jira", "Assignee", ["Custom field (PO)", "Custom field (Tech lead)"])],
    "gdk": [("jira", "Custom field (Board of Management)", ["Custom field (Team Name)"])],
    "phong": [("jira", "Custom field (Team Name)", ["Custom field (Department)"]), ("jira", "Custom field (Department)", [])],
    "loai": [("jira", "Custom field (Focus Areas)", ["Custom field (Work category)"])],
    "market": [("manual", "", []), ("jira", "Custom field (Region)", [])],
}


def _upgrade_rules(cfg: MappingConfig) -> bool:
    """Move the stored default mapping to the current default rules, only for columns still holding a previous factory default."""
    fresh = {c["field_id"]: c for c in default_columns()}
    cols, changed = json.loads(cfg.columns_json), False
    for c in cols:
        old = _OLD_DEFAULTS.get(c["field_id"])
        if old and (c["source_type"], c.get("source_field", ""), c.get("fallbacks", [])) in old:
            c.update({k: fresh[c["field_id"]][k] for k in ("source_type", "source_field", "fallbacks")})
            changed = True
    if changed:
        cfg.columns_json = json.dumps(cols, ensure_ascii=False)
    return changed


def seed_default_mapping(db: Session) -> MappingConfig:
    """Idempotent: create the default mapping on an empty table, otherwise return the existing one."""
    _upgrade_stored(db)
    existing = db.get(MappingConfig, DEFAULT_MAPPING_ID)
    if existing is not None:
        if _add_new_default_values(existing) | _upgrade_phong(existing) | _upgrade_rules(existing):
            db.commit()
        return existing
    cfg = MappingConfig(
        id=DEFAULT_MAPPING_ID, name=DEFAULT_MAPPING_NAME, description="77 quy tắc mapping chuẩn của PMO (Chặng 1)",
        is_default=True, columns_json=json.dumps(default_columns(), ensure_ascii=False),
        value_mappings_json=json.dumps(default_value_mappings(), ensure_ascii=False),
    )
    db.add(cfg)
    db.commit()
    return cfg
