"""Nhận xét PMO: câu mẫu theo khung (kết luận, dự án cần chú ý, rủi ro, đề xuất) và panel Insight có thẻ số + biểu đồ."""
from server.app.ai.agent import qa, visual

FACTS = {'kieu': 'nhan_xet', 'tong': 20, 'theo_tien_do': {'Đúng tiến độ': 9, 'Chậm tiến độ': 8, 'Có nguy cơ chậm': 3},
         'theo_muc_do_rui_ro': {'Chưa đánh giá': 20}, 'ty_le_dung_tien_do': 45, 'so_cham': 8, 'so_nguy_co_cham': 3, 'so_rui_ro_cao': 0,
         'so_qua_han': 4, 'so_sap_han': 3, 'so_ngay_sap_han': 14, 'so_chua_danh_gia_rui_ro': 20,
         'du_an_chu_y': [{'code': 'I.C.1.3', 'name': 'Điều phối tái phân bổ đội xe rỗng', 'tien_do': 'Chậm tiến độ', 'han': '20/11/2026', 'ly_do': ['chậm tiến độ', 'quá hạn']},
                         {'code': 'I.C.1.4', 'name': 'Tối ưu thuật toán gán cuốc', 'tien_do': 'Chậm tiến độ', 'han': '', 'ly_do': ['chậm tiến độ']}],
         'con_lai_chu_y': 6, 'nhan_xet_chung': []}


def test_template_is_structured():
    t = qa.template(FACTS).split('\n')
    assert t[0].startswith('Tuần này có 20 dự án, 45% đúng tiến độ')
    assert 'Dự án cần chú ý (8):' in t and '- I.C.1.3 (Điều phối tái phân…): chậm tiến độ, quá hạn' in t and '- và 6 dự án khác' in t
    assert 'Rủi ro cần chú ý:' in t and any('4 dự án quá hạn' in x for x in t)
    assert t[-1].startswith('Đề xuất:')


def test_from_comment_builds_kpis_chart_and_list():
    b = visual.from_comment(FACTS)
    assert [x['loai'] for x in b] == ['the_so', 'phan_bo', 'danh_sach']   # rủi ro chỉ một mức thì không vẽ
    assert b[0]['the'][0]['gia_tri'] == '45%' and b[0]['the'][1]['gia_tri'] == 8
    assert sum(x['so'] for x in b[1]['muc']) == 20
    lst = b[2]
    assert lst['tieu_de'] == '8 dự án cần chú ý' and lst['hang'][0]['o']['ly_do'] == 'chậm tiến độ, quá hạn' and lst['hang'][1]['o']['han'] is None
    assert visual.from_comment({'kieu': 'summary'}) == []
