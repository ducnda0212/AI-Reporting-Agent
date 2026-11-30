"""Khối insight cho panel bên phải: dựng từ kết quả công cụ, V-LLM chỉ chọn dạng khi người dùng nói rõ."""
import json

from server.app.ai.agent import chat, qa, visual
from tests.test_chat_mode import RAW, agent  # noqa: F401 - fixture dùng lại


def _by(blocks, loai):
    return next((b for b in blocks if b['loai'] == loai), None)


def test_group_count_by_status_becomes_pie_and_by_other_column_becomes_ranking():
    pie = visual.hinh([('truy_van_bang', {'nhom_theo': 'tien_do'}, {'so_luong': 3, 'tong': 3, 'nhom_theo': 'Tiến độ', 'dem': {'Đúng tiến độ': 2, 'Chậm tiến độ': 1}})])
    assert pie[0]['loai'] == 'phan_bo' and pie[0]['mac_dinh'] == 'tron' and pie[0]['views'] == ['tron', 'cot', 'bang']
    assert [(x['nhan'], x['so'], x['tone']) for x in pie[0]['muc']] == [('Đúng tiến độ', 2, 'ok'), ('Chậm tiến độ', 1, 'bad')]
    rank = visual.hinh([('truy_van_bang', {'nhom_theo': 'nhom'}, {'so_luong': 3, 'tong': 3, 'nhom_theo': 'Nhóm', 'dem': {'Platform': 2, 'Voice': 1}})])
    assert rank[0]['loai'] == 'xep_hang' and rank[0]['mac_dinh'] == 'cot'


def test_user_named_view_is_the_default_and_unsupported_view_is_ignored():
    res = {'so_luong': 3, 'tong': 3, 'nhom_theo': 'Tiến độ', 'dem': {'Đúng tiến độ': 2, 'Chậm tiến độ': 1}}
    assert visual.hinh([('truy_van_bang', {'nhom_theo': 'tien_do', 'hien_thi': 'cot'}, res)])[0]['mac_dinh'] == 'cot'
    assert visual.hinh([('truy_van_bang', {'nhom_theo': 'tien_do', 'hien_thi': 'bang'}, res)])[0]['mac_dinh'] == 'bang'
    assert visual.hinh([('truy_van_bang', {'nhom_theo': 'tien_do', 'hien_thi': 'ma_tran'}, res)])[0]['mac_dinh'] == 'tron'   # dạng này không vẽ được cho dữ liệu này
    assert visual.hinh([('truy_van_bang', {'nhom_theo': 'tien_do', 'hien_thi': 'linh_tinh'}, res)])[0]['mac_dinh'] == 'tron'


def test_short_answers_and_empty_results_open_no_panel():
    assert visual.hinh([('truy_van_bang', {}, {'so_luong': 0, 'tong': 3, 'du_an': []})]) == []
    two = {'so_luong': 2, 'tong': 3, 'du_an': [{'ma': 'A', 'ten': 'a', 'tien_do': 'x'}, {'ma': 'B', 'ten': 'b', 'tien_do': 'y'}]}
    assert visual.hinh([('truy_van_bang', {}, two)]) == []
    assert visual.hinh([('truy_van_bang', {'hien_thi': 'the'}, two)])[0]['loai'] == 'danh_sach'   # người dùng đòi xem dạng thẻ thì mở
    assert visual.hinh([('doc_du_an', {}, {'code': 'A'})]) == []


def test_long_list_defaults_to_table_and_has_card_view_and_labels():
    du_an = [{'ma': f'P{i}', 'ten': f'Dự án {i}', 'tien_do': 'Đúng tiến độ', 'han': '10/12/2026'} for i in range(15)]
    b = visual.hinh([('truy_van_bang', {}, {'so_luong': 15, 'tong': 15, 'du_an': du_an})])[0]
    assert b['loai'] == 'danh_sach' and b['mac_dinh'] == 'bang' and b['views'] == ['the', 'bang']
    assert [c['nhan'] for c in b['cot']] == ['Tiến độ', 'Hạn'] and b['hang'][0]['o'] == {'tien_do': 'Đúng tiến độ', 'han': '10/12/2026'}


OVERVIEW = {'hom_nay': '25/11/2026', 'tong_du_an': 3,
            'theo_tien_do': {'đúng tiến độ': {'so': 2, 'ma': ['A', 'B']}, 'chậm tiến độ': {'so': 1, 'ma': ['C']}, 'đã xong / huỷ': {'so': 0, 'ma': []}},
            'qua_han': [{'ma': 'C', 'ten': 'c', 'han': '20/11/2026', 'con_ngay': -5}],
            'den_han_trong_14_ngay': [{'ma': 'A', 'ten': 'a', 'han': '30/11/2026', 'con_ngay': 5}], 'ngay_han_don': [],
            'nguoi_phu_trach_nhieu_du_an': [{'nguoi': '[Người 1]', 'so_du_an': 3, 'so_du_an_cham_hoac_nguy_co': 2, 'ma': ['A', 'B', 'C']},
                                            {'nguoi': '[Người 2]', 'so_du_an': 2, 'so_du_an_cham_hoac_nguy_co': 0, 'ma': ['D', 'E']}]}


def test_overview_draws_progress_deadlines_and_workload_and_the_question_picks_the_focus():
    allb = visual.hinh([('phan_tich_pmo', {}, OVERVIEW)], 'tình hình chung tuần này')
    assert [b['loai'] for b in allb] == ['phan_bo', 'han', 'ma_tran']
    assert [x['nhan'] for x in allb[0]['muc']] == ['Đúng tiến độ', 'Chậm tiến độ']   # nhóm rỗng không vẽ
    assert [x['con_ngay'] for x in allb[1]['muc']] == [-5, 5]
    assert allb[2]['o'] == [[2, 1], [0, 2]] and allb[2]['cot'] == ['Chậm / nguy cơ', 'Còn lại']
    assert [b['loai'] for b in visual.hinh([('phan_tich_pmo', {}, OVERVIEW)], 'dự án nào sắp đến hạn')] == ['han']
    assert [b['loai'] for b in visual.hinh([('phan_tich_pmo', {}, OVERVIEW)], 'ai đang quá tải')] == ['ma_tran']
    assert [b['loai'] for b in visual.hinh([('phan_tich_pmo', {'hien_thi': 'han'}, OVERVIEW)], 'tình hình chung')] == ['han']


def test_names_are_unmasked_in_the_panel():
    un = lambda s: s.replace('[Người 1]', 'Bùi Thanh Hằng')  # noqa: E731
    b = visual.hinh([('phan_tich_pmo', {}, OVERVIEW)], 'ai đang quá tải', un)[0]
    assert b['hang'][0] == 'Bùi Thanh Hằng'


def test_review_criteria_and_weeks_blocks():
    rv = {'so_du_an_xet': 3, 'so_co_van_de': 2, 'so_nghiem_trong': 1, 'so_nho': 1,
          'co_van_de': [{'ma': 'A', 'ten': 'a', 'muc_do': 'nghiêm trọng', 'nguyen_nhan': 'chờ GPU', 'tom_tat': 'trễ', 'tien_do': 'Chậm tiến độ'},
                        {'ma': 'B', 'ten': 'b', 'muc_do': 'nhỏ', 'nguyen_nhan': 'thiếu người', 'tom_tat': 'x', 'tien_do': ''}],
          'nhom': [{'ten': 'Chờ hạ tầng', 'ma': ['A', 'B'], 'so_du_an': 2, 'so_nghiem_trong': 1}]}
    b = visual.hinh([('ra_soat_van_de', {}, rv)])[0]
    assert b['loai'] == 'van_de' and b['dem']['nghiem_trong'] == 1 and b['nhom'][0]['ten'] == 'Chờ hạ tầng' and b['muc'][0]['muc_do'] == 'nghiêm trọng'
    cr = {'du_an': [{'ma': 'A', 'loai_van_de': 'C3 Hạ tầng', 'priority': 'P1', 'canh_bao': 'red', 'hanh_dong_chuan': 'Báo lãnh đạo', 'do_chac_chan': 'high', 'impact': 4, 'urgency': 3}]}
    u = visual.hinh([('xu_ly_theo_tieu_chi', {}, cr)])[0]
    assert u['muc'][0]['priority'] == 'P1' and (u['muc'][0]['impact'], u['muc'][0]['urgency']) == (4, 3) and u['views'] == ['the']
    assert len(u['luoi']) == 4 and all(len(r) == 4 for r in u['luoi']) and u['luoi'][0][3] == 'P1' and u['luoi'][3][0] == 'P4'   # hàng trên = tác động 4, cột phải = cấp bách 4
    wk = {'tuan_a': 3, 'tuan_b': 4, 'xu_huong_cac_tuan': [{'tuan': 3, 'so_du_an_co_bao_cao': 3, 'so_du_an_co_ghi_van_de': 1}, {'tuan': 4, 'so_du_an_co_bao_cao': 3, 'so_du_an_co_ghi_van_de': 2}],
          'moi_phat_sinh_van_de': ['A'], 'het_ghi_van_de': [], 'van_con_ghi_van_de': ['B'], 'tuan_b_chua_bao_cao_du_an_da_co_o_tuan_a': []}
    x = visual.hinh([('so_sanh_tuan', {}, wk)])[0]
    assert x['loai'] == 'xu_huong' and x['tuan'][1] == {'tuan': 4, 'co_bao_cao': 3, 'co_van_de': 2} and x['thay_doi']['moi'] == ['A']
    wk['chi_tiet'] = [{'ma': 'A', 'tuan_3': {'da_lam': 'xong A'}, 'tuan_4': {'da_lam': 'xong B', 'van_de': 'chờ GPU'}}]
    both = visual.hinh([('so_sanh_tuan', {}, wk)])
    j = _by(both, 'dien_bien')
    assert [b['loai'] for b in both] == ['xu_huong', 'dien_bien'] and j['ma'] == 'A' and [t['tuan'] for t in j['tuan']] == [3, 4] and j['tuan'][1]['van_de'] == 'chờ GPU'


def test_same_block_called_twice_keeps_the_last_and_total_is_capped():
    first = {'so_luong': 3, 'tong': 3, 'nhom_theo': 'Tiến độ', 'dem': {'a': 1, 'b': 2}}
    second = {'so_luong': 3, 'tong': 3, 'nhom_theo': 'Tiến độ', 'dem': {'a': 2, 'b': 1}}
    out = visual.hinh([('truy_van_bang', {'nhom_theo': 'tien_do'}, first), ('truy_van_bang', {'nhom_theo': 'tien_do'}, second)])
    assert len(out) == 1 and out[0]['muc'][0]['so'] == 2


def test_broken_tool_result_never_breaks_the_answer():
    assert visual.hinh([('truy_van_bang', {}, None), ('phan_tich_pmo', None, {'theo_tien_do': 5}), ('so_sanh_tuan', {}, {'xu_huong_cac_tuan': [{}]})]) == []


def test_chat_mode_returns_blocks_next_to_the_short_text_answer(agent):  # noqa: F811
    agent['script'] = [('tool', 'truy_van_bang', {'nhom_theo': 'tien_do', 'hien_thi': 'cot'}),
                       ('text', 'Có 2 dự án đúng tiến độ và 1 dự án chậm tiến độ.')]
    out = qa.ask('cho tôi xem tiến độ dạng cột', RAW)
    hv = out['facts']['hinh']
    assert hv[0]['loai'] == 'phan_bo' and hv[0]['mac_dinh'] == 'cot' and sum(x['so'] for x in hv[0]['muc']) == 3
    assert out['answer'].startswith('Có 2 dự án') and 'hinh' not in json.dumps(out['answer'])
    assert 'hien_thi' in next(t for t in chat.TOOLS if t['name'] == 'truy_van_bang')['parameters']['properties']
    assert 'hien_thi' not in next(t for t in chat.TOOLS if t['name'] == 'doc_du_an')['parameters']['properties']


def test_answer_without_data_tools_has_no_blocks(agent):  # noqa: F811
    agent['script'] = [('text', 'Chào bạn.')]
    out = qa.ask('chào', RAW)
    assert 'hinh' not in out['facts']


def test_week_block_carries_new_projects_per_week():
    wk = {'tuan_a': 3, 'tuan_b': 4, 'xu_huong_cac_tuan': [{'tuan': 3, 'so_du_an_co_bao_cao': 3, 'so_du_an_co_ghi_van_de': 1, 'so_du_an_moi_xuat_hien': 2},
                                                          {'tuan': 4, 'so_du_an_co_bao_cao': 4, 'so_du_an_co_ghi_van_de': 2, 'so_du_an_moi_xuat_hien': 1}],
          'moi_phat_sinh_van_de': [], 'het_ghi_van_de': [], 'van_con_ghi_van_de': [], 'tuan_b_chua_bao_cao_du_an_da_co_o_tuan_a': ['D'], 'du_an_moi_xuat_hien': ['C']}
    x = visual.hinh([('so_sanh_tuan', {}, wk)])[0]
    assert x['tuan'][1] == {'tuan': 4, 'co_bao_cao': 4, 'co_van_de': 2, 'moi': 1}
    assert x['thay_doi']['xuat_hien'] == ['C'] and x['thay_doi']['chua_bao_cao'] == ['D']
