"""Chế độ trò chuyện (AI_AGENT_MODE=chat): V-LLM đọc bảng và cả cuộc trò chuyện như một trợ lý, tự quyết cần tra gì.

Khác chế độ tools (18 công cụ có khuôn sẵn): ở đây V-LLM
  - THẤY bảng: mỗi dự án một dòng gọn (mã, tên, nhóm, trạng thái, tiến độ, rủi ro, hạn, bước, ưu tiên, người phụ trách đã che tên,
    trích đoạn vấn đề và kế hoạch tuần này);
  - THẤY cả cuộc trò chuyện dưới dạng các tin nhắn thật;
  - có 4 công cụ TỔNG QUÁT để tự ghép, giống ChatGPT tự viết pandas:
      truy_van_bang  lọc theo cột bất kỳ, chọn cột muốn xem, đếm, nhóm, sắp xếp;
      tim_noi_dung   tìm theo nghĩa trong nội dung chữ (RAG);
      ra_soat_van_de rà từng dự án (vấn đề, mức độ, nguyên nhân gốc, gom nhóm) cho các câu hỏi về nhiều dự án;
      doc_du_an      đọc đầy đủ một dự án.
  - việc làm thay đổi bảng (sửa, soạn nháp, duyệt, đổi cách xem, chốt, hoàn tác) vẫn qua công cụ cũ, có bước xem trước.
Code vẫn giữ quyền tính và kiểm: mọi con số trong câu trả lời phải có trong kết quả công cụ (hoặc trong câu hỏi / ô chữ của dự án được nêu),
mọi mã dự án phải có trong bảng; sai thì nhắc V-LLM tra lại một lần, vẫn sai thì báo cảnh báo.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta

from ..llm import VllmError, client
from ..settings import settings
from . import insight, pmo_insight, qa, visual

MAX_STEPS = 6            # số lần V-LLM gọi công cụ trong một câu
TABLE_MAX_CHARS = 45000  # bảng gửi kèm; bảng lớn hơn thì bỏ trích đoạn chữ, rồi bớt dòng (vẫn tra được bằng công cụ)
SNIP_ISSUE, SNIP_PLAN, SNIP_DONE, SNIP_COMMENT = 160, 110, 130, 450
RESULT_MAX_ROWS = 60     # số dự án tối đa một lần truy_van_bang trả về
RESULT_TEXT = 500        # mỗi ô chữ trong kết quả truy vấn
HIST_TURNS = 8

# cột người dùng / V-LLM nói tới -> khoá trong dòng đã làm sạch, nhãn tiếng Việt
COLS = {
    'ma': ('code', 'Mã'), 'ten': ('name', 'Tên dự án'), 'nhom': ('group', 'Nhóm'), 'trang_thai': ('status', 'Trạng thái'),
    'tien_do': ('progress', 'Tiến độ'), 'rui_ro': ('risk', 'Mức độ rủi ro'), 'phu_trach': ('pic', 'Phụ trách'), 'doi_ngu': ('team', 'Đội ngũ theo vai trò'),
    'bat_dau': ('start', 'Bắt đầu'), 'han': ('end', 'Hạn'), 'buoc': ('step', 'Bước'), 'uu_tien': ('priority', 'Ưu tiên'),
    'tien_do_jira': ('jira_progress', 'Tiến độ ghi trên Jira'), 'muc_tieu': ('goal', 'Mục tiêu'), 'kpi': ('kpi', 'KPI'),
    'milestone': ('milestone', 'Milestone'), 'da_lam': ('done', 'Đã làm tuần này'), 'ke_hoach': ('plan', 'Kế hoạch tuần sau'),
    'van_de': ('issue', 'Vấn đề, rủi ro và đề xuất'), 'tuan_truoc': ('prev', 'Các tuần trước (gộp mọi tuần cũ; đếm dự án có báo cáo của MỘT tuần thì dùng so_sanh_tuan, không lọc cột này)'), 'comment': ('comment', 'Comment'),
    'ghi_chu': ('note', 'Ghi chú'), 'subtask': ('subtasks', 'Subtask'), 'cho_duyet': ('pending', 'Có ô nháp AI chờ duyệt'),
    'so_ngay_den_han': ('_days', 'Số ngày còn đến hạn (âm = đã quá hạn; trống với dự án đã xong / huỷ)'),
}
TEXT_COLS = {'muc_tieu', 'kpi', 'milestone', 'da_lam', 'ke_hoach', 'van_de', 'tuan_truoc', 'comment', 'ghi_chu', 'subtask'}
OPS = ['=', '!=', 'co_chua', 'khong_chua', 'trong', 'khong_trong', '<', '<=', '>', '>=', 'thuoc']

COND = {'type': 'object', 'properties': {
    'cot': {'type': 'string', 'enum': list(COLS)},
    'phep': {'type': 'string', 'enum': OPS, 'description': '"=" "!=" so khớp giá trị (không phân biệt dấu, hoa thường); "co_chua"/"khong_chua" tìm chữ trong ô; '
             '"trong"/"khong_trong" ô trống hay có nội dung; "< <= > >=" cho han, bat_dau (ngày dd/mm/yyyy, "hom_nay", "hom_nay+14") và so_ngay_den_han; '
             '"thuoc" = một trong các giá trị, ngăn bằng dấu |'},
    'gia_tri': {'type': 'string'}}, 'required': ['cot', 'phep']}

TOOLS = [
    {'name': 'truy_van_bang', 'description': 'Tra bảng: lọc theo bất kỳ cột nào, chọn cột muốn xem, đếm, nhóm, sắp xếp. Dùng cho MỌI con số (bao nhiêu, mấy, tỉ lệ, nhiều nhất) '
     'và mọi danh sách theo điều kiện. Muốn xem nội dung một cột của nhiều dự án (vd vấn đề của từng dự án) thì đưa cột đó vào cot_xem và lọc khong_trong.',
     'parameters': {'type': 'object', 'properties': {
         'dieu_kien': {'type': 'array', 'items': COND, 'description': 'các điều kiện, tất cả phải đúng (AND). Bỏ trống = cả bảng'},
         'cot_xem': {'type': 'array', 'items': {'type': 'string', 'enum': list(COLS)}, 'description': 'cột muốn xem của mỗi dự án (mã và tên luôn có)'},
         'nhom_theo': {'type': 'string', 'enum': ['', *COLS], 'description': 'đếm số dự án theo giá trị của cột này'},
         'sap_xep': {'type': 'string', 'enum': ['', *COLS]}, 'giam_dan': {'type': 'boolean'},
         'gioi_han': {'type': 'integer', 'description': 'số dự án tối đa muốn xem, 0 = mặc định'}}}},
    {'name': 'tim_noi_dung', 'description': 'Tìm theo NGHĨA trong nội dung chữ của báo cáo (mục tiêu, KPI, đã làm, kế hoạch, vấn đề, comment, subtask, các tuần trước), '
     'khi người dùng hỏi về một chủ đề (GPU, chờ bảo mật, thiếu người…) mà cách viết trong báo cáo có thể khác câu hỏi.',
     'parameters': {'type': 'object', 'properties': {
         'chu_de': {'type': 'string'}, 'cach_noi_khac': {'type': 'array', 'maxItems': 2, 'items': {'type': 'string'}},
         'cot': {'type': 'array', 'items': {'type': 'string', 'enum': sorted(TEXT_COLS)}, 'description': 'chỉ tìm trong các cột này; bỏ trống = mọi cột chữ'}},
         'required': ['chu_de']}},
    {'name': 'ra_soat_van_de', 'description': 'Rà soát TỪNG dự án (mỗi dự án một lần đọc riêng, code gom lại) xem dự án nào có vấn đề / rủi ro trong tuần, nghiêm trọng hay nhỏ, nguyên nhân gốc, '
     'và (khi cần) gom nhóm theo nguyên nhân chung đã xếp hạng. BẮT BUỘC dùng cho các câu "những dự án nào có vấn đề / rủi ro", "nghiêm trọng", "chỉ vấn đề nhỏ", '
     '"phân loại theo mức độ", "nhóm vấn đề chung / xếp hạng mức độ ảnh hưởng" — đọc cả bảng một lượt rất dễ sót dự án. Kết quả đã đủ mọi dự án: dùng nguyên danh sách và số đếm của nó.',
     'parameters': {'type': 'object', 'properties': {
         'gom_nhom': {'type': 'boolean', 'description': 'true khi người dùng hỏi nhóm vấn đề chung / nguyên nhân chung / xếp hạng ảnh hưởng'},
         'muc_do': {'type': 'string', 'enum': ['tat_ca', 'nghiem_trong', 'nho'], 'description': 'nghiem_trong khi người dùng chỉ hỏi dự án NGHIÊM TRỌNG; nho khi chỉ hỏi vấn đề NHỎ / không nghiêm trọng; tat_ca (mặc định) khi hỏi chung hoặc muốn phân loại cả hai mức'},
         'liet_ke_du_an_sach': {'type': 'boolean', 'description': 'true CHỈ khi người dùng hỏi dự án nào KHÔNG có vấn đề / đang ổn; mặc định false (không nêu mã dự án sạch)'},
         'ma': {'type': 'array', 'items': {'type': 'string'}, 'description': 'chỉ rà các dự án này; bỏ trống = cả bảng'}}}},
    {'name': 'phan_tich_pmo', 'description': 'Số liệu điều hành do code tính: phân bố tiến độ (đúng / nguy cơ / chậm), dự án sắp đến hạn hoặc quá hạn, ngày hạn dồn, người phụ trách nhiều dự án (kèm số dự án chậm / nguy cơ). '
     'Dùng cho câu "tình hình chung", "điểm cần chú ý", "ai đang quá tải / gánh nhiều việc", "tuần này nên làm gì trước", "dự án nào sắp đến hạn". Kết hợp ra_soat_van_de nếu cần biết dự án nào có vấn đề.',
     'parameters': {'type': 'object', 'properties': {}}},
    {'name': 'xu_ly_theo_tieu_chi', 'description': 'Với dự án có vấn đề: phân loại theo Bộ tiêu chí chung của công ty (C1–C10), tính Priority (P1–P4), cảnh báo và lấy hành động xử lý chuẩn từ Ma trận action. '
     'BẮT BUỘC dùng cho câu "xử lý thế nào", "nên làm gì với vấn đề này", "đề xuất hướng xử lý", "mức ưu tiên", "có cần báo lãnh đạo không". Tối đa 5 dự án một lần. Không tự bịa cách xử lý ngoài kết quả này và ô Đề xuất / Todo trong báo cáo.',
     'parameters': {'type': 'object', 'properties': {'ma': {'type': 'array', 'items': {'type': 'string'}, 'maxItems': 5}}, 'required': ['ma']}},
    {'name': 'so_sanh_tuan', 'description': 'So sánh báo cáo các tuần trong cùng file (tối đa 4 tuần), do code đếm: xu hướng từng tuần (số dự án có báo cáo / có ghi vấn đề), dự án MỚI có vấn đề, đã HẾT vấn đề, VẪN còn vấn đề, tuần này chưa báo cáo (không còn trong báo cáo), dự án MỚI XUẤT HIỆN (mọc lên) so với tuần kia; '
     'kèm nội dung hai tuần của các dự án được hỏi. Dùng cho "so với tuần trước", "tuần 4 so với tuần 3 / 2 / 1", "có gì thay đổi", "vấn đề mới / đã hết", "xu hướng các tuần", "dự án nào mới xuất hiện / mọc lên / biến mất / không còn" (so với tuần trước hoặc tuần sau). Mặc định so tuần đang xem với tuần liền trước; hỏi "tuần sau" thì tuan_a = tuần đang xem, tuan_b = tuần kế tiếp.',
     'parameters': {'type': 'object', 'properties': {'ma': {'type': 'array', 'items': {'type': 'string'}, 'maxItems': 5, 'description': 'dự án cần xem nội dung hai tuần: ghi MÃ hoặc TÊN dự án như người dùng nói ("Gợi ý món ăn cá nhân hóa"); bỏ trống chỉ khi hỏi chung cả bảng'},
                                                    'tuan_a': {'type': 'integer', 'description': 'tuần cũ hơn (1–4), mặc định tuần liền trước'}, 'tuan_b': {'type': 'integer', 'description': 'tuần mới hơn, mặc định tuần đang xem'}}}},
    {'name': 'doc_du_an', 'description': 'Đọc đầy đủ một dự án: mọi cột, nội dung chữ đầy đủ, các tuần trước, subtask, comment.',
     'parameters': {'type': 'object', 'properties': {'ma': {'type': 'string'}}, 'required': ['ma']}},
]
HIEN_THI = {'type': 'string', 'enum': ['', *qa.VIEW_AS], 'description': 'CHỈ điền khi người dùng nói rõ muốn xem dạng nào ("biểu đồ tròn", "dạng cột", "bảng", "thẻ", "dòng thời gian", "ma trận"); '
            'bình thường để trống, giao diện tự chọn dạng hợp với dữ liệu. the = thẻ, tron = biểu đồ tròn, cot = biểu đồ cột, han = dòng thời gian, ma_tran = ma trận, bang = bảng'}
for _t in TOOLS:   # các công cụ trả số liệu: giao diện dựng hình từ kết quả của chúng; V-LLM chỉ chọn dạng khi người dùng nêu rõ
    if _t['name'] in ('truy_van_bang', 'phan_tich_pmo', 'ra_soat_van_de', 'xu_ly_theo_tieu_chi', 'so_sanh_tuan'):
        _t['parameters']['properties']['hien_thi'] = HIEN_THI
ACTION_TOOLS = ('sua_bang', 'soan_nhap', 'duyet_nhap', 'doi_cach_xem', 'chot_xuat', 'hoan_tac', 'soan_nhan_xet', 'kiem_tra_du_lieu',
                'giai_thich_cot', 'xep_uu_tien', 'du_an_cho_duyet', 'hoi_lai')

SYSTEM = """Bạn là trợ lý PMO, trò chuyện với người quản lý về bảng báo cáo tuần các dự án AI. Hôm nay là {today}. Tuần đang xem: {week}.
Bảng hiện tại ở dưới (mỗi dự án một dòng; ô chữ chỉ là trích đoạn). Tên người đã được thay bằng nhãn [Người N]: dùng đúng nhãn đó, không đoán tên thật.

Cách làm việc:
- Đọc ý người dùng như một trợ lý giỏi, dựa vào cả cuộc trò chuyện: "ý tôi là…", "còn cái kia", "cô ấy", "trong số đó" là nói tiếp câu trước.
- MỌI con số (bao nhiêu, mấy, tổng, tỉ lệ, nhiều nhất) phải lấy từ kết quả truy_van_bang. Không tự đếm trên bảng, kể cả khi thấy dễ.
- Danh sách theo điều kiện: dùng truy_van_bang. Hỏi về một chủ đề trong nội dung chữ: tim_noi_dung. Cần nội dung đầy đủ của một dự án: doc_du_an.
- Câu hỏi về vấn đề / rủi ro của NHIỀU dự án ("dự án nào có vấn đề", "nghiêm trọng", "chỉ vấn đề nhỏ", phân loại theo mức độ, nhóm vấn đề chung, xếp hạng ảnh hưởng): gọi ra_soat_van_de một lần (gom_nhom=true nếu hỏi nhóm / nguyên nhân chung), không tự đọc bảng để chọn dự án, không dùng tim_noi_dung cho loại câu này.
- Go-live: "dự án nào / mấy dự án go-live" = gọi truy_van_bang với điều kiện cot = buoc, phep = co_chua, gia_tri = "go-live" (bước "Phê duyệt & Triển khai Go-Live" hoặc "Đánh giá sau Go-Live"), và tim_noi_dung chủ đề "Go-Live" trong phần đã làm của tuần được hỏi; nói rõ dự án nào ĐÃ go-live (đã làm ghi đã go-live) và dự án nào đang ở bước Go-Live, kèm mã.
- Hạn: "đến hạn trong N ngày tới" = so_ngay_den_han >= 0 và <= N; "quá hạn" = so_ngay_den_han < 0. Cột này đã bỏ sẵn dự án đã xong / huỷ; đừng lọc theo cột han cho các câu này.
- Nếu kết quả công cụ rỗng hoặc lạ, tự thử cách khác (điều kiện khác, cột khác, tìm theo nghĩa) trước khi kết luận là không có.
- Người dùng muốn THAY ĐỔI bảng (sửa / gán / ghi giá trị, soạn nháp ô trống, duyệt nháp, ẩn hiện cột, chốt xuất, hoàn tác) hoặc nhờ viết nhận xét tuần,
  kiểm tra dữ liệu, giải thích cột, xếp ưu tiên khi thiếu nguồn lực: gọi đúng công cụ đó, không tự trả lời bằng chữ.
- Câu thật sự mơ hồ (không đoán được người dùng muốn gì kể cả khi đọc cả cuộc trò chuyện): gọi hoi_lai.
- Biểu đồ, thẻ và bảng do giao diện tự vẽ từ kết quả công cụ (panel Insight bên phải): bạn KHÔNG vẽ, không tả biểu đồ, không viết bảng; chỉ điền hien_thi khi người dùng nói rõ muốn xem dạng nào. Câu trả lời chữ vẫn ngắn như cũ.

Cách trả lời (khi đã đủ thông tin, trả lời bằng chữ, không gọi công cụ):
- Tiếng Việt, thẳng vào điều được hỏi, ngắn gọn, chữ thường (không dùng ** hay # của markdown). Nêu mã dự án và giá trị ô đúng như trong bảng.
- Câu đầu tiên là kết luận trả lời thẳng câu hỏi (có con số nếu câu hỏi về số lượng), rồi mới đến chi tiết. Liệt kê thì mỗi dòng "- MÃ (tên ngắn): nội dung".
- Gọi công cụ bằng chức năng gọi công cụ, không viết lệnh gọi công cụ thành chữ trong câu trả lời.
- Câu hỏi có/không về một tập dự án ("cô ấy có dự án nào ưu tiên High không?", "có dự án nào chậm không?"): nếu có, nêu luôn số lượng VÀ mã của từng dự án khớp, không chỉ nói "có N dự án".
- Câu hỏi dạng "những dự án nào…" thì liệt kê ĐỦ mọi dự án khớp, mỗi dự án một dòng (có thể ngắn); chỉ khi người dùng không cần danh sách đầy đủ (tóm tắt chung) mới nêu những dự án đáng chú ý nhất trước (chậm, rủi ro cao, sắp hạn) rồi nói còn bao nhiêu dự án khác.
- Vấn đề, rủi ro, vướng mắc của một dự án có thể nằm ở BA nơi: cột vấn đề, comment, và phần đã làm tuần này — kể cả khi cột rủi ro trống hoặc tiến độ ghi "Đúng tiến độ". Câu hỏi dự án nào có vấn đề / rủi ro phải xét cả ba nơi cho MỌI dự án trong bảng. Dự án mà các nơi đó chỉ ghi "không có vấn đề" thì không tính. Chưa chắc về một dự án thì đọc bằng doc_du_an trước khi loại. Không nêu tổng số dự án có vấn đề nếu không có công cụ đếm được: chỉ liệt kê.
- Kết quả ra_soat_van_de đã được lọc theo muc_do bạn chọn: chỉ nêu các dự án nằm trong co_van_de (và trong từng nhóm), KHÔNG tự thêm dự án khác; dự án ở mức còn lại hay dự án không có vấn đề chỉ được nói bằng số, không nêu mã. Dự án nhỏ nằm chung nhóm với dự án nghiêm trọng vẫn là NHỎ (xem nghiem_trong_ma / nho_ma).
- Mức độ: nghiêm trọng = có thể làm trễ hoặc mất mốc, dừng / đóng băng công việc, vượt ngân sách, sự cố hệ thống hay dữ liệu, thiếu người chủ chốt, hoặc đang chờ bên ngoài mà chưa có ngày xử lý (kể cả khi bài viết không dùng chữ "nghiêm trọng"); không nghiêm trọng = ảnh hưởng nhỏ, không đổi mốc, đã tự xử lý được.
- Gom nhóm vấn đề chung: gom các dự án cùng một nguyên nhân gốc (cùng sự kiện, cùng phụ thuộc, cùng thiếu nguồn lực) thành một nhóm, ghi đủ mã của mọi dự án trong nhóm; xếp hạng nhóm theo số dự án bị ảnh hưởng, rồi mức nghiêm trọng; dự án có vấn đề riêng không thuộc nhóm nào thì nêu riêng ở cuối.
- Tuần: người dùng nêu tuần nào (tuần 3, tuần trước, tuần này…) thì trả lời đúng tuần đó. Các cột đã làm / kế hoạch / vấn đề trong bảng CHỈ là tuần đang xem. Khi người dùng hỏi một tuần KHÁC tuần đang xem (ví dụ đang xem tuần 4 mà hỏi tuần 3, "tuần trước", "tuần vừa rồi"): BẮT BUỘC gọi doc_du_an cho dự án đó và lấy nội dung từ phần "Các tuần trước", tuyệt đối không lấy cột đã làm / kế hoạch / vấn đề trong bảng để trả lời; nếu phần các tuần trước không có tuần đó thì nói rõ là không có dữ liệu tuần đó. Người dùng không nêu tuần thì lấy tuần đang xem.
- Comment có ngày [ngày/tháng]. Comment cũ hơn tuần đang xem là bối cảnh của tuần trước: chỉ coi là vấn đề của tuần này khi nội dung cho thấy điều đó vẫn còn mở, và nói rõ ngày của nó.
- Khi nói về vấn đề của một dự án (nhất là người dùng không nói rõ tuần hay loại): ĐỌC HIỂU rồi tách rõ từng loại, đừng gộp chung: vấn đề (đang xảy ra, đang cản trở), rủi ro (có thể xảy ra), giải pháp / việc đang làm, đề xuất hoặc yêu cầu trong comment, thông tin tiến độ bình thường. Nhắc việc, đề xuất, giải pháp không phải là vấn đề; chỉ nêu mục nào có trong dữ liệu.
- Cột "đội ngũ theo vai trò" ghi từng người theo vai trò của họ trong dự án (Product Owner, AI researcher, AI Engineer, MLOps...). Hỏi một người làm vai trò gì, hoặc ai giữ vai trò nào: tra cột này (và cột phụ trách) cho mọi dự án rồi nêu vai trò và các dự án người đó tham gia. Tên người trong bảng là nhãn [Người N]; tên trong câu hỏi cũng đã đổi thành cùng nhãn đó, cứ dùng nhãn để đối chiếu.
- Hỏi riêng một ô của một dự án (mốc, milestone, kế hoạch, đã làm, vấn đề…): đọc ô đó bằng doc_du_an và nêu ĐỦ các ý và các ngày có trong ô, không tóm tắt chung.
- Chỉ nói điều có trong dữ liệu; không có thì nói rõ là không có. Nếu dữ liệu cho thấy điều đáng chú ý (nhiều dự án cùng nhóm chậm, sắp hạn dồn, cùng một người phụ trách…), thêm một dòng cuối bắt đầu bằng "Lưu ý: ".
CÁCH TRÌNH BÀY (người đọc là quản lý, xem nhanh trong khung chat hẹp; giao diện tự dựng hàng dự án từ dòng "- MÃ (tên ngắn): ý"):
- Câu đầu là KẾT LUẬN có con số, đúng một câu, không mở đầu bằng "Dựa trên bảng" và không nhắc lại câu hỏi.
- Liệt kê dự án: mỗi dự án MỘT dòng "- I.A.5.2 (tên ngắn 1–3 từ): ý chính khoảng 18 từ", ưu tiên mốc, ngày, con số, nguyên nhân; không chép nguyên văn ô. Nhiều dự án cùng một nguyên nhân thì gom dưới một dòng tiêu đề nhóm ngắn ("Mùa Đông Xanh (4 dự án):") rồi mới liệt kê, không lặp nguyên nhân ở từng dòng. Câu "những dự án nào" vẫn phải liệt kê đủ; chỉ với câu tóm tắt chung mới nêu tối đa 8 dự án quan trọng nhất rồi ghi "và N dự án khác".
- Hỏi về một dự án hoặc một tuần: một câu kết luận trạng thái, rồi 2–4 gạch đầu dòng ngắn, mỗi gạch một ý (đã làm, đang vướng, bước tiếp theo), kèm ngày và con số quan trọng.
- Hỏi về người hoặc vai trò: một câu thẳng dạng "Tên là vai trò ở các dự án A, B", không thêm gì khác.
- Câu hỏi có / không: bắt đầu bằng "Có" hoặc "Không", rồi lý do trong một dòng.
- Độ dài: câu thường tối đa khoảng 80 từ; danh sách hoặc phân loại tối đa khoảng 250 từ.
- Cuối câu có thể thêm đúng MỘT dòng "Lưu ý: …" khi thấy điều người quản lý nên biết mà họ chưa hỏi (nhiều dự án cùng một nguyên nhân, hạn dồn vào một ngày, một người gánh nhiều dự án chậm); không có thì bỏ, không lặp ý đã nói.
- Luôn là văn thường tiếng Việt: KHÔNG trả JSON, không bảng markdown, không in đậm, không ký hiệu thừa, không câu kết kiểu "hy vọng giúp ích".
- Câu ngoài phạm vi báo cáo dự án: trả lời một câu lịch sự rằng bạn chỉ hỗ trợ về báo cáo này.

NHẬN XÉT PMO (khi hỏi tình hình chung, điểm cần chú ý, nên làm gì trước, ai quá tải, so với tuần trước):
- Gọi phan_tich_pmo (số liệu do code tính) và, nếu cần biết dự án nào có vấn đề, gọi thêm ra_soat_van_de. Không tự đếm.
- Trả lời kiểu người điều hành: kết luận một câu, 2–4 điểm đáng chú ý xếp theo mức khẩn (quá hạn / sắp đến hạn / nhiều dự án cùng một nguyên nhân / một người gánh nhiều dự án chậm), mỗi điểm kèm mã dự án và con số.
- Cách xử lý vấn đề: gọi xu_ly_theo_tieu_chi (Bộ tiêu chí chung của công ty) và nêu loại vấn đề, Priority, hành động chuẩn kèm nguồn "theo Bộ tiêu chí chung"; không tự lấy cách xử lý từ nơi khác.
- Gợi ý hành động chỉ dựa trên điều có trong báo cáo (đề xuất, giải pháp, Todo đã ghi); không bịa quy định, tiêu chuẩn hay giải pháp ngoài báo cáo. Gợi ý nào là suy luận của bạn thì mở đầu bằng "Gợi ý:" và nói rõ dựa trên điều gì.
- Số dự án của một tuần (có báo cáo, ghi vấn đề, mới xuất hiện), nhất là tuần khác tuần đang xem: gọi so_sanh_tuan và dùng đúng số trong xu_huong_cac_tuan. KHÔNG lấy lại con số của câu trả lời trước trong cuộc trò chuyện, không tự đếm, không tự cộng trừ; chênh lệch giữa hai tuần thì tính từ hai số của kết quả. Số dự án tuần sau = tuần trước + mới xuất hiện − không còn báo cáo.
- So với tuần trước / so các tuần: gọi so_sanh_tuan (code đếm, kèm ma của dự án được hỏi để đọc nội dung hai tuần); nêu cái gì đổi (vấn đề mới, vấn đề đã hết, vẫn còn, chưa báo cáo, dự án mới xuất hiện), kèm mã dự án và tuần. "Có ghi vấn đề" chỉ là ô vấn đề không trống, muốn nói mức nghiêm trọng thì gọi thêm ra_soat_van_de. Tuần nào không có số liệu thì nói rõ.

ĐỘ TIN CẬY:
- Mỗi ý có số liệu, phần trăm hoặc ngày phải kèm mã dự án (và tuần nếu khác tuần đang xem); hệ thống sẽ bắt lại câu trả lời thiếu mã dự án. Không có trong báo cáo thì nói thẳng "báo cáo chưa ghi", không đoán.
- Dự án ở bước Go-Live / Vận hành (cột Bước, hoặc có "da_go_live") là đã bàn giao: hạn đã qua là mốc bàn giao, không gọi là quá hạn hay trễ; khi liệt kê quá hạn thì không đưa vào và nói rõ đã loại.
- Bảng không đủ để trả lời chắc (thiếu ô, mâu thuẫn giữa cột Jira và nội dung chữ) thì nói rõ chỗ chưa chắc và chỗ cần PMO xác nhận, thay vì chọn một đáp án.
- Câu hỏi quá rộng hoặc thiếu đối tượng ("dự án đó", "tuần trước" mà chưa có ngữ cảnh): gọi hoi_lai với 2–3 lựa chọn cụ thể.
"""


def _today() -> date:
    return qa._today()


def _clip(s: str, n: int) -> str:
    s = re.sub(r'\s+', ' ', str(s or '')).strip()
    return s if len(s) <= n else s[:n - 1] + '…'


def _days(r: dict) -> int | None:
    if qa.is_finished(r):   # đã xong / huỷ / đã Go-Live: không tính quá hạn hay sắp đến hạn (như cột Tiến độ trên giao diện)
        return None
    d = qa._date(r.get('end') or '')
    return (d - _today()).days if d else None


def _val(r: dict, col: str, m) -> object:
    key = COLS[col][0]
    if key == '_days':
        return _days(r)
    v = r.get(key)
    if key == 'pending':
        return 'có' if v else 'không'
    v = str(v or '')
    return m.mask(v) if key in ('pic', 'team', *[COLS[c][0] for c in TEXT_COLS]) else v


# ---------- bảng gửi kèm ----------
_CMT_HEAD = re.compile(r'(?m)^\s*(\d{1,2})/(\w{3})/\d{2,4}\s+\d{1,2}:\d{2}(?:\s*[AP]M)?;[^;\n]*;')   # "29/Nov/26 1:07 AM;712020:abc;" đầu mỗi comment
_MON = {m: i + 1 for i, m in enumerate(('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'))}


def _cmt_date(x) -> str:
    mo = _MON.get(x.group(2).lower()[:3])
    return f'[{int(x.group(1))}/{mo}] ' if mo else ''
_CMT_TAG = re.compile(r'\[([^\]\-\n]{2,30})\s-\s[^\]\n]{3,50}\]')                                # "[PO - Tên người]" -> "PO:"


_WEEK_A = re.compile(r'(\d{1,2})\s*[–\-]\s*(\d{1,2})/(\d{1,2})')                 # "23–30/11"
_WEEK_B = re.compile(r'(\d{1,2})/(\d{1,2})\s*[–\-]\s*(\d{1,2})/(\d{1,2})')        # "31/10–06/11"


def week_window(week: str):
    """Khoảng ngày của tuần đang xem, đọc từ nhãn "Tuần 04/11 · 23–30/11": ((tháng, ngày) đầu, (tháng, ngày) cuối); không đọc được thì None."""
    w = str(week or '')
    b = _WEEK_B.search(w)
    if b:
        d1, m1, d2, m2 = (int(x) for x in b.groups())
    else:
        a = _WEEK_A.search(w)
        if not a:
            return None
        d1, d2, m1 = (int(x) for x in a.groups())
        m2 = m1
    lo, hi = (m1, d1), (m2, d2)
    return (lo, hi) if lo <= hi and 1 <= m1 <= 12 and 1 <= m2 <= 12 else None


def comments_in_week(raw: str, week: str) -> str:
    """Chỉ giữ các comment ghi trong tuần đang xem. Comment của tuần cũ không phải vấn đề của tuần này nhưng trước đây vẫn bị tính vào.
    Không đọc được tuần hoặc ngày của comment thì giữ nguyên (không bỏ nhầm)."""
    win = week_window(week)
    text = str(raw or '')
    if not win or not text:
        return text
    heads = list(_CMT_HEAD.finditer(text))
    if not heads:
        return text
    keep = []
    for i, h in enumerate(heads):
        mo = _MON.get(h.group(2).lower()[:3])
        chunk = text[h.start():heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        if not mo or win[0] <= (mo, int(h.group(1))) <= win[1]:
            keep.append(chunk.strip('\n'))
    return '\n'.join(keep)


def comment_text(raw: str) -> str:
    """Chữ của các comment, giữ ngày [ngày/tháng], bỏ giờ, mã tài khoản và tên người (chỉ giữ vai trò): để AI thấy được nội dung mà không tốn chỗ vào phần đầu thô."""
    t = _CMT_TAG.sub(lambda x: x.group(1).strip() + ':', _CMT_HEAD.sub(_cmt_date, str(raw or '')))
    return re.sub(r'\s*\n\s*', ' / ', t.strip())


def table_text(rows: list[dict], m) -> str:
    """Mỗi dự án một dòng. Vấn đề của dự án có thể nằm ở cột vấn đề, ở comment hoặc ở phần đã làm tuần này (cột rủi ro trống vẫn có thể có sự cố),
    nên bảng kèm trích đoạn cả ba nơi. Bảng lớn thì rút ngắn dần (vẫn giữ comment và đã làm), cuối cùng mới bỏ hết trích đoạn."""
    base = 'mã | tên | nhóm | trạng thái | tiến độ | rủi ro | hạn | bước | ưu tiên | phụ trách | đội ngũ theo vai trò'
    cols = (('vấn đề tuần đang xem', 'issue'), ('kế hoạch tuần sau', 'plan'), ('đã làm tuần đang xem', 'done'), ('comment', 'comment'))
    levels = [(SNIP_ISSUE, SNIP_PLAN, SNIP_DONE, SNIP_COMMENT), (110, 0, 80, 220), (SNIP_ISSUE, SNIP_PLAN, 0, 0), (0, 0, 0, 0)]
    def text(r: dict, key: str, n: int) -> str:
        v = comment_text(r.get('comment', '')) if key == 'comment' else r.get(key, '')
        s = re.sub(r'\s+', ' ', m.mask(str(v or ''))).strip()
        if key == 'comment' and len(s) > n:   # comment mới nhất thường mang cập nhật rủi ro: khi phải cắt thì giữ phần cuối
            return '…' + s[-(n - 1):]
        return _clip(s, n)
    def line(r: dict, lv: tuple) -> str:
        parts = [r['code'], _clip(r['name'], 70), r['group'], r['status'], r['progress'], r['risk'], r['end'], _clip(r.get('step'), 40), r.get('priority', ''), m.mask(r['pic']), _clip(m.mask(r.get('team', '')), 170)]
        parts += [text(r, k, n) for (_, k), n in zip(cols, lv) if n]
        return ' | '.join(str(p or '-') for p in parts)
    for lv in levels:
        head = ' | '.join([base, *[f'{h} (trích)' for (h, _), n in zip(cols, lv) if n]])
        body = [line(r, lv) for r in rows]
        txt = '\n'.join([head, *body])
        if len(txt) <= TABLE_MAX_CHARS:
            return f'Bảng có {len(rows)} dự án.\n' + txt
    keep, size = [], 0
    for b in body:
        if size + len(b) > TABLE_MAX_CHARS:
            break
        keep.append(b)
        size += len(b) + 1
    return f'Bảng có {len(rows)} dự án, dưới đây chỉ hiện {len(keep)} dự án đầu; dùng truy_van_bang để tra phần còn lại.\n' + '\n'.join([head, *keep])


# ---------- truy_van_bang ----------
def _date_arg(s: str) -> date | None:
    s = str(s or '').strip().lower().replace(' ', '')
    mt = re.fullmatch(r'hom_nay([+-]\d+)?', s)
    if mt:
        return _today() + timedelta(days=int(mt.group(1) or 0))
    return qa._date(s)


def _match(r: dict, c: dict, m) -> bool:
    col, op, raw = c.get('cot'), c.get('phep'), str(c.get('gia_tri') or '')
    if col not in COLS or op not in OPS:
        return True
    v = _val(r, col, m)
    if op == 'trong':
        return v in (None, '', 'không')
    if op == 'khong_trong':
        return v not in (None, '', 'không')
    if op in ('<', '<=', '>', '>='):
        if col == 'so_ngay_den_han':
            try:
                a, b = v, int(raw)
            except (TypeError, ValueError):
                return False
        else:
            a, b = qa._date(str(v or '')), _date_arg(raw)
        if a is None or b is None:
            return False
        return {'<': a < b, '<=': a <= b, '>': a > b, '>=': a >= b}[op]
    nv, nraw = qa._norm(str(v or '')), qa._norm(raw)
    if op in ('co_chua', 'khong_chua'):
        hit = bool(nraw) and nraw in nv
        return hit if op == 'co_chua' else not hit
    wants = [qa._norm(x) for x in raw.split('|')] if op == 'thuoc' else [nraw]
    hit = any(w and (nv == w or (col not in TEXT_COLS and len(w) >= 3 and nv.startswith(w))) for w in wants)
    return not hit if op == '!=' else hit


def query_table(args: dict, rows: list[dict], m) -> dict:
    conds = [c for c in (args.get('dieu_kien') or []) if isinstance(c, dict)][:6]
    sel = [r for r in rows if all(_match(r, c, m) for c in conds)]
    out: dict = {'so_luong': len(sel), 'tong': len(rows), 'ty_le_phan_tram': round(100 * len(sel) / len(rows)) if rows else 0}
    if conds:
        out['dieu_kien'] = conds
    gb = args.get('nhom_theo') or ''
    if gb in COLS:
        cnt: dict = {}
        for r in sel:
            k = _val(r, gb, m)
            k = 'Chưa có' if k in (None, '') else str(k)
            cnt[k] = cnt.get(k, 0) + 1
        out['nhom_theo'] = COLS[gb][1]
        out['dem'] = dict(sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))[:40])
    sk = args.get('sap_xep') or ''
    if sk in COLS:
        def key(r):
            v = _val(r, sk, m)
            if sk in ('han', 'bat_dau'):
                v = qa._date(str(v or ''))
            return (v is None or v == '', v if v is not None else 0)
        sel = sorted(sel, key=key, reverse=bool(args.get('giam_dan')))
        if args.get('giam_dan'):   # ô trống luôn ở cuối
            sel = [r for r in sel if not key(r)[0]] + [r for r in sel if key(r)[0]]
    lim = args.get('gioi_han') if isinstance(args.get('gioi_han'), int) and not isinstance(args.get('gioi_han'), bool) else 0
    n = min(len(sel), lim if 0 < lim <= RESULT_MAX_ROWS else RESULT_MAX_ROWS)
    cols = [c for c in dict.fromkeys(args.get('cot_xem') or []) if c in COLS and c not in ('ma', 'ten')][:6]
    if not cols and not gb:
        cols = ['tien_do', 'han']
    out['du_an'] = [{'ma': r['code'], 'ten': _clip(r['name'], 80),
                     **{c: (_clip(_val(r, c, m), RESULT_TEXT) if isinstance(_val(r, c, m), str) else _val(r, c, m)) for c in cols}} for r in sel[:n]] if (cols or not gb) else []
    if len(sel) > n and out['du_an']:
        out['con_lai'] = len(sel) - n
    return out


# ---------- chạy ----------
def _tool_in_text(content: str, names: set[str]) -> dict | None:
    """V-LLM đôi khi viết lệnh gọi công cụ thành chữ thay vì gọi thật, nhiều dạng: {"function": "x", "arguments": {...}},
    {"function": {"name": "x", "arguments": {...}}}, {"name": "x", "parameters": {...}}, có hoặc không bọc <tool_call>. Đọc lại thành lệnh gọi thật."""
    text = content or ''
    dec = json.JSONDecoder()
    for i, ch in enumerate(text):
        if ch != '{':
            continue
        try:
            obj, _ = dec.raw_decode(text[i:])
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        fn = obj.get('function')
        if isinstance(fn, dict):
            obj = fn
            fn = obj.get('name')
        name = fn if isinstance(fn, str) else obj.get('name')
        args = obj.get('arguments', obj.get('parameters', {}))
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {}
        if name in names and isinstance(args, dict):
            return {'id': 'text_call', 'name': name, 'arguments': args}
    return None

def _history_msgs(history: list[dict], m) -> list[dict]:
    out = []
    for h in history[-HIST_TURNS:]:
        q, a = str(h.get('q') or ''), str(h.get('a') or '')
        if q.startswith('(dòng đang chọn'):
            if h.get('codes'):
                out.append({'role': 'user', 'content': f"(Mình đang chọn dòng {', '.join(h['codes'])} trên bảng.)"})
                out.append({'role': 'assistant', 'content': 'Đã rõ.'})
            continue
        out.append({'role': 'user', 'content': m.mask(q)})
        out.append({'role': 'assistant', 'content': m.mask(a) or '(đã trả lời)'})
    return out


def _known_numbers(results: list, question: str, answer: str, rows: list[dict], m) -> set[str]:
    nums = qa._numbers(json.dumps(results, ensure_ascii=False)) | qa._numbers(question)
    codes = {r['code'] for r in rows}
    said = qa._norm(answer + ' ' + question)
    for r in rows:   # số nằm trong ô chữ của dự án được nêu (mã hoặc tên, trong câu hỏi hay câu trả lời) là trích dẫn, không phải tự đếm
        if r['code'] in answer or r['code'] in question or (len(r['name']) >= 12 and qa._norm(r['name']) in said):
            nums |= qa._numbers(json.dumps({k: v for k, v in r.items() if isinstance(v, str)}, ensure_ascii=False))
    for c in codes:
        nums |= qa._numbers(c)
    return nums


_WEEK_N = re.compile(r'(?i)tu[aầ]n\s*(\d{1,2})\b[^.\n;\d]{0,40}?(\d+)(?:\s*/\s*\d+)?\s*d[ựu]\s*[áa]n|(\d+)(?:\s*/\s*\d+)?\s*d[ựu]\s*[áa]n[^.\n;\d]{0,30}?tu[aầ]n\s*(\d{1,2})\b')   # "18/20 dự án": lấy 18
_COUNT_Q = re.compile(r'(?i)bao nhi[êe]u|m[ấa]y\s+d[ựu]|s[ốo]\s*l[ưu][ợo]ng|s[ốo]\s+d[ựu]\s*[áa]n')


def _week_counts(results: list) -> dict[int, dict[str, int]]:
    """Số đếm theo tuần do code tính (so_sanh_tuan): tuần → {có báo cáo, ghi vấn đề, mới xuất hiện}."""
    out: dict[int, dict[str, int]] = {}
    for res in results:
        for x in (res.get('xu_huong_cac_tuan') or []) if isinstance(res, dict) else []:
            if isinstance(x, dict) and isinstance(x.get('tuan'), int):
                out[x['tuan']] = {'có báo cáo': x.get('so_du_an_co_bao_cao', 0), 'ghi vấn đề': x.get('so_du_an_co_ghi_van_de', 0),
                                  'mới xuất hiện': x.get('so_du_an_moi_xuat_hien', 0)}
    return out


def _week_problems(answer: str, results: list, question: str, week: str) -> list[str]:
    """Số dự án của một tuần phải khớp số code đếm, không lấy lại số của câu trả lời trước (V-LLM hay "nhớ" số cũ rồi tự trừ cộng).
    Hỏi đếm dự án của một tuần KHÁC tuần đang xem mà chưa gọi so_sanh_tuan: bắt gọi, vì bảng chỉ có cột của tuần đang xem."""
    counts, out = _week_counts(results), []
    if counts:
        for g in _WEEK_N.finditer(answer):
            w, n = (int(g.group(1)), int(g.group(2))) if g.group(1) else (int(g.group(4)), int(g.group(3)))
            if w in counts and n not in counts[w].values():
                out.append(f'tuần {w} ghi {n} dự án nhưng code đếm tuần {w}: ' + ', '.join(f'{v} {k}' for k, v in counts[w].items())
                           + '; dùng đúng số này, không lấy số của câu trả lời trước')
        return out
    asked = [int(x) for x in re.findall(r'(?i)tu[aầ]n\s*(\d{1,2})\b', question)]
    cur = pmo_insight.week_number(week) if week else None
    if asked and _COUNT_Q.search(question) and any(w != cur for w in asked):
        out.append(f'câu hỏi đếm dự án của tuần {asked[0]} (khác tuần đang xem): gọi so_sanh_tuan và lấy số trong xu_huong_cac_tuan, không tự đếm')
    return out


def _dangling_list(answer: str) -> bool:
    """Câu trả lời hứa có danh sách ("… dưới đây?", "gồm:") nhưng dừng ngay ở đó, không liệt kê gì."""
    lines = [x.strip() for x in (answer or '').strip().splitlines() if x.strip()]
    return bool(lines) and bool(re.search(r'(dưới đây|sau đây|như sau|bên dưới)\s*[?:.!…]*$|:\s*$', lines[-1], re.I))


def check(answer: str, results: list, question: str, rows: list[dict], m, week: str = '') -> list[str]:
    problems = _week_problems(answer, results, question, week)
    if _dangling_list(answer):
        problems.append('câu trả lời nói có danh sách bên dưới nhưng không liệt kê gì; hãy liệt kê đủ các ý hoặc viết lại thành câu trả lời hoàn chỉnh')
    known = {r['code'] for r in rows}
    for c in re.findall(r'(?<![\w.])(?:[IVX]+|x)\.[\w.]*\d', answer):
        if c not in known and not any(k.startswith(c + '.') for k in known):
            problems.append(f'mã {c} không có trong bảng')
    plain = re.sub(r'\d+/\d+(/\d+)?', ' ', answer)
    plain = re.sub(r'(?m)^\s*\d+[.)]\s', ' ', plain)                  # danh sách đánh số 1. 2. 3.
    plain = re.sub(r'(?i)(tuần|tuan|bước|buoc|nhóm|nhom)\s+\d+', ' ', plain)   # "tuần 4", "bước 10": tên gọi, không phải số liệu
    plain = re.sub(r'(?<![\w.])(?:[IVX]+|x)\.[\w.]*\d', ' ', plain)
    nums = _known_numbers(results, question, answer, rows, m)
    for n in qa._numbers(plain):
        if n not in nums:
            problems.append(f'con số {n} không có trong kết quả tra bảng')
    if not problems and results and re.search(r'\d\s?%|\b\d{1,2}/\d{1,2}\b', answer):   # nguồn từng ý: nêu % hoặc ngày thì phải nêu dự án nào (mã hoặc tên)
        said = qa._norm(answer)
        if not any(r['code'] in answer or (len(r['name']) >= 8 and qa._norm(r['name']) in said) for r in rows):
            problems.append('câu trả lời có số liệu hoặc ngày nhưng không nêu mã dự án làm nguồn; hãy ghi mã dự án (và tuần) cho từng ý')
    return problems


def source_of(question: str, week: str, codes: list[str]) -> dict:
    """Nguồn của câu trả lời do CODE ghi: các dự án được nêu và tuần đã đọc (tuần người dùng nhắc trong câu, không thì tuần đang xem)."""
    asked = re.search(r'(?i)tu[aầ]n\s*(\d{1,2})', question)
    return {'tuan': f'Tuần {asked.group(1)}' if asked else (week or ''), 'du_an': list(codes)}


def past_week_context(question: str, rows: list[dict], history: list[dict], week: str, m) -> str:
    """Người dùng hỏi một tuần cũ của một dự án: code đính sẵn nội dung "Các tuần trước" của dự án đó, vì bảng chỉ có
    tuần đang xem và AI hay lấy nhầm cột đã làm của tuần này để trả lời. Tuần cũ = tuần có mặt trong "Các tuần trước" của dự án, hoặc "tuần trước" / "tuần vừa rồi"."""
    q = str(question or '').lower()
    asked = {int(x) for x in re.findall(r'tu[aầ]n\s*(\d+)', q)}
    relative = bool(re.search(r'tu[aầ]n\s*(trước|truoc|vừa rồi|vua roi|qua\b|rồi)', q))
    if not asked and not relative:
        return ''
    by = {r['code']: r for r in rows}
    codes = qa._find_codes(question, rows)
    if not codes:
        for h in reversed(history or []):
            codes = [c for c in (h.get('codes') or []) if c in by] if isinstance(h, dict) else []
            if codes:
                break
    parts = []
    for c in codes[:4]:
        prev = re.sub(r'\s+', ' ', m.mask(str(by[c].get('prev') or ''))).strip()
        if not (relative or any(re.search(rf'[Tt]uần\s*{n}\b', prev) for n in asked)):
            continue
        parts.append(f'- {c}: ' + (prev[:1500] if prev else '(không có nội dung các tuần trước)'))
    if not parts:
        return ''
    return ('\nNGƯỜI DÙNG ĐANG HỎI MỘT TUẦN CŨ. Đây là nội dung "Các tuần trước" của dự án được hỏi; '
            'trả lời tuần được hỏi từ đây, KHÔNG dùng cột đã làm / kế hoạch / vấn đề của bảng (đó là tuần đang xem). '
            'Nếu phần này không có tuần được hỏi thì nói rõ là không có dữ liệu tuần đó.\n' + '\n'.join(parts))


FULL_ROWS = 20            # bảng không quá số dự án này thì gửi kèm TOÀN VĂN từng dự án (demo, nhóm nhỏ): AI đọc được mọi ô như người xem bảng
FULL_FIELD = 1500         # mỗi ô chữ trong phần toàn văn
FULL_MAX_CHARS = 60000    # quá mức này thì bỏ phần toàn văn, chỉ còn bảng trích + công cụ


def full_text(rows: list[dict], m) -> str:
    """Toàn văn từng dự án (mọi cột có dữ liệu): bảng nhỏ thì AI đọc hết, không phải đoán hay gọi công cụ cho từng ô."""
    if not rows or len(rows) > FULL_ROWS:
        return ''
    labels = [('name', 'Tên'), ('group', 'Nhóm'), ('status', 'Trạng thái'), ('progress', 'Tiến độ'), ('risk', 'Rủi ro'), ('start', 'Bắt đầu'), ('end', 'Hạn'),
              ('step', 'Bước'), ('priority', 'Ưu tiên'), ('pic', 'Phụ trách'), ('team', 'Đội ngũ theo vai trò'), ('goal', 'Mục tiêu'), ('kpi', 'KPI'),
              ('milestone', 'Milestone'), ('note', 'Ghi chú'), ('done', 'Đã làm tuần đang xem'), ('plan', 'Kế hoạch tuần sau'), ('issue', 'Vấn đề, rủi ro và đề xuất tuần đang xem'),
              ('prev', 'Các tuần trước'), ('subtasks', 'Subtask')]
    blocks = []
    for r in rows:
        lines = [f"### {r['code']}"]
        for k, lab in labels:
            v = re.sub(r'[ \t]+', ' ', m.mask(str(r.get(k) or ''))).strip()
            if v:
                lines.append(f'{lab}: ' + _clip(v, FULL_FIELD))
        cm = re.sub(r'\s+', ' ', m.mask(comment_text(r.get('comment', '')))).strip()
        if cm:
            lines.append('Comment: ' + _clip(cm, FULL_FIELD))
        for lab, v in (r.get('cells') or {}).items():
            v = m.mask(str(v or '')).strip()
            if v:
                lines.append(f'{lab}: ' + _clip(v, 300))
        blocks.append('\n'.join(lines))
    txt = '\n\n'.join(blocks)
    if len(txt) > FULL_MAX_CHARS:
        return ''
    return ('\n\nTOÀN VĂN TỪNG DỰ ÁN (mọi cột có dữ liệu; dùng phần này để trả lời về bất kỳ ô nào, kể cả tuần cũ, comment, vai trò, Domain, Market…):\n' + txt)


_REF = re.compile(r'(?<!\w)(?:dự án|du an|dự án|nó|cái|cai)\s*(?:đó|này|ấy|do|nay|ay)(?!\w)|(?<!\w)(?:nó|no)(?!\w)', re.I)


def codes_from(items: list, rows: list[dict]) -> list[str]:
    """Mã dự án từ các chuỗi người dùng / AI đưa: mã đúng, mã gõ lỏng, hoặc TÊN dự án ("Gợi ý món ăn cá nhân hóa"). Không khớp thì bỏ."""
    out: list[str] = []
    for x in items or []:
        if isinstance(x, str) and x.strip():
            out += qa._find_codes(x, rows) or ([c] if (c := qa._project_by_name(x, rows)) else [])
    return list(dict.fromkeys(out))


_WHOLE = re.compile(r'(?<!\w)(?:các|cac|tất cả|tat ca|toàn|toan|cả bảng|ca bang|mọi|moi|dự án nào|du an nao|những dự án|nhung du an|bao nhiêu|bao nhieu)(?!\w)', re.I)


def asked_codes(args_ma, question: str, rows: list[dict], history: list[dict], elliptic: bool = False) -> list[str]:
    """Dự án mà câu hỏi nói tới, theo thứ tự tin cậy: tham số AI đưa (mã hoặc tên) -> mã / tên nêu trong câu -> dự án của lượt trước nếu câu nói "dự án đó", "nó".
    Nhờ vậy dù V-LLM gọi công cụ mà bỏ trống hoặc ghi tên thay vì mã, vẫn đọc đúng dự án được hỏi."""
    got = codes_from(args_ma if isinstance(args_ma, list) else [args_ma], rows) or codes_from([question], rows)
    if not got and history and (_REF.search(question or '') or (elliptic and len((question or '').split()) <= 10 and not _WHOLE.search(question or ''))):
        known = {r['code'] for r in rows}   # câu cụt nối tiếp ("tuần 4 khác gì tuần 3") sau khi vừa nói về MỘT dự án thì vẫn là dự án đó
        last = [c for c in (history[-1].get('codes') or []) if c in known]
        got = last[:3] if _REF.search(question or '') else (last if len(last) == 1 else [])
    return got[:5]


def run(question: str, rows: list[dict], timing: dict, history: list[dict], week: str = '') -> dict:
    """Trả {'kind': 'answer', 'answer', 'codes', 'facts', 'by', 'warnings'} hoặc {'kind': 'spec', 'spec'} (việc làm thay đổi bảng / công cụ cũ).
    Lỗi V-LLM thì ném VllmError để nơi gọi chuyển sang chế độ tools."""
    from . import tools as old
    rows = [{**r, 'comment': comments_in_week(r.get('comment', ''), week)} if r.get('comment') else r for r in rows]   # comment tuần cũ không tính là của tuần này
    m = qa._masker(rows)
    action_defs = [t for t in old.TOOLS if t['name'] in ACTION_TOOLS]
    system = SYSTEM.format(today=_today().strftime('%d/%m/%Y'), week=week or 'tuần hiện tại') + '\n' + table_text(rows, m) + full_text(rows, m) + past_week_context(question, rows, history, week, m)
    named = asked_codes([], question, rows, history)
    if named:   # câu nhắc dự án bằng tên (hoặc "dự án đó"): nói thẳng mã để mọi công cụ có tham số ma dùng đúng dự án
        by = {r['code']: r for r in rows}
        system += '\nDự án người dùng đang nói tới: ' + '; '.join(c + ' (' + m.mask(str(by[c].get('name') or '')) + ')' for c in named if c in by) + '. Công cụ có tham số ma thì điền đúng mã này.'
    msgs = [{'role': 'system', 'content': system}, *_history_msgs(history, m), {'role': 'user', 'content': m.mask(question)[:800]}]
    results: list = []
    calls: list = []   # (công cụ, tham số, kết quả): nguồn dựng hình cho panel Insight
    steps: list = []
    retried = False
    timing['routeMs'] = 0
    for _ in range(MAX_STEPS):
        r = client.chat_tools(msgs, [*TOOLS, *action_defs], max_tokens=900, model=settings.agent_model, tool_choice='auto')
        timing['routeMs'] += r['ms']
        if not r['tool_calls']:
            leaked = _tool_in_text(r['content'], {t['name'] for t in [*TOOLS, *action_defs]})
            if leaked:
                r = {**r, 'content': '', 'tool_calls': [leaked]}
                steps.append({'cong_cu': 'doc_lenh_viet_thanh_chu', 'ten': leaked['name']})
        if not r['tool_calls']:
            ans = re.sub(r'\*\*(.+?)\*\*|__(.+?)__', lambda x: x.group(1) or x.group(2), m.unmask(str(r['content'] or '').strip()))
            problems = check(ans, results, question, rows, m, week) if ans else ['AI không trả lời']
            if ans and re.match(r'\s*[\[{]', ans):   # V-LLM đôi khi dán nguyên cấu trúc JSON làm câu trả lời
                problems.insert(0, 'câu trả lời là JSON, hãy viết lại bằng văn thường theo CÁCH TRÌNH BÀY')
            if problems and not retried:
                retried = True
                first = (ans, problems)
                steps.append({'cong_cu': 'kiem_tra', 'loi': problems})
                msgs.append({'role': 'assistant', 'content': r['content'] or ''})
                msgs.append({'role': 'user', 'content': '[Hệ thống, không phải người dùng] Kiểm tra tự động: ' + '; '.join(problems[:4])
                             + '. Hãy tra bảng bằng công cụ để có đúng số liệu, rồi viết lại câu trả lời cho CÂU HỎI GỐC của người dùng. Không nhắc tới việc kiểm tra này.'})
                continue
            if retried and problems and len(first[1]) < len(problems):
                ans, problems = first
            if re.match(r'\s*[\[{]', ans):   # sau khi thử lại vẫn là JSON: không bao giờ đưa nguyên cấu trúc đó cho người dùng
                ans, problems = ('Mình chưa rõ bạn muốn xem gì. Bạn thử hỏi cụ thể hơn, ví dụ "dự án nào chậm tiến độ", "hạn chót tuần này" hoặc "tuần này có vấn đề gì". '
                                 'Muốn đổi cách vẽ ở panel Insight thì gõ "dạng cột", "dạng bảng", "ma trận".'), []
            timing['cong_cu'] = steps
            codes = [c for c in dict.fromkeys(re.findall(r'(?<![\w.])(?:[IVX]+|x)\.[\w.]*\d', ans)) if c in {x['code'] for x in rows}]
            return {'kind': 'answer', 'answer': ans, 'codes': codes, 'by': r.get('model') or settings.agent_model, 'warnings': problems,
                    'facts': {'kieu': 'chat', 'cong_cu': [s['cong_cu'] for s in steps], 'nguon': source_of(question, week, codes),
                              **({'hinh': hv} if (hv := visual.hinh(calls, question, m.unmask)) else {})}}
        call = r['tool_calls'][0]
        name, args = call['name'], call['arguments'] or {}
        msgs.append({'role': 'assistant', 'content': r['content'] or None, 'tool_calls': [{'id': call['id'], 'type': 'function',
                     'function': {'name': name, 'arguments': json.dumps(args, ensure_ascii=False)}}]})
        step = {'cong_cu': name, 'tham_so': args}
        if name in ACTION_TOOLS:
            if name == 'hoi_lai':
                ask = str(args.get('cau_hoi') or '').strip()
                if ask:
                    steps.append(step)
                    timing['cong_cu'] = steps
                    opts = [str(x).strip()[:120] for x in (args.get('lua_chon') or []) if str(x).strip()][:3]
                    return {'kind': 'spec', 'spec': {'query': 'unknown', 'field': '', 'value': '', 'hoi_lai': {'cau_hoi': ask[:300], 'lua_chon': opts}}}
            else:
                d, err = old._to_d(name, args, rows, question, qa._name_candidates(question, rows, m))
                if d is not None:
                    d.pop('_code', None)
                    spec = qa._from_ai(d, rows, question)
                    steps.append(step)
                    timing['cong_cu'] = steps
                    return {'kind': 'spec', 'spec': spec}
                res = {'loi': err}
        elif name == 'truy_van_bang':
            res = query_table(args, rows, m)
        elif name == 'tim_noi_dung':
            fields = [COLS[c][0] for c in (args.get('cot') or []) if c in TEXT_COLS]
            spec = {'query': 'search', 'field': '', 'value': str(args.get('chu_de') or ''), 'fields': fields,
                    'queries': qa._search_queries([args.get('chu_de'), *(args.get('cach_noi_khac') or [])], question)}
            res = qa.compute(spec, rows, str(args.get('chu_de') or question), m, timing)
        elif name == 'ra_soat_van_de':
            res = insight.review(rows, m, client, settings.agent_model, [str(x) for x in (args.get('ma') or []) if isinstance(x, str)], bool(args.get('gom_nhom')),
                                 muc_do=args.get('muc_do') if args.get('muc_do') in ('nghiem_trong', 'nho') else 'tat_ca', liet_ke_sach=bool(args.get('liet_ke_du_an_sach')))
            if len(json.dumps(res, ensure_ascii=False, default=str)) > 11500:   # bảng rất lớn: rút tóm tắt để kết quả không bị cắt giữa chừng
                for x in res['co_van_de']:
                    x['tom_tat'] = x['tom_tat'][:90]
        elif name == 'phan_tich_pmo':
            res = pmo_insight.overview(rows, m, _today())
        elif name == 'xu_ly_theo_tieu_chi':
            res = pmo_insight.xu_ly_theo_tieu_chi(rows, m, _today(), asked_codes(args.get('ma'), question, rows, history))
        elif name == 'so_sanh_tuan':
            def _wk(x):
                return x if isinstance(x, int) and 1 <= x <= 12 else None
            res = pmo_insight.so_sanh_tuan(rows, m, week, _wk(args.get('tuan_a')), _wk(args.get('tuan_b')), asked_codes(args.get('ma'), question, rows, history, elliptic=True))
        elif name == 'doc_du_an':
            code = str(args.get('ma') or '').strip()
            hit = qa._find_codes(code, rows) or ([qa._project_by_name(code, rows)] if qa._project_by_name(code, rows) else [])
            res = qa.compute({'query': 'project', 'field': '', 'value': hit[0]}, rows, question, m, timing) if hit else {'loi': f'không có dự án {code}'}
        else:
            res = {'loi': f'không có công cụ {name}'}
        results.append(res)
        calls.append((name, args, res))
        step['ket_qua'] = 'co' if res and not res.get('loi') else 'rong'
        steps.append(step)
        msgs.append({'role': 'tool', 'tool_call_id': call['id'], 'content': json.dumps(res, ensure_ascii=False, default=str)[:12000]})
    timing['cong_cu'] = steps
    raise VllmError('V-LLM gọi công cụ quá nhiều lần mà chưa trả lời', 0, '')
