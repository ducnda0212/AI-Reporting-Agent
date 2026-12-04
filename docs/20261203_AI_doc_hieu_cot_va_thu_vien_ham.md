# AI đọc hiểu cột và thư viện hàm cho luồng "Chuyển sang mẫu báo cáo khác"

*Ngày 03/12/2026. Phạm vi: server (FastAPI) và client (React) của luồng chuyển file bất kỳ (Template A) sang mẫu báo cáo bất kỳ (Template B). Luồng Jira → 49 cột không bị đụng.*

## 1. Kết quả kiểm thử

Chấm bằng `server/evals/convert_cases.py`, so **từng ô** với file đáp án kỳ vọng. Một cột "đạt" khi mọi ô của cột khớp đáp án. Số được so theo giá trị, công thức Excel trong đáp án (`=G3-H3`, `=IF(G3=0,0,H3/G3)`) được tính ra số rồi mới so.

| Bộ kiểm thử | Mẫu B | Chỉ bộ luật (không gọi V-LLM) | AI hai pha (câu trả lời ghi sẵn, xem lưu ý) |
|---|---|---|---|
| Cặp 1: Issue GSM → Báo cáo SLA tuần | **Không có ví dụ** | 9/12 (trước khi sửa: 2/12) | **11/12** |
| Cặp 1 | Có 2 dòng ví dụ | **12/12** | **12/12** |
| Cặp 2: Chiến dịch KM → Ngân sách KM | **Không có ví dụ** | **11/11** | **11/11** |
| Cặp 2 | Có 2 dòng ví dụ | **11/11** | **11/11** |

Theo yêu cầu, tôi chạy bản không có ví dụ trước. Cặp 1 đạt theo mức có thể đạt được, nên tôi chạy tiếp Cặp 2.

**Cột duy nhất chưa đạt: "Mã chuẩn hóa" của Cặp 1 khi mẫu không có ví dụ.** Đáp án là `HN / APP #0142`, dựng lại từ `GSM-HN-APP-2026-0142 (Khẩn)`. Dữ liệu không cho biết khuôn này (vì sao lại là "vùng / mảng #số"), nên không ai, kể cả AI, suy ra được nếu chưa thấy một dòng ví dụ. Ma trận QA của chính đáp án cũng ghi cột này cần "V-LLM sinh tệp .md mới" từ cặp mẫu A → B.

Hệ thống xử lý hai trường hợp như sau:
- Không có ví dụ: để trống, ghi lý do "cần một dòng ví dụ của mẫu".
- Có ví dụ: tự học khuôn `{2} / {3} #{5}` từ ví dụ, chạy đúng 8/8 dòng mà không chép cứng giá trị nào.

> **Lưu ý quan trọng về cột "AI hai pha".** Từ môi trường của tôi không gọi được V-LLM (mạng chỉ cho phép một số địa chỉ; máy ảo trên máy bạn không khởi động được vì ổ đĩa còn trống quá ít). Cột này vì vậy dùng **câu trả lời ghi sẵn**: tôi đọc đúng gói dữ liệu mà hệ thống gửi cho AI rồi viết câu trả lời như một model đọc được gói đó. Cột này chứng minh toàn bộ phần **code bao quanh AI** chạy đúng: gói dữ liệu, kiểm câu trả lời, chạy thử trên mọi dòng, chấm mức chắc chắn. Nó **chưa** chứng minh V-LLM medium sẽ trả lời đúng như vậy. Bạn cần chạy lại trên máy có V-LLM thật (mục 9).

Bộ luật chạy không cần AI nên luôn có kết quả. Nó cũng là "ý kiến thứ hai" để kiểm AI, và là phương án dự phòng khi V-LLM lỗi.

## 2. Vì sao AI trả lời như hai đoạn bạn trích

| Câu AI nói | Nguyên nhân trong code cũ | Đã sửa |
|---|---|---|
| "Hồ sơ đo chỉ có các giá trị bị rút gọn kết thúc bằng '…'" | Trợ lý chat cắt mỗi ô còn **60 ký tự**, luồng nối cột cắt còn **160 ký tự** rồi thêm "…". Ô "Chi tiết sự cố" dài khoảng 190 ký tự nên phần `[Tác động]` / `[Đề xuất]` bị mất trước khi tới AI. | AI nhận 2–4 **ô nguyên văn**, ô dưới 1.500 ký tự không bị cắt. Ô dài hơn ghi rõ "[còn N ký tự]" thay vì "…". Kèm theo là "thẻ cột" do code đo trên **toàn cột** và 2 dòng mẫu nguyên hàng. |
| "Schema chỉ cho phép phép biến đổi có sẵn, không có rule tính hiệu ngày" | Đúng là thư viện cũ không có phép tính nào. | Thêm 6 bước an toàn mới và 6 rule mới, gồm tính toán (hiệu ngày, today, tiền, tỷ lệ, chia 0), gắn nhãn điều kiện, quy đổi danh mục… AI còn tự ghép được "pipeline" từ các bước an toàn khi không rule nào vừa. |

Ngoài ra, bộ tách nhãn cũ chỉ nhận nhãn **đứng đầu dòng** ("KPI: …"). Ô `[Mô tả]: … [Tác động]: … [Đề xuất]: …` nằm trên một dòng nên không tách được. Bây giờ nhãn nằm giữa dòng và nhãn trong ngoặc vuông đều tách được. "07:30" không bị nhầm là nhãn.

## 3. Luồng hoạt động hiện tại

```
Thả file A + mẫu B
 │
 ├─ B0  Code đọc hai file, đo hồ sơ (kiểu, ô trống, phân bố, dòng tiêu đề)
 ├─ B0+ Code đọc hiểu cấu trúc từng cột (column_sense.column_card):
 │        kiểu (ngày / tiền / người / mã / văn bản có nhãn), định dạng ngày, đơn vị tiền,
 │        nhãn trong ô + số ô có nhãn + nhãn thiếu ở dòng nào, dấu ngăn chia ô thành phần cố định
 │        (+ chia tiếp nhiều cấp), hình dạng mã "A-A-A-9-9 (A)"
 ├─ B1  Code đoán cột mẫu cần gì (target_intent): tính số ngày trễ / còn lại / tỷ lệ, gộp nhóm người…
 ├─ B2  Bộ so khớp bằng luật (ai_matcher) sinh ứng viên + chạy thử: tên, giá trị, nhãn trong ô, phần của ô,
 │      tính toán, gộp người, tiền, quy đổi danh mục, gióng ví dụ mẫu, học khuôn mã từ ví dụ
 │
 ├─ (có V-LLM) AI pha 1 "HIỂU CỘT"  ── tri thức cũ từ bộ nhớ hiểu cột (column_knowledge) gửi kèm "da_biet"
 │        AI đọc 2–4 ô đầy đủ + thẻ cột → nghĩa từng cột nguồn, cách viết, các phần trong ô;
 │        cột mẫu cần gì (lay_nguyen | tach_mot_phan | gop_nhieu_cot | tinh_toan | quy_doi | doi_dang | khong_co_nguon)
 │        → ghi vào bộ nhớ hiểu cột (STORAGE_DIR/knowledge/convert_columns.json)
 ├─ (có V-LLM) AI pha 2 "NỐI CỘT"  ── chia lượt theo CONVERT_AI_CONTEXT_TOKENS (mặc định 32000), chạy song song
 │        AI thấy: thẻ cột + ô đầy đủ + dòng mẫu + "hieu_cot" + ứng viên code đã chạy thử ("goi_y_code")
 │        + ví dụ mẫu + thư viện rule (kèm ví dụ chạy thật) + bước an toàn → chọn nguồn + rule / pipeline + độ tin cậy
 │
 ├─ B4  Code KIỂM từng đề xuất của AI: cột có thật, rule/bước có thật, tham số có thật, công thức đủ cột,
 │      chạy trên MỌI dòng (tỉ lệ ra giá trị, cảnh báo, đúng kiểu, cùng dạng ví dụ mẫu), so với bộ luật
 │      → mức ok (≥0.85) / wn (cần xem) / bd (để trống)
 ├─ Giao diện hiện từng cặp nối; người dùng chỉ duyệt chỗ chưa chắc
 └─ Lưu cấu hình → ghi "cách làm đã duyệt" vào bộ nhớ hiểu cột (lần sau AI tái dùng); Xuất Excel an toàn
```

Khi V-LLM lỗi, hết giờ, hoặc đang ở chế độ `AI_MODE=mock`, hệ thống dùng đề xuất của bộ luật. Nếu pha 1 lỗi, pha 2 vẫn chạy.

## 4. Thư viện hàm cho AI

### 4.1 Bước an toàn (primitive) để AI ghép pipeline

Mọi bước là hàm nhỏ, thuần, kiểm được. AI chỉ được dùng tên bước có trong danh sách: không có `eval`, không chạy code tự do. Biểu thức tính được phân tích bằng AST, chỉ cho phép số, `{0}`, `{1}`…, `today`, `+ - * / ( )` và phép so sánh.

| Bước | Việc | Mới? |
|---|---|---|
| take, concat, coalesce | lấy ô thứ n / gộp các ô / lấy ô đầu có giá trị | concat thêm `dedupe` (bỏ trùng tên, tách "A, B") |
| trim, normalize, first_line | làm sạch | |
| after_label | phần sau nhãn tới nhãn kế tiếp | **nhãn giữa dòng + nhãn `[ngoặc vuông]`** |
| section, split, regex, replace, map, date, const | mục đánh số, tách theo dấu, regex, thay chữ, đổi theo bảng, ngày, giá trị cố định | |
| **number** | "200.000.000 đ", "1,234.5", "12,5%", "(1.000)" → số thuần | mới |
| **calc** | biểu thức trên các ô: hiệu hai ngày = số ngày, `today`, tiền, tỷ lệ; thiếu vế → trống; chia 0 → `div0` | mới |
| **if** | gắn nhãn theo so sánh (Quá hạn / Đúng hạn…) | mới |
| **period** | lấy mục `[W1]`…`[W4]` / "Tuần 1:" trong nhật ký | mới |
| **reformat** | khớp regex có nhóm rồi ghép theo khuôn `{1} / {2} #{3}` | mới |
| **lookup** | quy đổi theo từ điển, giá trị lạ giữ nguyên + cảnh báo | mới |

### 4.2 Rule `.md` có sẵn, đối chiếu bộ Rule-01..08

Mỗi rule chỉ được nạp khi chạy đúng mọi ví dụ của chính nó.

| Rule-xx (tài liệu) | Rule trong code | Quan hệ | Ghi chú |
|---|---|---|---|
| 01 Tách theo nhãn | `tach-theo-nhan` (nâng cấp) | 1:n | nhãn giữa dòng, `[Mô tả]:`; thiếu nhãn → trống + cảnh báo nhẹ |
| 02 Tách theo dấu | `tach-theo-dau` | 1:n | dấu có khoảng trắng `" - "` không cắt nhầm `KM26-MDX` |
| 03 Trích mã | `lay-theo-mau`, **`doi-dang-ma`** (mới) | 1:1 / 1:n | đổi dạng mã theo regex + khuôn |
| 04 Chuẩn hóa ngày / số / chữ | `chuan-hoa-ngay`, **`chuan-hoa-so`** (mới), `chuan-hoa-chu` | 1:1 | chống chèn công thức được làm ở bước xuất Excel |
| 05 Quy đổi danh mục | **`quy-doi-danh-muc`** (mới) | 1:1 | từ điển mặc định Open/In Progress/Resolved/Critical… → nhãn Việt; giá trị lạ giữ nguyên |
| 06 Gộp nhiều cột bỏ trùng | `gop-nhieu-cot` (nâng cấp `bo_trung`) | n:1 | "Trần Thu Hà ‖ Trần Thu Hà, Đỗ Minh Tuấn" → "Trần Thu Hà, Đỗ Minh Tuấn" |
| 07 Tính toán & gắn nhãn | **`tinh-toan`**, **`gan-nhan-dieu-kien`** (mới) | n:1 | `{0} - {1}`, `{0} - today`, `{1} / {0}`, chia 0 an toàn |
| 08 Phân bổ theo tuần | **`phan-bo-theo-tuan`** (mới) | 1:n | kỳ không có mục → trống, không lấy tuần khác |
| (có từ trước) | `lay-muc-danh-so`, `lay-dong-dau`, `lay-cot-co-gia-tri` | | |

Các rule mới hiện ngay trong menu "Rule có sẵn" của màn duyệt. Rule n:1 (tính toán, gắn nhãn) chỉ hiện khi cột đã có từ 2 cột nguồn trở lên.

### 4.3 Hàm đọc hiểu và hỗ trợ AI (code, không gọi mạng)

| Hàm | Ở đâu | Làm gì |
|---|---|---|
| `column_card(tên, giá trị)` | `modules/mapping/column_sense.py` | thẻ cột nguồn: kiểu, định dạng, nhãn trong ô (+ nhãn thiếu), dấu ngăn + giá trị từng phần (+ chia tiếp), hình dạng mã, đuôi "(Khẩn)" |
| `target_intent(tên cột mẫu)` | như trên | cột mẫu là tính số ngày trễ / số ngày còn lại / còn lại / tỷ lệ, hay nhóm người |
| `extra_candidates`, `part_candidates`, `reformat_candidates`, `lookup_transform` | như trên | dựng ứng viên có phép đổi cụ thể (tính, gộp, tiền, phần của ô, quy đổi, đổi dạng mã) và chạy thử trên mọi dòng |
| `synth_reformat(ví dụ, ô nguồn)` | `modules/mapping/alignment.py` | học khuôn đổi dạng từ ví dụ mẫu dù ví dụ là kỳ trước (không trùng dòng nào); bị từ chối nếu chỉ "giống hình dạng" (tránh nhầm với tên người) |
| `reading_pack`, `sample_rows` | `ai/convert_read.py` | gói đọc hiểu gửi AI: ô đầy đủ, thẻ cột, dòng nguyên hàng; tự thu nhỏ theo giới hạn context |
| `understand` | như trên | AI pha 1 (hiểu cột) |
| `decide`, `check_run`, `multi_ok` | như trên | kiểm và chấm đề xuất của AI (mục 6) |
| `remember`, `recall`, `remember_mapping` | `ai/column_knowledge.py` | bộ nhớ hiểu cột (RAG nhỏ): lưu nghĩa và cách làm theo tên cột, tìm lại theo tên trùng / gần, và theo nghĩa nếu có model embeddings |

## 5. Prompt đang dùng

Cả hai lời gọi đều ép JSON theo schema (`client.chat_json`, `temperature=0`, tự sửa JSON lỗi một lần). Khi `AI_MASK_NAMES=1`, tên người và email được che bằng Masker trước khi gửi (xem mục 10.5).

### 5.1 Pha 1: `UNDERSTAND_SYSTEM`

```text
Bạn là chuyên viên dữ liệu đọc hiểu hai bảng: "cot_nguon" (file dữ liệu) và "cot_mau" (mẫu báo cáo cần điền).
Code đã gửi cho mỗi cột nguồn: "the_cot" (code đo trên TOÀN cột: kiểu, cách viết ngày/tiền, nhãn trong ô như "[Mô tả]:", dấu ngăn chia ô
thành các phần cố định kèm giá trị của từng phần, hình dạng mã), "o_day_du" (2–4 ô NGUYÊN VĂN, không bị cắt) và có thể "tat_ca_gia_tri".
"dong_mau" là vài dòng nguyên hàng. Tên người đã thay bằng [Người n], email bằng [email]. "da_biet" là điều đã hiểu ở lần trước (nếu có).

Nhiệm vụ: chỉ cần đọc 2–4 ô là đủ hiểu cách viết của cả cột. Với từng cột:
- cột nguồn: "y_nghia" (cột này nói về điều gì, một câu), "cach_viet" (quy chuẩn viết giá trị: định dạng, nhãn, dấu ngăn, đơn vị, mã),
  "cac_phan": nếu một ô chứa nhiều thông tin thì liệt kê từng phần: tên phần theo nghĩa (ví dụ "khu vực", "hạng mục", "mô tả", "tác động")
  và "cach_lay" (theo nhãn nào / dấu ngăn nào phần thứ mấy / mẫu nào).
- cột mẫu: "y_nghia" (cột báo cáo này muốn giá trị gì), "can" (một trong: lay_nguyen | tach_mot_phan | gop_nhieu_cot | tinh_toan | quy_doi |
  doi_dang | khong_co_nguon), "cach_lam" (lấy từ cột/phần nào; nếu tính thì công thức bằng lời, ví dụ "Ngày xử lý xong − Hạn SLA, tính theo
  ngày; dòng chưa xong để trống"), "vi_du_y" nếu mẫu có "vi_du" thì nói khuôn của ví dụ (ví dụ "HCM / APP #0098 = vùng / mảng #số").
Tên cột mẫu dạng "Số ngày…", "Còn lại…", "Tỷ lệ…", "%…" thường là TÍNH TOÁN từ các cột nguồn, không phải lấy nguyên một cột.
Không bịa: không thấy nguồn thì can = khong_co_nguon. Trả về đúng một JSON theo schema.
```

Schema trả về:
- `cot_nguon[]`: `{ten, y_nghia, cach_viet, cac_phan[{ten_phan, cach_lay}]}`
- `cot_mau[]`: `{ten, y_nghia, can (enum), cach_lam, vi_du_y}`

### 5.2 Pha 2: `SYSTEM` (nối cột)

```text
Bạn là kỹ sư ánh xạ dữ liệu. Nhiệm vụ: với MỖI cột trong "cot_mau", chỉ ra lấy giá trị từ đâu trong "cot_nguon" và bằng cách nào,
dựa trên GIÁ TRỊ THẬT chứ không chỉ tên cột. Bạn có:
- "cot_nguon": mỗi cột có "the_cot" (code đo trên toàn cột: kiểu, cách viết, nhãn trong ô, dấu ngăn + giá trị từng phần), "o_day_du" (ô nguyên
  văn) và có thể "tat_ca_gia_tri". "dong_mau": vài dòng nguyên hàng. Tên người là [Người n], email là [email].
- "hieu_cot": điều đã đọc hiểu ở bước trước về nghĩa từng cột nguồn và cột mẫu cần gì (dùng nó làm kim chỉ nam).
- "goi_y_code" trên cột mẫu: ứng viên code đã CHẠY THỬ (nguồn, phép đổi, vài giá trị ra). Đúng thì dùng lại, sai thì bỏ.
- "vi_du" trên cột mẫu: giá trị người làm báo cáo đã điền tay = ĐÁP ÁN MẪU (khuôn đầu ra). "goi_y_cat": code đã gióng ví dụ vào ô nguồn.
- "thu_vien_rule": rule có sẵn kèm ví dụ chạy thật. "buoc_an_toan": các bước nhỏ để tự ghép "pipeline" khi không rule nào vừa.

Cách nối (kind):
- copy: lấy nguyên ô. date: đổi ngày (fmt kiểu Python "%d/%m/%Y"; mẫu không có ví dụ thì dùng "%d/%m/%Y").
- cut_code / drop_code: lấy mã ở đầu ô / bỏ mã giữ tên.
- value_map: bảng "table" from (giá trị THẤY trong nguồn) → to (thuộc "cho_phep" của mẫu nếu có).
- rule: một rule trong thu_vien_rule, ghi "rule" = rule_id và "args" = tham số. Hay dùng:
  · tach-theo-nhan (nhan = "Tác động"…) khi ô có nhiều phần mở đầu bằng nhãn, kể cả nhãn nằm giữa dòng "[Mô tả]: … [Tác động]: …";
  · tach-theo-dau (dau, phan đếm từ 1) khi ô chia phần bằng dấu cố định "Miền Bắc | Đặt xe 4 bánh";
  · quy-doi-danh-muc khi nhãn trạng thái/mức độ tiếng Anh (Open, In Progress, Critical…) cần nhãn tiếng Việt chuẩn; mẫu có ví dụ/tập
    cho phép khác thì truyền "bang" = "từ=>thành; …"; giá trị lạ giữ nguyên;
  · gop-nhieu-cot (sources ≥2, dau = ", ") để gộp người xử lý + người hỗ trợ… (tự bỏ trùng);
  · tinh-toan (sources theo thứ tự {0},{1}…, bieu_thuc): số ngày trễ = "{0} - {1}" với {0} = ngày xong, {1} = hạn; số ngày còn lại =
    "{0} - today"; còn lại = "{0} - {1}"; tỷ lệ = "{1} / {0}" (ra số thập phân 0.75, KHÔNG nhân 100 trừ khi ví dụ mẫu là 75);
    tiền "200.000.000 đ" và ngày ở mọi dạng code tự đọc được; thiếu một vế thì code để trống;
  · gan-nhan-dieu-kien (dieu_kien, neu_dung, neu_sai) để gắn nhãn Quá hạn/Đúng hạn…;
  · chuan-hoa-so khi cột mẫu là số/tiền mà nguồn viết "200.000.000 đ";
  · phan-bo-theo-tuan (ky = W1..W4) cho nhật ký gắn nhãn tuần;
  · doi-dang-ma (mau = regex có nhóm, khuon dùng {1},{2}…) khi mẫu có ví dụ cho thấy một dạng viết lại của mã nguồn
    ("GSM-HN-APP-2026-0142 (Khẩn)" → "HN / APP #0142"). KHÔNG có ví dụ mẫu thì không tự bịa khuôn: để trống, lop = khong_biet,
    ly_do = "cần một dòng ví dụ của mẫu".
- pipeline: khi không rule nào vừa, ghép "steps" từ buoc_an_toan, mỗi bước {op, args:[{name, value}]} (ví dụ tách theo "|" lấy phần 2 rồi
  quy đổi). Chỉ dùng op có trong buoc_an_toan.
- empty: không có nguồn.

Quy tắc chấm (playbook B1–B6): bằng chứng giá trị thắng tên; "tin_cay" ≥0.85 chỉ khi giá trị khớp rõ và cách lấy chạy được trên mọi dòng;
0.5–0.85 khi hợp lý nhưng còn nghi; <0.5 thì để trống. Hai ứng viên ngang nhau: chọn một, lop = "quy_uoc", ghi "ung_vien_khac".
Không bịa giá trị, không điền "N/A", không lấy đại một cột.

Bắt buộc: đúng một mục cho MỖI cột trong cot_mau, chép đúng tên cột (cả mẫu lẫn nguồn). "ly_do": một câu nêu giá trị đã thấy
(ví dụ "ô Chi tiết sự cố có nhãn [Tác động]: ở 8/8 dòng", "Ghi chú phân loại gốc = 'Miền Bắc | Đặt xe 4 bánh', phần 1 là vùng").
Trả về đúng một đối tượng JSON theo schema.
```

Mỗi mục trả về gồm `{target, source, sources[], kind, rule, args[{name,value}], table[{from,to}], fmt, steps[{op, args[]}], tin_cay, lop, ung_vien_khac, ly_do}`.

### 5.3 Ví dụ gói gửi AI (Cặp 1, rút gọn)

Gói pha 1 khoảng 2.100 token, gói pha 2 khoảng 6.900 token (12 cột mẫu, 1 lượt), vừa trong giới hạn 32.000.

```json
{"ten": "Chi tiết sự cố", "co_du_lieu": "8/8",
 "the_cot": {"kieu": "van_ban_co_nhan", "nhan_trong_o": [["Mô tả", 8], ["Tác động", 8], ["Đề xuất", 7]],
             "nhan_thieu_o_mot_so_dong": ["Đề xuất"], "do_dai_tb": 186},
 "o_day_du": ["[Mô tả]: Phản hồi API OTP chậm >8 giây từ 07:30–08:30 tại Hà Nội. [Tác động]: 12% lượt mở app đặt xe bị rớt phiên. [Đề xuất]: Bổ sung node Redis cache và tăng timeout cổng SMS dự phòng.", "…3 ô nữa, nguyên văn"]}
{"ten": "Ghi chú phân loại gốc", "the_cot": {"kieu": "text", "chia_phan": {"dau": " | ", "so_phan": 2,
  "phan": [{"thu": 1, "gia_tri": ["Miền Bắc", "Miền Nam", "Miền Trung", "Miền Tây"]}, {"thu": 2, "gia_tri": ["Đặt xe 4 bánh", "Ví tài xế", "…"]}]}}}
{"ten": "Số ngày trễ SLA", "goi_y_code": [{"nguon": ["Ngày xử lý xong", "Hạn SLA"], "cach": "rule:tinh-toan",
  "args": {"bieu_thuc": "{0} - {1}"}, "ra_thu": ["1", "0", "-1"]}]}
```

Trợ lý chat (nút "Hỏi AI" ở màn duyệt) nay dùng **cùng gói đọc hiểu** này, cùng thư viện rule và bước an toàn. Nó sẽ không còn nói "giá trị bị rút gọn" hay "không có rule tính hiệu ngày".

## 6. Code kiểm câu trả lời của AI

AI không tự chấm mình. Mỗi đề xuất bị kiểm:

1. **Tên cột phải có thật**: cột mẫu và cột nguồn chép đúng (so cả bản không dấu).
2. **Rule có thật, tham số có thật**: tham số bịa bị bỏ. Pipeline chỉ được dùng bước có trong thư viện; có một bước lạ thì bỏ cả đề xuất.
3. **Đủ cột cho phép tính**: rule n:1 cần ≥2 nguồn. Công thức dùng `{1}` mà AI chỉ đưa một cột thì giữ đề xuất của bộ luật.
4. **Chạy trên mọi dòng**:
   - tỉ lệ dòng ra được giá trị, số cảnh báo, kiểu ra đúng kiểu mẫu;
   - giá trị ra thuộc tập cho phép của mẫu;
   - giá trị ra cùng dạng ví dụ mẫu (chỉ áp cho mã/số có khuôn);
   - phép tính nhiều cột chỉ tính trên dòng có đủ vế (dòng chưa có "Ngày xử lý xong" để trống là đúng);
   - phép lấy một phần ô không bị phạt hai lần khi dòng thiếu nhãn.
5. **So với bộ luật**:
   - Đồng ý thì +0.05.
   - Bộ luật chắc chắn với một cột khác thì tối đa 0.7 và hiện "cần bạn xem".
6. **Khuôn đổi dạng mà mẫu không có ví dụ** (`doi-dang-ma` / `reformat`): tối đa 0.6, ghi "khuôn do AI tự đặt".
7. **Ngưỡng B4**:
   - ≥ 0.85 và không có cờ → `ok` (tự nối);
   - 0.5–0.85 → `wn` (nên xem);
   - < 0.5 → `bd` (để trống).

## 7. Thay đổi khác

- **Xuất Excel an toàn** (Rule-04, Cặp 2):
  - Ô chữ bắt đầu bằng `= + - @` (ví dụ `=SUM(A1) …`, `+HYPERLINK(…)`) được ghi thành **chữ có dấu nháy đầu ô**, không còn thành công thức. File CSV thêm dấu `'`.
  - Số thuần ("200000000", "0.75", "-1") được ghi thành **ô số**, nên cộng, lọc và định dạng % được.
  - Bản cũ ghi `=SUM(A1)` thành công thức thật.
- **Mẫu có cột khoảng ngày** ("01/11/2026 - 30/11/2026") không còn bị coi là cột ngày.
- **Gióng ví dụ mẫu**: chỉ 1/2 ví dụ trùng một ô thì không còn được coi là chắc chắn (0.97 → 0.7), tránh trường hợp "Vũ Hải Đăng" kéo "Đội ngũ phụ trách" về một cột người.
- **Giao diện**:
  - Màn tiến độ có dòng "AI đọc hiểu nghĩa từng cột" và ghi vào nhật ký "AI đã hiểu n cột nguồn, m cột mẫu".
  - Màn duyệt hiện phép đổi "Chuỗi bước AI ghép" kèm các bước.
  - Rule mới tự hiện trong menu.
- **Lưu cấu hình đã duyệt** thì cách làm của từng cột được ghi vào bộ nhớ hiểu cột với nhãn `nguoi_dung`. Điều người dùng đã duyệt thắng lời AI ở các lần sau.
- **Biến môi trường mới** `CONVERT_AI_UNDERSTAND=1` (mặc định bật): đặt `0` để bỏ pha hiểu cột khi cần nhanh.

## 8. Tệp đã đổi

Server:
- `app/modules/mapping/rules/engine.py`: 6 bước mới, tách nhãn giữa dòng, gộp bỏ trùng, biểu thức AST an toàn.
- `app/modules/mapping/rules/library.py`: 6 rule mới, nâng cấp 2 rule.
- `app/modules/mapping/column_sense.py` (mới): thẻ cột, ý định cột mẫu, ứng viên.
- `app/modules/mapping/alignment.py`: `synth_reformat`, gióng một phần.
- `app/modules/mapping/ai_matcher.py`: dùng ứng viên mới, nhãn giữa dòng, quy đổi danh mục.
- `app/modules/mapping/transforms.py`: kind `pipeline`.
- `app/modules/mapping/template_reader.py`: kiểu ngày chặt hơn.
- `app/modules/mapping/convert_router.py`: xuất an toàn, ghi bộ nhớ khi lưu.
- `app/ai/convert_read.py`: gói đọc hiểu mới, pha 1, prompt, kiểm.
- `app/ai/convert_assist.py`: trợ lý dùng gói mới, pipeline.
- `app/ai/column_knowledge.py` (mới).
- `app/schemas/convert.py`: `steps`, `sources` của ứng viên, `understood`.
- `.env.example`.

Kiểm thử:
- `tests/test_generic_mapping_step7.py` (mới, 15 bài).
- Cập nhật step5 và step6 theo gói mới.
- `evals/convert_cases.py` (mới): chấm theo từng ô, `--replay`, `--dump`.

Client: `lib/convert.ts`, `views/Import/ConvertProgress.tsx`, `views/Import/ConvertReview.tsx`, `styles/convert-v1.css`.

Đã chạy:
- 66/66 bài kiểm thử của luồng chuyển mẫu.
- Toàn bộ bộ kiểm thử server trên Python 3.11: 671 đạt. 86 bài lỗi giống hệt khi chạy trên bản gốc chưa sửa, do bản sao của tôi thiếu dữ liệu mẫu (bộ golden, bản build client), không phải do thay đổi này.
- Client: tsc sạch, 186/186 vitest.

## 9. Cách tự chạy lại trên máy có V-LLM

Chạy từ thư mục `AI-Reporting-Agent`, dùng venv của server, với `server/.env` đang có `AI_MODE=vllm`:

```bat
python server\evals\convert_cases.py "đường-dẫn\Cap1_Input-A.xlsx" "đường-dẫn\Cap1_Template-B.xlsx" "đường-dẫn\Cap1_Dap-an.xlsx" --dump cap1_prompt.json --json cap1_ketqua.json
```

- In ra từng cột: `PASS/FAIL`, mức `ok/wn/bd`, nguồn, phép đổi, các ô lệch.
- `--dump` ghi lại đúng gói đã gửi V-LLM để xem AI đã thấy gì.
- Đặt `AI_MODE=mock` để chỉ chạy bộ luật.

## 10. Chưa làm được / cần xem xét

1. **Chưa chạy với V-LLM thật.** Rủi ro chính là model medium:
   - đặt sai thứ tự `sources` cho công thức ({0} = ngày xong, {1} = hạn), hoặc nhân 100 cho tỷ lệ;
   - gọi sai tên tham số rule.

   Code đã chặn được tham số bịa, công thức thiếu cột và bước lạ, nhưng không chặn được **thứ tự đảo** (kết quả sẽ ra số âm ngược dấu).

   Đề xuất: thêm kiểm "dấu hợp lý" (số ngày trễ đa số ≥ 0, tỷ lệ trong 0..1), và thêm ca kiểm AI-P01..P06 của đặc tả vào `evals`.
2. **Prompt B "sinh tệp Rule .md" + kiểm định 5 bước + tự nạp (`storage/rules_md/generated/`) chưa làm.** Hiện có hai đường thay thế:
   - AI ghép `pipeline` từ bước an toàn, chỉ sống trong cấu hình đã lưu;
   - code tự học `doi-dang-ma` từ ví dụ.

   Cần làm tiếp:
   - endpoint `generate-rule-md` biến pipeline / cặp mẫu A → B thành file `.md` theo frontmatter của đặc tả, ghi vào kho rule người dùng (`STORAGE_DIR/rules`, đã có sẵn chỗ nạp);
   - Self-Repair một vòng.
3. **Định dạng frontmatter khác đặc tả.** Đặc tả dùng `skill_id, display_name_vi, slash_alias, relation_type, pattern_code, default_params, required_markers, fallback, origin, version`; loader hiện dùng `rule_id, name, cardinality` cùng bảng tham số / pipeline / ví dụ. Cần thêm lớp đọc frontmatter mới (đọc được cả hai) để nạp trực tiếp 8 file `.md` trong "Bộ Rule Function".
4. **Cột tính toán xuất ra giá trị, chưa xuất công thức Excel.** Đáp án Cặp 2 ghi `=G3-H3`, `=IF(G3=0,0,H3/G3)`. Bản hiện tại ra 50000000 và 0.75 (đúng số, chưa phải công thức). Nếu mẫu có ví dụ là công thức, có thể học và ghi công thức theo dòng. Chưa định dạng `0%` cho cột tỷ lệ.
5. **Che dữ liệu cá nhân đang tắt trong `server/.env` của bạn (`AI_MASK_NAMES=0`).** Khi tắt, `masking.py` tắt hẳn: **cả họ tên lẫn email** được gửi nguyên văn sang V-LLM. Với Cặp 2, cột "Email liên hệ" sẽ đi ra ngoài nguyên văn. Đặc tả (AI-P06) yêu cầu payload không chứa họ tên thật và email gốc, nên đặt `AI_MASK_NAMES=1`. Các bài kiểm thử đều chạy với `AI_MASK_NAMES=1`.
6. **"Khu vực triển khai" / "Hạng mục gốc" khi mẫu không có ví dụ**: ma trận QA muốn AI để trống ("mơ hồ"), còn yêu cầu mới của bạn là AI đọc hiểu nghĩa rồi tự chọn. Hiện tại:
   - bộ luật để trống, kèm gợi ý "Phần 1 / Phần 2";
   - AI (khi đọc được "Miền Bắc" = vùng) tự nối với mức `ok` / `wn`.

   Cần chốt bên nào đúng cho QA.
7. **Bộ nhớ hiểu cột** đang là file JSON cục bộ, tìm theo tên. Tìm theo nghĩa chỉ chạy khi `AI_EMBED_MODEL` có và gọi được. Chưa có màn xem / sửa / xóa tri thức đã lưu.
8. **Pha hiểu cột thêm một lượt gọi V-LLM**, khoảng +30–60% thời gian với file nhỏ. File rất rộng (> 60 cột nguồn) sẽ chia nhiều lượt; nên đo thời gian thật.
9. **Bảng dọc Khóa | Giá trị, Word / PDF / ảnh** (đặc tả mục 1) chưa hỗ trợ.

## 11. Kế hoạch tiếp

1. Chạy `convert_cases.py` với V-LLM thật trên hai cặp (cả bản có và không có ví dụ). Gửi `cap*_ketqua.json` và `--dump` để chỉnh prompt nếu model trả lời lệch.
2. Thêm kiểm "dấu / khoảng hợp lý" cho cột tính toán; thêm bộ ca AI-P01..P06 vào `evals`.
3. Đọc frontmatter Rule `.md` theo đặc tả và nạp 8 file "Bộ Rule Function".
4. Endpoint sinh Rule `.md` từ cặp mẫu (Prompt B) + kiểm định 5 bước + Self-Repair (Prompt C), dùng lại `synth_reformat` / pipeline làm bản nháp.
5. Ghi công thức Excel cho cột tính toán khi mẫu dùng công thức; định dạng % cho cột tỷ lệ.
6. Màn quản lý bộ nhớ hiểu cột (xem / sửa / quên).
