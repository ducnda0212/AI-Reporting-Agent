"""AI đọc hiểu giá trị và nối cột (playbook B1–B6), code đo trước và kiểm sau (B0, B4, B7).

Chia việc:
- Code (B0): đọc hết hai file, gói cho AI "gói đọc hiểu": mỗi cột nguồn có THẺ CỘT do code đo trên toàn cột (kiểu, cách viết, nhãn
  trong ô, dấu ngăn chia phần + giá trị từng phần) và 2–4 Ô ĐẦY ĐỦ (không cắt "…"); cột ngắn gửi thêm mọi giá trị khác nhau.
  Kèm 2 dòng mẫu nguyên hàng để AI thấy các cột của cùng một dòng liên quan nhau thế nào. Tên người và email được che.
- AI pha 1 "hiểu cột": nói nghĩa của từng cột nguồn, cách viết giá trị, các phần trong ô; và cột mẫu cần gì (lấy nguyên, tách một phần,
  gộp, tính toán, quy đổi, đổi dạng, không có nguồn). Kết quả lưu vào bộ nhớ hiểu cột (column_knowledge) để lần sau tái dùng.
- AI pha 2 "nối": với MỌI cột mẫu, chọn nguồn + rule (kể cả tính toán, gộp, quy đổi, phân bổ tuần, đổi dạng mã) hoặc tự ghép
  "pipeline" từ các bước an toàn; nêu độ tin cậy và lớp (du_lieu | quy_uoc | khong_biet).
- Code (kiểm): chạy từng đề xuất trên mọi dòng (tỉ lệ ra giá trị, cảnh báo, kiểu ra, có thuộc tập giá trị mẫu không), so với bộ so khớp
  bằng luật làm ý kiến thứ hai, rồi mới quyết định mức ok / wn / bd (B4). AI không tự chấm mình đúng.

File rộng thì chia các cột mẫu thành nhiều lượt theo giới hạn token (CONVERT_AI_CONTEXT_TOKENS, mặc định 32000), chạy song song.
"""
from __future__ import annotations

import json
import unicodedata
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed

from server.app.modules.mapping import ai_matcher
from server.app.modules.mapping import alignment as AL
from server.app.modules.mapping import transforms as T
from server.app.modules.mapping.ai_matcher import OK_AT, WARN_AT, Proposal
from server.app.modules.mapping.convert_run import run as run_mapping
from server.app.modules.mapping.fingerprint import norm_col
from server.app.modules.mapping.profile import distribution, kind_of
from server.app.modules.mapping.rules import all_rules
from server.app.modules.mapping.template_reader import TemplateSchema

from server.app.modules.mapping import column_sense as CS

from . import column_knowledge as KB
from .convert_assist import make_masker, primitive_catalog, profile_template, rule_catalog
from .llm import VllmError, client
from .masking import Masker
from .settings import settings

KINDS = ("copy", "cut_code", "drop_code", "value_map", "date", "empty", "rule", "pipeline", "ai")
NEEDS = ("lay_nguyen", "tach_mot_phan", "gop_nhieu_cot", "tinh_toan", "quy_doi", "doi_dang", "doc_hieu", "khong_co_nguon")
LAYERS = ("du_lieu", "quy_uoc", "khong_biet")
CHARS_PER_TOKEN = 3        # tiếng Việt có dấu: ước lượng thận trọng
INPUT_SHARE = 0.55         # phần context dành cho đầu vào, còn lại cho prompt hệ thống và câu trả lời
MAX_BATCH_COLS = 14        # tối đa số cột mẫu mỗi lượt, để model cỡ vừa không bỏ sót cột


def selfcheck_on() -> bool:
    return os.getenv("CONVERT_AI_SELFCHECK", "1").strip().lower() not in ("0", "false", "no", "off")


def understand_on() -> bool:
    return os.getenv("CONVERT_AI_UNDERSTAND", "1").strip().lower() not in ("0", "false", "no", "off")


def context_tokens() -> int:
    try:
        return max(4000, int(os.getenv("CONVERT_AI_CONTEXT_TOKENS", "32000")))
    except ValueError:
        return 32000


UNDERSTAND_SYSTEM = """Bạn là chuyên viên dữ liệu đọc hiểu hai bảng: "cot_nguon" (file dữ liệu) và "cot_mau" (mẫu báo cáo cần điền).
Code đã gửi cho mỗi cột nguồn: "the_cot" (code đo trên TOÀN cột: kiểu, cách viết ngày/tiền, nhãn trong ô như "[Mô tả]:", dấu ngăn chia ô
thành các phần cố định kèm giá trị của từng phần, hình dạng mã), "o_day_du" (2–4 ô NGUYÊN VĂN, không bị cắt) và có thể "tat_ca_gia_tri".
"dong_mau" là vài dòng nguyên hàng. Tên người đã thay bằng [Người n], email bằng [email]. "da_biet" là điều đã hiểu ở lần trước (nếu có).

Nhiệm vụ: chỉ cần đọc 2–4 ô là đủ hiểu cách viết của cả cột. Với từng cột:
- cột nguồn: "y_nghia" (cột này nói về điều gì, một câu), "cach_viet" (quy chuẩn viết giá trị: định dạng, nhãn, dấu ngăn, đơn vị, mã),
  "cac_phan": nếu một ô chứa nhiều thông tin thì liệt kê từng phần: tên phần theo nghĩa (ví dụ "khu vực", "hạng mục", "mô tả", "tác động")
  và "cach_lay" (theo nhãn nào / dấu ngăn nào phần thứ mấy / mẫu nào).
- cột mẫu: "y_nghia" (cột báo cáo này muốn giá trị gì), "can" (một trong: lay_nguyen | tach_mot_phan | gop_nhieu_cot | tinh_toan | quy_doi |
  doi_dang | doc_hieu | khong_co_nguon), "cach_lam" (lấy từ cột/phần nào; nếu tính thì công thức bằng lời, ví dụ "Ngày xử lý xong − Hạn SLA, tính theo
  ngày; dòng chưa xong để trống"), "vi_du_y" nếu mẫu có "vi_du" thì nói khuôn của ví dụ (ví dụ "HCM / APP #0098 = vùng / mảng #số").
Tên cột mẫu dạng "Số ngày…", "Còn lại…", "Tỷ lệ…", "%…" thường là TÍNH TOÁN từ các cột nguồn, không phải lấy nguyên một cột.
Cột mẫu cần ĐỌC HIỂU chữ tự do của dòng (phân loại chủ đề / mức độ / cảm xúc, tóm tắt phản hồi, rút ý chính, tên có "(AI)") mà nguồn
có cột chữ tự do (bình luận, phản hồi, mô tả) thì can = doc_hieu, KHÔNG phải khong_co_nguon.
Không bịa: không thấy nguồn thì can = khong_co_nguon. Trả về đúng một JSON theo schema."""

UNDERSTAND_SCHEMA = {
    "type": "object",
    "properties": {
        "cot_nguon": {"type": "array", "items": {"type": "object", "properties": {
            "ten": {"type": "string"}, "y_nghia": {"type": "string"}, "cach_viet": {"type": "string"},
            "cac_phan": {"type": "array", "items": {"type": "object", "properties": {"ten_phan": {"type": "string"}, "cach_lay": {"type": "string"}},
                                                     "required": ["ten_phan", "cach_lay"]}},
        }, "required": ["ten", "y_nghia", "cach_viet", "cac_phan"]}},
        "cot_mau": {"type": "array", "items": {"type": "object", "properties": {
            "ten": {"type": "string"}, "y_nghia": {"type": "string"}, "can": {"type": "string", "enum": list(NEEDS)},
            "cach_lam": {"type": "string"}, "vi_du_y": {"type": "string"},
        }, "required": ["ten", "y_nghia", "can", "cach_lam", "vi_du_y"]}},
    },
    "required": ["cot_nguon", "cot_mau"],
}

SYSTEM = """Bạn là kỹ sư ánh xạ dữ liệu. Nhiệm vụ: với MỖI cột trong "cot_mau", chỉ ra lấy giá trị từ đâu trong "cot_nguon" và bằng cách nào,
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
  Cột mẫu có "cho_phep" (danh sách chọn có sẵn) mà giá trị nguồn KHÁC danh sách đó (tiếng Anh, mã số 1/2/3, Y/N) thì phải ĐỔI sang đúng
  nhãn trong "cho_phep" bằng value_map hoặc quy-doi-danh-muc; KHÔNG copy nguyên. "goi_y_tieu_de" trên cột mẫu là điều tên cột đã nói
  (đơn vị, dạng ngày, danh sách nhãn): làm theo.
- rule: một rule trong thu_vien_rule, ghi "rule" = rule_id và "args" = tham số. Hay dùng:
  · tach-theo-nhan (nhan = "Tác động"…) khi ô có nhiều phần mở đầu bằng nhãn, kể cả nhãn nằm giữa dòng "[Mô tả]: … [Tác động]: …";
  · tach-theo-dau (dau, phan đếm từ 1) khi ô chia phần bằng dấu cố định "Miền Bắc | Đặt xe 4 bánh";
  · quy-doi-danh-muc khi nhãn trạng thái/mức độ tiếng Anh (Open, In Progress, Critical…) cần nhãn tiếng Việt chuẩn; mẫu có ví dụ/tập
    cho phép khác thì truyền "bang" = "từ=>thành; …"; giá trị lạ giữ nguyên;
  · gop-nhieu-cot (sources ≥2, dau = ", ") để gộp người xử lý + người hỗ trợ… (tự bỏ trùng);
  · tinh-toan (sources theo thứ tự {0},{1}…, bieu_thuc): số ngày trễ = "{0} - {1}" với {0} = ngày xong, {1} = hạn; số ngày còn lại =
    "{0} - today"; còn lại = "{0} - {1}"; tỷ lệ = "{1} / {0}" (ra số thập phân 0.75, KHÔNG nhân 100 trừ khi ví dụ mẫu là 75; cột "(%)" thường là số thập phân hiển thị dạng %);
    tiền "200.000.000 đ" và ngày ở mọi dạng code tự đọc được; thiếu một vế thì code để trống. Biểu thức có thêm max/min/abs/round.
    ĐỪNG tự cắt số âm về 0 (max(0, …)) chỉ vì nghĩa tên cột (ví dụ "trễ" không âm): giữ phép trừ thuần, trừ khi "vi_du" của mẫu cho thấy
    đã cắt về 0. Số âm = xong sớm hơn hạn, vẫn là thông tin thật; cần cắt thì người dùng quyết;
  · gan-nhan-dieu-kien (dieu_kien, neu_dung, neu_sai, khi_thieu) để gắn nhãn Quá hạn/Đúng hạn…: khi tên cột mẫu hoặc "cho_phep" liệt kê
    các nhãn ("Tình trạng hạn (Quá hạn/Đúng hạn/Chưa xong)") thì cột là NHÃN, không phải số ngày: dieu_kien = "{0} > {1}" ({0} = ngày
    xong, {1} = hạn), neu_dung = nhãn trễ, neu_sai = nhãn đúng hạn, khi_thieu = nhãn khi chưa có ngày xong;
  · chuan-hoa-so khi cột mẫu là số/tiền mà nguồn viết "200.000.000 đ";
  · chuan-hoa-chu (kieu = viet_hoa_dau_tu | thuong | hoa) khi chỉ đổi kiểu chữ: tên viết HOA → Nguyễn Văn An, email → chữ thường;
  · chuan-hoa-sdt khi số điện thoại viết nhiều kiểu (dấu cách, gạch, +84) cần một dạng 10 số;
  · Nguồn viết không đồng nhất mà cột mẫu là loại chuẩn (họ tên, email, số điện thoại) thì chuẩn hóa dù mẫu không có ví dụ: the_cot có
    "kieu_chu" = viết HOA toàn bộ (tên → chuan-hoa-chu kieu=viet_hoa_dau_tu), email "[EMAIL: có chữ hoa]" hoặc kieu_chu có chữ hoa
    (→ chuan-hoa-chu kieu=thuong), "so_dien_thoai_nhieu_kieu" (→ chuan-hoa-sdt). Mẫu không có ví dụ để kiểm thì lop = quy_uoc, tin_cay ≤ 0.8;
  · tach-theo-ngoac (vi_tri = 1 phần trước ngoặc, 2 phần trong ngoặc) cho ô "Tên (Phòng Kỹ thuật)"; KHÔNG dùng lay-theo-mau cho việc này;
  · phan-bo-theo-tuan (ky = W1..W4) cho nhật ký gắn nhãn tuần;
  · doi-dang-ma (mau = regex có nhóm, khuon dùng {1},{2}…) khi mẫu có ví dụ cho thấy một dạng viết lại của mã nguồn
    ("GSM-HN-APP-2026-0142 (Khẩn)" → "HN / APP #0142"). KHÔNG có ví dụ mẫu thì không tự bịa khuôn: để trống, lop = khong_biet,
    ly_do = "cần một dòng ví dụ của mẫu".
- pipeline: khi không rule nào vừa, ghép "steps" từ buoc_an_toan, mỗi bước {op, args:[{name, value}]} (ví dụ tách theo "|" lấy phần 2 rồi
  quy đổi). Chỉ dùng op có trong buoc_an_toan.
- pipeline nhiều nhánh: "calc" tính trước (vd trung bình ba điểm "({0}+{1}+{2})/3") rồi "case" gắn nhãn theo ngưỡng với {x} = kết quả
  vừa tính: cases = "{x} >= 4.5 => Hài lòng cao; {x} >= 3.5 => Bình thường", other = "Cần xử lý gấp". "if" chỉ có HAI nhánh.
- ai: cột cần ĐỌC HIỂU nội dung chữ tự do của từng dòng mà không quy tắc cố định nào làm được: phân loại chủ đề / vấn đề / cảm xúc
  từ bình luận, tóm tắt phản hồi, rút ý chính, cột mẫu có chữ "(AI)". "sources" = các cột chữ cần đọc (bình luận, mô tả…), "args":
  task = phan_loai | tom_tat | trich_y; nhan = các nhãn cách nhau ";" (phan_loai: lấy từ "cho_phep" / "vi_du" của mẫu nếu có, không có thì
  để trống cho code tự đặt bộ nhãn chung); nhieu_nhan = "có" nếu một dòng được nhiều nhãn; huong_dan = một câu nói rõ cần gì
  (vd "vấn đề chính khách phàn nàn: tài xế, ứng dụng, giá, xe…"). Code sẽ cho V-LLM đọc từng dòng và điền. KHÔNG dùng ai khi copy / rule /
  pipeline làm được (điểm số → nhãn theo ngưỡng là pipeline calc + case, không phải ai). Đừng để trống cột "(AI)" khi nguồn có chữ để đọc.
- empty: không có nguồn.

Quy tắc chấm (playbook B1–B6): bằng chứng giá trị thắng tên; "tin_cay" ≥0.85 chỉ khi giá trị khớp rõ và cách lấy chạy được trên mọi dòng;
0.5–0.85 khi hợp lý nhưng còn nghi; <0.5 thì để trống. Hai ứng viên ngang nhau: chọn một, lop = "quy_uoc", ghi "ung_vien_khac".
Không bịa giá trị, không điền "N/A", không lấy đại một cột.

Bắt buộc: đúng một mục cho MỖI cột trong cot_mau, chép đúng tên cột (cả mẫu lẫn nguồn). "ly_do": một câu nêu giá trị đã thấy
(ví dụ "ô Chi tiết sự cố có nhãn [Tác động]: ở 8/8 dòng", "Ghi chú phân loại gốc = 'Miền Bắc | Đặt xe 4 bánh', phần 1 là vùng").
Trả về đúng một đối tượng JSON theo schema."""

SCHEMA = {
    "type": "object",
    "properties": {"cot": {"type": "array", "items": {"type": "object", "properties": {
        "target": {"type": "string"}, "source": {"type": "string"},
        "sources": {"type": "array", "items": {"type": "string"}},
        "kind": {"type": "string", "enum": list(KINDS)},
        "rule": {"type": "string"},
        "args": {"type": "array", "items": {"type": "object", "properties": {"name": {"type": "string"}, "value": {"type": "string"}}, "required": ["name", "value"]}},
        "table": {"type": "array", "items": {"type": "object", "properties": {"from": {"type": "string"}, "to": {"type": "string"}}, "required": ["from", "to"]}},
        "fmt": {"type": "string"},
        "steps": {"type": "array", "items": {"type": "object", "properties": {
            "op": {"type": "string"},
            "args": {"type": "array", "items": {"type": "object", "properties": {"name": {"type": "string"}, "value": {"type": "string"}}, "required": ["name", "value"]}},
        }, "required": ["op", "args"]}},
        "tin_cay": {"type": "number"},
        "lop": {"type": "string", "enum": list(LAYERS)},
        "ung_vien_khac": {"type": "string"},
        "ly_do": {"type": "string"},
    }, "required": ["target", "source", "sources", "kind", "rule", "args", "table", "fmt", "steps", "tin_cay", "lop", "ung_vien_khac", "ly_do"]}}},
    "required": ["cot"],
}


CHECK_SYSTEM = """Bạn là người duyệt báo cáo. Code đã nối các cột mẫu và CHẠY THẬT; mỗi cột trong "cot" có "cach_dang_lam" và "ket_qua"
(vài dòng: "nguon" = ô nguồn, "ra" = giá trị đã điền), có thể kèm "y_nghia", "vi_du_mau" (giá trị người làm báo cáo điền tay = đáp án mẫu),
"cho_phep". Nhiệm vụ: đọc kết quả như người dùng sẽ đọc và bắt lỗi SAI NGHĨA mà code không đo được:
- lấy nhầm cột (ra tên người ở cột "Kênh", ra ngày ở cột "Mã"), tách sai phần, thiếu / thừa một phần so với vi_du_mau;
- nhãn sai so với nội dung (phân loại "Tài xế" cho bình luận về ứng dụng), tóm tắt lệch ý / bịa thêm;
- tính sai công thức (đảo vế, sai đơn vị, tỷ lệ nhân 100 khi mẫu là số thập phân), ngưỡng gắn nhãn sai;
- cột để trống ("ket_qua" rỗng) trong khi cot_nguon_ten có cột hợp lý.
Mỗi cột trả một mục: "dat" = true nếu ổn. Không ổn thì "van_de" (một câu nêu dòng và giá trị cụ thể) và nếu sửa được thì "co_sua" = true và
điền cách nối mới (source, sources, kind, rule, args, table, fmt, steps, tin_cay, lop, ly_do) theo đúng quy ước của thu_vien_rule /
buoc_an_toan như lúc nối. Không chắc là sai thì coi như dat = true: đừng sửa cái đang đúng. Chép đúng tên cột. Trả về đúng JSON theo schema."""

_ITEM = SCHEMA["properties"]["cot"]["items"]
CHECK_SCHEMA = {"type": "object", "properties": {"cot": {"type": "array", "items": {"type": "object", "properties": {
    **_ITEM["properties"], "dat": {"type": "boolean"}, "van_de": {"type": "string"}, "co_sua": {"type": "boolean"}},
    "required": ["target", "dat", "van_de", "co_sua", *[k for k in _ITEM["required"] if k != "target"]]}}}, "required": ["cot"]}
CHECK_ROWS = 8
CHECK_BATCH = 12


def _check_rows(records: list[dict], srcs: list[str]) -> list[int]:
    """Các dòng để AI soát: dòng có dữ liệu ở cột nguồn, ưu tiên giá trị khác nhau (thấy được nhiều kiểu ô)."""
    seen, out = set(), []
    for i, r in enumerate(records):
        key = tuple((r.get(s) or "").strip() for s in srcs)
        if any(key) and key not in seen:
            seen.add(key)
            out.append(i)
        if len(out) >= CHECK_ROWS:
            break
    return out


def check_pack(props: list[Proposal], tpl: TemplateSchema, headers: list[str], records: list[dict], masker: Masker, understood: dict | None) -> list[dict]:
    """Gói kết quả THẬT của từng cột cho AI soát (đã che tên người, email)."""
    from server.app.modules.mapping.convert_run import AI_PREVIEW_ROWS, _convert
    cols = {c.name: c for c in tpl.columns}
    meaning = {c.get("ten"): c.get("y_nghia") for c in (understood or {}).get("cot_mau", []) if isinstance(c, dict)}
    out = []
    for p in props:
        kind = (p.transform or {}).get("kind", "copy")
        if kind in ("const", "auto"):
            continue
        col = cols.get(p.target)
        srcs = p.sources or ([p.source] if p.source else [])
        d: dict = {"ten": p.target, "nguon": srcs, "cach_dang_lam": HOW.get(kind, kind) if kind != "rule" else f"rule {p.transform.get('rule')}",
                   "chi_tiet": masker.mask(json.dumps({k: v for k, v in (p.transform or {}).items() if k not in ("examples", "target")}, ensure_ascii=False)[:300])}
        if meaning.get(p.target):
            d["y_nghia"] = meaning[p.target]
        if col is not None and AL._usable(col.examples or []):
            d["vi_du_mau"] = [masker.mask(_clip(e, 120)) for e in AL._usable(col.examples)[:3]]
        if col is not None and col.allowed:
            d["cho_phep"] = [masker.mask(_clip(v, 40)) for v in col.allowed[:12]]
        if srcs and kind != "empty":
            idx = _check_rows(records, srcs)
            try:
                _st, matrix = _convert(headers, [records[i] for i in idx], [{"target": p.target, "source": p.source, "sources": p.sources or None, "transform": p.transform}], ai_limit=AI_PREVIEW_ROWS)
            except ValueError:
                continue
            d["ket_qua"] = [{"dong": i + 1, "nguon": masker.mask(_clip(" | ".join((records[i].get(s) or "").strip() for s in srcs), 220)), "ra": masker.mask(_clip(matrix[k][0], 160))}
                            for k, i in enumerate(idx)]
        else:
            d["ket_qua"] = []
        out.append(d)
    return out


def self_check(props: list[Proposal], tpl: TemplateSchema, headers: list[str], records: list[dict], by_rule: dict[str, Proposal], masker: Masker,
               understood: dict | None = None, emit=None) -> tuple[list[Proposal], dict]:
    """B7+: AI đọc kết quả thật (vài dòng mỗi cột) như người dùng, bắt lỗi sai nghĩa. Cách sửa của AI lại đi qua decide() (chạy thật, chấm
    lại); chỉ nhận khi chạy đạt và ra khác cách cũ. Cột bị nghi mà không sửa được thì không còn là "Chắc chắn"."""
    import copy
    emit = emit or (lambda _e: None)
    pack = check_pack(props, tpl, headers, records, masker, understood)
    stats = {"checked": len(pack), "fixed": [], "flagged": [], "errors": []}
    if not pack:
        return props, stats
    emit({"e": "ai", "phase": "tu_kiem", "batches": 1, "total": len(pack)})
    verdicts: dict[str, dict] = {}
    t_fold = {norm_col(t): t for t in tpl.names}
    for b in range(0, len(pack), CHECK_BATCH):
        part = pack[b:b + CHECK_BATCH]
        payload = {"cot": part, "cot_nguon_ten": headers, "thu_vien_rule": rule_catalog(), "buoc_an_toan": primitive_catalog(), "so_dong": len(records)}
        try:
            res = client.chat_json([{"role": "system", "content": CHECK_SYSTEM}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
                                   CHECK_SCHEMA, max_tokens=min(8000, 600 + 260 * len(part)), model=settings.agent_model, repair=True, temperature=0.0)
        except VllmError as e:
            stats["errors"].append(_err(e))
            continue
        for it in (res.get("data") or {}).get("cot") or []:
            if isinstance(it, dict):
                t = it.get("target") if it.get("target") in tpl.names else t_fold.get(norm_col(str(it.get("target") or "")))
                if t:
                    verdicts[t] = it
    cols = {c.name: c for c in tpl.columns}
    out = []
    for p in props:
        v = verdicts.get(p.target)
        if not v or v.get("dat") is not False:
            out.append(p)
            continue
        problem = masker.unmask(str(v.get("van_de") or "")).strip()[:240] or "AI tự kiểm thấy kết quả chưa đúng nghĩa"
        fixed = None
        if v.get("co_sua") and p.target in cols:
            cand = decide({k: v.get(k) for k in _ITEM["properties"]}, cols[p.target], headers, records, copy.deepcopy(by_rule[p.target]), masker)
            changed = (cand.source, cand.sources, cand.transform) != (p.source, p.sources, p.transform)
            if cand.level in ("ok", "wn") and changed and cand.transform.get("kind") != "empty":
                fixed = cand
        if fixed is not None:
            was = ", ".join(p.sources or ([p.source] if p.source else [])) or "để trống"
            fixed.reason = f"AI tự kiểm đã sửa ({problem}); " + fixed.reason
            fixed.evidence = [f"AI tự kiểm: {problem}", f"Cách cũ: {was} · {HOW.get(p.transform.get('kind'), p.transform.get('kind'))}"] + fixed.evidence
            stats["fixed"].append(p.target)
            out.append(fixed)
            emit(match_event(fixed))
            continue
        if p.level == "ok":
            p.level = "wn"
            p.score = min(p.score, OK_AT - 0.01)
        p.reason = (p.reason + f"; AI tự kiểm nghi: {problem}")[:600]
        p.evidence = list(p.evidence) + [f"AI tự kiểm nghi: {problem}"]
        stats["flagged"].append(p.target)
        out.append(p)
    emit({"e": "selfcheck", "checked": len(pack), "fixed": len(stats["fixed"]), "flagged": len(stats["flagged"])})
    return out, stats


# ---------------- gói đọc hiểu (B0 → đầu vào cho B1–B2) ----------------

def _clip(v: str, n: int) -> str:
    v = re.sub(r"\s+", " ", v).strip()
    return v if len(v) <= n else v[:n] + "…"


def _tokens(obj) -> int:
    return len(json.dumps(obj, ensure_ascii=False)) // CHARS_PER_TOKEN + 1


def _representative(vals: list[str], k: int) -> list[str]:
    """k ô khác nhau trải đều theo độ dài (ngắn, vừa, dài), để AI thấy cả dạng thường gặp lẫn dạng lạ."""
    uniq = sorted(dict.fromkeys(vals), key=len)
    if len(uniq) <= k:
        return uniq
    step = (len(uniq) - 1) / (k - 1)
    return [uniq[round(i * step)] for i in range(k)]


FULL_ROWS = (4, 3, 2, 2)        # số ô đầy đủ mỗi cột theo level
FULL_CAP = (1500, 900, 500, 260)  # ô dài hơn thế mới bị cắt (ghi rõ còn bao nhiêu ký tự), level 0 gần như không cắt
SAMPLE_ROWS = (2, 2, 1, 1)


def _full(v: str, cap: int) -> str:
    v = v.strip()
    return v if len(v) <= cap else v[:cap] + f" [còn {len(v) - cap} ký tự]"


def _mask_card(card: dict, masker: Masker) -> dict:
    out = dict(card)
    if "chia_phan" in out:
        cp = dict(out["chia_phan"])
        cp["phan"] = [{**ph, "gia_tri": [masker.mask(v) for v in ph["gia_tri"]]} for ph in cp["phan"]]
        out["chia_phan"] = cp
    return out


def _full_cells(vals: list[str], k: int) -> list[str]:
    """k ô khác nhau để AI đọc nguyên văn: các ô đầu (dạng thường gặp) + ô dài nhất + ô ngắn nhất (dạng lạ, thiếu phần)."""
    uniq = list(dict.fromkeys(v for v in vals if v))
    if len(uniq) <= k:
        return uniq
    pick = uniq[: max(1, k - 2)] + [max(uniq, key=len), min(uniq, key=len)]
    return list(dict.fromkeys(pick))[:k]


def reading_pack(headers: list[str], records: list[dict], masker: Masker, level: int = 0) -> list[dict]:
    """level 0 = đầy đủ nhất; mỗi level cao hơn gửi ít giá trị hơn, dùng khi gói vượt giới hạn context."""
    short_max = (60, 30, 15, 8)[level]
    out = []
    for h in headers:
        vals_all = [(r.get(h) or "").strip() for r in records]
        vals = [v for v in vals_all if v]
        dist = distribution(vals)
        d: dict = {"ten": h, "co_du_lieu": f"{len(vals)}/{len(records)}", "so_gia_tri_khac_nhau": len(dist),
                   "the_cot": _mask_card(CS.column_card(h, vals_all), masker)}
        avg = sum(map(len, vals)) / len(vals) if vals else 0
        if vals and avg <= 80 and len(dist) <= short_max:
            d["tat_ca_gia_tri"] = [[masker.mask(v), n] for v, n in dist]
        if vals and "tat_ca_gia_tri" not in d:
            d["o_day_du"] = [masker.mask(_full(v, FULL_CAP[level])) for v in _full_cells(vals, FULL_ROWS[level])]
        out.append(d)
    return out


def sample_rows(headers: list[str], records: list[dict], masker: Masker, level: int = 0) -> list[dict]:
    """Vài dòng NGUYÊN HÀNG (dòng có nhiều ô nhất trước) để AI thấy các cột của cùng một dòng liên quan nhau (ngày xong vs hạn, duyệt vs đã chi)."""
    rows = sorted(records, key=lambda r: -sum(1 for h in headers if (r.get(h) or "").strip()))[: SAMPLE_ROWS[level]]
    return [{h: masker.mask(_full(r.get(h) or "", FULL_CAP[level] // 2)) for h in headers if (r.get(h) or "").strip()} for r in rows]


def _hints(col, headers: list[str], records: list[dict], masker: Masker) -> list[dict]:
    """Code gióng ví dụ của cột mẫu vào từng cột nguồn: những cột có ví dụ xuất hiện (nguyên ô, đầu ô, sau mã)."""
    out = []
    for h in headers:
        a = AL.align(col.examples, [(r.get(h) or "") for r in records])
        if a:
            d = {"cot_nguon": h, "cach": a.mode, "khop": f"{a.hit}/{a.total} vi du", "o_minh_hoa": masker.mask(_clip(a.cell, 80))}
            if a.regex:
                d["regex_ma"] = a.regex
            out.append((a.score, d))
    return [d for _, d in sorted(out, key=lambda x: -x[0])[:3]]


def _code_hint(p: Proposal, records: list[dict], masker: Masker) -> list[dict]:
    """Ứng viên của bộ so khớp bằng luật đã chạy thử: AI thấy luôn cách lấy + giá trị ra, đúng thì dùng lại."""
    out = []
    for i, c in enumerate((p.candidates or [])[:2]):
        if c.get("score", 0) < (0.45 if i == 0 else 0.6):  # ứng viên thứ hai chỉ gửi khi đủ mạnh, tránh nhiễu
            continue
        tf = c.get("transform") or {"kind": "copy"}
        srcs = c.get("sources") or [c["source"]]
        outs = []
        for r in records[:40]:
            vals = [(r.get(s) or "").strip() for s in srcs]
            if any(vals):
                v = T.apply(tf.get("kind", "copy"), vals, tf).value
                if v and v not in outs:
                    outs.append(v)
            if len(outs) >= 3:
                break
        d = {"nguon": srcs, "cach": tf.get("kind") + (f":{tf['rule']}" if tf.get("rule") else ""), "ra_thu": [masker.mask(_clip(v, 80)) for v in outs]}
        if tf.get("args"):
            d["args"] = tf["args"]
        out.append(d)
    return out


def _template_pack(tpl: TemplateSchema, masker: Masker, headers: list[str] | None = None, records: list[dict] | None = None,
                   rule_props: list[Proposal] | None = None) -> list[dict]:
    pack = profile_template(tpl, masker)
    by = {p.target: p for p in rule_props or []}
    for d, col in zip(pack, tpl.columns):
        hh = CS.header_hints(col.name)
        if hh:
            d["goi_y_tieu_de"] = hh
    if headers is not None:
        for d, col in zip(pack, tpl.columns):
            if col.examples:
                hints = _hints(col, headers, records or [], masker)
                if hints:
                    d["goi_y_cat"] = hints
            if col.name in by:
                ch = _code_hint(by[col.name], records or [], masker)
                if ch:
                    d["goi_y_code"] = ch
    return pack


def plan_batches(src_pack_tokens: int, tpl_pack: list[dict], budget: int) -> list[list[dict]]:
    """Chia cột mẫu thành các lượt: mỗi lượt = toàn bộ gói nguồn + một nhóm cột mẫu vừa giới hạn."""
    room = max(budget - src_pack_tokens, 150)
    batches, cur, used = [], [], 0
    for c in tpl_pack:
        t = _tokens(c)
        if cur and (used + t > room or len(cur) >= MAX_BATCH_COLS):
            batches.append(cur)
            cur, used = [], 0
        cur.append(c)
        used += t
    if cur:
        batches.append(cur)
    return batches


# ---------------- kiểm bằng code (B4) ----------------

def _transform(c: dict, allowed: list[str], masker: Masker) -> dict | None:
    kind = c.get("kind")
    if kind == "rule":
        rule = all_rules().get(str(c.get("rule") or "").strip())
        if rule is None:
            return None
        names = {p["name"] for p in rule.params}
        args = {str(a.get("name")): masker.unmask(str(a.get("value"))) for a in c.get("args") or []
                if isinstance(a, dict) and a.get("name") in names and a.get("value") not in (None, "")}
        return {"kind": "rule", "rule": rule.rule_id, "args": args}
    if kind == "value_map":
        ok = set(allowed)
        table = {masker.unmask(p["from"]): masker.unmask(p["to"]) for p in c.get("table") or []
                 if isinstance(p, dict) and p.get("from") and p.get("to") and (not ok or masker.unmask(p["to"]) in ok)}
        return {"kind": kind, "table": table} if table else None
    if kind == "date":
        fmt = (c.get("fmt") or "").strip()
        return {"kind": kind, "fmt": fmt} if "%" in fmt else {"kind": kind}
    if kind == "pipeline":
        from server.app.modules.mapping.rules.engine import RuleError, check_pipeline
        steps = []
        for st in c.get("steps") or []:
            if not isinstance(st, dict) or not st.get("op"):
                continue
            step = {"op": str(st["op"]).strip()}
            raw = st.get("args") or []
            pairs = raw.items() if isinstance(raw, dict) else ((a.get("name"), a.get("value")) for a in raw if isinstance(a, dict))
            for k, v in pairs:
                if k and k != "op" and v not in (None, ""):
                    step[str(k)] = masker.unmask(str(v))
            steps.append(step)
        try:
            check_pipeline(steps)
        except RuleError:
            return None
        return {"kind": "pipeline", "steps": steps}
    if kind == "ai":
        raw = c.get("args") or []
        pairs = raw.items() if isinstance(raw, dict) else ((a.get("name"), a.get("value")) for a in raw if isinstance(a, dict))
        a = {str(k): masker.unmask(str(v)) for k, v in pairs if k and v not in (None, "")}
        task = a.get("task") if a.get("task") in ("phan_loai", "tom_tat", "trich_y") else ("phan_loai" if a.get("nhan") else "tom_tat")
        labels = [x.strip() for x in re.split(r"\s*[;\n|]\s*", a.get("nhan", "")) if x.strip()] or (list(allowed) if task == "phan_loai" else [])
        many = str(a.get("nhieu_nhan", "")).strip().lower() in ("có", "co", "true", "1", "yes")
        return {"kind": "ai", "task": task, "labels": labels[:12], "guide": a.get("huong_dan", "")[:400], "many": many}
    if kind in ("copy", "cut_code", "drop_code", "empty"):
        return {"kind": kind}
    return None


_MULTI_OPS = {"take", "concat", "coalesce", "calc", "if", "case"}


def multi_ok(tf: dict) -> bool:
    """Phép đổi này dùng được nhiều cột nguồn (n:1): rule n:1, hoặc pipeline có bước đọc nhiều ô."""
    if tf.get("kind") == "rule":
        r = all_rules().get(tf.get("rule") or "")
        return bool(r and r.cardinality == "n:1")
    if tf.get("kind") == "pipeline":
        return any(st.get("op") in _MULTI_OPS for st in tf.get("steps") or [])
    return tf.get("kind") == "ai"  # AI đọc nhiều cột chữ cùng lúc (tiêu đề + bình luận…)


_DATE_NAME = re.compile(r"\b(ngày|ngay|date|hạn|han|deadline|due)\b", re.I)


def _expects_date(col) -> bool:
    if CS.target_intent(col.name).get("tinh"):
        return False  # "Số ngày trễ", "Số ngày còn lại": kết quả là SỐ ngày, không phải ngày
    return col.kind == "date" or (col.kind == "text" and not col.allowed and not col.dist and bool(_DATE_NAME.search(col.name)))


def check_run(headers: list[str], records: list[dict], target_col, src: str, sources: list[str], tf: dict) -> dict:
    """Chạy đề xuất trên MỌI dòng và đo: bao nhiêu dòng nguồn có dữ liệu ra được giá trị, bao nhiêu cảnh báo, kiểu ra có đúng kiểu mẫu,
    giá trị ra có thuộc tập giá trị mẫu không. Trả về các số đo và hệ số phạt (1.0 = sạch)."""
    srcs = sources or [src]
    if tf.get("kind") == "ai":
        return check_ai(headers, records, target_col, src, sources, tf)
    need_all = len(srcs) > 1 and _computes(tf)  # tính từ nhiều cột: dòng thiếu một vế để trống là ĐÚNG (chưa có ngày xong…)
    have = sum(1 for r in records if (all if need_all else any)((r.get(s) or "").strip() for s in srcs))
    col = run_mapping(headers, records, [{"target": target_col.name, "source": src, "sources": sources or None, "transform": tf}])["columns"][0]
    outs, same = [], 0
    for r in records:
        vals = [(r.get(s) or "").strip() for s in srcs]
        if any(vals):
            v = T.apply(tf["kind"], vals, tf).value
            if v:
                outs.append(v)
                same += len(vals) == 1 and v == vals[0]
    m = {"have": have, "filled": col["filled"], "warn": col["warn_count"], "rows": len(records), "preview": col["preview"]}
    factor, notes = 1.0, []
    if have == 0:
        return {**m, "factor": 0.0, "notes": ["cột nguồn không có dữ liệu nào"]}
    yield_ = col["filled"] / have
    if yield_ < 0.5 and not (_optional_part(tf) and col["filled"] >= 2):  # mục chỉ có ở vài dòng (vd mục 3 trong danh sách 2–3 việc): ít dòng có là đúng
        factor *= 0.5
        notes.append(f"chỉ {col['filled']}/{have} dòng có dữ liệu ra được giá trị")
    elif yield_ < 0.9 and _optional_part(tf) and (yield_ >= 0.75 or col["filled"] >= 2):
        notes.append(f"{have - col['filled']} dòng không có phần này nên để trống")
    elif yield_ < 0.9 and not tf.get("code_re"):  # mã học từ ví dụ mẫu: dòng không có mã (vd dòng epic) để trống là đúng
        factor *= 0.85
        notes.append(f"{col['filled']}/{have} dòng ra được giá trị")
    cut_ops = {"split", "namepart", "regex", "section", "after_label", "reformat", "datepart"}
    if tf.get("kind") == "pipeline" and len(outs) >= 2 and same / len(outs) >= 0.9 and any(st.get("op") in cut_ops for st in tf.get("steps") or []):
        factor *= 0.5  # cách tách/cắt mà kết quả giống hệt ô nguồn: bước đó không có tác dụng (vd tách theo dấu cách nhưng ra nguyên họ tên)
        notes.append("kết quả giống hệt ô nguồn, bước tách/cắt không có tác dụng")
    warn_n = 0 if tf.get("code_re") else col["warn_count"]  # mã học từ ví dụ mẫu: dòng không có mã để trống là đúng, không phạt
    if warn_n and col["warn_count"] <= have - col["filled"] and _optional_part(tf):
        warn_n = 0  # dòng thiếu nhãn/phần thì để trống kèm cảnh báo nhẹ (Rule-01): đã tính ở tỉ lệ ra giá trị, không phạt hai lần
    if warn_n:
        rate = warn_n / have
        factor *= 0.6 if rate > 0.2 else 0.85
        notes.append(f"{col['warn_count']} dòng bị cảnh báo khi đổi")
    ex = AL._usable(target_col.examples) if getattr(target_col, "examples", None) else []
    if outs and len(ex) >= 2 and not target_col.allowed:
        got = {AL.norm(v) for v in outs}
        reproduced = sum(1 for e in ex if AL.norm(e) in got)
        m["ex_hit"] = f"{reproduced}/{len(ex)}"
        shape_hit = AL.shape_overlap(ex, outs)
        m["ex_shape"] = round(shape_hit, 2)
        if reproduced == 0 and AL.codelike(ex) and shape_hit == 0:
            factor *= 0.5
            notes.append("giá trị ra khác hẳn dạng ví dụ của mẫu")
        elif reproduced == 0 and shape_hit == 0 and max(map(len, ex)) <= 30 and all(any(ch.isdigit() for ch in e) for e in ex):  # chỉ mã/số có khuôn
            factor *= 0.7
            notes.append("giá trị ra không cùng dạng với ví dụ của mẫu")
    if outs and _expects_date(target_col):
        ok = sum(1 for v in outs if T._parse_date(v) is not None) / len(outs)
        if ok < 0.9:
            factor *= 0.5
            notes.append(f"chỉ {round(ok * 100)}% giá trị ra là ngày, mẫu cần ngày")
    if outs and sum(1 for v in outs if v.count("(") != v.count(")")) / len(outs) >= 0.5:
        factor *= 0.5
        notes.append("giá trị ra bị cắt dở ngoặc")
    if outs and target_col.allowed:
        inside = sum(1 for v in outs if v in set(target_col.allowed)) / len(outs)
        m["in_allowed"] = round(inside, 2)
        if inside < 0.6:
            factor *= 0.6
            notes.append(f"chỉ {round(inside * 100)}% giá trị ra nằm trong tập giá trị của mẫu")
    return {**m, "factor": factor, "notes": notes}


def check_ai(headers: list[str], records: list[dict], target_col, src: str, sources: list[str], tf: dict) -> dict:
    """Cột AI đọc hiểu: chạy trên các dòng đầu (convert_run giới hạn), đo tỉ lệ ra giá trị, nhãn có thuộc tập mẫu không; không đo khuôn ví dụ
    (mỗi dòng một nội dung riêng). Nguồn phải là chữ tự do: cột ngắn kiểu mã / số thì AI đọc không có ý nghĩa."""
    srcs = sources or [src]
    col = run_mapping(headers, records, [{"target": target_col.name, "source": src, "sources": sources or None, "transform": tf}])["columns"][0]
    n = min(len(records), col.get("ai_partial") or len(records))
    have = sum(1 for r in records[:n] if any((r.get(s) or "").strip() for s in srcs))
    m = {"have": have, "filled": col["filled"], "warn": col["warn_count"], "rows": n, "preview": col["preview"]}
    if have == 0:
        return {**m, "factor": 0.0, "notes": ["cột nguồn không có chữ để AI đọc"]}
    factor, notes = 1.0, [f"AI đọc nội dung {n} dòng" + (f" đầu (chạy thật sẽ đọc đủ {len(records)} dòng)" if n < len(records) else "")]
    lens = [len((r.get(s) or "").strip()) for r in records[:n] for s in srcs if (r.get(s) or "").strip()]
    if lens and sum(lens) / len(lens) < 15:
        factor *= 0.6
        notes.append("cột nguồn là chữ ngắn, có thể không cần AI đọc")
    if col["filled"] / have < 0.6:
        factor *= 0.7
        notes.append(f"chỉ {col['filled']}/{have} dòng có kết quả")
    if col["warn_count"]:
        notes.append(col["warn_examples"][0] if col["warn_examples"] else f"{col['warn_count']} dòng cảnh báo")
    return {**m, "factor": factor, "notes": notes}


def _computes(tf: dict) -> bool:
    if tf.get("kind") == "rule":
        return tf.get("rule") in ("tinh-toan", "gan-nhan-dieu-kien")
    return tf.get("kind") == "pipeline" and any(st.get("op") in ("calc", "if", "case") for st in tf.get("steps") or [])


def _optional_part(tf: dict) -> bool:
    """Phép lấy MỘT PHẦN của ô (sau nhãn, mục đánh số, kỳ tuần): dòng không có phần đó để trống là đúng."""
    if tf.get("kind") == "rule":
        return tf.get("rule") in ("tach-theo-nhan", "lay-muc-danh-so", "phan-bo-theo-tuan")
    return tf.get("kind") == "pipeline" and any(st.get("op") in ("after_label", "section", "period") for st in tf.get("steps") or [])


def _resolve(name: str, headers: list[str], fold: dict[str, str]) -> str:
    name = (name or "").strip()
    return name if name in headers else fold.get(norm_col(name), "")


def _fold_txt(s: str) -> str:
    return " " + re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", "".join(c for c in unicodedata.normalize("NFD", str(s or "").lower()) if not unicodedata.combining(c)).replace("đ", "d"))).strip() + " "


def _is_num(v) -> bool:
    try:
        float(str(v).replace(",", "").strip())
        return True
    except ValueError:
        return False


def _complete_sources(first: str, headers: list[str], text: str, n: int, numeric: set[str] | None = None) -> list[str]:
    """AI viết công thức nhiều ô ({0}+{1}+{2}) mà chỉ đưa một cột: tìm các cột còn lại trong lời giải thích của chính AI.
    Một cột được nhận khi mọi từ riêng của tên cột (bỏ từ có ở từ 3 cột trở lên, vd 'Điểm') xuất hiện trọn từ trong lời giải thích.
    Chỉ nhận khi đủ đúng n cột; thứ tự theo vị trí nhắc trong lời giải thích (cột đầu giữ nguyên).
    Nếu lời giải thích không nhắc cột nào thì lấy các cột cùng từ đầu (vd 'Điểm Ứng dụng', 'Điểm Tài xế', 'Điểm Xe') khi đủ đúng số cần."""
    from collections import Counter
    words = {h: [w for w in _fold_txt(h).split()] for h in headers}
    common = Counter(w for ws in words.values() for w in set(ws))
    hay = _fold_txt(text)
    found = []
    for h in headers:
        if h == first:
            continue
        own = [w for w in words[h] if common[w] < 3] or words[h]
        pos = [hay.find(f" {w} ") for w in own]
        if own and all(x >= 0 for x in pos):
            found.append((min(pos), h, set(own)))
    def _alone(f):  # 'Xe' nằm trong 'Tài xế': chỉ tính là nhắc riêng khi còn xuất hiện sau khi bỏ cụm của cột dài hơn
        rest = hay
        for g in found:
            if f[2] < g[2]:
                rest = rest.replace(" " + " ".join(w for w in words[g[1]] if w in g[2]) + " ", " ", 1)
        return all(f" {w} " in rest for w in f[2])
    found = [f for f in found if _alone(f)]
    got = [h for _, h, _ in sorted(found)]
    if not found:  # lời giải thích không nhắc tên cột nào khác: thử các cột cùng từ đầu với cột đầu (vd "Điểm …")
        head = _fold_txt(first).split()[:1]
        sib = [h for h in headers if h != first and head and _fold_txt(h).split()[:1] == head and (numeric is None or h in numeric)]
        if sib and not any(f" {w} " in hay for h in sib for w in words[h] if common[w] < 3):
            got = sib  # chỉ nhận khi số cột đúng bằng số ô công thức cần, theo thứ tự cột trong file
    return [first] + got if len(got) == n - 1 else []


def decide(item: dict | None, col, headers: list[str], records: list[dict], rule_prop: Proposal, masker: Masker) -> Proposal:
    """Gộp đề xuất của AI, kết quả chạy thật và ý kiến của bộ so khớp bằng luật thành một quyết định (B4–B7)."""
    if rule_prop.transform.get("kind") == "auto":  # STT / ngày lập báo cáo: tự sinh, nguồn không có gì để AI nối
        return rule_prop
    if item is None:
        rule_prop.evidence = rule_prop.evidence + ["AI không trả lời cột này, dùng bộ so khớp bằng luật"]
        return rule_prop
    fold = {norm_col(h): h for h in headers}
    src = _resolve(item.get("source", ""), headers, fold)
    sources = [s for s in dict.fromkeys(_resolve(x, headers, fold) for x in item.get("sources") or []) if s]
    if len(sources) >= 2:
        src = src if src in sources else sources[0]
    else:
        sources = []
    ai_conf = item.get("tin_cay")
    ai_conf = max(0.0, min(1.0, float(ai_conf))) if isinstance(ai_conf, (int, float)) else 0.5
    layer = item.get("lop") if item.get("lop") in LAYERS else "du_lieu"
    reason = masker.unmask(str(item.get("ly_do") or "")).strip()[:300] or "AI không nêu lý do"
    rule_best = rule_prop.source if rule_prop.level in ("ok", "wn") else None

    if not src or layer == "khong_biet" or item.get("kind") == "empty" or ai_conf < WARN_AT:
        # AI nói không có nguồn. Bộ luật chắc chắn có nguồn thì đó là bất đồng, phải hiện ra; không thì để trống (B5).
        if rule_prop.level == "ok":
            rule_prop.level = "wn"
            rule_prop.reason += f"; AI đọc giá trị thì không thấy khớp ({reason}): cần bạn xem"
            rule_prop.evidence = rule_prop.evidence + [f"AI: {reason}"]
            return rule_prop
        if rule_prop.transform.get("kind") == "const":
            return rule_prop
        return Proposal(col.name, "bd", ai_conf if src else 0.0, None, {"kind": "empty"}, f"Để trống: {reason}",
                        rule_prop.candidates, [], [f"AI: {reason}"])

    tf = _transform({**item, "kind": item.get("kind") or "copy"}, col.allowed, masker)
    if tf is None or tf["kind"] == "empty":
        rule_prop.evidence = rule_prop.evidence + [f"AI đề xuất cách đổi không dùng được ({item.get('kind')} {item.get('rule') or ''}), giữ bộ luật"]
        return rule_prop
    if tf["kind"] in ("cut_code", "drop_code") and not tf.get("code_re") and col.examples and not sources:
        # AI chọn cách cắt nhưng không biết mã dài thế nào: code bổ sung hình dạng mã học từ ví dụ mẫu (nếu ví dụ gióng vào cột này đúng kiểu cắt)
        al = AL.align(col.examples, [(r.get(src) or "") for r in records])
        if al and al.regex and al.transform["kind"] == tf["kind"]:
            tf = {**tf, "code_re": al.regex}
    if tf["kind"] == "ai":
        ex = [e for e in AL._usable(col.examples or [])][:4]
        tf = {**tf, "target": col.name, **({"examples": ex} if ex else {})}
        if tf["task"] == "phan_loai" and not tf["labels"] and ex and all(len(e) <= 40 for e in ex):
            tf["labels"] = list(dict.fromkeys(x.strip() for e in ex for x in re.split(r"\s*;\s*", e) if x.strip()))[:12]
    if sources and not multi_ok(tf):
        sources = []  # nhiều cột mà không có rule gộp/tính: chỉ giữ cột đầu
    if not sources and multi_ok(tf) and tf["kind"] == "rule" and all_rules()[tf["rule"]].cardinality == "n:1":
        needs = {int(x) for x in re.findall(r"\{(\d+)\}", json.dumps(tf.get("args") or {}))}
        if needs and max(needs) >= 1:  # công thức dùng {1} mà AI chỉ đưa một cột: không chạy được, giữ bộ luật
            rule_prop.evidence = rule_prop.evidence + ["AI đưa công thức nhiều cột nhưng chỉ chỉ một cột nguồn, giữ bộ luật"]
            return rule_prop
    if tf["kind"] == "pipeline" and len(sources) < 2 and src:  # công thức nhiều ô nhưng AI chỉ đưa một cột: thử tìm đủ cột trong lời giải thích
        _need = {int(x) for x in re.findall(r"\{(\d+)\}", json.dumps([st for st in tf.get("steps") or [] if st.get("op") in ("template", "calc", "if", "case")], ensure_ascii=False))}
        if _need and max(_need) >= 1:
            _nums = {h for h in headers if all(_is_num(r.get(h)) for r in records if str(r.get(h) or "").strip())}  # công thức số: chỉ cột số mới được đoán
            _more = _complete_sources(src, headers, reason + " " + json.dumps(item.get("chi_tiet") or "", ensure_ascii=False), max(_need) + 1,
                                      numeric=_nums if any(st.get("op") == "calc" for st in tf.get("steps") or []) else set())  # không phải công thức số: không đoán cột cùng tên
            if _more:
                sources = _more
    if tf["kind"] == "pipeline":  # chuỗi bước dùng {1}, {2}… mà AI không đưa đủ cột nguồn: ra thiếu phần (vd "019 - "), giữ bộ luật
        needs = {int(x) for x in re.findall(r"\{(\d+)\}", json.dumps([st for st in tf.get("steps") or [] if st.get("op") in ("template", "calc", "if", "case")], ensure_ascii=False))}  # reformat dùng {1} cho nhóm regex, không tính
        if needs and max(needs) >= max(1, len(sources)):
            rule_prop.evidence = rule_prop.evidence + [f"AI dùng ô nguồn thứ {max(needs) + 1} trong chuỗi bước nhưng chỉ đưa {max(1, len(sources))} cột nguồn, giữ bộ luật"]
            return rule_prop
    if tf["kind"] == "pipeline" and getattr(col, "examples", None):  # phép tính chưa nói làm tròn: theo số lẻ của ví dụ mẫu
        _ex = [e for e in AL._usable(col.examples) if re.fullmatch(r"-?\d+(\.\d+)?", str(e).strip())]
        _steps = [dict(st) for st in tf.get("steps") or []]
        if _ex and _steps and _steps[-1].get("op") == "calc" and not str(_steps[-1].get("decimals") or "").strip():
            _steps[-1]["decimals"] = str(max(len(str(e).strip().split(".")[1]) if "." in str(e) else 0 for e in _ex))
            tf = {**tf, "steps": _steps}
    try:
        chk = check_run(headers, records, col, src, sources, tf)
    except ValueError as e:
        rule_prop.evidence = rule_prop.evidence + [f"Đề xuất của AI chạy lỗi ({e}), giữ bộ luật"]
        return rule_prop

    conf = ai_conf * chk["factor"]
    agree = rule_best == src or bool(sources and rule_best in sources)
    flags = []
    if agree:
        conf = min(1.0, conf + 0.05)
    elif rule_prop.level == "ok" and rule_best:
        conf = min(conf, 0.7)
        flags.append(f"bộ so khớp bằng luật chọn “{rule_best}” ({round(rule_prop.score * 100)}%)")
    invents_format = tf.get("rule") == "doi-dang-ma" or any(st.get("op") == "reformat" for st in tf.get("steps") or [])
    if invents_format and not AL._usable(col.examples or []):
        conf = min(conf, 0.6)  # khuôn đổi dạng mà mẫu không có ví dụ để đối chiếu: AI tự nghĩ ra, người phải xem
        flags.append("khuôn đổi dạng do AI tự đặt, mẫu không có ví dụ để kiểm")
    if tf["kind"] == "ai":
        conf = min(conf, 0.8)  # nội dung do V-LLM viết cho từng dòng: luôn để người dùng xem lại vài dòng
        flags.append("nội dung do AI đọc từng dòng rồi viết ra, xem lại vài dòng")
    convention = layer == "quy_uoc"
    alt = _resolve(item.get("ung_vien_khac", ""), headers, fold)
    if convention:
        flags.append("chọn theo quy ước" + (f", ứng viên khác: “{alt}”" if alt and alt != src else ""))
    if conf >= OK_AT and not flags:
        level = "ok"
    elif conf >= WARN_AT:
        level = "wn"
    else:
        level = "bd"
    text = reason + ("; " + "; ".join(chk["notes"] + flags) if chk["notes"] or flags else "")
    if level == "bd" and rule_prop.level in ("ok", "wn") and rule_prop.source and rule_prop.transform.get("kind") not in ("empty", None):
        # công thức/cách đổi của AI chạy không ra: bộ luật có cách chạy được thì dùng, hiện ra cho người xem thay vì bỏ trống
        rule_prop.level = "wn"
        rule_prop.reason += f"; AI đề xuất “{src}” ({reason}) nhưng chạy không đạt ({'; '.join(chk['notes'])}), dùng cách của bộ luật"
        rule_prop.evidence = rule_prop.evidence + [f"AI: {reason}"] + chk["notes"]
        return rule_prop
    if level == "bd":
        return Proposal(col.name, "bd", round(conf, 3), None, {"kind": "empty"}, f"Chưa chắc nên để trống: {text}", rule_prop.candidates, [],
                        [f"AI gợi ý “{src}” ({round(ai_conf * 100)}%) nhưng chạy thử không đạt"] + chk["notes"])
    evidence = [f"AI đọc giá trị: {reason} (tự đánh giá {round(ai_conf * 100)}%)",
                f"Chạy thử trên {chk['rows']} dòng: {chk['filled']}/{chk['have']} dòng có dữ liệu ra giá trị, {chk['warn']} cảnh báo"]
    if "ex_hit" in chk:
        evidence.append(f"Đối chiếu ví dụ mẫu: {chk['ex_hit']} ví dụ được tái tạo đúng từ file nguồn"
                        + (f", {round(chk['ex_shape'] * 100)}% giá trị ra cùng dạng ví dụ" if chk.get("ex_shape") else ""))
    if "in_allowed" in chk:
        evidence.append(f"{round(chk['in_allowed'] * 100)}% giá trị ra nằm trong tập giá trị của mẫu")
    evidence.append("Bộ so khớp bằng luật: " + ("đồng ý" if agree else f"chọn “{rule_best}”" if rule_best else "không có ý kiến chắc"))
    evidence += ai_matcher._evidence(col, src, records)
    cands = [{"source": src, "score": round(conf, 3), "reason": "AI: " + reason, "transform": tf}] + \
            [c for c in rule_prop.candidates if c["source"] != src][:2]
    preview = ai_matcher._preview(records, src, tf, sources or None)
    return Proposal(col.name, level, round(conf, 3), src, tf, text, cands, preview, evidence, sources, convention=convention or bool(flags and level == "wn" and not agree))


# ---------------- điều phối ----------------

def _err(e: VllmError) -> str:
    """Thông báo lỗi kèm đoạn đầu câu trả lời hỏng của model (nếu có) để biết nó trả lời sai ở đâu."""
    d = (getattr(e, "detail", "") or "").replace("\n", " ")[:200]
    return f"{e}" + (f" [model trả: {d}]" if d else "")


def _call(batch: list[dict], src_pack: list[dict], n_rows: int, rows: list[dict] | None = None, understood: dict | None = None) -> list[dict]:
    payload = {"cot_nguon": src_pack, "dong_mau": rows or [], "cot_mau": batch, "thu_vien_rule": rule_catalog(),
               "buoc_an_toan": primitive_catalog(), "so_dong": n_rows}
    if understood:
        names = {c.get("ten") for c in batch}
        payload["hieu_cot"] = {"cot_nguon": understood.get("cot_nguon", []),
                               "cot_mau": [c for c in understood.get("cot_mau", []) if c.get("ten") in names]}
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
    out_tokens = min(max(settings.max_tokens, 900 + 300 * len(batch)), 8000)
    res = client.chat_json(messages, SCHEMA, max_tokens=out_tokens, model=settings.agent_model, repair=True, temperature=0.0)
    data = res.get("data") if isinstance(res.get("data"), dict) else {}
    return [c for c in data.get("cot") or [] if isinstance(c, dict)]


def understand(src_pack: list[dict], rows: list[dict], tpl_pack: list[dict], known: dict, budget: int) -> tuple[dict, list[str]]:
    """AI pha 1: đọc hiểu nghĩa từng cột nguồn và cột mẫu cần gì. Chia lượt nếu gói lớn. -> (hiểu biết, lỗi)."""
    out: dict = {"cot_nguon": [], "cot_mau": []}
    errors: list[str] = []
    room = max(budget - _tokens(rows), 600)
    groups, cur, used = [], {"cot_nguon": [], "cot_mau": []}, 0
    for side, items in (("cot_nguon", src_pack), ("cot_mau", tpl_pack)):
        for c in items:
            t = _tokens(c)
            if used and used + t > room:
                groups.append(cur)
                cur, used = {"cot_nguon": [], "cot_mau": []}, 0
            cur[side].append(c)
            used += t
    if cur["cot_nguon"] or cur["cot_mau"]:
        groups.append(cur)
    def ask(g: dict) -> None:
        payload = {**g, "dong_mau": rows, "da_biet": {k: v for k, v in known.items() if any(c.get("ten") == k for c in g["cot_nguon"] + g["cot_mau"])}}
        messages = [{"role": "system", "content": UNDERSTAND_SYSTEM}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
        n = len(g["cot_nguon"]) + len(g["cot_mau"])
        try:
            res = client.chat_json(messages, UNDERSTAND_SCHEMA, max_tokens=min(max(settings.max_tokens, 300 + 140 * n), 8000),
                                   model=settings.agent_model, repair=True, temperature=0.0)
        except VllmError as e:
            if n > 1:  # lượt lỗi: chia đôi rồi hỏi lại
                a, b = ({"cot_nguon": g["cot_nguon"][:len(g["cot_nguon"]) // 2], "cot_mau": g["cot_mau"][:len(g["cot_mau"]) // 2]},
                        {"cot_nguon": g["cot_nguon"][len(g["cot_nguon"]) // 2:], "cot_mau": g["cot_mau"][len(g["cot_mau"]) // 2:]})
                if (a["cot_nguon"] or a["cot_mau"]) and (b["cot_nguon"] or b["cot_mau"]):
                    ask(a)
                    ask(b)
                    return
            errors.append(_err(e))
            return
        data = res.get("data") if isinstance(res.get("data"), dict) else {}
        for side in ("cot_nguon", "cot_mau"):
            out[side] += [c for c in data.get(side) or [] if isinstance(c, dict) and c.get("ten")]

    for g in groups:
        ask(g)
    return out, errors


def _remember_understanding(understood: dict, masker: Masker) -> None:
    for c in understood.get("cot_nguon", []):
        KB.remember("nguon", c["ten"], y_nghia=masker.unmask(str(c.get("y_nghia") or ""))[:300], cach_viet=masker.unmask(str(c.get("cach_viet") or ""))[:300],
                    cac_phan=[{"ten_phan": str(x.get("ten_phan"))[:60], "cach_lay": str(x.get("cach_lay"))[:120]} for x in c.get("cac_phan") or [] if isinstance(x, dict)][:8],
                    tu="ai")
    for c in understood.get("cot_mau", []):
        KB.remember("mau", c["ten"], y_nghia=masker.unmask(str(c.get("y_nghia") or ""))[:300], can=c.get("can") if c.get("can") in NEEDS else None,
                    cach_lam=masker.unmask(str(c.get("cach_lam") or ""))[:300], tu="ai")


def ai_ready() -> bool:
    return settings.mode == "vllm" and not settings.problems()


HOW = {"copy": "lấy nguyên giá trị", "cut_code": "lấy mã ở đầu ô", "drop_code": "bỏ mã, giữ phần tên", "date": "đổi định dạng ngày",
       "value_map": "đổi nhãn theo bảng", "const": "giữ nội dung mẫu", "empty": "để trống", "email_to_name": "đổi email thành tên", "auto": "tự sinh",
       "pipeline": "chuỗi bước AI ghép", "ai": "AI đọc nội dung từng dòng"}


def match_event(p: Proposal) -> dict:
    """Một cặp nối vừa được quyết, gửi cho giao diện hiện từng bước: cột mẫu <- cột nguồn, cách đổi, mức chắc chắn."""
    tf = p.transform or {}
    kind = tf.get("kind", "copy")
    rule = all_rules().get(tf.get("rule") or "") if kind == "rule" else None
    how = rule.name if rule else HOW.get(kind, kind)
    srcs = p.sources or ([p.source] if p.source else [])
    return {"e": "match", "target": p.target, "sources": srcs, "level": p.level, "score": p.score, "how": how, "kind": kind,
            "convention": p.convention, "reason": (p.reason or "")[:160]}


def read_and_map(headers: list[str], records: list[dict], tpl: TemplateSchema, rule_props: list[Proposal], emit=None) -> tuple[list[Proposal], dict]:
    """-> (đề xuất cuối cho mọi cột mẫu, thông tin lượt chạy AI). Lượt nào lỗi thì các cột của lượt đó giữ đề xuất của bộ luật.
    `emit(sự kiện)` được gọi ngay khi từng cột mẫu được quyết (không đợi cả file), để giao diện hiện từng cặp nối."""
    emit = emit or (lambda _e: None)
    masker = make_masker(headers, records)
    budget = int(context_tokens() * INPUT_SHARE) - _tokens(SYSTEM) - _tokens(rule_catalog()) - _tokens(primitive_catalog())
    level, src_pack = 0, reading_pack(headers, records, masker, 0)
    rows = sample_rows(headers, records, masker, 0)
    while _tokens(src_pack) + _tokens(rows) > budget * 0.6 and level < 3:
        level += 1
        src_pack = reading_pack(headers, records, masker, level)
        rows = sample_rows(headers, records, masker, level)
    tpl_pack = _template_pack(tpl, masker, headers, records, rule_props)
    understood: dict = {}
    u_errors: list[str] = []
    if understand_on():
        emit({"e": "ai", "phase": "hieu_cot", "batches": 1, "total": len(tpl.columns)})
        known = {**KB.recall("nguon", headers), **KB.recall("mau", tpl.names, semantic=True)}
        understood, u_errors = understand(src_pack, rows, profile_template(tpl, masker), known, budget)
        if understood.get("cot_nguon") or understood.get("cot_mau"):
            _remember_understanding(understood, masker)
            emit({"e": "understood", "src": len(understood.get("cot_nguon", [])), "tpl": len(understood.get("cot_mau", []))})
    u_tokens = _tokens(understood) if understood else 0
    batches = plan_batches(_tokens(src_pack) + _tokens(rows) + u_tokens // 2, tpl_pack, budget)
    answers: dict[str, dict] = {}
    errors: list[str] = []
    t_fold = {norm_col(t): t for t in tpl.names}
    by_rule = {p.target: p for p in rule_props}
    cols = {c.name: c for c in tpl.columns}
    decided: dict[str, Proposal] = {}

    def one(b, depth=0):
        try:
            return _call(b, src_pack, len(records), rows, understood), None
        except VllmError as e:
            if len(b) > 1 and depth == 0:  # lượt lỗi (JSON hỏng, trả lời bị cắt…): chia đôi một lần rồi hỏi lại, mỗi nửa ngắn hơn nên dễ trả lời đúng hơn
                mid = len(b) // 2
                (a1, e1), (a2, e2) = one(b[:mid], 1), one(b[mid:], 1)
                return a1 + a2, e1 or e2
            return [], _err(e)

    emit({"e": "ai", "phase": "noi_cot", "batches": len(batches), "total": len(tpl.columns)})
    with ThreadPoolExecutor(max_workers=max(1, min(settings.concurrency, len(batches)))) as ex:
        futs = {ex.submit(one, b): b for b in batches}
        for k, f in enumerate(as_completed(futs), 1):
            items, err = f.result()
            if err:
                errors.append(err)
            if not err:  # V-LLM trả JSON hợp lệ nhưng bỏ sót cột: hỏi lại riêng các cột thiếu một lần (tránh lặng lẽ quay về bộ luật)
                got = {(it.get("target") if it.get("target") in tpl.names else t_fold.get(norm_col(str(it.get("target") or "")))) for it in items}
                miss = [c for c in futs[f] if c.get("ten") not in got]
                if miss:
                    more, err2 = one(miss, 1)
                    items = items + more
                    got2 = {(it.get("target") if it.get("target") in tpl.names else t_fold.get(norm_col(str(it.get("target") or "")))) for it in more}
                    left = [c for c in miss if c.get("ten") not in got2]
                    if left and len(left) > 1:  # vẫn thiếu: hỏi TỪNG cột một (prompt ngắn nên model ít bỏ sót hay bị lỗi định dạng hơn)
                        with ThreadPoolExecutor(max_workers=max(1, min(settings.concurrency, len(left)))) as ex2:
                            for more1, err1 in ex2.map(lambda c: one([c], 1), left):
                                items = items + more1
                                err2 = err2 or err1
                        got3 = {(it.get("target") if it.get("target") in tpl.names else t_fold.get(norm_col(str(it.get("target") or "")))) for it in items}
                        left = [c for c in left if c.get("ten") not in got3]
                    if err2:
                        errors.append(err2)
                    if left:
                        errors.append(f"V-LLM vẫn bỏ sót {len(left)}/{len(futs[f])} cột sau khi hỏi lại: {', '.join(str(c.get('ten')) for c in left[:4])}")
            for it in items:
                t = it.get("target")
                t = t if t in tpl.names else t_fold.get(norm_col(str(t or "")))
                if t and t not in answers:
                    answers[t] = it
            for c in futs[f]:  # các cột mẫu của lượt này: quyết ngay và báo từng cặp
                name = c.get("ten")
                if name in cols and name not in decided:
                    decided[name] = decide(answers.get(name), cols[name], headers, records, by_rule[name], masker)
                    emit(match_event(decided[name]))
            emit({"e": "batch", "done": k, "batches": len(batches)})
    props = [decided.get(c.name) or decide(answers.get(c.name), c, headers, records, by_rule[c.name], masker) for c in tpl.columns]
    check = None
    if selfcheck_on() and answers:
        props, check = self_check(props, tpl, headers, records, by_rule, masker, understood, emit)
    ai_matcher._relations(props)
    info = {"mode": "vllm", "batches": len(batches), "pack_level": level, "answered": len(answers), "total": len(tpl.columns),
            "errors": (u_errors + errors)[:3], "understood": len(understood.get("cot_nguon", [])) + len(understood.get("cot_mau", [])) if understood else 0}
    if check is not None:
        info["self_check"] = {"checked": check["checked"], "fixed": check["fixed"], "flagged": check["flagged"]}
        info["errors"] = (info["errors"] + check["errors"])[:3]
    return props, info
