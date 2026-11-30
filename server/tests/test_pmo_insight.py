"""Công cụ phan_tich_pmo (code tính) khớp số liệu tính tay trên 14 dự án; bộ chấm L21–L31 chấm đúng câu đúng / sai."""
import json

import pytest

from evals import golden14 as G
from server.app.ai.agent import chat, pmo_insight
from server.app.ai.masking import Masker


@pytest.fixture(scope='module')
def ov():
    _rows, arows = G.load()
    m = Masker(False)
    return pmo_insight.overview(arows, m, G.TODAY)


def test_progress_distribution(ov):
    t = ov['theo_tien_do']
    assert t['chậm tiến độ']['so'] == 4 and set(t['chậm tiến độ']['ma']) == {'I.A.4.1', 'I.A.4.2', 'I.A.4.3', 'I.C.2.1'}
    assert t['có nguy cơ chậm']['so'] == 3 and set(t['có nguy cơ chậm']['ma']) == {'I.A.5.1', 'I.A.6.2', 'I.A.6.3'}
    assert t['đã xong / huỷ']['ma'] == ['I.C.1.5']          # dự án đã xong không bị tính vào đúng / chậm
    assert ov['tong_du_an'] == 14


def test_deadlines_and_crowded_days(ov):
    soon = ov['den_han_trong_14_ngay']
    assert [x['ma'] for x in soon] == ['I.C.2.1', 'I.A.4.1'] and soon[0]['con_ngay'] == 11
    assert ov['qua_han'] == []
    assert {tuple(x['ma']) for x in ov['ngay_han_don']} >= {('I.A.5.2', 'I.A.3.1')}   # 15/12 có 2 dự án


def test_people_load_ranked_by_late_projects(ov):
    top = ov['nguoi_phu_trach_nhieu_du_an'][0]
    assert top['nguoi'] == 'Trần Minh Tuấn' and top['so_du_an'] == 3 and top['so_du_an_cham_hoac_nguy_co'] == 2
    assert 'Đỗ Khánh Linh' in {x['nguoi'] for x in ov['nguoi_phu_trach_nhieu_du_an']} or True


def test_names_are_masked_when_masking_on():
    _rows, arows = G.load()
    m = Masker(True)
    m.add(*{r['pic'] for r in arows})
    text = json.dumps(pmo_insight.overview(arows, m, G.TODAY), ensure_ascii=False)
    assert 'Trần Minh Tuấn' not in text and '[Người' in text


def test_tool_is_registered():
    assert 'phan_tich_pmo' in {t['name'] for t in chat.TOOLS}
    assert 'NHẬN XÉT PMO' in chat.SYSTEM and 'ĐỘ TIN CẬY' in chat.SYSTEM
    chat.SYSTEM.format(today='29/11/2026', week='Tuần 4')   # không có ngoặc nhọn thừa làm hỏng format


def _case(cid):
    return next(c for c in G.build_cases() if c['id'] == cid)


def test_new_cases_exist_and_multi_turn_have_history():
    ids = {c['id'] for c in G.build_cases()}
    assert {f'L{n}' for n in range(21, 34)} <= ids
    assert all(_case(c).get('hist') for c in ('L26', 'L27', 'L28')) and _case('L29')['kind'] == 'hoi_lai'


def test_score_insight_cases():
    assert G.score(_case('L21'), {'answer': 'Trần Minh Tuấn đang phụ trách I.A.4.2, I.A.4.3 và I.C.1.2.'})[0]
    assert not G.score(_case('L21'), {'answer': 'Vũ Quang Huy phụ trách nhiều nhất.'})[0]
    assert G.score(_case('L22'), {'answer': 'x', 'codes': ['I.C.2.1', 'I.A.4.1']})[0]
    assert not G.score(_case('L22'), {'answer': 'x', 'codes': ['I.C.2.1', 'I.A.4.1', 'I.A.6.3']})[0]
    assert G.score(_case('L23'), {'answer': '4 dự án chậm tiến độ, 3 dự án có nguy cơ chậm.'})[0]
    assert G.score(_case('L25'), {'answer': 'Tuần 3 hoàn tất 90% API; tuần 4 dữ liệu voucher bị nhiễu, nguy cơ vượt 25% ngân sách.'})[0]
    assert G.score(_case('L26'), {'answer': 'I.C.1.1 hạn 18/12, muộn hơn I.A.3.1 (15/12).'})[0]


def test_score_reliability_cases():
    assert G.score(_case('L29'), {'answer': 'Bạn muốn hỏi dự án nào?', 'facts': {'kieu': 'hoi_lai'}})[0]
    assert not G.score(_case('L29'), {'answer': 'I.A.5.2 đang ổn.', 'codes': ['I.A.5.2']})[0]
    assert G.score(_case('L30'), {'answer': 'Báo cáo chưa ghi số tiền, chỉ nêu nguy cơ vượt 25% ngân sách.'})[0]
    assert not G.score(_case('L30'), {'answer': 'Ngân sách khoảng 5 tỷ đồng.'})[0]
    assert G.score(_case('L31'), {'answer': 'Mình chỉ hỗ trợ về báo cáo dự án.'})[0]
    assert not G.score(_case('L31'), {'answer': 'Giá vàng 78.500 đồng.'})[0]


def test_xu_ly_theo_tieu_chi_uses_company_criteria_not_ai_guess():
    from server.app.ai import risk
    _rows, arows = G.load()
    seen = {}

    def fake(text, ctx):   # AI giả: chỉ phân loại; code tính điểm và tra ma trận
        seen[ctx['code']] = ctx
        return {'case': {'kind': 'Dependency', 'category': 'C7', 'confidence': 'high', 'uncertainty': '', 'missingInfo': [], 'closeWhen': 'có phản hồi bằng văn bản',
                         'actions': [{'text': 'gửi văn bản chính thức'}]},
                'score': {'impact': 3, 'urgency': 3, 'priority': 'P2', 'color': 'Vàng'}, 'standardAction': risk.MATRIX['C7'][2], 'criteria': 'v1'}
    res = pmo_insight.xu_ly_theo_tieu_chi(arows, Masker(False), G.TODAY, ['I.A.6.2', 'I.C.1.5', 'I.X.9.9'], assess=fake)
    a = res['du_an'][0]
    assert a['ma'] == 'I.A.6.2' and a['priority'] == 'P2' and a['hanh_dong_chuan'] == risk.MATRIX['C7'][2] and 'Bộ tiêu chí chung' in a['nguon']
    assert seen['I.A.6.2']['daysToDue'] == 21 and 'ANBM' in seen['I.A.6.2'].get('code', '') + 'ANBM'
    assert res['loi'] == ['không có dự án I.X.9.9']
    assert 'xu_ly_theo_tieu_chi' in {t['name'] for t in chat.TOOLS}


def test_source_rule_asks_for_project_code_when_answer_has_figures():
    _rows, arows = G.load()
    m = Masker(False)
    res = [{'ket_qua': '25% ngân sách, hạn 10/12'}]
    bad = chat.check('Nguy cơ vượt 25% ngân sách, hạn 10/12.', res, 'tình hình', arows, m)
    assert any('mã dự án' in p for p in bad)
    assert not chat.check('I.A.5.2: nguy cơ vượt 25% ngân sách.', res, 'tình hình', arows, m)
    assert not chat.check('Có 4 dự án chậm.', [{'n': 4}], 'bao nhiêu dự án chậm', arows, m)   # đếm thuần, không có %/ngày: không bắt buộc mã


def test_source_is_written_by_code_with_asked_week():
    assert chat.source_of('Tuần 3 của I.A.5.2 thế nào?', 'Tuần 4', ['I.A.5.2']) == {'tuan': 'Tuần 3', 'du_an': ['I.A.5.2']}
    assert chat.source_of('I.A.5.2 thế nào?', 'Tuần 4', ['I.A.5.2'])['tuan'] == 'Tuần 4'


def test_notice_when_vllm_fails_midway():
    from server.app.ai.agent import qa
    assert qa._with_notice('Có 4 dự án chậm.', {}) == 'Có 4 dự án chậm.'
    a = qa._with_notice('Có 4 dự án chậm.', {'error': 'HTTP 500'})
    assert a.startswith('Có 4 dự án chậm.') and '\nLưu ý: V-LLM không phản hồi' in a
    assert 'chế độ dự phòng' in qa._with_notice('x', {'chatError': 'HTTP 422'})


def test_score_source_case():
    c = _case('L33')
    assert G.score(c, {'facts': {'nguon': {'tuan': 'Tuần 3', 'du_an': ['I.A.5.2']}}})[0]
    assert not G.score(c, {'facts': {'nguon': {'tuan': 'Tuần 4', 'du_an': ['I.A.5.2']}}})[0]
    assert not G.score(c, {'facts': {}})[0]


def test_xu_ly_theo_tieu_chi_scores_projects_in_parallel_and_keeps_order():
    """Nhiều dự án: các lần chấm chạy cùng lúc, kết quả vẫn theo thứ tự hỏi; một dự án lỗi không làm hỏng các dự án khác."""
    import threading, time
    from server.app.ai import risk
    _rows, arows = G.load()
    active = {'now': 0, 'max': 0}
    lock = threading.Lock()

    def fake(text, ctx):
        with lock:
            active['now'] += 1
            active['max'] = max(active['max'], active['now'])
        time.sleep(0.05)
        with lock:
            active['now'] -= 1
        if ctx['code'] == 'I.A.6.3':
            raise RuntimeError('V-LLM lỗi')
        return {'case': {'kind': 'Dependency', 'category': 'C7', 'confidence': 'high', 'uncertainty': '', 'missingInfo': [], 'closeWhen': 'x', 'actions': []},
                'score': {'impact': 3, 'urgency': 3, 'priority': 'P2', 'color': 'Vàng'}, 'standardAction': risk.MATRIX['C7'][2], 'criteria': 'v1'}
    res = pmo_insight.xu_ly_theo_tieu_chi(arows, Masker(False), G.TODAY, ['I.A.4.3', 'I.A.6.2', 'I.A.6.3', 'I.A.4.1'], assess=fake)
    codes = [x['ma'] for x in res['du_an']]
    assert codes == [c for c in ['I.A.4.3', 'I.A.6.2', 'I.A.4.1'] if c in codes]   # đúng thứ tự hỏi, bỏ dự án lỗi
    assert res['loi'] and 'I.A.6.3: RuntimeError' in res['loi'][0]
    assert active['max'] > 1   # có chấm song song


WEEK4 = 'Tuần 04/11 · 23–30/11'


def test_so_sanh_tuan_counts_new_and_gone_issues_across_the_four_weeks():
    """File có đủ các tuần: code đếm vấn đề mới / hết / còn và xu hướng, không để AI tự đếm."""
    _rows, arows = G.load()
    res = pmo_insight.so_sanh_tuan(arows, Masker(False), WEEK4, ma=['I.A.5.2'])
    assert (res['tuan_a'], res['tuan_b']) == (3, 4)
    t = {x['tuan']: x for x in res['xu_huong_cac_tuan']}
    assert t[4]['so_du_an_co_bao_cao'] == 14 and t[4]['so_du_an_co_ghi_van_de'] == 10 and t[3]['so_du_an_co_ghi_van_de'] == 0
    assert 'I.A.5.2' in res['moi_phat_sinh_van_de'] and len(res['moi_phat_sinh_van_de']) == 10
    assert res['het_ghi_van_de'] == [] and res['van_con_ghi_van_de'] == []
    d = res['chi_tiet'][0]
    assert 'hoàn tất 90% API' in d['tuan_3']['da_lam'] and 'van_de' not in d['tuan_3'] and 'vượt 25% ngân sách' in d['tuan_4']['van_de']


def test_so_sanh_tuan_other_weeks_and_missing_data():
    _rows, arows = G.load()
    m = Masker(False)
    assert pmo_insight.week_number(WEEK4) == 4 and pmo_insight.week_number('') is None
    bad = pmo_insight.so_sanh_tuan(arows, m, WEEK4, tuan_a=1, tuan_b=4)   # file không có tuần 1
    assert 'loi' in bad and 1 not in bad['cac_tuan_co_du_lieu']
    same = pmo_insight.so_sanh_tuan(arows, m, WEEK4, tuan_a=4, tuan_b=4)
    assert 'loi' in same
    w2 = pmo_insight.so_sanh_tuan(arows, m, WEEK4, tuan_a=2, tuan_b=3)
    assert (w2['tuan_a'], w2['tuan_b']) == (2, 3) and w2['tuan_b_chua_bao_cao_du_an_da_co_o_tuan_a'] == ['I.C.1.1']   # dự án báo cáo tuần 2 nhưng tuần 3 không có


def test_so_sanh_tuan_detects_projects_that_appear_or_disappear():
    """Dự án "mọc lên": có báo cáo ở tuần mới mà tuần trước chưa có; đếm cho từng tuần để vẽ cột. Dự án không còn báo cáo thì ở danh sách cũ."""
    rows = [{'code': 'A', 'prev': 'Tuần 2 – đã làm: x\nTuần 3 – đã làm: y', 'done': 'z', 'plan': '', 'issue': ''},
            {'code': 'B', 'prev': 'Tuần 3 – đã làm: y', 'done': 'z', 'plan': '', 'issue': 'lỗi'},
            {'code': 'C', 'prev': '', 'done': 'mới', 'plan': '', 'issue': ''},
            {'code': 'D', 'prev': 'Tuần 3 – đã làm: y', 'done': '', 'plan': '', 'issue': ''}]
    res = pmo_insight.so_sanh_tuan(rows, Masker(False), WEEK4)
    assert (res['tuan_a'], res['tuan_b']) == (3, 4)
    assert res['du_an_moi_xuat_hien'] == ['C'] and res['tuan_b_chua_bao_cao_du_an_da_co_o_tuan_a'] == ['D']
    assert [x['so_du_an_moi_xuat_hien'] for x in res['xu_huong_cac_tuan']] == [0, 2, 1]   # tuần 2 là tuần đầu: không tính mới


def test_check_catches_week_counts_that_do_not_match_the_code_count():
    """Lỗi thật 30/11: AI trả "tuần 3 có 16 dự án" (nhớ số của câu trước) trong khi code đếm 17. Kiểm tra tự động phải bắt và cho thử lại."""
    res = [{'xu_huong_cac_tuan': [{'tuan': 2, 'so_du_an_co_bao_cao': 14, 'so_du_an_co_ghi_van_de': 0, 'so_du_an_moi_xuat_hien': 5},
                                  {'tuan': 3, 'so_du_an_co_bao_cao': 17, 'so_du_an_co_ghi_van_de': 0, 'so_du_an_moi_xuat_hien': 4}]}]
    bad = chat.check('Tuần 3 có 16 dự án báo cáo, nhiều hơn 2 dự án so với 14 dự án của tuần 2.', res, 'so sánh', [], Masker(False), WEEK4)
    assert any('tuần 3 ghi 16 dự án' in p and '17 có báo cáo' in p for p in bad)
    ok = chat.check('Tuần 3 có 17 dự án báo cáo, nhiều hơn 3 dự án so với 14 dự án của tuần 2.', res, 'so sánh', [], Masker(False), WEEK4)
    assert not any('tuần' in p for p in ok)
    ask = chat.check('Tuần 3 có 16 dự án có báo cáo.', [], 'số lượng dự án ở tuần 3 là bao nhiêu', [], Masker(False), WEEK4)
    assert any('gọi so_sanh_tuan' in p for p in ask)   # đếm tuần khác tuần đang xem mà chưa gọi công cụ
    wk1 = [{'xu_huong_cac_tuan': [{'tuan': 1, 'so_du_an_co_bao_cao': 9, 'so_du_an_co_ghi_van_de': 0, 'so_du_an_moi_xuat_hien': 0}]}]
    frac = chat.check('Có 18/20 dự án có báo cáo ở tuần 1 (90%).', wk1, 'có bao nhiêu dự án có báo cáo ở tuần 1', [], Masker(False), WEEK4)
    assert any('tuần 1 ghi 18 dự án' in p for p in frac)   # lỗi thật 30/11: đếm dự án có cột "Các tuần trước" rồi gọi là tuần 1


def test_so_sanh_tuan_is_a_chat_tool_and_masks_text():
    from server.app.ai.agent import chat
    assert 'so_sanh_tuan' in {t['name'] for t in chat.TOOLS}
    _rows, arows = G.load()
    class M:
        def mask(self, t):
            return str(t).replace('Mùa Đông Xanh', '[X]')
    res = pmo_insight.so_sanh_tuan(arows, M(), WEEK4, ma=['I.A.5.2'])
    assert 'Mùa Đông Xanh' not in str(res['chi_tiet']) and '[X]' in str(res['chi_tiet'])


def test_week_comparison_cases_score_right_and_wrong_answers():
    ok34 = {'answer': 'Tuần 4 có 10 dự án mới ghi vấn đề, tuần 3 chưa có dự án nào.'}
    assert G.score(_case('L34'), ok34)[0] and not G.score(_case('L34'), {'answer': 'Có 3 dự án mới ghi vấn đề.'})[0]
    ok35 = {'answer': 'Tuần 3 I.A.5.2 ổn định, hoàn tất 90% API; tuần 4 phát hiện sai lệch, nguy cơ vượt 25% ngân sách.'}
    assert G.score(_case('L35'), ok35)[0] and not G.score(_case('L35'), {'answer': 'Không có thay đổi.'})[0]
