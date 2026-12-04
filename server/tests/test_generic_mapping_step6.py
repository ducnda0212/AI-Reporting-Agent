"""Bước 6: AI đọc giá trị từng cột rồi nối (B1–B6), code đo trước và kiểm sau (B0, B4, B7). V-LLM được thay bằng hàm giả."""
import pytest

from server.app.ai import convert_read
from server.app.ai.llm import VllmError
from server.app.ai.masking import Masker
from server.app.ai.settings import settings
from test_generic_mapping_step5 import HEAD, ROWS, _analyze


def _item(target, source="", kind="copy", conf=0.9, layer="du_lieu", rule="", args=None, sources=None, table=None, fmt="", why="đã đọc giá trị", alt=""):
    return {"target": target, "source": source, "sources": sources or [], "kind": kind, "rule": rule,
            "args": [{"name": k, "value": v} for k, v in (args or {}).items()], "table": table or [], "fmt": fmt,
            "tin_cay": conf, "lop": layer, "ung_vien_khac": alt, "ly_do": why}


@pytest.fixture
def fake_ai(monkeypatch):
    """Bật chế độ vllm và thay V-LLM bằng một hàm trả lời theo bảng `answers` (target -> item); ghi lại các lượt gọi."""
    state = {"answers": {}, "calls": [], "error": None, "understand": {"cot_nguon": [], "cot_mau": []}, "u_calls": []}
    monkeypatch.setattr(settings, "mode", "vllm")
    monkeypatch.setattr(settings, "problems", lambda: [])

    def chat_json(messages, schema, **kw):
        import json
        payload = json.loads(messages[-1]["content"])
        if schema is convert_read.UNDERSTAND_SCHEMA:  # pha 1: đọc hiểu nghĩa cột
            state["u_calls"].append(payload)
            if state["error"]:
                raise VllmError(state["error"])
            return {"data": state["understand"]}
        if schema is convert_read.CHECK_SCHEMA:  # lượt AI tự kiểm kết quả (bước 12): các test cũ coi như mọi cột đạt
            state.setdefault("check_calls", []).append(payload)
            return {"data": state.get("check") or {"cot": []}}
        state["calls"].append(payload)
        if state["error"]:
            raise VllmError(state["error"])
        return {"data": {"cot": [state["answers"][c["ten"]] for c in payload["cot_mau"] if c["ten"] in state["answers"]]}}

    monkeypatch.setattr(convert_read.client, "chat_json", chat_json)
    return state


def _by(res):
    return {p["target"]: p for p in res["proposals"]}


def test_ai_reads_values_and_code_verifies(fake_ai):
    fake_ai["answers"] = {
        "Mã DA": _item("Mã DA", "Issue key", conf=0.95, why="nguồn có P-1…P-6, đúng dạng mã"),
        "Công việc": _item("Công việc", "Summary", conf=0.9),
        "KPI": _item("KPI", "Description", "rule", 0.92, rule="tach-theo-nhan", args={"nhan": "KPI"}, why="ô Description có nhãn KPI: ở 6/6 dòng"),
        "Trạng thái": _item("Trạng thái", "Delivery status_0", "rule", 0.9, rule="lay-cot-co-gia-tri", sources=["Delivery status_0", "Delivery status_1"]),
        "Ngày bắt đầu": _item("Ngày bắt đầu", "Start date", "date", 0.9, fmt="%d/%m/%Y"),
        "Khối": _item("Khối", "", "empty", 0.0, "khong_biet", why="file không có cột đơn vị"),
        # "Mục tiêu" cố ý không trả lời: phải giữ đề xuất của bộ luật
    }
    res = _analyze()
    by = _by(res)
    assert res["ai"]["mode"] == "vllm" and res["ai"]["answered"] == 6 and res["ai"]["total"] == 7
    pack = {c["ten"]: c for c in fake_ai["calls"][0]["cot_nguon"]}
    assert ["P-1", 1] in pack["Issue key"]["tat_ca_gia_tri"]          # cột ngắn: gửi đủ giá trị
    assert ["KPI", 6] in pack["Description"]["the_cot"]["nhan_trong_o"]  # cấu trúc trong ô đã đo sẵn
    cells = pack["Description"].get("o_day_du") or [v for v, _ in pack["Description"]["tat_ca_gia_tri"]]
    assert cells and not any(v.endswith("…") for v in cells)  # ô gửi NGUYÊN VĂN, không cắt
    assert fake_ai["u_calls"] and fake_ai["calls"][0]["dong_mau"]  # có pha đọc hiểu, và AI thấy dòng nguyên hàng
    assert by["Mã DA"]["level"] == "ok" and by["Mã DA"]["source"] == "Issue key"
    assert any("Chạy thử trên 6 dòng" in e for e in by["Mã DA"]["evidence"])
    assert by["KPI"]["transform"]["rule"] == "tach-theo-nhan" and by["KPI"]["preview"][0]["after"].startswith("CTR")
    assert by["KPI"]["relation"] == "1:n"
    assert by["Trạng thái"]["sources"] == ["Delivery status_0", "Delivery status_1"] and by["Trạng thái"]["relation"] == "n:1"
    assert by["Ngày bắt đầu"]["preview"][0]["after"] == "01/05/2026"
    assert by["Khối"]["transform"]["kind"] == "const"  # AI không thấy nguồn, mẫu có sẵn nội dung: giữ đề xuất nhóm d
    assert any("AI không trả lời" in e for e in by["Mục tiêu"]["evidence"])


def test_wrong_type_and_invented_column_are_caught(fake_ai):
    fake_ai["answers"] = {
        "Ngày bắt đầu": _item("Ngày bắt đầu", "Summary", conf=0.95, why="tự tin sai"),  # văn bản vào cột ngày
        "Mã DA": _item("Mã DA", "Project Code", conf=0.99),                              # cột không có trong file
    }
    by = _by(_analyze())
    assert by["Ngày bắt đầu"]["level"] != "ok" and "ngày" in by["Ngày bắt đầu"]["reason"]
    assert by["Mã DA"]["source"] != "Project Code"


def test_disagreement_with_rule_matcher_is_shown(fake_ai):
    fake_ai["answers"] = {"Mã DA": _item("Mã DA", "Summary", conf=0.95, why="nhầm")}
    p = _by(_analyze())["Mã DA"]
    assert p["level"] == "wn" and "bộ so khớp bằng luật chọn “Issue key”" in p["reason"]


def test_convention_is_never_auto(fake_ai):
    fake_ai["answers"] = {"Công việc": _item("Công việc", "Summary", conf=0.95, layer="quy_uoc", alt="Description")}
    p = _by(_analyze())["Công việc"]
    assert p["level"] == "wn" and p["convention"] and "Description" in p["reason"]


def test_vllm_error_falls_back_to_rules(fake_ai):
    fake_ai["error"] = "Không kết nối được V-LLM"
    res = _analyze()
    assert res["ai"]["errors"] and res["ai"]["answered"] == 0
    assert _by(res)["Mã DA"]["source"] == "Issue key"


def test_mock_mode_does_not_call_ai():
    res = _analyze()
    assert res["ai"]["mode"] == "rule"


def test_reading_pack_masks_and_shrinks():
    headers = ["Assignee", "Note"]
    recs = [{"Assignee": f"Nguyễn Văn A{i % 3}", "Note": f"mail a{i}@x.com " + "dài " * 60} for i in range(40)]
    m = Masker(True)
    m.add(*{r["Assignee"] for r in recs})
    full = convert_read.reading_pack(headers, recs, m, 0)
    assert all("[Người" in v for v, _ in full[0]["tat_ca_gia_tri"])
    assert "@" not in str(full[1])
    small = convert_read.reading_pack(headers, recs, m, 3)
    assert len(small[1]["o_day_du"]) < len(full[1]["o_day_du"])
    assert all(len(v) > 200 and "…" not in v for v in full[1]["o_day_du"])  # ô dài vẫn gửi nguyên văn ở level 0


def test_batches_follow_budget():
    cols = [{"ten": f"Cột {i}", "kieu": "text"} for i in range(40)]
    assert len(convert_read.plan_batches(100, cols, 10_000)) == 3   # tối đa 14 cột một lượt
    assert len(convert_read.plan_batches(100, cols, 250)) > 3        # giới hạn nhỏ: chia nhỏ hơn


# ---------------- gióng ví dụ mẫu vào ô nguồn (cắt từ đâu tới đâu) ----------------
import io
import openpyxl
from test_generic_mapping_step2 import _client


def _x(rows):
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


PROJ = [("PMOGOLD-101", "I.A.3.PAI – Cá nhân hóa trải nghiệm", "Epic"), ("PMOGOLD-102", "I.A.3.1 Điều phối thí điểm", "Task"),
        ("PMOGOLD-103", "I.A.4.1 Tối ưu ghép chuyến", "Task"), ("PMOGOLD-104", "I.A.4.2 Gợi ý món ăn", "Task"),
        ("PMOGOLD-105", "I.A.4.3 Tối ưu định tuyến", "Task"), ("PMOGOLD-106", "I.A.5.1 Nền tảng thực thi", "Task")]
SRC2 = "\n".join(["Issue key,Summary,Issue Type"] + [",".join(f'"{c}"' for c in r) for r in PROJ]).encode()
TPL2 = _x([["Mã DA", "Công việc"], ["I.A.3.1", "Điều phối thí điểm"], ["I.A.4.1", "Tối ưu ghép chuyến"], ["I.A.4.2", "Gợi ý món ăn"]])


def _an2(src=SRC2, tpl=TPL2):
    r = _client().post("/api/v1/convert/analyze", files={"source_file": ("a.csv", src, "text/csv"), "template_file": ("m.xlsx", tpl, "application/octet-stream")})
    assert r.status_code == 200, r.text
    return {p["target"]: p for p in r.json()["proposals"]}


def test_template_examples_decide_where_to_cut_without_ai():
    by = _an2()
    ma, cv = by["Mã DA"], by["Công việc"]
    assert ma["source"] == "Summary" and ma["transform"]["kind"] == "cut_code" and ma["level"] == "ok"   # không phải Issue key dù tên giống
    assert [c["after"] for c in ma["preview"] if c["after"]][:2] == ["I.A.3.1", "I.A.4.1"]
    assert cv["source"] == "Summary" and cv["transform"]["kind"] == "drop_code"
    assert cv["preview"][1]["after"] == "Điều phối thí điểm"


def test_alignment_unit():
    from server.app.modules.mapping import alignment as AL
    a = AL.align(["I.A.3.1", "I.A.4.1", "I.A.4.2"], [r[1] for r in PROJ])
    assert a.mode == "lay_dau_o" and a.hit == 3 and a.transform["kind"] == "cut_code"
    assert AL.align(["I.A.3.1", "I.A.4.1"], [r[0] for r in PROJ]) is None            # Issue key không chứa ví dụ nào
    assert AL.codelike(["I.A.3.1", "I.A.4.1"]) and not AL.codelike(["Điều phối", "Gợi ý món"])


def test_ai_pack_carries_examples_and_hints(fake_ai):
    fake_ai["answers"] = {"Mã DA": _item("Mã DA", "Issue key", conf=0.95, why="tên giống")}  # AI nhầm theo tên
    by = _an2()
    tpl = {c["ten"]: c for c in fake_ai["calls"][0]["cot_mau"]}
    assert "I.A.3.1" in tpl["Mã DA"]["vi_du"]
    hint = tpl["Mã DA"]["goi_y_cat"][0]
    assert hint["cot_nguon"] == "Summary" and hint["cach"] == "lay_dau_o"
    assert by["Mã DA"]["level"] != "ok" and "Issue key" in by["Mã DA"]["reason"]          # AI nhầm bị chặn, bộ luật được dùng thay và nêu rõ AI đã đề xuất gì


def test_ai_wrong_shape_is_penalised_by_examples(fake_ai):
    fake_ai["answers"] = {"Mã DA": _item("Mã DA", "Summary", "cut_code", 0.9, why="mã ở đầu Summary"),
                          "Công việc": _item("Công việc", "Summary", "drop_code", 0.9, why="phần sau mã")}
    by = _an2()
    assert by["Mã DA"]["level"] == "ok" and by["Công việc"]["level"] == "ok"
    assert any("Đối chiếu ví dụ mẫu" in e for e in by["Mã DA"]["evidence"] + by["Công việc"]["evidence"])


# ---------------- luồng tiến độ /analyze/stream ----------------
import json as _json


def _stream(src=SRC2, tpl=TPL2):
    r = _client().post("/api/v1/convert/analyze/stream", files={"source_file": ("a.csv", src, "text/csv"), "template_file": ("m.xlsx", tpl, "application/octet-stream")})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/x-ndjson")
    return [_json.loads(x) for x in r.text.splitlines() if x.strip()]


def test_stream_reports_steps_and_each_match_then_the_full_result():
    ev = _stream()
    kinds = [e["e"] for e in ev]
    assert kinds[-1] == "done" and kinds.count("match") == 2
    steps = [(e["i"], e["status"]) for e in ev if e["e"] == "step"]
    assert steps.index((0, "end")) < steps.index((1, "start")) < steps.index((3, "start")) < steps.index((4, "end"))
    m = {e["target"]: e for e in ev if e["e"] == "match"}
    assert m["Mã DA"]["sources"] == ["Summary"] and m["Mã DA"]["how"] == "lấy mã ở đầu ô" and m["Mã DA"]["level"] == "ok"
    assert m["Công việc"]["how"] == "bỏ mã, giữ phần tên"
    done = ev[-1]["result"]
    assert [p["target"] for p in done["proposals"]] == ["Mã DA", "Công việc"] and done["ai"]["mode"] == "rule"


def test_stream_with_ai_emits_matches_per_batch(fake_ai):
    fake_ai["answers"] = {"Mã DA": _item("Mã DA", "Summary", "cut_code", 0.9, why="mã ở đầu Summary"),
                          "Công việc": _item("Công việc", "Summary", "drop_code", 0.9, why="phần sau mã")}
    ev = _stream()
    assert any(e["e"] == "ai" and e["total"] == 2 for e in ev) and any(e["e"] == "batch" for e in ev)
    assert ev[-1]["result"]["ai"]["mode"] == "vllm"
    assert [e["target"] for e in ev if e["e"] == "match"] == ["Mã DA", "Công việc"]


def test_stream_file_errors_are_plain_http_errors():
    r = _client().post("/api/v1/convert/analyze/stream", files={"source_file": ("a.txt", b"x", "text/plain"), "template_file": ("m.xlsx", TPL2, "application/octet-stream")})
    assert r.status_code == 422
