"""Mốc và tiến độ tuần viết tự do (không theo mẫu Jira): chỉ trích khi có ngày, chỉ điền chỗ mẫu chuẩn còn trống."""
from datetime import date

from server.app.modules.mapping.wiki_parser import free_milestones, free_progress

WEEKS = [
    {"week": 1, "start": date(2026, 10, 31), "end": date(2026, 11, 6)},
    {"week": 2, "start": date(2026, 11, 7), "end": date(2026, 11, 14)},
    {"week": 3, "start": date(2026, 11, 15), "end": date(2026, 11, 22)},
    {"week": 4, "start": date(2026, 11, 23), "end": date(2026, 11, 30)},
]


def test_milestones_from_a_free_paragraph_with_dates_after_the_text():
    desc = ("1. BÀI TOÁN\nDự án gợi ý món.\n\nLịch trình và các mốc dự kiến: hoàn thành chốt yêu cầu nghiệp vụ vào ngày 30/11/2026, "
            "hoàn tất bản dựng thử nghiệm nội bộ ngày 10/12/2026 và mở chạy chính thức từ 22/12/2026.")
    assert free_milestones(desc, "", 2026).split("\n") == [
        "2026-11-30 Hoàn thành chốt yêu cầu nghiệp vụ", "2026-12-10 Hoàn tất bản dựng thử nghiệm nội bộ", "2026-12-22 Mở chạy chính thức"]


def test_milestones_from_bullets_with_the_year_taken_from_the_due_date():
    desc = "2. MỤC TIÊU\n- Chính xác >= 85%.\n\nThời gian triển khai:\n- 15/10: Xong mô hình v1\n- 02/12: Chốt nghiệm thu UAT\n- 18/12: Bàn giao"
    assert free_milestones(desc, "", 2026).split("\n") == ["2026-10-15 Xong mô hình v1", "2026-12-02 Chốt nghiệm thu UAT", "2026-12-18 Bàn giao"]


def test_milestones_from_a_comment_need_the_word_moc_and_two_dates():
    cm = ("29/Nov/26 1:07 AM;712020:abc;[Tech Lead - A] Đã tái hiện lỗi 500 request/giây.\n"
          "29/Nov/26 1:08 AM;712020:abc;[PO - B] Bổ sung các mốc quan trọng cho PMO theo dõi: 01/12 chốt bản vá, 05/12 test tải lại, 10/12 mở Go-Live.")
    assert free_milestones("1. A\nkhông có mốc", cm, 2026).split("\n") == ["2026-12-01 Chốt bản vá", "2026-12-05 Test tải lại", "2026-12-10 Mở Go-Live"]
    assert free_milestones("", "29/Nov/26 1:08 AM;1;[PO - B] Chốt mốc lúc 10/12 nhé", 2026) == ""      # chỉ một ngày: không đoán
    assert free_milestones("Không có ngày nào ở đây", "", 2026) == ""


def test_week_progress_from_a_comment_fills_only_missing_weeks():
    cm = ("29/Nov/26 1:10 AM;712020:abc;[PO - B] Cập nhật tiến độ tuần 4 (23-29/11) tại đây: đã chạy xong 92% bộ test, đạt 89%. "
          "Kế hoạch tuần sau: chốt UAT ngày 02/12.")
    got = free_progress("||*Week*||x||\n|{{2026-11-12}}|a|b|", cm, WEEKS, {2}, 2026, date(2026, 11, 29))
    assert got[4]["done"].startswith("Đã chạy xong 92%") and got[4]["plan"] == "- Chốt UAT ngày 02/12." and got[4]["date"] == "2026-11-29"
    assert free_progress("", cm, WEEKS, {4}, 2026) == {}                       # tuần 4 đã có trong bảng chuẩn: không ghi đè


def test_week_progress_from_a_prose_report_keeps_the_no_issue_sentence():
    pr = ("Tuần 4 (23/11 - 29/11): Đã tích hợp cảm biến trên 500 xe, khớp 98%. Kế hoạch tuần tới: mở rộng lên 1.500 xe. "
          "Hiện không có vấn đề hay rủi ro phát sinh.")
    got = free_progress(pr, "", WEEKS, set(), 2026)[4]
    assert "98%" in got["done"] and "không có vấn đề" in got["done"] and got["plan"] == "- Mở rộng lên 1.500 xe."
    assert free_progress("Tuần 9: không thuộc kỳ này.", "", WEEKS, set(), 2026) == {}
