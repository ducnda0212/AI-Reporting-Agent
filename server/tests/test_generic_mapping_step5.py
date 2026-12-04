"""Bước 5: rule .md (primitive → pattern → rule), quan hệ 1:n / n:1, nhóm B1.5, quy ước B6, trợ lý dùng rule."""
import io
import json

import openpyxl
import pytest

from server.app.ai import convert_assist
from server.app.modules.mapping import ai_matcher
from server.app.modules.mapping.convert_run import run
from server.app.modules.mapping.rules import RuleError, all_rules, parse_rule, run_pipeline, validate_rule
from server.app.modules.mapping.rules.engine import parse_any_date
from server.app.modules.mapping.rules.library import RULES_MD
from server.app.modules.mapping.template_reader import read_template
from test_generic_mapping_step2 import _client


def _xlsx(rows):
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


DESC = "*Mục tiêu:* Tăng tỉ lệ {i}%\n**KPI:** CTR >= {i}%\nRủi ro: thiếu GPU"
HEAD = ["Issue key", "Summary", "Description", "Delivery status", "Delivery status", "Start date"]
ROWS = [[f"P-{i}", f"Việc {i}", DESC.format(i=i), "On track" if i % 2 else "", "" if i % 2 else "Late", f"0{i}/May/26 12:00 AM"] for i in range(1, 7)]
SRC = "\n".join([",".join(HEAD)] + [",".join(f'"{c}"' for c in r) for r in ROWS]).encode()
TPL = _xlsx([["Mã DA", "Công việc", "Mục tiêu", "KPI", "Trạng thái", "Ngày bắt đầu", "Khối"], ["", "", "", "", "", "", "Khối KD"], ["", "", "", "", "", "", "Khối KD"]])


def _analyze():
    r = _client().post("/api/v1/convert/analyze", files={"source_file": ("a.csv", SRC, "text/csv"), "template_file": ("m.xlsx", TPL, "application/octet-stream")})
    assert r.status_code == 200, r.text
    return r.json()


# ---------------- engine + library ----------------

def test_every_builtin_rule_passes_its_own_examples():
    assert len(RULES_MD) == len(all_rules()) >= 9
    for md in RULES_MD:
        r = parse_rule(md)
        assert validate_rule(r) == [], r.rule_id
        assert r.examples and r.cardinality in ("1:1", "1:n", "n:1")


def test_primitives():
    v = "1. Mục tiêu A\n2. Phạm vi B"
    assert run_pipeline([{"op": "section", "n": "2"}], [v]).value == "Phạm vi B"
    assert run_pipeline([{"op": "after_label", "label": "kpi"}], ["Mô tả: x\nKPI : 18%"]).value == "18%"
    st = run_pipeline([{"op": "after_label", "label": "KPI"}], ["Không có nhãn"])
    assert st.value == "" and "không thấy nhãn" in st.warning  # không thấy thì để trống, không đoán
    assert run_pipeline([{"op": "coalesce"}], ["", "B", "C"]).value == "B"
    assert run_pipeline([{"op": "concat", "sep": " / "}], ["A", "", "C"]).value == "A / C"
    assert run_pipeline([{"op": "normalize"}], ["Ａ  b​"]).value == "A b"
    assert parse_any_date("46143").strftime("%Y-%m-%d") == "2026-05-01"  # serial Excel (playbook C3)
    assert parse_any_date("01/May/26 12:00 AM").strftime("%Y-%m-%d") == "2026-05-01"


def test_rule_parse_rejects_unknown_primitive_and_wrong_examples():
    bad_op = RULES_MD[0].replace('"op": "after_label"', '"op": "exec_python"')
    with pytest.raises(RuleError, match="không có"):
        parse_rule(bad_op)
    wrong = RULES_MD[0].replace("| nhan=KPI | CTR >= 18% |", "| nhan=KPI | CTR 99% |")
    errs = validate_rule(parse_rule(wrong))
    assert errs and "mong “CTR 99%”" in errs[0]
    no_ex = RULES_MD[4].split("## Ví dụ")[0]
    assert validate_rule(parse_rule(no_ex)) == ["rule cần ít nhất một ví dụ ở phần ## Ví dụ"]


def test_rules_endpoint_and_check_save(tmp_path, monkeypatch):
    from server.app.core.config import settings
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path))
    c = _client()
    j = c.get("/api/v1/convert/rules").json()
    assert {"tach-theo-nhan", "gop-nhieu-cot"} <= {r["rule_id"] for r in j["rules"]} and "after_label" in j["primitives"]
    dup = c.post("/api/v1/convert/rules/check", json={"md": RULES_MD[0], "save": True}).json()
    assert not dup["ok"] and "trùng rule có sẵn" in dup["errors"][0]
    mine = RULES_MD[0].replace("rule_id: tach-theo-nhan", "rule_id: tach-kpi-jira").replace("author", "x")
    ok = c.post("/api/v1/convert/rules/check", json={"md": mine, "save": True}).json()
    assert ok["ok"] and ok["saved"] and (tmp_path / "rules" / "tach-kpi-jira.md").exists()
    assert "tach-kpi-jira" in {r["rule_id"] for r in c.get("/api/v1/convert/rules").json()["rules"]}  # tự import vào kho
    bad = c.post("/api/v1/convert/rules/check", json={"md": "---\nrule_id: x\n---\n## Pipeline\nkhông có json", "save": True}).json()
    assert not bad["ok"] and bad["errors"]


# ---------------- chạy: rule, n:1, const ----------------

def test_run_with_rule_multi_source_and_const():
    hs = ["A", "B", "D"]
    recs = [{"A": "", "B": "x", "D": "Mục tiêu: m1\nKPI: k1"}, {"A": "y", "B": "z", "D": "KPI: k2"}]
    out = run(hs, recs, [
        {"target": "KPI", "source": "D", "transform": {"kind": "rule", "rule": "tach-theo-nhan", "args": {"nhan": "KPI"}}},
        {"target": "Mục tiêu", "source": "D", "transform": {"kind": "rule", "rule": "tach-theo-nhan", "args": {"nhan": "Mục tiêu"}}},
        {"target": "Gộp", "source": "A", "sources": ["A", "B"], "transform": {"kind": "rule", "rule": "lay-cot-co-gia-tri", "args": {}}},
        {"target": "Khối", "source": None, "transform": {"kind": "const", "value": "Khối KD"}},
        {"target": "Lạ", "source": "A", "transform": {"kind": "rule", "rule": "khong-co"}},
    ])
    by = {c["target"]: c for c in out["columns"]}
    assert [p["after"] for p in by["KPI"]["preview"]] == ["k1", "k2"]
    assert by["Mục tiêu"]["preview"][1]["after"] == "" and by["Mục tiêu"]["warn_count"] == 1  # dòng 2 không có nhãn: trống + cảnh báo
    assert [p["after"] for p in by["Gộp"]["preview"]] == ["x", "y"] and by["Gộp"]["preview"][0]["before"] == " | x"
    assert by["Khối"]["filled"] == 2 and by["Lạ"]["warn_count"] == 2  # rule không có: mọi dòng đều báo


def test_preview_endpoint_accepts_sources_and_rules():
    m = [{"target": "T", "source": "Delivery status_0", "sources": ["Delivery status_0", "Delivery status_1"], "transform": {"kind": "rule", "rule": "lay-cot-co-gia-tri"}}]
    r = _client().post("/api/v1/convert/preview", files={"source_file": ("a.csv", SRC, "text/csv")}, data={"mapping": json.dumps(m)})
    assert r.status_code == 200, r.text
    assert r.json()["columns"][0]["filled"] == 6


# ---------------- matcher: B1.5, quan hệ, quy ước ----------------

def test_analyze_auto_splits_labels_merges_copies_and_keeps_template_content():
    by = {p["target"]: p for p in _analyze()["proposals"]}
    kpi, goal = by["KPI"], by["Mục tiêu"]
    assert kpi["source"] == "Description" and kpi["transform"] == {**kpi["transform"], "kind": "rule", "rule": "tach-theo-nhan", "args": {"nhan": "KPI"}}
    assert kpi["relation"] == "1:n" and kpi["category"] == "b" and kpi["level"] == "ok"
    assert kpi["preview"][0]["after"] == "CTR >= 1%" and goal["preview"][0]["after"] == "Tăng tỉ lệ 1%"
    st = by["Trạng thái"]
    assert st["relation"] == "n:1" and st["sources"] == ["Delivery status_0", "Delivery status_1"] and st["transform"]["rule"] == "lay-cot-co-gia-tri"
    assert st["level"] == "wn"  # tên chỉ "có cụm" status: giả thuyết, cần người xem
    kh = by["Khối"]
    assert kh["category"] == "d" and kh["transform"] == {**kh["transform"], "kind": "const", "value": "Khối KD"} and kh["convention"] and kh["level"] == "wn"
    assert by["Mã DA"]["relation"] == "1:1" and by["Mã DA"]["category"] == "a"
    assert by["Ngày bắt đầu"]["source"] == "Start date" and by["Ngày bắt đầu"]["transform"]["kind"] == "date"
    assert by["Ngày bắt đầu"]["preview"][0]["after"] == "01/05/2026"  # mẫu trống nhưng tên là ngày, giá trị Jira "01/May/26 12:00 AM"


def test_template_profile_does_not_warn_about_empty_example_columns():
    j = _analyze()
    codes = {w["code"] for w in j["template_profile"]["warnings"]}
    assert "EMPTY_COLS" not in codes and "SPARSE_ROWS" not in codes  # mẫu chỉ có tiêu đề + vài dòng ví dụ là bình thường


def test_near_tie_is_a_convention_not_a_certainty():
    tpl = read_template(_xlsx([["Người phụ trách"]]), "m.xlsx")
    recs = [{"Assignee": f"Người {i}", "Owner": f"Người {i + 1}"} for i in range(4)]
    p = ai_matcher.analyze(["Assignee", "Owner"], recs, tpl)[0]
    assert p.level == "wn" and p.convention and "dữ liệu không phân xử được" in p.reason


# ---------------- trợ lý AI ----------------

def _fake(monkeypatch, data, sink):
    monkeypatch.setattr(convert_assist.settings, "mode", "vllm")
    monkeypatch.setattr(convert_assist.settings, "api_key", "k")
    monkeypatch.setattr(convert_assist.settings, "base_url", "http://x/v1")
    monkeypatch.setattr(convert_assist.client, "chat_json", lambda messages, schema, **kw: (sink.append(messages), {"data": data})[1])


def test_assist_vllm_rule_and_multi_source_are_validated(monkeypatch):
    sent = []
    _fake(monkeypatch, {"reply": "Tách KPI từ Description.", "changes": [
        {"target": "KPI", "source": "Description", "sources": [], "kind": "rule", "rule": "tach-theo-nhan", "args": [{"name": "nhan", "value": "KPI"}, {"name": "bia", "value": "x"}], "table": [], "fmt": "", "reason": "nhãn KPI: ở 6/6 dòng"},
        {"target": "Trạng thái", "source": "", "sources": ["Delivery status_0", "Delivery status_1"], "kind": "rule", "rule": "gop-nhieu-cot", "args": [{"name": "dau", "value": " / "}], "table": [], "fmt": "", "reason": "hai cột trùng tên"},
        {"target": "Mục tiêu", "source": "Description", "sources": [], "kind": "rule", "rule": "rule-ai-bia", "args": [], "table": [], "fmt": "", "reason": "bịa"},
        {"target": "Công việc", "source": "", "sources": ["Summary", "Issue key"], "kind": "copy", "rule": "", "args": [], "table": [], "fmt": "", "reason": "nhiều nguồn không có rule gộp"},
    ]}, sent)
    mapping = [{"target": t, "source": None, "transform": {"kind": "empty"}} for t in ["KPI", "Trạng thái", "Mục tiêu", "Công việc"]]
    r = _client().post("/api/v1/convert/assist", files={"source_file": ("a.csv", SRC, "text/csv"), "template_file": ("m.xlsx", TPL, "application/octet-stream")},
                       data={"mapping": json.dumps(mapping)})
    assert r.status_code == 200, r.text
    by = {c["target"]: c for c in r.json()["changes"]}
    assert set(by) == {"KPI", "Trạng thái"}  # rule bịa, nhiều nguồn mà không có rule gộp: bị loại
    assert by["KPI"]["transform"]["args"] == {"nhan": "KPI"} and by["KPI"]["after"] == "CTR >= 1%"  # tham số bịa bị bỏ
    assert by["Trạng thái"]["sources"] == ["Delivery status_0", "Delivery status_1"] and by["Trạng thái"]["after"] == "On track"
    prompt = json.dumps(sent[0], ensure_ascii=False)
    assert "thu_vien_rule" in prompt and "tach-theo-nhan" in prompt and "nhan_trong_o" in prompt and "tat_ca_gia_tri" in prompt
    assert "o_day_du" in prompt and "the_cot" in prompt and "tinh-toan" in prompt and "buoc_an_toan" in prompt
