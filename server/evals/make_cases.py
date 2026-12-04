"""Sinh bộ test case mới: mỗi case có Input-A, Template-B (không ví dụ), Template-B (kèm 2 dòng ví dụ), Đáp án kỳ vọng."""
import datetime as dt, random, sys
from pathlib import Path
import openpyxl
from openpyxl.worksheet.datavalidation import DataValidation

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
R = random.Random(7)
D = dt.date
def iso(d): return d.isoformat()
def dmy(d): return d.strftime("%d/%m/%Y")

def write(path, title, heads, rows, validations=None):
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Sheet1"
    ws.append([title]); ws.append(heads)
    for r in rows: ws.append(r)
    for col, vals in (validations or {}).items():
        dv = DataValidation(type="list", formula1='"' + ",".join(vals) + '"', allow_blank=True)
        ws.add_data_validation(dv); L = openpyxl.utils.get_column_letter(heads.index(col) + 1)
        dv.add(f"{L}3:{L}200")
    wb.save(path)

def case(name, title, src_heads, src_rows, tgt_heads, tgt_rows, validations=None, n_example=2, skip_noex=()):
    """src_rows/tgt_rows có n_example dòng đầu dành cho ví dụ (không có trong input)."""
    d = OUT / name; d.mkdir(exist_ok=True)
    write(d / f"{name}_Input-A.xlsx", f"DỮ LIỆU NGUỒN – {title}", src_heads, src_rows[n_example:])
    write(d / f"{name}_Template-B_KHONG-VI-DU.xlsx", f"MẪU BÁO CÁO – {title}", tgt_heads, [], validations)
    write(d / f"{name}_Template-B_CO-VI-DU.xlsx", f"MẪU BÁO CÁO – {title} (kèm 2 dòng ví dụ)", tgt_heads, tgt_rows[:n_example], validations)
    write(d / f"{name}_Dap-an.xlsx", f"ĐÁP ÁN KỲ VỌNG – {title}", tgt_heads, tgt_rows[n_example:])
    if skip_noex:  # cột mà mẫu không ví dụ thì không thể biết (vd tiền tố cố định): chỉ chấm khi có ví dụ
        (d / "KHONG-VI-DU_bo-qua.txt").write_text("\n".join(skip_noex), encoding="utf-8")

NAMES = ["Nguyễn Minh Anh", "Trần Thu Hà", "Lê Hoàng Nam", "Phạm Quốc Bảo", "Vũ Hải Đăng", "Đỗ Minh Tuấn", "Hoàng Thị Lan", "Bùi Văn Hùng", "Đặng Thùy Linh", "Ngô Quang Vinh"]

# ---------- C3: ngân sách dự án (tiền, tỷ lệ %, số ngày, đổi dạng ngày) ----------
rows_s, rows_t = [], []
for i in range(10):
    b = R.choice([8, 12, 20, 45, 60, 100]) * 10_000_000; s = int(b * R.choice([0.25, 0.4, 0.5, 0.75, 0.8]))
    st = D(2026, R.randint(1, 6), R.randint(1, 28)); en = st + dt.timedelta(days=R.choice([90, 120, 180, 240]))
    code = f"DA-2026-{17 + i:03d}"; nm = f"Dự án số hóa quy trình {['kho', 'mua hàng', 'nhân sự', 'bảo hành', 'đại lý'][i % 5]} đợt {i // 5 + 1}"
    rows_s.append([code, nm, f"{b:,}".replace(",", ".") + " đ", f"{s:,}".replace(",", ".") + " đ", dmy(st), iso(en), NAMES[i], R.choice(["Đang chạy", "Chậm tiến độ", "Hoàn thành"])])
    rows_t.append([code, nm, b, s, b - s, round(s / b, 3), iso(st), (en - st).days, NAMES[i]])
for r, rs in zip(rows_t, rows_s): r.insert(9, rs[7])
case("TC3_Ngan-sach-du-an", "NGÂN SÁCH DỰ ÁN",
     ["Mã DA", "Tên dự án", "Ngân sách kế hoạch", "Đã giải ngân", "Ngày bắt đầu", "Ngày kết thúc", "PM", "Tình trạng"], rows_s,
     ["Mã dự án", "Tên dự án", "Ngân sách (VNĐ)", "Đã giải ngân (VNĐ)", "Còn lại (VNĐ)", "Tỷ lệ giải ngân (%)", "Ngày bắt đầu (yyyy-mm-dd)", "Số ngày thực hiện", "Quản lý dự án", "Tình trạng"], rows_t)

# ---------- C4: nhật ký theo tuần, tách tên/phòng, quy đổi ưu tiên và Y/N, số % ----------
PH = ["Phòng Kỹ thuật", "Phòng Vận hành", "Phòng Kinh doanh", "Phòng Tài chính"]
ACT = ["Thiết kế CSDL", "Viết API", "Kiểm thử tích hợp", "Phát hành bản beta", "Đào tạo người dùng", "Chốt nghiệm thu"]
PR = {"1": "Cao", "2": "Trung bình", "3": "Thấp"}
rows_s, rows_t = [], []
for i in range(10):
    ph = R.choice(PH); wk = {w: R.choice(ACT) for w in range(1, 5) if R.random() > 0.2}
    log = "; ".join(f"[W{w}] {a}" for w, a in wk.items()); p = R.choice(["1", "2", "3"]); pc = R.choice([20, 45, 60, 80, 100]); yn = "Y" if pc == 100 else "N"
    code = f"TSK-{300 + i}"
    rows_s.append([code, f"{NAMES[i]} ({ph})", log, f"{pc}%", p, yn])
    rows_t.append([code, NAMES[i], ph] + [wk.get(w, "") for w in range(1, 5)] + [f"{pc}%", PR[p], "Có" if yn == "Y" else "Không"])
case("TC4_Nhat-ky-tuan", "NHẬT KÝ CÔNG VIỆC THEO TUẦN",
     ["Mã task", "Nhân sự", "Nhật ký tuần", "Tiến độ", "Ưu tiên", "Hoàn thành"], rows_s,
     ["Mã task", "Họ tên", "Phòng ban", "Tuần 1", "Tuần 2", "Tuần 3", "Tuần 4", "Tiến độ", "Mức ưu tiên (Cao/Trung bình/Thấp)", "Hoàn thành (Có/Không)"], rows_t,
     validations={"Mức ưu tiên (Cao/Trung bình/Thấp)": ["Cao", "Trung bình", "Thấp"], "Hoàn thành (Có/Không)": ["Có", "Không"]})

# ---------- C5: làm sạch danh bạ (viết hoa, số điện thoại, nhiều dạng ngày, tách địa chỉ) ----------
QU = ["Quận 1", "Quận 7", "Quận Cầu Giấy", "Quận Hải Châu", "Quận Ba Đình"]; TP = {"Quận 1": "TP.HCM", "Quận 7": "TP.HCM", "Quận Cầu Giấy": "Hà Nội", "Quận Hải Châu": "Đà Nẵng", "Quận Ba Đình": "Hà Nội"}
rows_s, rows_t = [], []
for i in range(10):
    ph = f"09{R.randint(10, 99)}{R.randint(100, 999)}{R.randint(100, 999)}"; q = QU[i % 5]; bd = D(R.randint(1980, 2000), R.randint(1, 12), R.randint(13, 28))
    raw_ph = [ph[:4] + " " + ph[4:7] + " " + ph[7:], "+84" + ph[1:], ph[:4] + "-" + ph[4:7] + "-" + ph[7:]][i % 3]
    raw_bd = [iso(bd), dmy(bd), bd.strftime("%d-%m-%Y")][i % 3]
    nm = NAMES[i]; email = f"{nm.split()[-1].lower()}{i}@example.vn".replace("đ", "d")
    rows_s.append([f"  {nm.upper()} ", raw_ph, raw_bd, f"Số {R.randint(1, 99)}, {q}, {TP[q]}", email.upper()])
    addr = rows_s[-1][3]
    rows_t.append([nm, ph, dmy(bd), addr.split(", ")[0], q, TP[q], email])
case("TC5_Lam-sach-danh-ba", "LÀM SẠCH DANH BẠ KHÁCH HÀNG",
     ["Họ tên KH", "Điện thoại", "Ngày sinh", "Địa chỉ", "Email"], rows_s,
     ["Họ tên", "Số điện thoại", "Ngày sinh (dd/mm/yyyy)", "Số nhà", "Quận/Huyện", "Tỉnh/Thành", "Email"], rows_t)

# ---------- C6: điều kiện + chênh lệch + tỷ lệ ----------
rows_s, rows_t = [], []
for i in range(10):
    hd = D(2026, 11, R.randint(10, 25)); done = R.choice([None, hd - dt.timedelta(days=2), hd, hd + dt.timedelta(days=3)])
    kh = R.choice([20, 40, 80, 100]); tt = R.choice([kh - 10, kh, kh + 20, kh + 40]) if done else None
    lab = "Chưa xong" if done is None else ("Quá hạn" if done > hd else "Đúng hạn")
    rows_s.append([f"CV-{500 + i}", NAMES[i], iso(hd), iso(done) if done else "", kh, tt if tt is not None else ""])
    rows_t.append([f"CV-{500 + i}", NAMES[i], dmy(hd), lab, "" if tt is None else tt - kh, "" if tt is None else round((tt - kh) / kh, 3)])
case("TC6_Dieu-kien-va-tinh-toan", "ĐÚNG HẠN / QUÁ HẠN VÀ CHÊNH LỆCH GIỜ CÔNG",
     ["Mã công việc", "Người phụ trách", "Hạn", "Ngày hoàn thành", "Giờ công kế hoạch", "Giờ công thực tế"], rows_s,
     ["Mã công việc", "Người phụ trách", "Hạn (dd/mm/yyyy)", "Tình trạng hạn (Quá hạn/Đúng hạn/Chưa xong)", "Chênh lệch giờ công", "Tỷ lệ vượt giờ công (số thập phân)"], rows_t,
     validations={"Tình trạng hạn (Quá hạn/Đúng hạn/Chưa xong)": ["Quá hạn", "Đúng hạn", "Chưa xong"]})

# ---------- C7: nguồn tiếng Anh, mẫu tiếng Việt, danh sách cho phép ----------
ST = {"To Do": "Mở", "Doing": "Đang làm", "Done": "Xong"}; PRI = {"Highest": "Rất cao", "High": "Cao", "Low": "Thấp"}
rows_s, rows_t = [], []
for i in range(10):
    s = R.choice(list(ST)); p = R.choice(list(PRI)); cr = D(2026, 11, R.randint(1, 20)); du = cr + dt.timedelta(days=R.randint(3, 14))
    rows_s.append([f"PRJ-{900 + i}", f"Cập nhật màn hình {['đăng nhập', 'thanh toán', 'hồ sơ', 'thông báo', 'báo cáo'][i % 5]}", NAMES[i], NAMES[(i + 3) % 10], s, p, iso(cr), iso(du)])
    rows_t.append([f"PRJ-{900 + i}", rows_s[-1][1], NAMES[i], NAMES[(i + 3) % 10], ST[s], PRI[p], dmy(cr), dmy(du)])
case("TC7_Nguon-tieng-Anh", "PHIẾU CÔNG VIỆC (NGUỒN TIẾNG ANH)",
     ["Ticket ID", "Summary", "Assignee", "Reporter", "Status", "Priority", "Created", "Due"], rows_s,
     ["Mã phiếu", "Tóm tắt", "Người thực hiện", "Người báo cáo", "Trạng thái", "Mức ưu tiên", "Ngày tạo (dd/mm/yyyy)", "Hạn (dd/mm/yyyy)"], rows_t,
     validations={"Trạng thái": list(ST.values()), "Mức ưu tiên": list(PRI.values())})

# ---------- C8: ô nhiều dòng (nhãn theo dòng, mục đánh số) ----------
rows_s, rows_t = [], []
for i in range(10):
    ph = f"09{R.randint(10, 99)}{R.randint(1000000, 9999999)}"; em = f"lienhe{i}@example.vn"
    items = [f"Rà soát hợp đồng {R.randint(1, 9)}", f"Chuẩn bị tài liệu {R.randint(1, 9)}", f"Họp chốt với đối tác {R.randint(1, 9)}"][: R.choice([2, 3])]
    info = f"Tên: {NAMES[i]}\nSĐT: {ph}\nEmail: {em}"; work = "\n".join(f"{k}. {t}" for k, t in enumerate(items, 1))
    rows_s.append([f"KH-{70 + i}", info, work])
    rows_t.append([f"KH-{70 + i}", NAMES[i], ph, em] + items + [""] * (3 - len(items)))
case("TC8_O-nhieu-dong", "THÔNG TIN LIÊN HỆ VÀ VIỆC CẦN LÀM",
     ["Mã KH", "Thông tin liên hệ", "Việc cần làm"], rows_s,
     ["Mã khách hàng", "Người liên hệ", "Số điện thoại", "Email", "Việc 1", "Việc 2", "Việc 3"], rows_t)
# ---------- C9: cột tự sinh (STT, ngày lập báo cáo = hôm nay) + cột lấy thẳng ----------
HOM_NAY = "{HOM_NAY}"   # bộ so sánh đổi thành ngày chạy test (dd/mm/yyyy)
rows_s, rows_t = [], []
for i in range(10):
    code = f"HD-{2000 + i}"; kh = f"Khách hàng {chr(65 + i)}"; val = R.choice([15, 28, 42, 90]) * 1_000_000
    rows_s.append([code, kh, val, R.choice(["Hà Nội", "TP.HCM", "Đà Nẵng"])])
    rows_t.append([i + 1 if i < 2 else i - 1, code, kh, val, rows_s[-1][3], HOM_NAY if i >= 2 else dmy(dt.date.today())])
case("TC9_Cot-tu-sinh", "DANH SÁCH HỢP ĐỒNG (CỘT TỰ SINH)",
     ["Mã hợp đồng", "Khách hàng", "Giá trị", "Khu vực"], rows_s,
     ["STT", "Mã hợp đồng", "Khách hàng", "Giá trị", "Khu vực", "Ngày lập báo cáo (dd/mm/yyyy)"], rows_t)

# ---------- C10: quý / tháng / tuần lấy từ ngày ----------
rows_s, rows_t = [], []
for i in range(10):
    d = D(2026, R.randint(1, 12), R.randint(1, 28)); amt = R.choice([5, 12, 30, 75]) * 1_000_000
    rows_s.append([f"DH-{4000 + i}", iso(d), amt])
    rows_t.append([f"DH-{4000 + i}", dmy(d), f"Q{(d.month - 1) // 3 + 1}/{d.year}", f"{d.month:02d}/{d.year}", f"W{d.isocalendar()[1]}", amt])
case("TC10_Quy-thang-tuan", "DOANH THU THEO KỲ",
     ["Mã đơn", "Ngày đặt", "Giá trị"], rows_s,
     ["Mã đơn", "Ngày đặt (dd/mm/yyyy)", "Quý (Qn/yyyy)", "Tháng (mm/yyyy)", "Tuần (Wnn)", "Giá trị"], rows_t)

# ---------- C11: ghép chuỗi kèm chữ cố định + tách họ / đệm / tên ----------
HO = ["Nguyễn", "Trần", "Lê", "Phạm", "Vũ", "Đỗ", "Hoàng", "Bùi", "Đặng", "Ngô"]; DEM = ["Văn", "Thị", "Minh", "Quốc", "Hải", "Thu", "Ngọc", "Gia", "Anh", "Bảo"]; TEN = ["An", "Bình", "Châu", "Dũng", "Hà", "Khoa", "Lan", "Mai", "Nam", "Phúc"]
rows_s, rows_t = [], []
for i in range(10):
    full = f"{HO[i]} {DEM[(i * 3) % 10]} {TEN[(i * 7) % 10]}"; ma = f"{i + 17:03d}"; ct = ["Mùa Đông Xanh", "Sân Bay Mùa Lễ", "Giao Nhanh Cuối Năm"][i % 3]
    rows_s.append([ma, ct, full])
    rows_t.append([f"KM26-{ma}", f"{ma} - {ct}", full.split()[0], " ".join(full.split()[1:-1]), full.split()[-1]])
case("TC11_Ghep-chuoi-ho-ten", "GHÉP MÃ CHIẾN DỊCH VÀ TÁCH HỌ TÊN",
     ["Mã số", "Tên chiến dịch", "Họ và tên"], rows_s,
     ["Mã chiến dịch", "Chiến dịch (Mã - Tên)", "Họ", "Tên đệm", "Tên"], rows_t, skip_noex=["Mã chiến dịch"])

# ---------- C12: dòng tiêu đề nằm sâu (3 dòng đầu là tiêu đề báo cáo, có ô gộp), dữ liệu có dòng trống xen kẽ ----------
def write_deep(path, heads, rows, sheet="Du lieu"):
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = sheet
    ws.append(["CÔNG TY CỔ PHẦN ABC"]); ws.append(["BÁO CÁO TỔNG HỢP ĐƠN HÀNG THÁNG 11/2026"]); ws.append([f"Đơn vị tính: VND"]); ws.append([])
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(heads)); ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(heads))
    ws.append(heads)
    for r in rows: ws.append(r)
    wb.save(path)

rows_s, rows_t = [], []
for i in range(10):
    d = D(2026, 11, R.randint(1, 28)); v = R.choice([20, 35, 80, 150]) * 1_000_000
    rows_s.append([f"DH-{6000 + i}", NAMES[i], dmy(d), f"{v:,}".replace(",", ".") + " đ"])
    rows_t.append([f"DH-{6000 + i}", NAMES[i], iso(d), v])
d12 = OUT / "TC12_Tieu-de-lech"; d12.mkdir(exist_ok=True)
write_deep(d12 / "TC12_Tieu-de-lech_Input-A.xlsx", ["Mã đơn", "Khách hàng", "Ngày đặt", "Giá trị đơn"], rows_s[2:])
write(d12 / "TC12_Tieu-de-lech_Template-B_KHONG-VI-DU.xlsx", "MẪU BÁO CÁO – ĐƠN HÀNG", ["Mã đơn hàng", "Tên khách hàng", "Ngày đặt (yyyy-mm-dd)", "Giá trị (VND)"], [])
write(d12 / "TC12_Tieu-de-lech_Template-B_CO-VI-DU.xlsx", "MẪU BÁO CÁO – ĐƠN HÀNG (kèm 2 dòng ví dụ)", ["Mã đơn hàng", "Tên khách hàng", "Ngày đặt (yyyy-mm-dd)", "Giá trị (VND)"], rows_t[:2])
write(d12 / "TC12_Tieu-de-lech_Dap-an.xlsx", "ĐÁP ÁN KỲ VỌNG", ["Mã đơn hàng", "Tên khách hàng", "Ngày đặt (yyyy-mm-dd)", "Giá trị (VND)"], rows_t[2:])
print(sorted(p.name for p in OUT.iterdir()))
