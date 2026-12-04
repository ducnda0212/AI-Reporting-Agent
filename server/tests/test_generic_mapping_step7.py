"""Bước 7: AI đọc hiểu cột + thư viện hàm (Rule-01..08): ô đầy đủ, thẻ cột, tách theo nhãn giữa dòng, tính toán (hiệu ngày, tiền, tỷ lệ),
gộp bỏ trùng, quy đổi danh mục, phân bổ tuần, học khuôn mã từ ví dụ, pipeline do AI ghép, bộ nhớ hiểu cột, xuất Excel an toàn.

Dữ liệu mô phỏng theo cấu trúc hai bộ kiểm thử Cặp 1 (Issue vận hành / Báo cáo SLA) và Cặp 2 (Ngân sách khuyến mại)."""
import io
import json

import openpyxl
import pytest

from server.app.ai import column_knowledge, convert_read
from server.app.ai.llm import VllmError
from server.app.ai.settings import settings as ai_settings
from server.app.modules.mapping import ai_matcher, column_sense
from server.app.modules.mapping import transforms as T
from server.app.modules.mapping.alignment import synth_reformat
from server.app.modules.mapping.convert_run import run_full
from server.app.modules.mapping.rules import RuleError, all_rules
from server.app.modules.mapping.rules.engine import p_after_label, p_calc, p_concat, p_if, p_period, p_reformat, parse_number
from server.app.modules.mapping.template_reader import read_template
from test_generic_mapping_step2 import _client
from test_generic_mapping_step5 import _xlsx

H1 = ["Mã phiếu gốc", "Tiêu đề sự cố", "Trạng thái nguồn", "Mức độ", "Chi tiết sự cố", "Người xử lý chính", "Người hỗ trợ", "Hạn SLA",
      "Ngày xử lý xong", "Ghi chú phân loại gốc"]
R1 = [
    ["GSM-HN-APP-2026-0142 (Khẩn)", "Lỗi OTP", "In Progress", "Critical",
     "[Mô tả]: Phản hồi API chậm >8 giây từ 07:30–08:30. [Tác động]: 12% phiên bị rớt. [Đề xuất]: Thêm Redis cache.",
     "Nguyễn Minh Anh", "Lê Hoàng Nam", "2026-11-30", "2026-12-01", "Miền Bắc | Đặt xe 4 bánh"],
    ["GSM-HCM-DRV-2026-0143 (Thường)", "Sai thưởng", "Resolved", "High",
     "[Mô tả]: Tổng thưởng thiếu mục Chủ nhật. [Tác động]: 450 khiếu nại. [Đề xuất]: Đối soát ledger.",
     "Trần Thu Hà", "Trần Thu Hà, Đỗ Minh Tuấn", "2026-11-28", "2026-11-28", "Miền Nam | Ví tài xế"],
    ["GSM-DN-PAY-2026-0144 (Thường)", "Chậm hoàn tiền", "Open", "Medium",
     "[Mô tả]: Hoàn tiền chậm 24h. [Tác động]: Tăng cuộc gọi CSKH. [Đề xuất]: Job webhook 15 phút.",
     "Phạm Quốc Huy", "", "2026-12-03", "", "Miền Trung | Cổng thanh toán"],
    ["GSM-HCM-APP-2026-0146 (Thường)", "Lệch bản đồ", "Closed", "Low",
     "[Mô tả]: Ghim tọa độ bị trôi. [Tác động]: Khó đón khách.",
     "Lê Hoàng Nam", "Nguyễn Minh Anh", "2026-11-26", "2026-11-25", "Miền Nam | Bản đồ định vị"],
    ["GSM-HP-APP-2026-0149 (Khẩn)", "Văng app", "Escalated", "Critical",
     "[Mô tả]: Crash màn PDF. [Tác động]: B2B không tải chứng từ. [Đề xuất]: Hotfix thư viện PDF.",
     "Vũ Hải Đăng", "Đỗ Minh Tuấn", "2026-12-02", "2026-12-04", "Miền Bắc | Hóa đơn B2B"],
]
T1 = ["Mã chuẩn hóa", "Tiêu đề sự cố", "Trạng thái", "Mức độ", "Tóm tắt mô tả", "Tác động vận hành", "Đề xuất xử lý", "Đội ngũ phụ trách",
      "Hạn SLA", "Số ngày trễ SLA", "Khu vực triển khai", "Hạng mục gốc"]
T1_EX = [["HCM / APP #0098", "Lỗi bookmark", "Đang xử lý", "Khẩn cấp (P1)", "Không lưu được.", "Tăng cuộc gọi.", "Phát hành bản vá.",
          "Nguyễn Hoàng Long, Trần Thu Hà", "21/11/2026", 1, "Miền Nam", "Đặt xe 4 bánh"],
         ["HN / PAY #0099", "Chậm thông báo", "Đã khắc phục", "Cao (P2)", "Hàng đợi nghẽn.", "Tài xế phản ánh.", "Tăng worker.",
          "Vũ Hải Đăng", "22/11/2026", 0, "Miền Bắc", "Ví tài xế"]]

H2 = ["Chiến dịch & Kênh", "Kỳ áp dụng", "Người phụ trách", "Email liên hệ", "Ngân sách được duyệt", "Đã giải ngân", "Ghi chú điều hành"]
R2 = [
    ["KM26-MDX - Mùa Đông Xanh 2026 | App + SMS", "01/12/2026 - 31/12/2026", "Lê Thảo Vy", "vy.lt@demo.local", "200.000.000 đ", "150.000.000 đ", "Ưu tiên khách mới"],
    ["KM26-SBM - Sân Bay Mùa Lễ | Sân bay + B2B", "05/12/2026 - 05/01/2027", "Nguyễn Hoàng Long", "long.nh@demo.local", "350.000.000 đ", "175.000.000 đ", "=SUM(A1) rà ngưỡng"],
    ["KM26-EXP - Giao Nhanh Cuối Năm | Xanh SM Express", "10/12/2026 - 31/12/2026", "Phạm Gia Hân", "han.pg@demo.local", "120.000.000 đ", "96.000.000 đ", "Nội thành"],
    ["KM26-NEW - Chào Thành Viên Mới | Đa kênh", "01/12/2026 - 31/12/2026", "Phạm Gia Hân", "han.pg@demo.local", "0 đ", "0 đ", "Chờ duyệt (chia 0)"],
]
T2 = ["Mã chiến dịch", "Tên chiến dịch", "Kênh triển khai", "Kỳ áp dụng", "Phụ trách", "Email liên hệ", "Ngân sách duyệt (VND)", "Đã chi (VND)",
      "Còn lại (VND)", "Tỷ lệ giải ngân (%)", "Ghi chú điều hành"]


def _recs(h, rows):
    return [dict(zip(h, r)) for r in rows]


def _convert(h, rows, tpl_rows):
    tpl = read_template(_xlsx(tpl_rows), "m.xlsx")
    recs = _recs(h, rows)
    props = ai_matcher.analyze(h, recs, tpl)
    mapping = [{"target": p.target, "source": p.source, "sources": p.sources or None, "transform": p.transform} for p in props]
    out = run_full(h, recs, mapping)
    return {p.target: p for p in props}, [dict(zip(out["targets"], r)) for r in out["rows"]]


# ---------------- thư viện hàm (Rule-01..08) ----------------

def test_inline_bracket_labels_and_missing_label():
    c = R1[0][4]
    assert p_after_label(c, [c], "[Tác động]:").value == "12% phiên bị rớt."
    assert p_after_label(c, [c], "mô tả").value.startswith("Phản hồi API chậm >8 giây từ 07:30")  # "07:30" không bị coi là nhãn
    miss = p_after_label(R1[3][4], [], "Đề xuất")
    assert miss.value == "" and miss.warning  # Rule-01: thiếu nhãn thì trống + cảnh báo nhẹ, không lấy nhầm phần Tác động


def test_numbers_money_and_safe_calc():
    assert parse_number("200.000.000 đ") == 200000000 and parse_number("1,234.5") == 1234.5 and parse_number("(1.000)") == -1000
    assert parse_number("2026-11-30") is None and parse_number("Chưa chốt") is None
    assert p_calc("", ["2026-12-01", "2026-11-30"]).value == "1"                       # hiệu hai ngày = số ngày
    assert p_calc("", ["", "2026-11-30"]).value == "" and not p_calc("", ["", "2026-11-30"]).warning  # thiếu vế: trống, không #VALUE!
    assert p_calc("", ["200.000.000 đ", "150.000.000 đ"], expr="{1} / {0}").value == "0.75"
    assert p_calc("", ["0 đ", "0 đ"], expr="{1} / {0}").value == "0"                  # chia 0 an toàn
    assert p_calc("", ["2026-12-31"], expr="{0} - today", today="2026-12-03").value == "28"
    for bad in ('__import__("os")', "{0}.real", "open(1)", "[1]*9"):
        with pytest.raises(RuleError):
            p_calc("", ["1"], expr=bad)


def test_condition_period_reformat_and_dedupe():
    assert p_if("", ["2026-12-01", "2026-11-30"], cond="{0} > {1}", then="Quá hạn", other="Đúng hạn").value == "Quá hạn"
    assert p_if("", ["", "2026-11-30"], cond="{0} > {1}", then="Quá hạn").value == ""
    log = "[W1] Chốt PRD; [W2] Hoàn tất API; [W3] Đang UAT"
    assert p_period(log, [], tag="W2").value == "Hoàn tất API" and p_period(log, [], tag="W4").value == ""
    assert p_reformat("GSM-DN-WEB-2026-0099", [], pattern=r"^\w+-(\w+)-(\w+)-\d+-(\d+)", template="{1} / {2} #{3}").value == "DN / WEB #0099"
    assert p_concat("", ["Trần Thu Hà", "Trần Thu Hà, Đỗ Minh Tuấn", ""], sep=", ", dedupe="có").value == "Trần Thu Hà, Đỗ Minh Tuấn"


def test_new_library_rules_are_valid_and_listed():
    rules = all_rules()
    for rid in ("chuan-hoa-so", "quy-doi-danh-muc", "tinh-toan", "gan-nhan-dieu-kien", "phan-bo-theo-tuan", "doi-dang-ma"):
        assert rid in rules, rid  # rule có sẵn chỉ được nạp khi chạy đúng mọi ví dụ của chính nó
    assert rules["tinh-toan"].cardinality == "n:1" and rules["gan-nhan-dieu-kien"].cardinality == "n:1"
    r = _client().get("/api/v1/convert/rules").json()
    assert {"calc", "if", "period", "reformat", "number", "lookup"} <= set(r["primitives"])


def test_pipeline_transform_runs_only_safe_steps():
    ok = T.apply("pipeline", ["Miền Bắc | Đặt xe 4 bánh"], {"steps": [{"op": "split", "sep": "|", "index": 2}, {"op": "trim"}]})
    assert ok.value == "Đặt xe 4 bánh"
    bad = T.apply("pipeline", ["x"], {"steps": [{"op": "exec", "code": "1"}]})
    assert bad.value == "" and "không có" in bad.warning


# ---------------- code đọc hiểu cột ----------------

def test_column_card_reads_structure():
    card = lambda h: column_sense.column_card(h, [r[H1.index(h)] for r in R1])  # noqa: E731
    lab = card("Chi tiết sự cố")
    assert lab["kieu"] == "van_ban_co_nhan" and ["Mô tả", 5] in lab["nhan_trong_o"] and "Đề xuất" in lab["nhan_thieu_o_mot_so_dong"]
    parts = card("Ghi chú phân loại gốc")["chia_phan"]
    assert parts["dau"] == " | " and "Miền Bắc" in parts["phan"][0]["gia_tri"]
    assert card("Mã phiếu gốc")["hinh_dang"] == "A-A-A-9-9 (A)"
    c2 = column_sense.column_card("Chiến dịch & Kênh", [r[0] for r in R2])
    sub = c2["chia_phan"]["phan"][0]["chia_tiep"]  # "KM26-MDX - Mùa Đông Xanh" chia tiếp theo " - " (không cắt nhầm KM26-MDX)
    assert sub["dau"] == " - " and sub["phan"][0]["gia_tri"][0] == "KM26-MDX"
    assert column_sense.column_card("Ngân sách được duyệt", [r[4] for r in R2])["kieu"] == "tien"
    assert column_sense.target_intent("Số ngày trễ SLA") == {"tinh": "so_ngay_tre"}
    assert column_sense.target_intent("Tỷ lệ giải ngân (%)")["tinh"] == "ty_le"
    assert column_sense.target_intent("Đội ngũ phụ trách").get("gop_nguoi")


def test_reformat_is_learned_from_examples_without_hardcoding():
    src = [r[0] for r in R1]
    sr = synth_reformat(["HCM / APP #0098", "HN / PAY #0099"], src)
    assert sr and sr["template"] == "{2} / {3} #{5}" and "0098" not in sr["pattern"] + sr["template"]
    assert synth_reformat(["Nguyễn A", "Lê B"], src) is None  # chỉ giống hình dạng: không đủ bằng chứng


# ---------------- bộ so khớp bằng luật (không có V-LLM) ----------------

def test_case1_shape_without_ai_or_examples():
    by, rows = _convert(H1, R1, [T1])
    assert by["Trạng thái"].transform["rule"] == "quy-doi-danh-muc" and [r["Trạng thái"] for r in rows][:2] == ["Đang xử lý", "Đã khắc phục"]
    assert rows[4]["Trạng thái"] == "Escalated"  # ngoài danh mục: giữ nguyên + cảnh báo
    assert rows[0]["Mức độ"] == "Khẩn cấp (P1)"
    assert rows[0]["Tác động vận hành"] == "12% phiên bị rớt." and rows[3]["Đề xuất xử lý"] == ""
    assert by["Đội ngũ phụ trách"].sources == ["Người xử lý chính", "Người hỗ trợ"] and rows[1]["Đội ngũ phụ trách"] == "Trần Thu Hà, Đỗ Minh Tuấn"
    assert rows[0]["Hạn SLA"] == "30/11/2026"
    assert [r["Số ngày trễ SLA"] for r in rows] == ["1", "0", "", "-1", "2"]
    assert by["Khu vực triển khai"].level == "bd"  # mơ hồ, không ví dụ: bộ luật không đoán (AI đọc nghĩa mới chọn)
    assert by["Mã chuẩn hóa"].level == "bd"        # không có ví dụ thì không biết khuôn


def test_case1_with_examples_learns_parts_and_code_format():
    by, rows = _convert(H1, R1, [T1, *T1_EX])
    assert rows[0]["Mã chuẩn hóa"] == "HN / APP #0142" and rows[2]["Mã chuẩn hóa"] == "DN / PAY #0144"
    assert rows[0]["Khu vực triển khai"] == "Miền Bắc" and rows[0]["Hạng mục gốc"] == "Đặt xe 4 bánh"
    assert by["Đội ngũ phụ trách"].sources == ["Người xử lý chính", "Người hỗ trợ"]


def test_case2_money_ratio_and_nested_split():
    by, rows = _convert(H2, R2, [T2])
    r0 = rows[0]
    assert (r0["Mã chiến dịch"], r0["Tên chiến dịch"], r0["Kênh triển khai"]) == ("KM26-MDX", "Mùa Đông Xanh 2026", "App + SMS")
    assert (r0["Ngân sách duyệt (VND)"], r0["Đã chi (VND)"], r0["Còn lại (VND)"], r0["Tỷ lệ giải ngân (%)"]) == ("200000000", "150000000", "50000000", "0.75")
    assert rows[3]["Tỷ lệ giải ngân (%)"] == "0"  # chia 0 an toàn
    assert r0["Kỳ áp dụng"] == "01/12/2026 - 31/12/2026"


def test_export_blocks_formula_injection_and_writes_numbers():
    mapping = [{"target": "Ghi chú", "source": "Ghi chú điều hành", "transform": {"kind": "copy"}},
               {"target": "Đã chi", "source": "Đã giải ngân", "transform": {"kind": "rule", "rule": "chuan-hoa-so", "args": {}}}]
    csv = ("\n".join([",".join(H2)] + [",".join(f'"{c}"' for c in r) for r in R2])).encode()
    r = _client().post("/api/v1/convert/export", files={"source_file": ("a.csv", csv, "text/csv")}, data={"mapping": json.dumps(mapping), "fmt": "xlsx"})
    assert r.status_code == 200, r.text
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
    cell = ws.cell(row=3, column=1)
    assert cell.value == "=SUM(A1) rà ngưỡng" and cell.data_type == "s" and cell.quotePrefix  # chữ, không phải công thức
    assert ws.cell(row=2, column=2).value == 150000000  # số thật, cộng/lọc được


# ---------------- AI hai pha: hiểu cột rồi nối ----------------

def _item(target, source="", kind="copy", conf=0.9, rule="", args=None, sources=None, steps=None, why="đã đọc giá trị", lop="du_lieu"):
    return {"target": target, "source": source, "sources": sources or [], "kind": kind, "rule": rule,
            "args": [{"name": k, "value": v} for k, v in (args or {}).items()], "table": [], "fmt": "", "steps": steps or [],
            "tin_cay": conf, "lop": lop, "ung_vien_khac": "", "ly_do": why}


@pytest.fixture
def ai(monkeypatch, tmp_path):
    from server.app.core.config import settings as app_settings
    monkeypatch.setattr(app_settings, "STORAGE_DIR", str(tmp_path))
    column_knowledge.reset_cache()
    state = {"understand": {"cot_nguon": [], "cot_mau": []}, "map": {}, "u_calls": [], "calls": []}
    monkeypatch.setattr(ai_settings, "mode", "vllm")
    monkeypatch.setattr(ai_settings, "problems", lambda: [])

    def chat_json(messages, schema, **kw):
        payload = json.loads(messages[-1]["content"])
        if schema is convert_read.CHECK_SCHEMA:  # lượt AI tự kiểm (bước 12): coi như mọi cột đạt
            return {"data": {"cot": []}}
        if schema is convert_read.UNDERSTAND_SCHEMA:
            state["u_calls"].append(payload)
            return {"data": state["understand"]}
        state["calls"].append(payload)
        return {"data": {"cot": [state["map"][c["ten"]] for c in payload["cot_mau"] if c["ten"] in state["map"]]}}

    monkeypatch.setattr(convert_read.client, "chat_json", chat_json)
    yield state
    column_knowledge.reset_cache()


def _ai_run(h, rows, tpl_rows):
    tpl = read_template(_xlsx(tpl_rows), "m.xlsx")
    recs = _recs(h, rows)
    props, info = convert_read.read_and_map(h, recs, tpl, ai_matcher.analyze(h, recs, tpl))
    return {p.target: p for p in props}, info


def test_ai_sees_full_cells_card_rows_and_code_hints(ai):
    _ai_run(H1, R1, [T1])
    u, m = ai["u_calls"][0], ai["calls"][0]
    detail = next(c for c in m["cot_nguon"] if c["ten"] == "Chi tiết sự cố")
    cells = detail.get("o_day_du") or [v for v, _ in detail["tat_ca_gia_tri"]]
    assert any(v.endswith("[Đề xuất]: Thêm Redis cache.") for v in cells)  # ô NGUYÊN VĂN, không bị cắt "…"
    assert detail["the_cot"]["nhan_trong_o"] and m["dong_mau"] and u["dong_mau"]
    assert "[Người" in json.dumps(m, ensure_ascii=False) and "Nguyễn Minh Anh" not in json.dumps(m, ensure_ascii=False)  # che tên
    tpl = {c["ten"]: c for c in m["cot_mau"]}
    assert tpl["Số ngày trễ SLA"]["goi_y_code"][0]["cach"] == "rule:tinh-toan"
    assert {"tinh-toan", "quy-doi-danh-muc", "doi-dang-ma"} <= {r["rule_id"] for r in m["thu_vien_rule"]} and "calc" in m["buoc_an_toan"]


def test_ai_pipeline_and_calc_are_verified(ai):
    ai["map"] = {
        "Khu vực triển khai": _item("Khu vực triển khai", "Ghi chú phân loại gốc", "pipeline", 0.9,
                                    steps=[{"op": "split", "args": [{"name": "sep", "value": "|"}, {"name": "index", "value": "1"}]}, {"op": "trim", "args": []}],
                                    why="phần 1 là Miền Bắc/Nam = vùng"),
        "Số ngày trễ SLA": _item("Số ngày trễ SLA", "Ngày xử lý xong", "rule", 0.9, rule="tinh-toan", args={"bieu_thuc": "{0} - {1}"},
                                 sources=["Ngày xử lý xong", "Hạn SLA"]),
        "Hạng mục gốc": _item("Hạng mục gốc", "Ghi chú phân loại gốc", "pipeline", 0.95, steps=[{"op": "eval", "args": []}]),  # bước bịa
        "Tóm tắt mô tả": _item("Tóm tắt mô tả", "Chi tiết sự cố", "rule", 0.9, rule="tinh-toan", args={"bieu_thuc": "{0} - {1}"}),  # 1 nguồn mà công thức cần 2
    }
    by, info = _ai_run(H1, R1, [T1])
    assert info["understood"] == 0 and info["mode"] == "vllm"
    k = by["Khu vực triển khai"]
    assert k.transform["kind"] == "pipeline" and k.level == "ok" and k.preview[0]["after"] == "Miền Bắc"
    s = by["Số ngày trễ SLA"]
    assert s.level == "ok" and s.sources == ["Ngày xử lý xong", "Hạn SLA"] and [p["after"] for p in s.preview] == ["1", "0", ""]
    assert by["Hạng mục gốc"].transform.get("kind") != "pipeline"   # bước không có thật: bỏ đề xuất của AI
    assert by["Tóm tắt mô tả"].transform.get("rule") == "tach-theo-nhan"  # công thức thiếu nguồn: giữ bộ luật


def test_understanding_is_remembered_and_recalled(ai):
    ai["understand"] = {"cot_nguon": [{"ten": "Ghi chú phân loại gốc", "y_nghia": "vùng và hạng mục", "cach_viet": "Miền | hạng mục",
                                       "cac_phan": [{"ten_phan": "khu vực", "cach_lay": "phần 1 theo |"}]}],
                        "cot_mau": [{"ten": "Số ngày trễ SLA", "y_nghia": "số ngày xử lý muộn", "can": "tinh_toan", "cach_lam": "ngày xong − hạn", "vi_du_y": ""}]}
    _, info = _ai_run(H1, R1, [T1])
    assert info["understood"] == 2
    assert column_knowledge.recall("nguon", ["Ghi chú phân loại gốc"])["Ghi chú phân loại gốc"]["y_nghia"] == "vùng và hạng mục"
    _ai_run(H1, R1, [T1])  # lần sau: điều đã hiểu được gửi lại cho AI
    assert "Số ngày trễ SLA" in ai["u_calls"][-1]["da_biet"]
    column_knowledge.remember_mapping([{"target": "Số ngày trễ SLA", "sources": ["Ngày xử lý xong", "Hạn SLA"],
                                        "transform": {"kind": "rule", "rule": "tinh-toan", "args": {"bieu_thuc": "{0} - {1}"}}}])
    got = column_knowledge.recall("mau", ["Số ngày trễ"])  # gần tên
    assert got["Số ngày trễ"]["phep_doi"]["rule"] == "tinh-toan" and got["Số ngày trễ"]["tu"] == "nguoi_dung"


def test_understanding_failure_still_maps(ai, monkeypatch):
    def boom(messages, schema, **kw):
        if schema is convert_read.CHECK_SCHEMA:  # lượt AI tự kiểm (bước 12): coi như mọi cột đạt
            return {"data": {"cot": []}}
        if schema is convert_read.UNDERSTAND_SCHEMA:
            raise VllmError("hết giờ")
        return {"data": {"cot": []}}
    monkeypatch.setattr(convert_read.client, "chat_json", boom)
    by, info = _ai_run(H1, R1, [T1])
    assert "hết giờ" in info["errors"][0] and by["Tiêu đề sự cố"].source == "Tiêu đề sự cố"  # vẫn có đề xuất của bộ luật


def test_calc_allows_max_min_but_blocks_other_calls():
    from server.app.modules.mapping.rules import engine as E
    r = E.p_calc("", ["2026-11-29", "2026-11-30"], expr="max(0, {0} - {1})")
    assert r.value == "0"
    r = E.p_calc("", ["2026-12-01", "2026-11-30"], expr="max(0, {0} - {1})")
    assert r.value == "1"
    for bad in ("__import__('os')", "open('x')", "{0}.real", "max(a, 1)", "round(x=1)"):
        with pytest.raises(E.RuleError):
            E.p_calc("", ["1", "2"], expr=bad)


def _rule(rule_id, args, *vals):
    from server.app.modules.mapping.rules import get_rule, run_rule
    return run_rule(get_rule(rule_id), args, list(vals)).value


def test_new_small_rules_phone_case_paren_and_missing_label():
    assert _rule("chuan-hoa-sdt", {}, "+84925218969") == "0925218969" and _rule("chuan-hoa-sdt", {}, "0958 252 749") == "0958252749"
    assert _rule("chuan-hoa-chu", {"kieu": "viet_hoa_dau_tu"}, "  LÊ HOÀNG  NAM ") == "Lê Hoàng Nam"
    assert _rule("chuan-hoa-chu", {"kieu": "thuong"}, "NAM@EXAMPLE.VN") == "nam@example.vn"
    assert _rule("tach-theo-ngoac", {"vi_tri": "1"}, "Lê Hoàng Nam (Phòng Kỹ thuật)") == "Lê Hoàng Nam"
    assert _rule("tach-theo-ngoac", {"vi_tri": "2"}, "Lê Hoàng Nam (Phòng Kỹ thuật)") == "Phòng Kỹ thuật"
    args = {"dieu_kien": "{0} > {1}", "neu_dung": "Quá hạn", "neu_sai": "Đúng hạn", "khi_thieu": "Chưa xong"}
    assert _rule("gan-nhan-dieu-kien", args, "", "2026-11-30") == "Chưa xong"
    assert _rule("gan-nhan-dieu-kien", args, "2026-12-01", "2026-11-30") == "Quá hạn"


def test_ambiguous_slash_date_is_day_first_and_us_style_still_read():
    from server.app.modules.mapping import transforms as T
    assert T._parse_date("08/01/2026").month == 1       # 8 tháng 1 (dd/mm), không phải 1 tháng 8
    assert T._parse_date("03/25/2026").month == 3        # 25 không thể là tháng: đọc kiểu mm/dd


def test_parse_json_tolerates_bad_backslash_and_raw_newline():
    from server.app.ai.llm import parse_json
    assert parse_json('{"a":"^\\d+\\w","b":"x\ny"}') == {"a": "^\\d+\\w", "b": "x\ny"}


def test_dropdown_lists_of_xlsx_template_become_allowed_values():
    import io
    from openpyxl.worksheet.datavalidation import DataValidation
    from server.app.modules.mapping.template_reader import read_template
    wb = openpyxl.Workbook(); ws = wb.active
    ws.append(["Mã", "Trạng thái"])
    dv = DataValidation(type="list", formula1='"Mở,Đang làm,Xong"'); ws.add_data_validation(dv); dv.add("B2:B50")
    buf = io.BytesIO(); wb.save(buf)
    tpl = read_template(buf.getvalue(), "t.xlsx")
    assert {c.name: c.allowed for c in tpl.columns}["Trạng thái"] == ["Mở", "Đang làm", "Xong"]


def test_model_error_message_carries_raw_snippet(monkeypatch):
    from server.app.ai import convert_read as CR
    from server.app.ai.llm import VllmError
    calls = []

    def fake(batch, *a, **k):
        calls.append(len(batch))
        if len(batch) > 1:
            raise VllmError("V-LLM không trả về JSON hợp lệ.", 200, "bad")
        return [{"target": batch[0]["ten"]}]
    monkeypatch.setattr(CR, "_call", fake)
    # mô phỏng đúng đoạn điều phối: gọi hàm `one` qua read_and_map là nặng; kiểm hàm chia đôi bằng lỗi chi tiết
    assert "model trả: bad" in CR._err(VllmError("x", 200, "bad"))


def test_empty_or_cut_answer_is_retried_with_double_budget():
    from server.app.ai.llm import VllmClient, VllmError
    seen = []
    c = VllmClient.__new__(VllmClient)

    def fake_chat(messages, schema=None, max_tokens=None, model=None, **kw):
        seen.append(max_tokens)
        return {"content": "" if len(seen) == 1 else '{"ok": 1}', "usage": {}, "finish": "length"}
    c.chat = fake_chat
    c.cfg = type("C", (), {"max_tokens": 2048})()
    assert c.chat_json([{"role": "user", "content": "x"}], {}, max_tokens=1000)["data"] == {"ok": 1}
    assert seen == [1000, 2000]
    seen.clear()
    c.chat = lambda *a, **k: {"content": "", "usage": {"completion_tokens": 5}, "finish": "length"}
    with pytest.raises(VllmError) as e:
        c.chat_json([{"role": "user", "content": "x"}], {}, max_tokens=1000)
    assert "finish=length" in str(e.value) and "0 ký tự" in str(e.value)


def test_contacts_are_always_hidden_even_when_name_masking_is_off():
    from server.app.ai.masking import Masker
    m = Masker(False)
    out = m.mask("Gọi 0922-472-728 hoặc +84925218969, mail NAM@EXAMPLE.VN, mã GSM-HN-2026-0142, tiền 200.000.000 đ, ngày 01/12/2026")
    assert "472" not in out and "925218969" not in out and "EXAMPLE" not in out
    assert "0xxx-xxx-xxx" in out and "[EMAIL" in out and "[email]" in m.mask("a@b.vn")
    assert "GSM-HN-2026-0142" in out and "200.000.000 đ" in out and "01/12/2026" in out


def test_rule_catalog_sent_to_ai_has_no_real_looking_phone_or_email():
    import json
    from server.app.ai.convert_assist import rule_catalog
    s = json.dumps(rule_catalog(), ensure_ascii=False)
    assert "0922" not in s and "925218969" not in s and "@EXAMPLE" not in s.upper().replace("[EMAIL]", "")


def test_column_card_flags_upper_case_names_messy_phones_and_upper_emails():
    from server.app.modules.mapping.column_sense import column_card
    assert column_card("Họ tên KH", ["LÊ HOÀNG NAM", "PHẠM QUỐC BẢO", "VŨ HẢI ĐĂNG"])["kieu_chu"] == "viết HOA toàn bộ"
    c = column_card("Điện thoại", ["0922-472-728", "0958 252 749", "+84925218969"])
    assert c["kieu"] == "so_dien_thoai" and "so_dien_thoai_nhieu_kieu" in c
    assert column_card("Email", ["NAM2@EXAMPLE.VN", "BAO3@EXAMPLE.VN"])["kieu"] == "email"

def test_columns_the_model_skipped_are_asked_again(monkeypatch, ai):
    full = {
        "Khu vực triển khai": _item("Khu vực triển khai", "Ghi chú phân loại gốc", "rule", 0.9, rule="tach-theo-dau", args={"dau": " | ", "phan": "1"}),
        "Hạng mục gốc": _item("Hạng mục gốc", "Ghi chú phân loại gốc", "rule", 0.9, rule="tach-theo-dau", args={"dau": " | ", "phan": "2"}),
    }
    asked = []

    def chat_json(messages, schema, **kw):
        payload = json.loads(messages[-1]["content"])
        if schema is convert_read.CHECK_SCHEMA:  # lượt AI tự kiểm (bước 12): coi như mọi cột đạt
            return {"data": {"cot": []}}
        if schema is convert_read.UNDERSTAND_SCHEMA:
            return {"data": {"cot_nguon": [], "cot_mau": []}}
        names = [c["ten"] for c in payload["cot_mau"]]
        asked.append(names)
        if len(asked) == 1:  # lượt đầu: JSON hợp lệ nhưng chỉ trả 1 cột
            names = [n for n in names if n == "Khu vực triển khai"]
        return {"data": {"cot": [full[n] for n in names if n in full]}}

    monkeypatch.setattr(convert_read.client, "chat_json", chat_json)
    by, info = _ai_run(H1, R1, [T1])
    assert len(asked) >= 2 and "Hạng mục gốc" in asked[1] and "Khu vực triển khai" not in asked[1]
    assert info["answered"] == 2


def test_columns_still_missing_are_asked_one_by_one(monkeypatch, ai):
    asked = []

    def chat_json(messages, schema, **kw):
        payload = json.loads(messages[-1]["content"])
        if schema is convert_read.CHECK_SCHEMA:  # lượt AI tự kiểm (bước 12): coi như mọi cột đạt
            return {"data": {"cot": []}}
        if schema is convert_read.UNDERSTAND_SCHEMA:
            return {"data": {"cot_nguon": [], "cot_mau": []}}
        names = [c["ten"] for c in payload["cot_mau"]]
        asked.append(names)
        if len(names) > 1:  # lô nhiều cột: model chỉ trả 1 cột; hỏi riêng từng cột thì trả đủ
            names = names[:1]
        return {"data": {"cot": [_item(n, "Tiêu đề sự cố", "copy", 0.9) for n in names]}}

    monkeypatch.setattr(convert_read.client, "chat_json", chat_json)
    by, info = _ai_run(H1, R1, [T1])
    assert info["answered"] == info["total"] and not info["errors"]
    assert any(len(a) == 1 for a in asked)


def test_ai_pipeline_missing_sources_or_no_effect_falls_back_to_rules(ai):
    ai["map"] = {
        # dùng {1} mà chỉ một cột nguồn: ra "x - " thiếu phần, phải giữ bộ luật
        "Đội ngũ phụ trách": _item("Đội ngũ phụ trách", "Người xử lý chính", "pipeline", 0.95, steps=[{"op": "template", "args": [{"name": "text", "value": "{0} - {1}"}]}]),
        # tách theo dấu cách mà ra nguyên họ tên: bước không có tác dụng
        "Khu vực triển khai": _item("Khu vực triển khai", "Ghi chú phân loại gốc", "pipeline", 0.9, steps=[{"op": "split", "args": [{"name": "sep", "value": "#"}, {"name": "index", "value": "1"}]}]),
    }
    by, info = _ai_run(H1, R1, [T1])
    assert by["Đội ngũ phụ trách"].transform.get("rule") == "gop-nhieu-cot"
    assert by["Khu vực triển khai"].transform.get("kind") != "pipeline" or by["Khu vực triển khai"].level != "ok"
