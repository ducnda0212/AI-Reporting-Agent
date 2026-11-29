"""Phase 1 end-to-end: messy Jira CSV -> upload -> lock -> Excel export roundtrip."""
import csv
import io

import openpyxl
from fastapi.testclient import TestClient

from server.app.core.config import settings
from server.app.main import app
from server.tests.helpers import golden_csv

client = TestClient(app)
EPIC_CODES = ["I.A.1.1", "I.B.1.1", "I.A.1.2",  # I.A.1 appears split around I.B.1
              "I.B.2.1", "I.C.1.1", "I.C.1.2", "II.A.1.1", "II.A.1.2",
              "II.B.1.1", "II.B.1.2", "III.A.1.1", "III.A.1.2", "III.B.1.1", "III.B.1.2"]
TEAM = "Tổ Phase1 E2E"


def _csv() -> bytes:
    head = next(csv.reader(io.StringIO(golden_csv().decode("utf-8-sig"))))
    n = 100

    def row(summary, itype, parent="", key=None):
        nonlocal n
        n += 1
        r = [""] * len(head)
        r[head.index("Summary")], r[head.index("Issue key")] = summary, key or f"E2E-{n}"
        r[head.index("Issue Type")], r[head.index("Status")] = itype, "In Progress"
        r[head.index("Custom field (Team Name)")] = TEAM
        r[head.index("Custom field (PO)")] = "Lê PO"
        r[head.index("Custom field (Start date)")], r[head.index("Due date")] = "01/Jun/26 12:00 AM", "31/Dec/26 12:00 AM"
        r[head.index("Parent key")] = parent
        return r

    rows = [row(f"{c} Dự án {c}", "Epic", key=f"EP-{i}") for i, c in enumerate(EPIC_CODES)]
    rows += [row("Task con 1", "Task", "EP-0"), row("Subtask con", "Sub-task", "EP-1")]
    rows += [row("x.x.x Dự án trùng", "Epic") for _ in range(3)]
    rows += [row("II.D.2.1 Dự án trùng mã", "Epic") for _ in range(2)]
    rows += [row("Việc lẻ không mã", "Task", key="NOCODE-1")]
    rows += [row("I.A.10.1 Task mồ côi", "Task", parent="GONE-999")]
    out = io.StringIO()
    csv.writer(out).writerows([head, *rows])
    return out.getvalue().encode("utf-8")


def test_phase1_upload_lock_export_roundtrip(monkeypatch):
    monkeypatch.setattr(settings, "DEFAULT_CYCLE_ID", "2026_11_w4")
    up = client.post("/api/v1/ingest/upload", files={"file": ("p1.csv", _csv(), "text/csv")},
                     data={"cycle_id": "2026_11_w4", "force_reload": "true"}).json()
    rows = up["rows"]
    assert up["orphans"] == [] and up["blockers"] == []
    assert len(rows) == 14 + 3 + 2 + 1 + 1  # Task/Subtask with valid parent are not rows
    assert all(r["phong"] == TEAM for r in rows)
    assert sorted(r["ma"] for r in rows).count("x.x.x") == 3 and [r["ma"] for r in rows].count("II.D.2.1") == 2
    assert any(r["ma"] == "NOCODE-1" for r in rows)

    snap = {}
    seen = {}
    for r in rows:
        k = seen[r["ma"]] = seen.get(r["ma"], 0) + 1
        p = r["ma"] if k == 1 else f"{r['ma']}#{k}"
        snap[f"{p}|ma"] = r["ma"]
        snap[f"{p}|mang"] = r["mang"]
        for w in ("w1", "w2", "w4"):
            snap[f"{p}|{w}ht"] = f"{w} done {p}"
        snap[f"{p}|ht"] = f"w3 done {p}"
    v = client.post("/api/v1/reports/lock", json={
        "session_id": up["session_id"], "cycle_id": "2026_11_w4", "wk": "w4", "by": "QA",
        "file_name": "p1.csv", "snap": snap}).json()
    exp = client.post("/api/v1/reports/export-excel", json={
        "version_id": v["id"], "ex_cols": "vis", "only_current_week": False, "append_override_note": False})
    assert exp.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(exp.content))
    assert wb.sheetnames == ["Mẫu_báo_cáo.xlsx"]
    ws = wb.active
    assert ws.max_row == 2 + len(rows) and ws.max_column >= 49
    titles = [ws.cell(1, c).value for c in (38, 41, 44, 47)]  # AL1, AO1, AR1, AU1
    assert all(str(t).startswith("Tuần ") and "/11" in t for t in titles) and len(set(titles)) == 4
    body = [(ws.cell(r, 1).value, ws.cell(r, 2).value) for r in range(3, ws.max_row + 1)]
    mangs = [a for a, _ in body if a]
    assert len(mangs) == len(set(mangs))  # col A once per group => split group regrouped contiguously
    assert any(str(a).startswith("I.A.10") and "mới" in str(a) for a in mangs)
    assert [b for _, b in body].count("x.x.x") == 3 and [b for _, b in body].count("II.D.2.1") == 2
    assert body[0][0] and all(a is None or b for a, b in body)
    # each group's rows are contiguous: col A change only at group starts, so first-row count == group count
    assert len(mangs) == len({r["mang"] for r in rows})
    assert [ws.cell(r, 2).value for r in range(3, 5)] == ["I.A.1.1", "I.A.1.2"]  # split I.A.1 regrouped
    for col in (38, 41, 44, 47):  # all four week blocks carry data
        assert any(ws.cell(r, col).value for r in range(3, ws.max_row + 1)), col
