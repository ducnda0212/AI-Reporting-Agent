import io

import openpyxl
from fastapi.testclient import TestClient

from server.app.core.config import settings
from server.app.main import app

client = TestClient(app)
XLSX = "spreadsheetml"


def _upload():
    with open(f"{settings.FIXTURES_DIR}/golden_dataset.csv", "rb") as f:
        return client.post("/api/v1/ingest/upload", files={"file": ("g.csv", f, "text/csv")},
                           data={"cycle_id": "2026_11_w3", "force_reload": "true"}).json()["session_id"]


def test_lock_versions_export_and_reexport_roundtrip():
    sid = _upload()
    lk = client.post("/api/v1/reports/lock", json={
        "session_id": sid, "cycle_id": "2026_11_w3", "wk": "w3", "by": "Khuê", "note": "v1", "file_name": "g.csv",
        "snap": {"I.C.1.2|ma": "I.C.1.2", "I.C.1.2|ht": "Done W3 Export"}, "raw_notes": {},
        "fmt": {"I.C.1.2|ht": {"b": True}}, "wrap": {}, "hidden": {"x": True},
    })
    assert lk.status_code == 200
    vid = lk.json()["id"]

    exp = client.post("/api/v1/reports/export-excel", json={
        "version_id": vid, "file_name": "PMO_Báo cáo.xlsx", "ex_cols": "vis", "only_current_week": True, "append_override_note": True})
    assert exp.status_code == 200 and XLSX in exp.headers["content-type"]
    assert "filename*=UTF-8''" in exp.headers["content-disposition"]
    assert exp.headers["x-exported-filename"] == "PMO_B%C3%A1o%20c%C3%A1o.xlsx"
    ws = openpyxl.load_workbook(io.BytesIO(exp.content))["Mẫu_báo_cáo.xlsx"]
    assert ws.cell(3, 2).value == "I.C.1.2" and ws.cell(3, 44).value == "Done W3 Export" and ws.max_row == 3

    re_exp = client.get("/api/v1/reports/export-excel", params={"version_id": vid})
    assert re_exp.status_code == 200 and re_exp.content == exp.content

    vers = client.get("/api/v1/reports/versions").json()
    assert any(v["id"] == vid and v["exported"] == "PMO_Báo cáo.xlsx" for v in vers)
    assert client.get("/api/v1/reports/versions", params={"cycle_month": "2099_01"}).json() == []


def test_export_logs_to_existing_draft():
    sid = _upload()
    client.put(f"/api/v1/sessions/{sid}/draft", json={"session_id": sid, "cycle_id": "2026_11_w3", "rows": [], "log_seq": 4})
    vid = client.post("/api/v1/reports/lock", json={
        "session_id": sid, "cycle_id": "2026_11_w3", "wk": "w3", "by": "Khuê", "snap": {"I.C.1.2|ma": "I.C.1.2"}}).json()["id"]
    assert client.post("/api/v1/reports/export-excel", json={"version_id": vid}).status_code == 200
    d = client.get(f"/api/v1/sessions/{sid}/draft").json()
    assert d["audit_logs"][-1]["a"] == "Xuất báo cáo" and d["audit_logs"][-1]["seq"] == 5 and d["log_seq"] == 5


def test_reporting_errors():
    sid = _upload()
    base = {"session_id": sid, "cycle_id": "2026_11_w3", "wk": "w3", "by": "Khuê"}
    assert client.post("/api/v1/reports/lock", json={**base, "session_id": "nope"}).json()["detail"]["code"] == "E_SESSION_NOT_FOUND"
    r = client.post("/api/v1/reports/lock", json={**base, "by": " "})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "E_LOCK_BY_REQUIRED"
    assert client.post("/api/v1/reports/lock", json={**base, "cycle_id": "x"}).json()["detail"]["code"] == "E_CYCLE_INVALID"
    assert client.post("/api/v1/reports/export-excel", json={"version_id": "nope"}).status_code == 404
    assert client.get("/api/v1/reports/export-excel", params={"version_id": "nope"}).json()["detail"]["code"] == "E_VERSION_NOT_FOUND"


def test_duplicate_ma_lock_counts_rows_and_shows_raw_code_in_changes():
    sid = _upload()
    base = {"session_id": sid, "cycle_id": "2025_03_w2", "wk": "w2", "by": "Khuê"}
    snap = {"x.x.x|ma": "x.x.x", "x.x.x|viec": "A", "x.x.x#2|ma": "x.x.x", "x.x.x#2|viec": "B"}
    assert client.post("/api/v1/reports/lock", json={**base, "snap": snap}).json()["stats"]["rows"] == 2
    v2 = client.post("/api/v1/reports/lock", json={**base, "snap": {**snap, "x.x.x#2|viec": "B2"}}).json()
    assert v2["changes"] == [["x.x.x", "C Công việc", "B", "B2"]]


def _locked(snap=None):
    sid = _upload()
    return client.post("/api/v1/reports/lock", json={
        "session_id": sid, "cycle_id": "2026_11_w3", "wk": "w3", "by": "Khuê",
        "snap": snap or {"I.C.1.2|ma": "I.C.1.2"}}).json()["id"], sid


def test_export_commit_false_does_not_mark_exported_until_confirm_and_deletes_old_file():
    import os
    from server.app.core.database import SessionLocal
    from server.app.models.version import ReportVersion

    vid, sid = _locked()
    client.put(f"/api/v1/sessions/{sid}/draft", json={"session_id": sid, "cycle_id": "2026_11_w3", "rows": [], "log_seq": 0})

    raw = client.post("/api/v1/reports/export-excel", json={"version_id": vid, "commit_export": False})
    assert raw.status_code == 200
    ver = next(v for v in client.get("/api/v1/reports/versions").json() if v["id"] == vid)
    assert ver["exported"] is None and client.get(f"/api/v1/sessions/{sid}/draft").json()["audit_logs"] == []

    ok = client.post(f"/api/v1/reports/versions/{vid}/confirm-export", json={"file_name": "saved.xlsx", "is_edit_wk": True})
    assert ok.status_code == 200 and ok.json()["exported"] == "saved.xlsx"
    assert client.get(f"/api/v1/sessions/{sid}/draft").json()["audit_logs"] == []  # editing an older week: no log on this draft
    assert client.post("/api/v1/reports/versions/nope/confirm-export", json={}).status_code == 404
    assert client.get("/api/v1/reports/export-excel", params={"version_id": vid}).status_code == 200  # path was cleared: rebuilt
    assert next(v for v in client.get("/api/v1/reports/versions").json() if v["id"] == vid)["exported"] == "saved.xlsx"

    assert client.post("/api/v1/reports/export-excel", json={"version_id": vid}).status_code == 200
    with SessionLocal() as db:
        old = db.get(ReportVersion, vid).export_path
    assert os.path.exists(old)
    client.post("/api/v1/reports/export-excel", json={"version_id": vid})
    assert not os.path.exists(old)


def test_lock_report_concurrent_retry_no_duplicate_version_no():
    from server.app.core.database import SessionLocal
    from server.app.modules.reporting.service import lock_report
    from server.app.schemas.reporting import LockReportRequest

    sid = _upload()
    req = LockReportRequest(session_id=sid, cycle_id="2031_03_w3", wk="w3", by="A", snap={"a|ma": "a"})
    with SessionLocal() as db:
        first = lock_report(db, req)

        class Stale:  # the first "latest version" read happens before a concurrent lock committed
            reads = 0

            def __getattr__(self, k):
                return getattr(db, k)

            def scalars(self, *a, **k):
                Stale.reads += 1
                return type("R", (), {"first": lambda _s: None})() if Stale.reads == 1 else db.scalars(*a, **k)

        second = lock_report(Stale(), req)
    assert second.v == first.v + 1
