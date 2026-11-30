import pytest
from fastapi.testclient import TestClient

from server.app.core.config import settings
from server.app.main import app

client = TestClient(app)
GOLDEN = f"{settings.FIXTURES_DIR}/golden_dataset.csv"


def _upload(content: bytes, name="x.csv", cycle="2026_11_w3", force=False):
    return client.post(
        "/api/v1/ingest/upload",
        files={"file": (name, content, "text/csv")},
        data={"cycle_id": cycle, "force_reload": str(force).lower()},
    )


def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_upload_rejects_bad_input_cleanly():
    r = _upload(b"Summary,Other\nA,B\n", cycle="2026_10_w1")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "E_FILE_INVALID_SCHEMA"
    r = _upload(b"x", name="report.pdf", cycle="2026_10_w2")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "E_FILE_UNSUPPORTED_FORMAT"
    r = _upload(b"Summary,Issue key\nA,K-1\n", cycle="not a cycle!")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "E_CYCLE_INVALID"


def test_duplicate_upload_returns_cached_session_then_force_reload_reparses():
    content = open(GOLDEN, "rb").read()
    first = _upload(content, cycle="2026_11_w2").json()
    assert first["is_duplicate_file"] is False
    again = _upload(content, cycle="2026_11_w2").json()
    assert again["is_duplicate_file"] is True
    assert again["session_id"] == first["session_id"] and again["rows"] == first["rows"]
    dup_warn = [w for w in again["warnings"] if w["code"] == "W_DUPLICATE_FILE"]
    assert len(dup_warn) == 1 and "đã được nạp" in dup_warn[0]["message"]
    assert not any(w["code"] == "W_DUPLICATE_FILE" for w in first["warnings"])
    forced = _upload(content, cycle="2026_11_w2", force=True).json()
    assert forced["is_duplicate_file"] is False and forced["session_id"] != first["session_id"]
    assert forced["diff_summary"]["has_previous_session"] is True
    assert forced["diff_summary"]["modified_count"] == 0 and forced["diff_summary"]["added_projects"] == []


def test_second_file_in_cycle_reports_diff():
    base = open(GOLDEN, "rb").read().decode("utf-8-sig")
    _upload(base.encode(), cycle="2026_09_w3")
    changed = base.replace("I.A.4.3 Tối ưu định tuyến", "I.A.4.3 Tối ưu định tuyến (v2)", 1)
    assert changed != base
    r = _upload(changed.encode(), cycle="2026_09_w3").json()
    assert r["diff_summary"]["has_previous_session"] is True
    assert r["diff_summary"]["modified_count"] == 1


def test_upload_sheet_index_and_duplicate_cache_respects_sheet_and_mapping():
    import io
    import openpyxl
    wb = openpyxl.Workbook()
    wb.active.append(["Summary", "Issue key"])
    wb.active.append(["I.C.1.2 A", "K-1"])
    ws2 = wb.create_sheet("S2")
    ws2.append(["Summary", "Issue key"])
    ws2.append(["I.C.1.2 A", "K-1"])
    ws2.append(["I.C.1.3 B", "K-2"])
    buf = io.BytesIO()
    wb.save(buf)

    def up(**data):
        return client.post(
            "/api/v1/ingest/upload", files={"file": ("m.xlsx", buf.getvalue(), "application/octet-stream")},
            data={"cycle_id": "2026_08_w1", **data},
        ).json()

    a = up(sheet_index=0)
    b = up(sheet_index=1)
    assert a["file_stats"]["total_rows"] == 1 and a["file_stats"]["sheet_index"] == 0
    assert b["is_duplicate_file"] is False and b["file_stats"]["sheet_index"] == 1 and b["file_stats"]["total_rows"] == 2
    assert up(sheet_index=1)["is_duplicate_file"] is True
    other = client.post("/api/v1/mappings/map_default_pmo_49col/clone", json={}).json()["id"]
    c = up(sheet_index=1, mapping_id=other)
    assert c["is_duplicate_file"] is False and c["applied_mapping"]["id"] == other


def test_upload_14_and_duplicate_codes_and_no_blockers():
    head = "Summary,Issue key,Issue Type,Parent key,Status,Assignee,Custom field (Start date),Due date\n"
    body = ("I.A.4.1 Food,E1,Task,,In Progress,An,01/10/2026,31/12/2026\n"
            "x.x.x Giữ chỗ 1,X1,Task,,In Progress,An,01/10/2026,31/12/2026\n"
            "x.x.x Giữ chỗ 2,X2,Task,,In Progress,An,01/10/2026,31/12/2026\n"
            "Họp PMO,PMO-300,Task,,In Progress,An,01/10/2026,31/12/2026\n"
            "I.A.10.1 Con mất cha,L1,Task,PMO-GONE,In Progress,An,01/10/2026,31/12/2026\n")
    cycle = "2026_06_w2"
    first = _upload((head + body).encode(), cycle=cycle).json()
    assert [(r["key"], r["ma"]) for r in first["rows"]] == [
        ("E1", "I.A.4.1"), ("X1", "x.x.x"), ("X2", "x.x.x"), ("PMO-300", "PMO-300"), ("L1", "I.A.10.1")]
    assert first["orphans"] == [] and not any(b["code"] == "E_NO_CODE" for b in first["blockers"])
    assert next(r for r in first["rows"] if r["key"] == "L1")["mang"] == "I.A.10 - mới"
    same = _upload((head + body).encode(), cycle=cycle, force=True).json()["diff_summary"]
    assert (same["modified_count"], same["added_projects"], same["removed_projects"]) == (0, [], [])
    changed = _upload((head + body.replace("Giữ chỗ 2", "Giữ chỗ 2 (v2)")).encode(), cycle=cycle).json()["diff_summary"]
    assert (changed["modified_count"], changed["added_projects"], changed["removed_projects"]) == (1, [], [])


def test_upload_does_not_leave_file_or_db_on_422_and_cache_respects_mapping_update():
    import os
    from server.app.core.database import SessionLocal
    from server.app.models.file import UploadedFile

    bad = b"foo,bar\n1,2\n"
    cycle = "2026_07_w1"
    assert _upload(bad, cycle=cycle).status_code == 422
    with SessionLocal() as db:
        assert db.query(UploadedFile).filter_by(cycle_id=cycle).count() == 0
    folder = os.path.join(settings.UPLOADS_DIR, cycle)
    assert not os.path.isdir(folder) or os.listdir(folder) == []

    good = b"Summary,Issue key\nI.C.1.2 A,K-1\n"
    clone = client.post("/api/v1/mappings/map_default_pmo_49col/clone", json={}).json()["id"]

    def up():
        return client.post("/api/v1/ingest/upload", files={"file": ("m.csv", good, "text/csv")},
                           data={"cycle_id": cycle, "mapping_id": clone}).json()
    assert up()["is_duplicate_file"] is False and up()["is_duplicate_file"] is True
    client.put(f"/api/v1/mappings/{clone}", json={"description": "edited"})
    assert up()["is_duplicate_file"] is False
