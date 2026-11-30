import json

import pytest

from server.app.core.database import Base, SessionLocal, engine
from server.app.modules.ingestion.file_handler import save_and_fingerprint
from server.app.modules.ingestion.service import run_pipeline, save_session
from server.app.modules.mapping.recalculate import recalculate_session
from server.app.modules.mapping.seed import seed_default_mapping
from server.app.schemas.mapping import OrphanAssignment
from server.tests.helpers import golden_csv

CYCLE = "2026_11_w3"


@pytest.fixture
def db():
    Base.metadata.create_all(bind=engine)
    s = SessionLocal()
    seed_default_mapping(s)
    yield s
    s.close()


def _session(db, extra=None, cycle=CYCLE):
    content = golden_csv(extra)
    record, _ = save_and_fingerprint(content, "golden.csv", f"rc_{cycle}", db, True)
    resp, source_rows, headers = run_pipeline(content, "golden.csv", cycle, None)
    save_session(db, cycle, record.id, resp, source_rows, headers)
    return resp


def test_recalculate_codeless_ticket_stays_a_row_and_keeps_overrides(db):
    resp = _session(db, extra="PKD-202")
    assert resp.orphans == [] and not any(b.code == "E_NO_CODE" for b in resp.blockers)
    assert any(r.ma == "PKD-202" for r in resp.rows)

    new_resp = recalculate_session(
        session_id=resp.session_id, mapping_id=None, orphan_assignments=[],
        overrides={"I.C.1.2": {"pic": "PIC Đã Sửa Tay"}}, db=db,
    )
    assert new_resp.session_id == resp.session_id
    row = next(r for r in new_resp.rows if r.ma == "I.C.1.2")
    assert row.pic == "PIC Đã Sửa Tay" and row.ovr == {"pic": "PIC Đã Sửa Tay"}
    assert any(r.ma == "PKD-202" for r in new_resp.rows)
    with pytest.raises(ValueError, match="E_ORPHAN_ASSIGNMENT_INVALID"):  # no orphans left to re-link
        recalculate_session(resp.session_id, None, [OrphanAssignment(key="PKD-202", target_ma_da="I.C.1.2")], {}, db)

    # overrides survive a later recalculate that does not resend them
    again = recalculate_session(resp.session_id, None, [], {}, db)
    assert next(r for r in again.rows if r.ma == "I.C.1.2").pic == "PIC Đã Sửa Tay"


def test_recalculate_default_mapping_matches_ingest_and_custom_mapping_applies(db):
    from server.app.modules.mapping.service import clone_mapping, update_mapping
    from server.app.schemas.mapping import MappingConfigUpdate, ValueMappings

    resp = _session(db, cycle="2026_11_w2")
    same = recalculate_session(resp.session_id, "map_default_pmo_49col", [], {}, db)
    assert [r.model_dump() for r in same.rows] == [r.model_dump() for r in resp.rows]  # seed == Phase-1 rules

    clone = clone_mapping(db, "map_default_pmo_49col")
    update_mapping(db, clone.id, MappingConfigUpdate(value_mappings=ValueMappings(status_map={"In Progress": "Đang làm gấp"})))
    custom = recalculate_session(resp.session_id, clone.id, [], {}, db)
    assert any(r.tt == "Đang làm gấp" for r in custom.rows)


def test_recalculate_rejects_bad_input(db):
    resp = _session(db, cycle="2026_11_w1")
    with pytest.raises(LookupError, match="E_SESSION_NOT_FOUND"):
        recalculate_session("nope", None, [], {}, db)
    with pytest.raises(LookupError, match="E_MAPPING_NOT_FOUND"):
        recalculate_session(resp.session_id, "nope", [], {}, db)
    with pytest.raises(ValueError, match="E_ORPHAN_ASSIGNMENT_INVALID"):
        recalculate_session(resp.session_id, None, [OrphanAssignment(key="PMOGOLD-18", target_ma_da="Z.Z.9")], {}, db)
    with pytest.raises(ValueError, match="E_OVERRIDE_INVALID_FIELD"):
        recalculate_session(resp.session_id, None, [], {"I.C.1.2": {"nope": "x"}}, db)


def test_recalculate_preserves_existing_session_draft_manual_edits_and_fmt(db):
    import json

    from server.app.modules.session.service import get_session_draft, save_session_draft
    from server.app.schemas.mapping import AuditLogEntry, SessionDraftSaveRequest

    resp = _session(db, cycle="2026_10_w1")
    rows = [r.model_dump(mode="json") for r in resp.rows]
    ic12 = next(r for r in rows if r["ma"] == "I.C.1.2")
    ic12.update(caitien="Cải tiến tay", rui="Rủi ro tay", note="Ghi chú tay", ai={"x": {"v": 1}})
    save_session_draft(db, SessionDraftSaveRequest(
        session_id=resp.session_id, cycle_id="2026_10_w1", rows=rows, overrides={"I.C.1.2": {"pic": "PIC Tay"}},
        fmt={"0|ht": {"b": True}}, wrap={"0|ht": True}, touched={"0|pic": 1}, hidden={"x": True}, log_seq=1,
        audit_logs=[AuditLogEntry(t="02:00", day="26/11/2026", seq=1, a="Sửa ô", o="I.C.1.2", d="x", r="Thành công")],
    ))

    new = recalculate_session(resp.session_id, None, [], {}, db, src_overrides={"phong": "Components"})
    row = next(r for r in new.rows if r.ma == "I.C.1.2")
    assert row.pic == "PIC Tay" and row.ovr == {"pic": "PIC Tay"}
    assert (row.caitien, row.rui, row.note, row.ai) == ("Cải tiến tay", "Rủi ro tay", "Ghi chú tay", {"x": {"v": 1}})

    db.expire_all()
    d = get_session_draft(db, resp.session_id)
    saved = next(r for r in json.loads(d.rows_json) if r["ma"] == "I.C.1.2")
    assert saved["caitien"] == "Cải tiến tay" and saved["pic"] == "PIC Tay"
    assert json.loads(d.fmt_json) == {"0|ht": {"b": True}} and json.loads(d.wrap_json) == {"0|ht": True}
    assert json.loads(d.touched_json) == {"0|pic": 1} and d.log_seq == 1
    assert len(json.loads(d.audit_logs_json)) == 1


DUP_CSV = ("Summary,Issue key,Issue Type,Status\n"
           "x.x.x Giữ chỗ 1,X1,Task,In Progress\nx.x.x Giữ chỗ 2,X2,Task,In Progress\nx.x.x Giữ chỗ 3,X3,Task,In Progress\n"
           "II.D.2.1 Dự án A,D1,Task,In Progress\nII.D.2.1 Dự án B,D2,Task,In Progress\n").encode()


def test_recalculate_keeps_each_duplicate_ma_rows_own_draft_edits(db):
    from server.app.modules.session.service import get_session_draft, save_session_draft
    from server.app.schemas.mapping import SessionDraftSaveRequest

    record, _ = save_and_fingerprint(DUP_CSV, "dup.csv", "rc_dup_draft", db, True)
    resp, source_rows, headers = run_pipeline(DUP_CSV, "dup.csv", "2026_05_w1", None)
    save_session(db, "2026_05_w1", record.id, resp, source_rows, headers)
    rows = [r.model_dump(mode="json") for r in resp.rows]
    for r in rows:
        r.update(note=f"note {r['key']}", output=f"out {r['key']}", ai={"k": {"v": r["key"]}})
    save_session_draft(db, SessionDraftSaveRequest(session_id=resp.session_id, cycle_id="2026_05_w1", rows=rows))

    new = recalculate_session(resp.session_id, None, [], {}, db)
    assert [(r.key, r.note, r.output, r.ai) for r in new.rows] == [
        (k, f"note {k}", f"out {k}", {"k": {"v": k}}) for k in ("X1", "X2", "X3", "D1", "D2")]
    db.expire_all()
    saved = json.loads(get_session_draft(db, resp.session_id).rows_json)
    assert [r["note"] for r in saved] == [f"note {k}" for k in ("X1", "X2", "X3", "D1", "D2")]


def test_reupload_carries_overrides_per_duplicate_ma_row(db):
    from server.app.models.session import IngestSession

    record, _ = save_and_fingerprint(DUP_CSV, "dup.csv", "rc_dup_carry", db, True)
    first, source_rows, headers = run_pipeline(DUP_CSV, "dup.csv", "2026_05_w2", None)
    first.rows[1].pic, first.rows[1].ovr = "PIC X2", {"pic": "PIC X2"}  # hand edit on the 2nd x.x.x row only
    save_session(db, "2026_05_w2", record.id, first, source_rows, headers)
    baseline = db.get(IngestSession, first.session_id)

    again, _, _ = run_pipeline(DUP_CSV, "dup.csv", "2026_05_w2", baseline)
    assert [(r.key, r.pic, r.ovr) for r in again.rows[:3]] == [("X1", "", {}), ("X2", "PIC X2", {"pic": "PIC X2"}), ("X3", "", {})]
    req, _, _ = run_pipeline(DUP_CSV, "dup.csv", "2026_05_w2", baseline, overrides={"II.D.2.1": {"note": "n"}})
    assert [r.ovr for r in req.rows] == [{}, {"pic": "PIC X2"}, {}, {"note": "n"}, {"note": "n"}]  # request stays keyed by ma


TWIN_CSV = ("Summary,Issue key,Issue Type,Status,Assignee\n"
            "I.A.3.1 Dự án A,PKD-2,Task,In Progress,An\nI.A.3.1 Dự án A bản 2,PKD-9,Task,In Progress,Bình\n").encode()


def _twin_session(db, cycle):
    from server.app.modules.session.service import save_session_draft
    from server.app.schemas.mapping import SessionDraftSaveRequest

    record, _ = save_and_fingerprint(TWIN_CSV, "twin.csv", f"rc_{cycle}", db, True)
    resp, source_rows, headers = run_pipeline(TWIN_CSV, "twin.csv", cycle, None)
    save_session(db, cycle, record.id, resp, source_rows, headers)
    rows = [r.model_dump(mode="json") for r in resp.rows]
    save_session_draft(db, SessionDraftSaveRequest(
        session_id=resp.session_id, cycle_id=cycle, rows=rows, overrides={"PKD-2": {"pic": "Sửa tay"}}))
    return resp.session_id


def test_recalculate_overrides_are_keyed_by_uid_so_duplicate_ma_rows_stay_apart(db):
    from server.app.modules.session.service import get_session_draft

    sid = _twin_session(db, "2026_04_w1")
    new = recalculate_session(sid, None, [], {}, db)
    assert [(r.key, r.pic, r.ovr) for r in new.rows] == [("PKD-2", "Sửa tay", {"pic": "Sửa tay"}), ("PKD-9", "Bình", {})]
    db.expire_all()
    assert json.loads(get_session_draft(db, sid).overrides_json) == {"PKD-2": {"pic": "Sửa tay"}}


def test_recalculate_reverted_override_is_not_resurrected_by_old_response(db):
    from server.app.modules.session.service import get_session_draft

    sid = _twin_session(db, "2026_04_w2")
    recalculate_session(sid, None, [], {}, db)  # response_json now remembers the override
    d = get_session_draft(db, sid)
    d.overrides_json = "{}"  # the user reverted the cell on the grid
    db.commit()
    again = recalculate_session(sid, None, [], {}, db)
    assert [(r.pic, r.ovr) for r in again.rows] == [("An", {}), ("Bình", {})]


def test_recalculate_reads_legacy_ma_keyed_draft_only_when_ma_is_unique(db):
    from server.app.modules.session.service import get_session_draft

    sid = _twin_session(db, "2026_04_w3")
    d = get_session_draft(db, sid)
    d.overrides_json = json.dumps({"I.A.3.1": {"pic": "Cũ"}})  # old draft: ma is shared by both rows -> ambiguous, ignored
    db.commit()
    assert [r.ovr for r in recalculate_session(sid, None, [], {}, db).rows] == [{}, {}]


def test_reupload_in_same_cycle_carries_baseline_draft_edits():
    from fastapi.testclient import TestClient
    from server.app.main import app

    c, cycle = TestClient(app), "2026_03_w1"
    up = lambda body: c.post("/api/v1/ingest/upload", files={"file": ("t.csv", body, "text/csv")}, data={"cycle_id": cycle}).json()
    first = up(TWIN_CSV)
    rows = first["rows"]
    rows[0].update(note="ghi chú tay", loai="Dự án tay", reasons={"pic": "vì sao"})
    assert c.put(f"/api/v1/sessions/{first['session_id']}/draft", json={
        "session_id": first["session_id"], "cycle_id": cycle, "rows": rows, "overrides": {"PKD-2": {"pic": "Sửa tay"}}}).status_code == 200

    again = up(TWIN_CSV + "I.A.3.2 Dự án mới,PKD-10,Task,To Do,Chi\n".encode())
    r = {x["key"]: x for x in again["rows"]}
    assert (r["PKD-2"]["pic"], r["PKD-2"]["ovr"], r["PKD-2"]["note"], r["PKD-2"]["loai"], r["PKD-2"]["reasons"]) == (
        "Sửa tay", {"pic": "Sửa tay"}, "ghi chú tay", "Dự án tay", {"pic": "vì sao"})
    assert r["PKD-9"]["ovr"] == {} and r["PKD-9"]["note"] == "" and r["PKD-10"]["note"] == ""
