from datetime import date

from server.app.modules.mapping.normalizer import infer_column_day_first, parse_jira_date
from server.app.modules.mapping.rule_engine import map_jira_issue_to_row
from server.app.modules.mapping.wiki_parser import parse_risk_notes, progress_entries

WEEKS = [{"week": 1, "start": date(2026, 10, 31), "end": date(2026, 11, 6)}]


def _row(**cols):
    issue = {"Issue key": "PKD-2", "Summary": "I.A.3.1 Điều phối", "Issue Type": "Task", **cols}
    return map_jira_issue_to_row(issue, None, WEEKS, 0)


def test_pic_combines_assignee_po_tech_lead_unique_order():
    r = _row(**{"Assignee": "Lê Ngọc Anh", "Custom field (PO)": "Nguyễn Văn Hùng",
                "Custom field (Tech Lead )": "Lê Ngọc Anh, Trần Minh Tuấn"})
    assert r.pic == "Lê Ngọc Anh, Nguyễn Văn Hùng, Trần Minh Tuấn"
    assert r.tl == "Lê Ngọc Anh, Trần Minh Tuấn"  # trailing-space Jira header is read too


def test_phong_only_team_name_and_gdk_manual_blank():
    r = _row(**{"Team Name": "Tổ Điều phối", "Custom field (Department)": "Sếp A", "Custom field (Board of Management)": "Sếp A"})
    assert (r.phong, r.gdk) == ("Tổ Điều phối", "")
    assert _row(**{"Custom field (Department)": "Sếp A"}).phong == ""


def test_loai_and_market_raw_jira_values_and_formula_error_fallback():
    r = _row(**{"Custom field (Project Type)": "KHHĐ 2026", "Custom field (Location/Department)": "VN, LAO",
                "Custom field (Goals)": "#NAME?", "Description": "Mục tiêu thực"})
    assert (r.loai, r.market, r.muctieu) == ("", "VN, LAO", "Mục tiêu thực")
    blank = _row()
    assert (blank.loai, blank.market) == ("", "")


def test_wiki_parser_skips_invalid_dates_without_crash():
    bad = "||*Week*||*Mục tiêu*||*Việc*||\n|{{2026-02-30}}|*Mục tiêu:* a\n*Tiến độ:* b|* c|"
    assert progress_entries(bad, WEEKS) == []
    assert parse_risk_notes("||*STT*||*Date*||*Mô tả*||*Todo*||\n|1|2026-02-30|x|y|", WEEKS) == {}


def test_normalizer_column_level_date_order():
    assert infer_column_day_first(["15/06/2026", "01/05/2026"]) is True
    assert infer_column_day_first(["6/15/2026", "5/1/2026"]) is False
    assert infer_column_day_first(["5/1/2026"]) is False  # Jira export default M/D/Y
    assert parse_jira_date("01/05/2026", day_first=True) == date(2026, 5, 1)
    assert parse_jira_date("01/05/2026") == date(2026, 1, 5)
