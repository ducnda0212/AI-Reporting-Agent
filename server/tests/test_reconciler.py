from datetime import date

from server.app.modules.mapping.reconciler import reconcile_issues

WEEKS = [{"week": 1, "start": date(2026, 10, 31), "end": date(2026, 11, 6)}]
CATALOG = {"I.C.1.2": {"mang_viec": "AI Mobility"}, "I.A.4.1": {"mang_viec": "Food"}, "I.A.4.2": {"mang_viec": "Food"}}


def _rec(key, summary, typ="Task", parent="", team="", status="To Do", **extra):
    return {"Issue key": key, "Summary": summary, "Issue Type": typ, "Parent key": parent, "Status": status,
            "Custom field (Team Name)": team, **extra}


def test_epic_never_becomes_row_and_supplies_task_mang():
    records = [
        _rec("PKD-1", "I.A.3.PAI – Cá nhân hóa trải nghiệm", "Epic", **{"Custom field (ID Epic)": "I.A.3"}),
        _rec("PKD-2", "I.A.3.1 Điều phối thích ứng", parent="PKD-1"),
    ]
    rows, orphans = reconcile_issues(records, {}, WEEKS)
    assert orphans == []
    assert [r.key for r in rows] == ["PKD-2"]
    assert (rows[0].ma, rows[0].g, rows[0].mang) == ("I.A.3.1", "I.A.3", "I.A.3.PAI – Cá nhân hóa trải nghiệm")


def test_subtasks_and_orphan_subtasks_excluded_completely():
    records = [
        _rec("PKD-2", "I.A.3.1 Điều phối"),
        _rec("PKD-2-1", "Việc con", "Subtask", parent="PKD-2"),
        _rec("PKD-99", "Subtask mồ côi", "Sub-task", parent="GONE"),
    ]
    rows, _ = reconcile_issues(records, {}, WEEKS)
    assert [r.key for r in rows] == ["PKD-2"]
    assert rows[0].subtasks == [] and rows[0].nChild == 0


def test_orphan_task_with_parent_summary_fallback_no_moi():
    records = [_rec("PKD-4", "I.A.4.1 Ghép đơn", parent="PKD-3", **{"Parent summary": "I.A.4.Tối ưu Food & Express"})]
    rows, _ = reconcile_issues(records, {}, WEEKS)
    assert (rows[0].mang, rows[0].g) == ("I.A.4.Tối ưu Food & Express", "I.A.4")


def test_task_under_task_is_row_only_with_independent_code():
    records = [
        _rec("E", "I.A.4.Food", "Epic"),
        _rec("T1", "I.A.4.1 Cha", parent="E"),
        _rec("T2", "I.A.4.1.1 Bước con", parent="T1"),     # sub-step of ancestor code -> dropped
        _rec("T3", "Việc con không mã", parent="T1"),      # no code -> dropped
        _rec("T4", "I.A.4.2 Dự án độc lập", parent="T1"),  # independent code -> row, epic via chain
        _rec("T5", "Không mã gốc"),                         # no parent -> row
    ]
    rows, _ = reconcile_issues(records, {}, WEEKS)
    assert [r.key for r in rows] == ["T1", "T4", "T5"]
    assert rows[1].mang == "I.A.4.Food"


def test_missing_parent_without_summary_still_marked_new_and_cycles_terminate():
    records = [
        _rec("L1", "I.A.10.1 Mất cha", parent="GONE"),
        _rec("P", "I.A.7.1 Vòng P", parent="Q"),
        _rec("Q", "I.A.7.2 Vòng Q", parent="P"),
    ]
    rows, _ = reconcile_issues(records, CATALOG, WEEKS)
    assert rows[0].mang == "I.A.10 - mới"
    assert {r.key for r in rows} == {"L1", "P", "Q"}


def test_build_groups_uses_imported_row_order_no_empty_catalog_groups():
    from server.app.modules.ingestion.service import build_groups
    from server.app.schemas.ingest import GroupInfo
    from server.app.schemas.row import ReportRow
    b, a = ReportRow(i=0, g="I.A.4", mang="I.A.4.Food"), ReportRow(i=1, g="I.A.3", mang="I.A.3.PAI")
    dup = ReportRow(i=2, g="I.A.4", mang="I.A.4.Food")
    assert build_groups(CATALOG, [b, a, dup]) == [GroupInfo(k="I.A.4", name="I.A.4.Food"), GroupInfo(k="I.A.3", name="I.A.3.PAI")]
