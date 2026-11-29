from datetime import date

from server.app.modules.mapping.reconciler import reconcile_issues

WEEKS = [{"week": 1, "start": date(2026, 10, 31), "end": date(2026, 11, 6)}]
CATALOG = {"I.C.1.2": {"mang_viec": "AI Mobility"}, "I.A.4.1": {"mang_viec": "Food"}, "I.A.4.2": {"mang_viec": "Food"}}


def _rec(key, summary, typ="Task", parent="", team="", status="To Do"):
    return {"Issue key": key, "Summary": summary, "Issue Type": typ, "Parent key": parent, "Status": status,
            "Custom field (Team Name)": team}


def test_reconciler_choice_a_children_and_codeless_ticket_is_a_row():
    records = [
        {"Issue key": "MAIN-1", "Summary": "I.C.1.2 Dự án gợi ý điểm đỗ", "Issue Type": "Epic", "Status": "In Progress"},
        {"Issue key": "SUB-1", "Parent key": "MAIN-1", "Summary": "Viết API Docker", "Issue Type": "Sub-task", "Status": "Done"},
        {"Issue key": "ORPHAN-1", "Summary": "Hỗ trợ họp PMO không mã DA", "Issue Type": "Task", "Status": "Open"},
    ]
    rows, orphans = reconcile_issues(records, CATALOG, WEEKS)
    assert [r.ma for r in rows] == ["I.C.1.2", "ORPHAN-1"]
    assert [s.key for s in rows[0].subtasks] == ["SUB-1"] and rows[0].subtasks[0].status == "Done"
    assert rows[0].tt == "Đang thực hiện"  # Choice A: child status never changes the main ticket
    assert rows[1].viec == "Hỗ trợ họp PMO không mã DA" and rows[1].mang == "Chưa phân mảng"
    assert orphans == []


def test_all_nine_row_cases_method_a():
    records = [
        _rec("E1", "I.A.4.1 Food", "Epic", team="Tổ Food"),                         # 1. standard Epic
        _rec("XE", "x.x.20 Cảnh báo SLA", "Epic"),                                  # 2. Epic x.x.*
        _rec("X1", "x.x.x Giữ chỗ 1", "Epic"),                                     # 2+4. Epic x.x.x, duplicated x3
        _rec("X2", "x.x.x Giữ chỗ 2", "Epic"),
        _rec("X3", "x.x.x Giữ chỗ 3", "Epic"),
        _rec("PMO-200", "Họp PMO", team="Tổ MLOps"),                               # 3. ticket without code
        _rec("D1", "II.D.2.1 Dự án A", "Epic"),                                     # 4. duplicate II.D.2.1 x2
        _rec("D2", "II.D.2.1 Dự án B", "Epic"),
        _rec("C1", "I.A.4.1.1 Bước con", parent="E1"),                              # 5. dependent children of E1
        _rec("C2", "x.x.x Giữ chỗ con", parent="E1"),
        _rec("C3", "Việc con không mã", parent="E1"),
        _rec("C4", "Subtask của C3", "Subtask", parent="C3"),                       #    grandchild -> nearest root E1
        _rec("T1", "I.A.4.2 Gợi ý món", parent="E1"),                               # 6. independent code under a parent
        _rec("E2", "I.A.5.2 Khuyến mại", "Epic"),
        _rec("T2", "IV.Z.99.99 Ngoài mẫu", parent="E2"),
        _rec("T2-S", "Con của T2", "Subtask", parent="T2"),
        _rec("L1", "I.A.10.1 Dự án con mất cha", parent="PMO-GONE"),               # 7. Task lost its parent
        _rec("L2", "Subtask mồ côi", "Subtask", team="Tổ Data"),                   # 8. Subtask lost its parent
        _rec("EP", "I.B.1.1 Epic có cha ngoài file", "Epic", parent="PMO-GONE"),    # 9. Epic: never "- mới"
        _rec("T10", "I.A.4.10 Không phải con của I.A.4.1", parent="E1"),            # dotted prefix, not startswith
    ]
    rows, orphans = reconcile_issues(records, {}, WEEKS)
    assert orphans == []
    by = {r.key: r for r in rows}
    assert list(by) == ["E1", "XE", "X1", "X2", "X3", "PMO-200", "D1", "D2", "T1", "E2", "T2", "L1", "L2", "EP", "T10"]
    assert [r.i for r in rows] == list(range(len(rows)))
    assert (by["E1"].ma, by["E1"].mang, by["E1"].g) == ("I.A.4.1", "I.A.4", "I.A.4")
    assert [s.key for s in by["E1"].subtasks] == ["C1", "C2", "C3", "C4"] and by["E1"].nChild == 4
    assert (by["XE"].ma, by["XE"].mang) == ("x.x.20", "x.x")
    assert [by[k].ma for k in ("X1", "X2", "X3")] == ["x.x.x"] * 3 and by["X1"].mang == "x.x"
    assert [by[k].ma for k in ("D1", "D2")] == ["II.D.2.1"] * 2
    assert (by["PMO-200"].ma, by["PMO-200"].viec, by["PMO-200"].mang) == ("PMO-200", "Họp PMO", "Tổ MLOps")
    assert by["T1"].ma == "I.A.4.2" and by["T1"].subtasks == []
    assert by["T2"].ma == "IV.Z.99.99" and [s.key for s in by["T2"].subtasks] == ["T2-S"]
    assert (by["L1"].ma, by["L1"].viec, by["L1"].mang, by["L1"].g) == (
        "I.A.10.1", "Dự án con mất cha", "I.A.10 - mới", "I.A.10 - mới")
    assert (by["L2"].ma, by["L2"].mang, by["L2"].g) == ("L2", "Tổ Data - mới", "Tổ Data - mới")
    assert (by["EP"].ma, by["EP"].mang) == ("I.B.1.1", "I.B.1")
    assert by["T10"].ma == "I.A.4.10"
    assert not any(r.isNew for r in rows)  # empty catalog: isNew comes from the baseline diff, not the catalog


def test_catalog_isnew_task_same_code_as_parent_and_parent_cycles():
    records = [
        _rec("A", "I.C.1.2 Epic", "Epic"),
        _rec("B", "I.C.1.2 Task trùng mã cha", parent="A"),  # same code as its parent: not a sub-step -> own row
        _rec("N", "IV.Z.99.99 Ngoài catalog", "Epic"),
        _rec("P", "Vòng lặp P", parent="Q"),
        _rec("Q", "Vòng lặp Q", parent="P"),
        _rec("S", "Tự trỏ chính nó", "Subtask", parent="S"),
    ]
    rows, orphans = reconcile_issues(records, CATALOG, WEEKS)
    by = {r.key: r for r in rows}
    assert orphans == []
    assert list(by) == ["A", "B", "N", "Q", "S"]  # no ticket lost, no infinite loop
    assert by["A"].isNew is False and by["A"].mang == "AI Mobility" and by["N"].isNew is True
    assert [s.key for s in by["Q"].subtasks] == ["P"]
    assert by["S"].mang == "Chưa phân mảng - mới"
