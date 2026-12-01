"""Các câu hỏi ngày 01/12 (evals/dec01.py), chấm tầng code không gọi AI; cộng kỳ báo cáo đọc từ file và cột Trạng thái 1 của dự án đã Go-Live."""
from evals import dec01 as D
from evals import qa_truth as T
from server.app.modules.ingestion.cycles import cycle_for_records
from server.app.modules.mapping.tabular_reader import read_tabular


def test_every_dec01_question_passes_on_the_code_layer():
    passed, total, bad = D.run('offline')
    assert total == 11 and not bad, bad


def test_file_keeps_its_own_month_and_go_live_rows_are_not_late():
    tab = read_tabular(D.FILE.read_bytes(), D.FILE.name)
    assert cycle_for_records(tab.headers, tab.records) == '2026_11_w4'   # file tháng 11 mở vào tháng 12 vẫn là tuần 4 tháng 11
    rows = {r.ma: r for r in T.load_report_rows(D.FILE, D.CYCLE)}
    arows = {a['code']: a for a in T.agent_rows(list(rows.values()), D.TODAY, 'w4')}
    for c in D.LIVE4:
        assert rows[c].tt1 == 'Đang thực hiện Đúng tiến độ' and arows[c]['progress'] == 'Đúng tiến độ', c
