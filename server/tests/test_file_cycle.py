"""Kỳ báo cáo lấy theo dữ liệu trong file (ngày Updated mới nhất), không theo ngày máy: file tháng 11 mở vào tháng 12 vẫn là tuần 4 tháng 11."""
from server.app.modules.ingestion.cycles import cycle_for_records


def test_latest_updated_decides_the_cycle():
    rows = [{'Updated': '24/Nov/26 4:30 PM'}, {'Updated': '30/Nov/26 2:15 PM'}, {'Updated': ''}]
    assert cycle_for_records(['Summary', 'Updated'], rows) == '2026_11_w4'


def test_excel_dates_and_month_start():
    assert cycle_for_records(['Updated'], [{'Updated': '12/03/2026 09:00'}]) == '2026_12_w1'   # Excel: M/D/Y
    assert cycle_for_records(['Updated'], [{'Updated': '2026-10-31'}]) == '2026_11_w1'   # ngày 31 mở tuần 1 tháng sau


def test_no_updated_column_gives_none():
    assert cycle_for_records(['Summary', 'Created'], [{'Summary': 'x', 'Created': '01/Nov/26'}]) is None
