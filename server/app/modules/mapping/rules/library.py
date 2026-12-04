"""Thư viện rule có sẵn (playbook 5.2), mỗi rule là một file .md đặt ngay trong code để bản đóng gói desktop luôn có.
Tên đặt theo việc người dùng hiểu ("Tách nội dung theo nhãn"), người dùng chỉ khai dấu hiệu nhận biết ở phần Tham số.
Rule người dùng hoặc AI tạo thêm nằm trong STORAGE_DIR/rules/*.md và không được trùng rule_id với rule có sẵn."""
from functools import lru_cache

from .loader import Rule, parse_rule, validate_rule

RULES_MD = [
r"""---
rule_id: tach-theo-nhan
name: Tách nội dung theo nhãn
cardinality: 1:n
---
## Dùng khi
Một ô chứa nhiều phần, mỗi phần mở đầu bằng một nhãn (ví dụ "Mục tiêu:", "KPI:", "[Mô tả]:", "[Tác động]:"), nhãn đứng đầu dòng hoặc nối tiếp nhau trên cùng dòng. Mỗi cột đích lấy phần sau một nhãn tới trước nhãn kế tiếp; dòng thiếu nhãn thì để trống.

## Tham số
| Tên | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|
| nhan | có | | Nhãn đứng trước phần cần lấy, ví dụ KPI hoặc [Tác động] |
| dung_o | không | | Chữ đánh dấu chỗ dừng (bỏ trống = dừng ở nhãn kế tiếp) |

## Pipeline
```json
[{"op": "normalize"}, {"op": "after_label", "label": "{nhan}", "until": "{dung_o}"}, {"op": "trim"}]
```

## Ví dụ
| Đầu vào | Tham số | Đầu ra |
|---|---|---|
| Mục tiêu: Tăng CTR\nKPI: CTR >= 18% | nhan=KPI | CTR >= 18% |
| Mục tiêu: Tăng CTR\nKPI: CTR >= 18% | nhan=Mục tiêu | Tăng CTR |
| **KPI:** giảm 10%\nthêm dòng 2\n**Rủi ro:** thiếu GPU | nhan=kpi | giảm 10%\nthêm dòng 2 |
| Chỉ có mô tả | nhan=KPI | |
| [Mô tả]: Lỗi timeout. [Tác động]: Ảnh hưởng 12% giao dịch. [Đề xuất]: Tăng pool DB. | nhan=Tác động | Ảnh hưởng 12% giao dịch. |
| [Mô tả]: Lỗi timeout. [Tác động]: Ảnh hưởng 12% giao dịch. | nhan=[Đề xuất]: | |
""",
r"""---
rule_id: tach-theo-dau
name: Tách theo dấu ngăn cách
cardinality: 1:n
---
## Dùng khi
Một ô gồm nhiều phần ngăn bằng một dấu cố định ("Mã - Tên", "A; B; C"). Mỗi cột đích lấy một phần theo thứ tự.

## Tham số
| Tên | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|
| dau | không | " - " | Dấu ngăn cách, ví dụ " - " hoặc ";" |
| phan | không | 1 | Lấy phần thứ mấy (đếm từ 1; -1 = phần cuối) |

## Pipeline
```json
[{"op": "split", "sep": "{dau}", "index": "{phan}"}, {"op": "trim"}]
```

## Ví dụ
| Đầu vào | Tham số | Đầu ra |
|---|---|---|
| KD.2.4 - CRM bán lẻ | phan=2 | CRM bán lẻ |
| A; B; C | dau=";"; phan=-1 | C |
| A; B; C | dau=";"; phan=1 | A |
""",
r"""---
rule_id: lay-muc-danh-so
name: Lấy mục đánh số
cardinality: 1:n
---
## Dùng khi
Văn bản có các mục đánh số "1.", "2.", "3." (ví dụ mô tả dự án gộp mục tiêu, phạm vi, KPI). Mỗi cột đích lấy một mục.

## Tham số
| Tên | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|
| muc | có | | Số thứ tự của mục cần lấy |

## Pipeline
```json
[{"op": "section", "n": "{muc}"}, {"op": "trim"}]
```

## Ví dụ
| Đầu vào | Tham số | Đầu ra |
|---|---|---|
| 1. Mục tiêu A\n2. Phạm vi B\n3. KPI C | muc=2 | Phạm vi B |
| 1. Mục tiêu A\n2. Phạm vi B | muc=3 | |
""",
r"""---
rule_id: lay-theo-mau
name: Lấy phần khớp mẫu
cardinality: 1:n
---
## Dùng khi
Phần cần lấy có hình dạng cố định (mã dự án, số phần trăm, ngày trong câu…) mà không có nhãn hay dấu ngăn rõ ràng.

## Tham số
| Tên | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|
| mau | có | | Mẫu (regex), ví dụ \d+% |
| nhom | không | 0 | Nhóm cần lấy trong mẫu (0 = cả phần khớp) |

## Pipeline
```json
[{"op": "regex", "pattern": "{mau}", "group": "{nhom}"}]
```

## Ví dụ
| Đầu vào | Tham số | Đầu ra |
|---|---|---|
| Đã xong 80% khối lượng | mau=\d+% | 80% |
| I.A.5.2 Hệ thống cảnh báo | mau=^([IVX]+(\.[A-Z0-9]+)+)\s; nhom=1 | I.A.5.2 |
""",
r"""---
rule_id: lay-dong-dau
name: Lấy dòng đầu tiên
cardinality: 1:1
---
## Dùng khi
Ô có nhiều dòng nhưng cột đích chỉ cần dòng tiêu đề / dòng đầu.

## Tham số
| Tên | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|

## Pipeline
```json
[{"op": "normalize"}, {"op": "first_line"}]
```

## Ví dụ
| Đầu vào | Tham số | Đầu ra |
|---|---|---|
| \nDòng một\nDòng hai | | Dòng một |
""",
r"""---
rule_id: chuan-hoa-chu
name: Chuẩn hóa chữ
cardinality: 1:1
---
## Dùng khi
Giá trị có khoảng trắng thừa, ký tự vô hình, khoảng trắng không ngắt (NBSP) hoặc chữ full-width làm so khớp thất bại.

## Tham số
| Tên | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|
| kieu | không | | Đổi kiểu chữ: viet_hoa_dau_tu (Nguyễn Văn An), thuong (chữ thường), hoa (CHỮ HOA), viet_hoa_dau_cau; bỏ trống = giữ kiểu chữ |

## Pipeline
```json
[{"op": "normalize", "case": "{kieu}"}]
```

## Ví dụ
| Đầu vào | Tham số | Đầu ra |
|---|---|---|
| Ｄｏｎｅ   ngay​ | | Done ngay |
|   LÊ HOÀNG  NAM | kieu=viet_hoa_dau_tu | Lê Hoàng Nam |
| NAM2@EXAMPLE.VN | kieu=thuong | nam2@example.vn |
""",
r"""---
rule_id: chuan-hoa-ngay
name: Chuẩn hóa ngày
cardinality: 1:1
---
## Dùng khi
Cột ngày ở bất kỳ dạng nào (2026-05-01, 05/01/2026, 01/May/26 12:00 AM, số serial của Excel) cần ghi về một định dạng.

## Tham số
| Tên | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|
| dinh_dang | không | %d/%m/%Y | Định dạng ghi ra |

## Pipeline
```json
[{"op": "date", "fmt": "{dinh_dang}"}]
```

## Ví dụ
| Đầu vào | Tham số | Đầu ra |
|---|---|---|
| 01/May/26 12:00 AM | | 01/05/2026 |
| 46143 | | 01/05/2026 |
| 2026-12-31 | dinh_dang=%m-%d-%y | 12-31-26 |
""",
r"""---
rule_id: gop-nhieu-cot
name: Gộp nhiều cột
cardinality: n:1
---
## Dùng khi
Một cột đích cần nội dung của nhiều cột nguồn ghép lại (ví dụ Tech lead + PO vào một ô PIC).

## Tham số
| Tên | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|
| dau | không | "; " | Dấu ngăn giữa các phần |
| bo_trung | không | có | Bỏ ô trống và tên lặp lại (một ô có nhiều tên ngăn bằng , hoặc ; được tách ra trước khi bỏ trùng) |

## Pipeline
```json
[{"op": "concat", "sep": "{dau}", "dedupe": "{bo_trung}"}]
```

## Ví dụ
| Đầu vào | Tham số | Đầu ra |
|---|---|---|
| An ‖ Bình | dau=" / " | An / Bình |
| An ‖  ‖ Chi | dau=", " | An, Chi |
| An ‖ Bình | | An; Bình |
| Trần Thu Hà ‖ Trần Thu Hà, Đỗ Minh Tuấn | dau=", " | Trần Thu Hà, Đỗ Minh Tuấn |
| An ‖ An | bo_trung=không | An; An |
""",
r"""---
rule_id: lay-cot-co-gia-tri
name: Lấy cột đầu tiên có giá trị
cardinality: n:1
---
## Dùng khi
Nhiều cột nguồn cùng ý nghĩa (cột trùng tên, cột dự phòng); lấy giá trị ở cột đầu tiên không trống.

## Tham số
| Tên | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|

## Pipeline
```json
[{"op": "coalesce"}]
```

## Ví dụ
| Đầu vào | Tham số | Đầu ra |
|---|---|---|
|  ‖ On track ‖ Late | | On track |
""",
r"""---
rule_id: chuan-hoa-so
name: Chuẩn hóa số tiền
cardinality: 1:1
---
## Dùng khi
Cột số hoặc tiền viết kèm đơn vị và dấu ngăn hàng nghìn ("200.000.000 đ", "1,234.5 USD", "15%") cần thành số thuần để tính và xuất Excel đúng kiểu số.

## Tham số
| Tên | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|
| so_le | không | | Số chữ số thập phân (bỏ trống = giữ nguyên) |

## Pipeline
```json
[{"op": "number", "decimals": "{so_le}"}]
```

## Ví dụ
| Đầu vào | Tham số | Đầu ra |
|---|---|---|
| 200.000.000 đ | | 200000000 |
| 1,234.5 | | 1234.5 |
| 0 đ | | 0 |
""",
r"""---
rule_id: quy-doi-danh-muc
name: Quy đổi theo danh mục
cardinality: 1:1
---
## Dùng khi
Cột trạng thái / mức độ / loại có tập giá trị ngắn (Open, In Progress, Resolved, Critical, High…) cần đổi sang nhãn chuẩn của mẫu (Mở mới, Đang xử lý, Khẩn cấp (P1)…). Giá trị lạ giữ nguyên kèm cảnh báo, không đoán.

## Tham số
| Tên | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|
| bang | không | "Open=>Mở mới; To Do=>Mở mới; New=>Mở mới; In Progress=>Đang xử lý; Doing=>Đang xử lý; Monitoring=>Đang triển khai; Resolved=>Đã khắc phục; Fixed=>Đã khắc phục; Closed=>Đã đóng; Done=>Hoàn thành; Cancelled=>Đã hủy; Critical=>Khẩn cấp (P1); Blocker=>Khẩn cấp (P1); Highest=>Khẩn cấp (P1); High=>Cao (P2); Medium=>Trung bình (P3); Low=>Thấp (P4); Lowest=>Thấp (P4)" | Bảng đổi "từ=>thành" ngăn bằng ; (bỏ trống = từ điển trạng thái / mức độ chuẩn) |
| giu_gia_tri_la | không | có | Giá trị ngoài bảng: có = giữ nguyên kèm cảnh báo, không = để trống |

## Pipeline
```json
[{"op": "normalize"}, {"op": "lookup", "table": "{bang}", "keep": "{giu_gia_tri_la}"}]
```

## Ví dụ
| Đầu vào | Tham số | Đầu ra |
|---|---|---|
| In Progress | | Đang xử lý |
| Critical | | Khẩn cấp (P1) |
| Escalated | | Escalated |
| Late | bang="On track=>Đúng tiến độ; Late=>Trễ" | Trễ |
""",
r"""---
rule_id: tinh-toan
name: Tính toán từ nhiều cột
cardinality: n:1
---
## Dùng khi
Cột mẫu là kết quả tính từ các cột nguồn: còn lại = duyệt - đã chi, tỷ lệ = đã chi / duyệt, số ngày trễ = ngày xong - hạn, số ngày còn lại = hạn - hôm nay. {0}, {1}… là các cột nguồn theo thứ tự; tiền "200.000.000 đ" và ngày ở mọi dạng đều đọc được; hiệu hai ngày là số ngày. Thiếu một vế thì để trống.

## Tham số
| Tên | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|
| bieu_thuc | có | | Biểu thức dùng {0}, {1}…, today, + - * / ( ) và max/min/abs/round, ví dụ {0} - {1} hoặc max(0, {0} - {1}) |
| so_le | không | | Số chữ số thập phân (bỏ trống = tự gọn) |
| khi_chia_0 | không | 0 | Giá trị khi chia cho 0 |
| hom_nay | không | | Ngày coi là hôm nay (bỏ trống = ngày chạy) |

## Pipeline
```json
[{"op": "calc", "expr": "{bieu_thuc}", "decimals": "{so_le}", "div0": "{khi_chia_0}", "today": "{hom_nay}"}]
```

## Ví dụ
| Đầu vào | Tham số | Đầu ra |
|---|---|---|
| 200.000.000 đ ‖ 150.000.000 đ | bieu_thuc="{0} - {1}" | 50000000 |
| 200.000.000 đ ‖ 150.000.000 đ | bieu_thuc="{1} / {0}" | 0.75 |
| 0 đ ‖ 0 đ | bieu_thuc="{1} / {0}" | 0 |
| 2026-12-01 ‖ 2026-11-30 | bieu_thuc="{0} - {1}" | 1 |
|  ‖ 2026-11-30 | bieu_thuc="{0} - {1}" | |
| 2026-12-31 | bieu_thuc="{0} - today"; hom_nay=2026-12-03 | 28 |
| 2026-11-29 ‖ 2026-11-30 | bieu_thuc="max(0, {0} - {1})" | 0 |
""",
r"""---
rule_id: gan-nhan-dieu-kien
name: Gắn nhãn theo điều kiện
cardinality: n:1
---
## Dùng khi
Cột mẫu là nhãn đánh giá từ các cột nguồn (Quá hạn / Đúng hạn, Vượt ngân sách / Trong ngân sách). Điều kiện so sánh số hoặc ngày; thiếu dữ liệu thì để trống.

## Tham số
| Tên | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|
| dieu_kien | có | | So sánh dùng {0}, {1}…, today và > < >= <= == !=, ví dụ {0} > {1} |
| neu_dung | có | | Nhãn khi điều kiện đúng |
| neu_sai | không | | Nhãn khi điều kiện sai |
| hom_nay | không | | Ngày coi là hôm nay (bỏ trống = ngày chạy) |
| khi_thieu | không | | Nhãn khi thiếu dữ liệu để so (ví dụ ngày hoàn thành còn trống -> Chưa xong); bỏ trống = để trống |

## Pipeline
```json
[{"op": "if", "cond": "{dieu_kien}", "then": "{neu_dung}", "other": "{neu_sai}", "today": "{hom_nay}", "missing": "{khi_thieu}"}]
```

## Ví dụ
| Đầu vào | Tham số | Đầu ra |
|---|---|---|
| 2026-12-01 ‖ 2026-11-30 | dieu_kien="{0} > {1}"; neu_dung=Quá hạn; neu_sai=Đúng hạn | Quá hạn |
| 2026-11-28 ‖ 2026-11-30 | dieu_kien="{0} > {1}"; neu_dung=Quá hạn; neu_sai=Đúng hạn | Đúng hạn |
|  ‖ 2026-11-30 | dieu_kien="{0} > {1}"; neu_dung=Quá hạn; neu_sai=Đúng hạn | |
|  ‖ 2026-11-30 | dieu_kien="{0} > {1}"; neu_dung=Quá hạn; neu_sai=Đúng hạn; khi_thieu=Chưa xong | Chưa xong |
""",
r"""---
rule_id: phan-bo-theo-tuan
name: Phân bổ theo kỳ tuần
cardinality: 1:n
---
## Dùng khi
Ô nhật ký tiến độ gắn nhãn kỳ ([W1]..[W4] hoặc "Tuần 1:") cần chia vào đúng từng cột Tuần 1..Tuần 4 của mẫu. Kỳ không có mục thì để trống, không lấy tuần khác điền vào.

## Tham số
| Tên | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|
| ky | có | | Kỳ của cột mẫu: W1, W2, W3, W4 |
| dau | không | "\n" | Dấu nối khi một kỳ có nhiều mục |

## Pipeline
```json
[{"op": "period", "tag": "{ky}", "sep": "{dau}"}]
```

## Ví dụ
| Đầu vào | Tham số | Đầu ra |
|---|---|---|
| [W1] Chốt PRD; [W2] Hoàn tất API; [W3] Đang UAT nội bộ | ky=W2 | Hoàn tất API |
| [W1] Chốt PRD; [W2] Hoàn tất API | ky=W4 | |
""",
r"""---
rule_id: doi-dang-ma
name: Đổi dạng mã theo mẫu
cardinality: 1:1
---
## Dùng khi
Cột mẫu là một dạng viết lại của mã nguồn (GSM-HN-APP-2026-0142 → HN / APP #0142): lấy các phần của mã bằng một mẫu có nhóm rồi ghép lại theo khuôn. Dùng khi mẫu có ví dụ cho thấy khuôn đích.

## Tham số
| Tên | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|
| mau | có | | Regex có nhóm bắt ( ), ví dụ ^\w+-(\w+)-(\w+)-\d+-(\d+) |
| khuon | có | | Khuôn ghép dùng {1}, {2}… là các nhóm, ví dụ {1} / {2} #{3} |

## Pipeline
```json
[{"op": "reformat", "pattern": "{mau}", "template": "{khuon}"}]
```

## Ví dụ
| Đầu vào | Tham số | Đầu ra |
|---|---|---|
| GSM-HN-APP-2026-0142 (Khẩn) | mau="^\w+-(\w+)-(\w+)-\d+-(\d+)"; khuon="{1} / {2} #{3}" | HN / APP #0142 |
| GSM-DN-WEB-2026-0099 | mau="^\w+-(\w+)-(\w+)-\d+-(\d+)"; khuon="{1} / {2} #{3}" | DN / WEB #0099 |
""",
r"""---
rule_id: chuan-hoa-sdt
name: Chuẩn hóa số điện thoại
cardinality: 1:1
---
## Dùng khi
Số điện thoại viết nhiều kiểu (có dấu cách, dấu gạch, có +84) cần về một dạng 10 số bắt đầu bằng 0.

## Tham số
| Tên | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|

## Pipeline
```json
[{"op": "phone"}]
```

## Ví dụ
| Đầu vào | Tham số | Đầu ra |
|---|---|---|
| 0922-472-728 | | 0922472728 |
| +84925218969 | | 0925218969 |
| 0958 252 749 | | 0958252749 |
""",
r"""---
rule_id: tach-theo-ngoac
name: Tách phần trước / trong ngoặc
cardinality: 1:n
---
## Dùng khi
Ô có dạng "Tên (Chi tiết)" như "Lê Hoàng Nam (Phòng Kỹ thuật)": cột đích cần phần đứng trước ngoặc (tên) hoặc phần nằm trong ngoặc (phòng ban, mức ưu tiên). Dùng rule này thay vì cắt theo mẫu khi ô có ngoặc.

## Tham số
| Tên | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|
| vi_tri | không | 1 | 1 = phần đứng trước ngoặc; 2 = phần nằm trong ngoặc |
| dau_mo | không | ( | Ký tự mở ngoặc |

## Pipeline
```json
[{"op": "split", "sep": "{dau_mo}", "index": "{vi_tri}"}, {"op": "replace", "find": ")", "repl": ""}, {"op": "trim"}]
```

## Ví dụ
| Đầu vào | Tham số | Đầu ra |
|---|---|---|
| Lê Hoàng Nam (Phòng Kỹ thuật) | vi_tri=1 | Lê Hoàng Nam |
| Lê Hoàng Nam (Phòng Kỹ thuật) | vi_tri=2 | Phòng Kỹ thuật |
""",
]


@lru_cache(maxsize=1)
def builtin_rules() -> dict[str, Rule]:
    out = {}
    for md in RULES_MD:
        r = parse_rule(md, builtin=True)
        if not validate_rule(r):  # rule có sẵn sai ví dụ thì không dùng (test bắt lỗi này)
            out[r.rule_id] = r
    return out
