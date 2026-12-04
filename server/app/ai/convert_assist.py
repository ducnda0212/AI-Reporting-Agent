"""Trợ lý nối cột cho luồng "chuyển sang mẫu báo cáo khác".

V-LLM nhận HỒ SƠ do code đã đo (kiểu, số ô có dữ liệu, phân bố nhãn, nhãn tìm thấy trong ô) của từng cột nguồn và cột mẫu, cùng thư viện
rule có sẵn, rồi đề xuất cách nối theo quy trình của playbook (B1 giả thuyết → B2 giá trị thật → B3 điểm → B4 ngưỡng → B5 để trống → B6 quy ước).
Code quyết định: chỉ nhận cột có thật, phép biến đổi / rule có thật, tham số có thật; tự chạy thử để cho thấy trước → sau.
Tên người và email được che trước khi gửi (AI_MASK_NAMES).
"""
from __future__ import annotations

import json
import re

from server.app.modules.mapping import ai_matcher
from server.app.modules.mapping.convert_run import run as run_mapping
from server.app.modules.mapping.fingerprint import norm_col
from server.app.modules.mapping.profile import distribution, kind_of
from server.app.modules.mapping.rules import all_rules
from server.app.modules.mapping.template_reader import TemplateSchema

from .llm import VllmError, client
from .masking import Masker, hide_contact
from .settings import settings

KINDS = ("copy", "cut_code", "drop_code", "value_map", "date", "empty", "rule", "pipeline", "ai")  # không có email_to_name (cần bảng tên); gộp/tính nhiều cột dùng rule n:1
MAX_COLS, MAX_SAMPLES, MAX_CELL, MAX_CHANGES, MAX_HISTORY = 120, 6, 60, 60, 6
_PERSON = re.compile(r"assignee|reporter|creator|owner|\bpic\b|người|nguoi|phụ trách|phu trach|lead|manager|reviewer|nhân sự|nhan su", re.I)

SYSTEM = """Bạn là kỹ sư ánh xạ dữ liệu trong công cụ chuyển một file bất kỳ (cot_nguon) sang một mẫu báo cáo bất kỳ (cot_mau).
Code gửi cho mỗi cột nguồn: "the_cot" (đo trên TOÀN cột: kiểu, cách viết, nhãn trong ô như "[Mô tả]:", dấu ngăn chia phần + giá trị
từng phần), "o_day_du" (2–4 ô NGUYÊN VĂN, không bị cắt) hoặc "tat_ca_gia_tri" (mọi giá trị khác nhau của cột ngắn); "dong_mau" là vài
dòng nguyên hàng. Như vậy bạn ĐỌC ĐƯỢC giá trị thật, đừng nói là không thấy dữ liệu. Ô hiếm hoi rất dài mới có ghi "[còn N ký tự]".

Quy trình bắt buộc cho từng cột mẫu cần xử lý:
B1. Đọc tên cột mẫu, nghĩ ra NHIỀU ứng viên trong cot_nguon (trùng nghĩa, viết tắt, dịch Việt–Anh). Tên chỉ là giả thuyết.
B2. Kiểm giá trị thật của ứng viên: kiểu (ngày/số/danh sách/văn bản), tập nhãn, phân bố, cấu trúc trong ô (nhãn, mục đánh số, "Mã - Tên").
B3. Chọn theo thứ tự bằng chứng: phân bố > kiểu > cấu trúc > tên > vị trí. Hai cột cùng nhãn phổ biến thì so CẢ vector nhãn.
B4. Chỉ đề xuất khi bằng chứng rõ. Không đủ bằng chứng thì để source rỗng (""), KHÔNG đoán.
B5. Không có ứng viên: để trống. Không bịa giá trị, không điền "N/A".
B6. Hai ứng viên ngang nhau mà dữ liệu không phân xử được: chọn một, ghi rõ trong reason là "quy ước, cần xác nhận".

Quan hệ (tầng ô):
- 1:1: một cột nguồn → một cột mẫu (kind copy/date/value_map/cut_code/drop_code).
- 1:n: một ô nguồn chứa nhiều phần (ví dụ "Mục tiêu: … KPI: …") → mỗi cột mẫu dùng một rule tách riêng, cùng source. Xem nhan_trong_o.
- n:1: nhiều cột nguồn → một cột mẫu: điền "sources" (≥2 cột, đúng thứ tự) và dùng rule có cardinality n:1 (gộp hoặc lấy cột đầu có giá trị).

Phép biến đổi ("kind"): copy, cut_code (lấy mã ở đầu ô), drop_code (bỏ mã ở đầu, giữ tên), value_map (bảng "table" from→to; from phải là giá trị
THẤY trong nguồn; to phải thuộc "cho_phep" của cột mẫu nếu có), date (fmt kiểu Python "%d/%m/%Y"), empty, rule (dùng một rule
trong thu_vien_rule: ghi "rule" = rule_id và "args" = các tham số, xem "vi_du" của rule), pipeline ("steps" ghép từ buoc_an_toan).
Thư viện CÓ SẴN phép tính: rule tinh-toan (sources theo thứ tự {0},{1}…; bieu_thuc như "{0} - {1}" = hiệu hai ngày ra số ngày, "{0} - today",
"{1} / {0}"; tiền "200.000.000 đ" tự đọc), gan-nhan-dieu-kien (Quá hạn/Đúng hạn), quy-doi-danh-muc (Open/In Progress/Critical → nhãn tiếng Việt),
gop-nhieu-cot (bỏ trùng), tach-theo-nhan (cả nhãn giữa dòng "[Tác động]:"), tach-theo-dau, chuan-hoa-so, phan-bo-theo-tuan, doi-dang-ma.
Gắn nhãn NHIỀU NHÁNH theo ngưỡng (vd hài lòng theo điểm trung bình): pipeline [calc expr "({0}+{1}+{2})/3", case cases
"{x} >= 4.5 => Hài lòng cao; {x} >= 3.5 => Bình thường" other "Cần xử lý gấp"] với sources là các cột điểm theo thứ tự; {x} = kết quả bước trước.
kind "ai" = V-LLM ĐỌC chữ tự do của từng dòng rồi điền (phân loại chủ đề / vấn đề / cảm xúc từ bình luận, tóm tắt phản hồi, rút ý, cột "(AI)"):
sources = các cột chữ cần đọc; args task = phan_loai | tom_tat | trich_y, nhan = "Tài xế; Ứng dụng; Giá; Khác" (bỏ trống thì code tự đặt
bộ nhãn chung), nhieu_nhan = "có" nếu một dòng nhiều nhãn, huong_dan = một câu nói rõ cần gì. Người dùng nhờ "tự phân loại / tóm tắt feedback"
thì dùng kind này, đừng nói là không có nguồn. Không dùng ai khi copy / rule / pipeline làm được.

Ràng buộc:
- Chép đúng từng ký tự tên cột có trong danh sách. Không tự đặt tên cột, rule hay tham số không có.
- Mỗi đề xuất có "reason": một câu tiếng Việt nêu SỐ ĐO đã dùng (ví dụ "phân bố On track 9 · At risk 7 trùng mẫu", "nhãn KPI: có ở 17/18 dòng").
- Chỉ đề xuất cho cột mẫu được nhờ hoặc đang trống/chưa chắc; không đụng cột đã nối ổn trừ khi người dùng yêu cầu.
- Người dùng có thể ra lệnh ("Mã DA lấy từ Epic Key", "KPI tách từ Description theo nhãn KPI").
- "reply": 1–3 câu tiếng Việt: bạn đã đọc ra gì, chỗ nào là quy ước cần xác nhận, chỗ nào không có nguồn nên để trống.

Khi người dùng nói bằng lời thường để SỬA một cột đang nối (ví dụ "không lấy chữ GSM", "chỉ lấy từ HN", "bỏ phần trong ngoặc", "viết hoa"):
- Hiểu yêu cầu theo kết quả người dùng muốn THẤY trong ô, không theo từng chữ. "không lấy chữ X" / "bỏ X" = ô kết quả không còn X
  (kể cả dấu nối đi kèm như "X-"); "chỉ lấy từ Y" = kết quả bắt đầu từ Y; "giữ như cũ nhưng …" = giữ cách đang làm rồi thêm bước.
- Đọc "cach_doi" và "vi_du_hien_tai" của cột đó trong dang_noi. GIỮ phần đang đúng, chỉ thêm hoặc sửa bước để đạt yêu cầu.
  Cách hiện tại là rule hay kind khác thì viết lại thành pipeline tương đương rồi thêm bước (vd đang lấy phần trước ngoặc → regex "^[^(]+" rồi trim).
- Pipeline bắt đầu từ giá trị ô nguồn đầu tiên; KHÔNG cần bước "take" trừ khi lấy ô nguồn khác. Tên tham số đúng như buoc_an_toan:
  replace(find, repl), regex(pattern, group), split(sep, index), trim, normalize(case), wrap(prefix, suffix), reformat(pattern, template).
  Ví dụ: "GSM-HN-APP-2026-0142 (Khẩn)" + yêu cầu "không lấy GSM, bỏ ngoặc" → steps [regex pattern "^[^(]+", trim, replace find "GSM-" repl ""] → "HN-APP-2026-0142".
- Tự kiểm: áp các bước lên vi_du_hien_tai trong đầu; nếu kết quả còn thứ người dùng muốn bỏ thì sửa lại trước khi trả.
- "reason" và "reply" chỉ mô tả ĐÚNG những gì các bước làm, kèm một ví dụ trước → sau. Không hứa điều mà changes không làm.
- Không làm được bằng các bước có sẵn thì nói rõ trong reply và để changes rỗng cho cột đó.
Nhật ký: mỗi cột trong dang_noi có "ai_luc_dau" (AI đã nối thế nào lúc phân tích, chắc bao nhiêu, vì sao), "trang_thai" và "da_xay_ra"
(trợ lý đã đề xuất gì, người dùng đã sửa, đồng ý hay hoàn tác gì, mới nhất ở cuối). Đó là trí nhớ của bạn về phiên này:
- Hỏi "bạn đã làm gì", "sao cột X ra vậy" → trả lời theo nhật ký và cach_doi, không bịa.
- Cột người dùng đã tự chọn hoặc đã đồng ý: KHÔNG đổi, trừ khi họ yêu cầu đúng cột đó.
- Đề xuất người dùng đã hoàn tác: đừng đề xuất lại y như vậy.
- "dang_chon" là cột (và ô) người dùng đang bấm chọn trên bảng. Câu không nêu tên cột ("bỏ chữ này", "sai rồi", "sửa lại", "cột này")
  là nói về dang_chon.

Công cụ: khi cần biết thêm thì GỌI, đừng đoán. Điền "goi" (danh sách lời gọi) và để changes rỗng; code chạy rồi gửi lại "ket_qua_cong_cu".
- xem_cot (cot): cột mẫu → cách đang nối đầy đủ, 5 ví dụ nguồn → ra, nhật ký; cột nguồn → các giá trị khác nhau của cột.
- xem_o (dong, cot): mọi ô nguồn của dòng đó (đếm từ 1) và kết quả đang ra của cột mẫu cot.
- tim (tim): những ô nguồn có chứa chữ đó (dòng, cột, giá trị).
- chay_thu (thu): chạy thử MỘT đề xuất (cùng dạng một phần tử changes) trên dữ liệu thật → 5 ví dụ trước → sau, hoặc lý do bị loại.
Với lệnh sửa của người dùng, nên chay_thu trước rồi mới trả changes. "con_luot" là số lượt gọi còn lại; con_luot = 0 thì phải trả lời luôn.
Đủ thông tin rồi thì "goi" rỗng, điền changes và reply. Các trường không dùng của một lời gọi để "" hoặc 0.
Trả về đúng một đối tượng JSON theo schema."""

_ARGS = {"type": "array", "items": {"type": "object", "properties": {"name": {"type": "string"}, "value": {"type": "string"}}, "required": ["name", "value"]}}
CHANGE = {"type": "object", "properties": {
    "target": {"type": "string"}, "source": {"type": "string"},
    "sources": {"type": "array", "items": {"type": "string"}},
    "kind": {"type": "string", "enum": list(KINDS)},
    "rule": {"type": "string"}, "args": _ARGS,
    "table": {"type": "array", "items": {"type": "object", "properties": {"from": {"type": "string"}, "to": {"type": "string"}}, "required": ["from", "to"]}},
    "fmt": {"type": "string"}, "reason": {"type": "string"},
    "steps": {"type": "array", "items": {"type": "object", "properties": {"op": {"type": "string"}, "args": _ARGS}, "required": ["op", "args"]}},
}, "required": ["target", "source", "sources", "kind", "rule", "args", "table", "fmt", "steps", "reason"]}
TOOLS = ("xem_cot", "xem_o", "tim", "chay_thu")
MAX_TOOL_CALLS = 6

SCHEMA = {
    "type": "object",
    "properties": {
        "goi": {"type": "array", "items": {"type": "object", "properties": {
            "tool": {"type": "string", "enum": list(TOOLS)}, "cot": {"type": "string"}, "dong": {"type": "integer"}, "tim": {"type": "string"}, "thu": CHANGE,
        }, "required": ["tool", "cot", "dong", "tim", "thu"]}},
        "reply": {"type": "string"},
        "changes": {"type": "array", "items": {"type": "object", "properties": {
            "target": {"type": "string"}, "source": {"type": "string"},
            "sources": {"type": "array", "items": {"type": "string"}},
            "kind": {"type": "string", "enum": list(KINDS)},
            "rule": {"type": "string"},
            "args": {"type": "array", "items": {"type": "object", "properties": {"name": {"type": "string"}, "value": {"type": "string"}}, "required": ["name", "value"]}},
            "table": {"type": "array", "items": {"type": "object", "properties": {"from": {"type": "string"}, "to": {"type": "string"}}, "required": ["from", "to"]}},
            "fmt": {"type": "string"}, "reason": {"type": "string"},
            "steps": {"type": "array", "items": {"type": "object", "properties": {
                "op": {"type": "string"},
                "args": {"type": "array", "items": {"type": "object", "properties": {"name": {"type": "string"}, "value": {"type": "string"}}, "required": ["name", "value"]}},
            }, "required": ["op", "args"]}},
        }, "required": ["target", "source", "sources", "kind", "rule", "args", "table", "fmt", "steps", "reason"]}},
    },
    "required": ["goi", "reply", "changes"],
}


def _cut(v: str) -> str:
    v = re.sub(r"\s+", " ", v).strip()
    return v if len(v) <= MAX_CELL else v[:MAX_CELL] + "…"


def profile_source(headers: list[str], records: list[dict], masker: Masker) -> list[dict]:
    """Mỗi cột nguồn: tên, kiểu, tỷ lệ có dữ liệu, phân bố nhãn (nếu là danh sách) hoặc vài giá trị mẫu, nhãn tìm thấy trong ô (đã che tên người, email)."""
    labels = ai_matcher.label_index(headers, records)
    out = []
    for h in headers[:MAX_COLS]:
        vals = [(r.get(h) or "").strip() for r in records]
        vals = [v for v in vals if v]
        dist = distribution(vals)
        d = {"ten": h, "kieu": kind_of(vals), "co_du_lieu": f"{len(vals)}/{len(records)}", "so_gia_tri_khac_nhau": len(dist)}
        if 1 < len(dist) <= 12:
            d["phan_bo"] = [[masker.mask(_cut(v)), n] for v, n in dist[:12]]
        else:
            d["gia_tri_mau"] = [masker.mask(_cut(v)) for v, _ in dist[:MAX_SAMPLES]]
        if h in labels:
            d["nhan_trong_o"] = [[lab, n] for lab, n, _ in sorted(labels[h].values(), key=lambda x: -x[1])[:10]]
        out.append(d)
    return out


def rule_catalog() -> list[dict]:
    """Thư viện rule gửi AI: tên, khi nào dùng, tham số, và MỘT ví dụ chạy thật (AI nhìn ví dụ là biết điền tham số thế nào)."""
    out = []
    for r in all_rules().values():
        d = {"rule_id": r.rule_id, "ten": r.name, "quan_he": r.cardinality, "dung_khi": hide_contact(r.when)[:320],
             "tham_so": [{"ten": p["name"], "bat_buoc": p["required"], "mac_dinh": p["default"][:80], "mo_ta": p["desc"][:160]} for p in r.params]}
        ex = next((e for e in r.examples if e["output"]), r.examples[0] if r.examples else None)
        if ex:
            d["vi_du"] = {"vao": hide_contact(" ‖ ".join(ex["input"]))[:160], "tham_so": ex["args"], "ra": hide_contact(ex["output"])[:120]}
        out.append(d)
    return out


def primitive_catalog() -> dict[str, str]:
    """Các bước an toàn AI được ghép thành "pipeline" khi không rule nào vừa (xem rules/engine.py)."""
    from server.app.modules.mapping.rules.engine import PRIMITIVE_DOC
    return dict(PRIMITIVE_DOC)


def profile_template(tpl: TemplateSchema, masker: Masker) -> list[dict]:
    out = []
    for c in tpl.columns[:MAX_COLS]:
        d = {"ten": c.name, "kieu": c.kind}
        if c.allowed:
            d["cho_phep"] = [masker.mask(_cut(v)) for v in c.allowed]
        if c.examples and not c.allowed:
            d["vi_du"] = [masker.mask(_cut(v)) for v in c.examples[:6]]
        if c.dist:
            d["phan_bo"] = [[masker.mask(_cut(v)), n] for v, n in c.dist]
        if c.const:
            d["noi_dung_san"] = masker.mask(_cut(c.const))
        out.append(d)
    return out


def make_masker(headers: list[str], records: list[dict]) -> Masker:
    m = Masker(settings.mask_names)
    for h in headers:
        if _PERSON.search(h):
            m.add(*dict.fromkeys((r.get(h) or "").strip() for r in records))
    return m


def _transform(c: dict) -> dict | None:
    kind = c["kind"]
    if kind == "rule":
        rule = all_rules().get(str(c.get("rule") or "").strip())
        if rule is None:
            return None  # rule AI tự đặt tên, không có trong kho: bỏ
        names = {p["name"] for p in rule.params}
        raw = c.get("args") or []
        pairs = raw.items() if isinstance(raw, dict) else ((a.get("name"), a.get("value")) for a in raw if isinstance(a, dict))
        args = {str(k): str(v) for k, v in pairs if k in names and v not in (None, "")}
        return {"kind": "rule", "rule": rule.rule_id, "args": args}
    if kind == "value_map":
        table = {p["from"]: p["to"] for p in c.get("table") or [] if p.get("from") and p.get("to")}
        return {"kind": kind, "table": table} if table else None
    if kind == "date":
        fmt = (c.get("fmt") or "").strip()
        return {"kind": kind, "fmt": fmt} if fmt and "%" in fmt else {"kind": kind}
    if kind in ("pipeline", "ai"):
        from .convert_read import _transform as read_transform
        return read_transform(c, [], Masker(False))
    return {"kind": kind}


def validate(raw: list[dict], headers: list[str], tpl_names: list[str], records: list[dict], current: dict[str, dict], masker: Masker,
             notes: list[str] | None = None) -> list[dict]:
    """Giữ đề xuất hợp lệ, tự chạy thử từng cái. Cột mẫu hoặc cột nguồn không có thật, đề xuất trùng cái đang có, đề xuất cho ra kết quả
    y hệt hiện tại đều bị bỏ (lý do ghi vào notes để AI tự sửa ở vòng kiểm)."""
    notes = notes if notes is not None else []
    by_fold = {norm_col(h): h for h in headers}
    t_fold = {norm_col(t): t for t in tpl_names}
    out, seen = [], set()
    for c in raw[:MAX_CHANGES]:
        if not isinstance(c, dict):
            continue
        target = c.get("target") if c.get("target") in tpl_names else t_fold.get(norm_col(str(c.get("target", ""))))
        if not target or target in seen or (c.get("kind") not in KINDS and not c.get("_tf")):
            continue
        src = (c.get("source") or "").strip()
        if src and src not in headers:
            src = by_fold.get(norm_col(src), "")
            if not src:
                continue  # tên cột AI đưa ra không có trong file: bỏ, không đoán
        sources = []
        for x in c.get("sources") or []:
            x = str(x).strip()
            x = x if x in headers else by_fold.get(norm_col(x), "")
            if x and x not in sources:
                sources.append(x)
        if len(sources) >= 2:
            src = src if src in sources else sources[0]
        else:
            sources = []
        pre = c.get("_tf")  # bộ so khớp bằng luật (chế độ mock) đã có sẵn phép biến đổi đầy đủ
        kind = (pre["kind"] if pre else c["kind"]) if src else "empty"
        c = {**c, "kind": kind}
        tf = (pre if pre and src else None) or _transform(c)
        if tf is None:
            continue
        if tf.get("kind") == "ai":
            tf = {**tf, "target": target}
        from .convert_read import multi_ok
        if sources and not multi_ok(tf):
            continue  # nhiều cột nguồn mà không có rule gộp/tính: không biết gộp thế nào, bỏ
        now = current.get(target) or {}
        if (now.get("source") or "") == src and (now.get("sources") or []) == sources and _norm_tf(now.get("transform")) == _norm_tf(tf):
            notes.append(f"{target}: đề xuất trùng y cách đang nối")
            continue
        new = {"target": target, "source": src or None, "sources": sources or None, "transform": tf}
        try:
            run = run_mapping(headers, records, [new])["columns"][0]
        except ValueError:
            notes.append(f"{target}: các bước không chạy được")
            continue
        if now and src:
            try:
                same = _outputs(headers, records, new) == _outputs(headers, records, now)
            except ValueError:
                same = False
            if same:
                notes.append(f"{target}: chạy thử ra kết quả y hệt hiện tại, không đổi gì")
                continue
        ex = next((p for p in run["preview"] if p["before"] or p["after"]), {"before": "", "after": ""})
        seen.add(target)
        out.append({"target": target, "source": src or None, "sources": sources or None, "transform": tf, "reason": masker.unmask(str(c.get("reason") or ""))[:240],
                    "before": ex["before"], "after": ex["after"], "warn_count": run["warn_count"], "filled": run["filled"]})
    return out


def _mock(headers, records, tpl, current) -> dict:
    """Chưa bật V-LLM (AI_MODE=mock): dùng bộ so khớp bằng luật để vẫn có đề xuất cho các cột chưa nối."""
    props = ai_matcher.analyze(headers, records, tpl)
    raw = []
    for p in props:
        if (current.get(p.target) or {}).get("source"):
            continue
        c = p.candidates[0] if p.candidates else None
        if c and c["score"] >= 0.3:
            tf = dict(c.get("transform") or {"kind": "copy"})
            raw.append({"target": p.target, "source": c["source"], "kind": tf.get("kind", "copy"), "_tf": tf, "table": [], "fmt": "",
                        "reason": f"{c['reason']} (bộ so khớp bằng luật, chưa bật V-LLM)"})
    return {"reply": "V-LLM chưa bật (AI_MODE=mock) nên mình chỉ dùng bộ so khớp bằng luật cho các cột chưa nối. Đặt AI_MODE=vllm trong server/.env để AI đọc giá trị từng cột.", "raw": raw}


def assist(headers: list[str], records: list[dict], tpl: TemplateSchema, mapping: list[dict], message: str, history: list[dict] | None = None,
           journal: list[dict] | None = None, focus: dict | None = None) -> dict:
    """-> {mode, reply, changes, tools}. Ném VllmError nếu lượt gọi V-LLM đầu tiên lỗi (route đổi thành 502).
    journal: nhật ký từng cột do trình duyệt ghi (AI lúc phân tích đã nối gì, trợ lý đề xuất gì, người dùng sửa / đồng ý / hoàn tác gì).
    focus: cột (và ô) người dùng đang bấm chọn. Với V-LLM đây là một vòng agent: AI được gọi công cụ (xem cột, xem ô, tìm chữ, chạy thử)
    rồi mới trả đề xuất; code kiểm từng đề xuất và với lệnh người dùng tự gõ thì cho AI xem kết quả chạy thử thật một lần trước khi chốt."""
    current = {m["target"]: m for m in mapping}
    masker = make_masker(headers, records)
    msg = (message or "").strip() or "Đọc giá trị các cột rồi đề xuất nối cho những cột mẫu còn trống hoặc nên xem lại."
    if settings.mode != "vllm":
        m = _mock(headers, records, tpl, current)
        return {"mode": "mock", "reply": m["reply"], "changes": validate(m["raw"], headers, tpl.names, records, current, masker), "tools": []}
    if settings.problems():
        raise VllmError("; ".join(settings.problems()))
    from .convert_read import reading_pack, sample_rows
    jmap = clean_journal(journal, tpl.names)
    payload = {
        "yeu_cau": masker.mask(msg),
        "cot_nguon": reading_pack(headers[:MAX_COLS], records, masker, 1 if len(headers) > 40 else 0),
        "dong_mau": sample_rows(headers[:MAX_COLS], records, masker, 1),
        "cot_mau": profile_template(tpl, masker),
        "dang_noi": current_view(headers, records, mapping, masker, jmap),
        "thu_vien_rule": rule_catalog(),
        "buoc_an_toan": primitive_catalog(),
        "so_dong": len(records),
    }
    sel = focus_view(focus, headers, records, tpl, current, masker)
    if sel:
        payload["dang_chon"] = sel
    messages = [{"role": "system", "content": SYSTEM}]
    for h in (history or [])[-MAX_HISTORY:]:
        if isinstance(h, dict) and h.get("role") in ("user", "assistant") and isinstance(h.get("text"), str):
            messages.append({"role": h["role"], "content": masker.mask(h["text"])[:600]})
    command = is_command(message)
    budget = 4 if command else 2   # số lượt gọi V-LLM tối đa cho một câu
    payload["con_luot"] = budget - 1
    messages.append({"role": "user", "content": json.dumps(payload, ensure_ascii=False)})
    ask = lambda msgs: client.chat_json(msgs, SCHEMA, max_tokens=min(settings.max_tokens * 3, 6000), model=settings.agent_model, repair=True, temperature=0.0)
    box = Toolbox(headers, records, tpl, mapping, jmap, masker)
    best = None          # (data, changes, notes) tốt nhất đến giờ
    checked = False
    for turn in range(budget):
        left = budget - turn - 1
        try:
            res = ask(messages)
        except VllmError:
            if best is None:
                raise
            break  # lượt sau lỗi: giữ kết quả đã có
        data = res["data"] if isinstance(res.get("data"), dict) else {}
        calls = [g for g in data.get("goi") or [] if isinstance(g, dict) and g.get("tool") in TOOLS][:MAX_TOOL_CALLS]
        raw = [c for c in data.get("changes") or [] if isinstance(c, dict)]
        said = {"role": "assistant", "content": json.dumps(data, ensure_ascii=False)[:6000]}
        if calls and not raw and left:
            out = [box.run(g) for g in calls]
            messages = messages + [said, {"role": "user", "content": json.dumps({"ket_qua_cong_cu": out, "con_luot": left - 1,
                         "viec": "Dùng kết quả này để trả lời yêu cầu. Cần thêm thì gọi tiếp; đủ rồi thì goi rỗng, điền changes và reply."}, ensure_ascii=False)}]
            continue
        notes: list[str] = []
        changes = validate([{**c, "reason": c.get("reason", "")} for c in raw], headers, tpl.names, records, current, masker, notes)
        if best is None or changes or not best[1]:
            best = (data, changes, notes)
        verified = bool(changes) and not notes and all(box.was_tried(c) for c in changes)
        if command and not checked and left and (raw or notes) and not verified:
            # Vòng tự kiểm: cho AI xem kết quả chạy thử THẬT của đề xuất (và các đề xuất bị loại vì không đổi gì), so với lời người dùng rồi sửa.
            checked = True
            check = {"yeu_cau": masker.mask(msg), "ket_qua_chay_thu": [preview_view(c, headers, records, masker) for c in changes],
                     "bi_loai": [masker.mask(n) for n in notes], "con_luot": left - 1,
                     "viec": "So kết quả chạy thử với yêu cầu. Đúng rồi thì trả lại y nguyên changes. Chưa đúng (còn chữ cần bỏ, không đổi gì, sai phần) thì sửa "
                             "các bước dựa trên cach_doi hiện tại rồi trả changes mới. reply mô tả đúng kết quả thật, kèm một ví dụ trước → sau."}
            messages = messages + [said, {"role": "user", "content": json.dumps(check, ensure_ascii=False)}]
            continue
        break
    data, changes, notes = best or ({}, [], [])
    reply = masker.unmask(str(data.get("reply") or "").strip()) or ("Mình chưa thấy chỗ nào nên đổi thêm." if not changes else f"Mình đề xuất {len(changes)} thay đổi, bạn xem rồi bấm Áp dụng.")
    if notes and not changes:
        reply += " (Chưa đổi được: " + "; ".join(masker.unmask(n) for n in notes[:3]) + ".)"
    return {"mode": "vllm", "reply": reply[:1200], "changes": changes, "tools": box.trace}


def _norm_tf(t: dict | None) -> dict:
    """So hai cách đổi bỏ qua các khóa rỗng (bản gửi từ trình duyệt có đủ khóa, giá trị None)."""
    return {k: v for k, v in (t or {"kind": "copy"}).items() if v not in (None, "", {}, [])} or {"kind": "copy"}


AUTO_PREFIX = ("Xử lý giúp các cột mẫu AI chưa chắc", "Đọc giá trị các cột rồi đề xuất")


def is_command(message: str | None) -> bool:
    """Người dùng tự gõ (không phải lời nhờ tự động lúc mở màn duyệt)."""
    m = (message or "").strip()
    return bool(m) and not m.startswith(AUTO_PREFIX)


def _outputs(headers: list[str], records: list[dict], m: dict) -> list[str]:
    from server.app.modules.mapping.convert_run import _convert
    from server.app.modules.mapping.convert_run import AI_PREVIEW_ROWS
    _, matrix = _convert(headers, records, [m], ai_limit=AI_PREVIEW_ROWS)
    return [r[0] for r in matrix]


_STATE = {"ai": "AI đề xuất, người dùng chưa xem", "auto": "trợ lý AI đã tự nối", "confirmed": "người dùng đã đồng ý", "edited": "người dùng đã tự chọn"}


def clean_journal(journal: list[dict] | None, tpl_names: list[str]) -> dict[str, dict]:
    """Nhật ký trình duyệt gửi lên -> {cột mẫu: {ai_luc_dau, trang_thai, da_xay_ra}}; chỉ cột mẫu có thật, chuỗi bị cắt ngắn."""
    out: dict[str, dict] = {}
    names = set(tpl_names)
    for j in journal or []:
        if not isinstance(j, dict) or j.get("cot") not in names:
            continue
        d: dict = {}
        a = j.get("ai_dau")
        if isinstance(a, dict):
            d["ai_luc_dau"] = {k: str(a.get(k) or "")[:200] for k in ("nguon", "cach", "chac", "ly_do") if a.get(k) not in (None, "")}
        if j.get("trang_thai") in _STATE:
            d["trang_thai"] = _STATE[j["trang_thai"]]
        ev = [str(e.get("viec") if isinstance(e, dict) else e)[:220] for e in (j.get("su_kien") or [])][-6:]
        if ev:
            d["da_xay_ra"] = ev
        if d:
            out[j["cot"]] = d
    return out


def current_view(headers: list[str], records: list[dict], mapping: list[dict], masker: Masker, journal: dict[str, dict] | None = None,
                 n_ex: int = 2) -> list[dict]:
    """Cách đang nối của từng cột mẫu: cách đổi ĐẦY ĐỦ (bước, tham số), vài ví dụ nguồn → kết quả và nhật ký (AI đã làm gì, người dùng sửa
    gì), để AI sửa tiếp chứ không làm lại từ đầu."""
    out = []
    journal = journal or {}
    for m in mapping[:MAX_COLS]:
        tf = m.get("transform") or {"kind": "copy"}
        d = {"cot_mau": m["target"], "cot_nguon": m.get("source") or "", "nhieu_nguon": m.get("sources") or [], "kind": tf.get("kind", "copy"),
             "rule": tf.get("rule") or "", "cach_doi": masker.mask(json.dumps(tf, ensure_ascii=False)[:400])}
        if m.get("source") or m.get("sources"):
            try:
                outs = _outputs(headers, records, m)
            except ValueError:
                outs = []
            srcs = m.get("sources") or [m.get("source")]
            ex = []
            for r, o in zip(records, outs):
                v = " ‖ ".join((r.get(s) or "").strip() for s in srcs if s)
                if v and len(ex) < n_ex:
                    ex.append({"nguon": masker.mask(_cut(v)), "ra": masker.mask(_cut(o))})
            if ex:
                d["vi_du_hien_tai"] = ex
        for k, v in (journal.get(m["target"]) or {}).items():
            d[k] = json.loads(masker.mask(json.dumps(v, ensure_ascii=False)))
        out.append(d)
    return out


def focus_view(focus: dict | None, headers: list[str], records: list[dict], tpl: TemplateSchema, current: dict[str, dict], masker: Masker) -> dict | None:
    """Cột / ô người dùng đang bấm chọn trên bảng: cột mẫu, cách đang nối, kết quả đang ra (và dòng nếu chọn một ô)."""
    if not isinstance(focus, dict):
        return None
    t_fold = {norm_col(t): t for t in tpl.names}
    cot = focus.get("cot") if focus.get("cot") in tpl.names else t_fold.get(norm_col(str(focus.get("cot") or "")))
    if not cot:
        return None
    d: dict = {"cot_mau": cot}
    m = current.get(cot)
    if m:
        d["cot_nguon"] = " + ".join(m.get("sources") or [m.get("source") or ""]).strip(" +")
    try:
        dong = int(focus.get("dong") or 0)
    except (TypeError, ValueError):
        dong = 0
    if 1 <= dong <= len(records) and m:
        r = records[dong - 1]
        outs = _outputs(headers, records, m) if (m.get("source") or m.get("sources")) else [""] * len(records)
        srcs = m.get("sources") or [m.get("source")]
        d.update({"dong": dong, "nguon": masker.mask(_cut(" ‖ ".join((r.get(s) or "").strip() for s in srcs if s))), "dang_ra": masker.mask(_cut(outs[dong - 1]))})
    elif focus.get("gia_tri"):
        d["dang_ra"] = masker.mask(_cut(str(focus["gia_tri"])))
    return d


class Toolbox:
    """Công cụ AI được gọi trong vòng agent. Mọi kết quả đều là dữ liệu thật đã che tên người / email; không công cụ nào ghi gì."""

    def __init__(self, headers, records, tpl, mapping, journal, masker):
        self.h, self.r, self.tpl, self.masker = headers, records, tpl, masker
        self.mapping = {m["target"]: m for m in mapping}
        self.journal = journal
        self.trace: list[str] = []
        self.tried: set[str] = set()

    @staticmethod
    def _key(c: dict) -> str:
        return json.dumps([c["target"], c.get("source"), c.get("sources") or [], _norm_tf(c.get("transform"))], ensure_ascii=False, sort_keys=True)

    def was_tried(self, c: dict) -> bool:
        return self._key(c) in self.tried

    def _col(self, name: str) -> tuple[str, str]:
        name = self.masker.unmask(str(name or "")).strip()
        if name in self.tpl.names:
            return "mau", name
        if name in self.h:
            return "nguon", name
        f = norm_col(name)
        t = {norm_col(x): x for x in self.tpl.names}.get(f)
        if t:
            return "mau", t
        s = {norm_col(x): x for x in self.h}.get(f)
        return ("nguon", s) if s else ("", name)

    def run(self, g: dict) -> dict:
        tool = g.get("tool")
        try:
            if tool == "xem_cot":
                return self.xem_cot(g.get("cot"))
            if tool == "xem_o":
                return self.xem_o(g.get("dong"), g.get("cot"))
            if tool == "tim":
                return self.tim(g.get("tim"))
            if tool == "chay_thu":
                return self.chay_thu(g.get("thu") or {})
        except (ValueError, TypeError) as e:
            return {"tool": tool, "loi": str(e)[:200]}
        return {"tool": tool, "loi": "không có công cụ này"}

    def xem_cot(self, cot) -> dict:
        kind, name = self._col(cot)
        self.trace.append(f"Xem cột {name}")
        if kind == "mau":
            m = self.mapping.get(name) or {"target": name, "source": None, "transform": {"kind": "empty"}}
            d = current_view(self.h, self.r, [m], self.masker, self.journal, n_ex=5)[0]
            c = next((x for x in self.tpl.columns if x.name == name), None)
            if c is not None and (c.allowed or c.examples):
                d["mau_cho_phep" if c.allowed else "mau_vi_du"] = [self.masker.mask(_cut(v)) for v in (c.allowed or c.examples)[:8]]
            return {"tool": "xem_cot", **d}
        if kind == "nguon":
            vals = [(r.get(name) or "").strip() for r in self.r]
            filled = [v for v in vals if v]
            dist = distribution(filled)
            used = [t for t, m in self.mapping.items() if m.get("source") == name or name in (m.get("sources") or [])]
            return {"tool": "xem_cot", "cot_nguon": name, "kieu": kind_of(filled), "co_du_lieu": f"{len(filled)}/{len(vals)}",
                    "so_gia_tri_khac_nhau": len(dist), "gia_tri": [[self.masker.mask(v[:160]), n] for v, n in dist[:8]], "dang_dung_cho": used}
        return {"tool": "xem_cot", "loi": f"không có cột “{self.masker.mask(name)}”", "cot_mau": self.tpl.names[:40], "cot_nguon": self.h[:40]}

    def xem_o(self, dong, cot) -> dict:
        i = int(dong or 0)
        self.trace.append(f"Xem dòng {i}")
        if not 1 <= i <= len(self.r):
            return {"tool": "xem_o", "loi": f"dòng phải từ 1 đến {len(self.r)}"}
        r = self.r[i - 1]
        d = {"tool": "xem_o", "dong": i, "o_nguon": {h: self.masker.mask((r.get(h) or "").strip()[:200]) for h in self.h[:40]}}
        kind, name = self._col(cot)
        m = self.mapping.get(name) if kind == "mau" else None
        if m and (m.get("source") or m.get("sources")):
            d["cot_mau"], d["dang_ra"] = name, self.masker.mask(_outputs(self.h, self.r, m)[i - 1][:200])
        return d

    def tim(self, text) -> dict:
        q = self.masker.unmask(str(text or "")).strip()
        self.trace.append(f"Tìm “{q[:30]}”")
        if not q:
            return {"tool": "tim", "loi": "chưa có chữ cần tìm"}
        f, hits, n = q.casefold(), [], 0
        for i, r in enumerate(self.r, 1):
            for h in self.h:
                v = (r.get(h) or "").strip()
                if f in v.casefold():
                    n += 1
                    if len(hits) < 6:
                        hits.append({"dong": i, "cot": h, "gia_tri": self.masker.mask(_cut(v))})
        return {"tool": "tim", "tim": self.masker.mask(q), "so_o": n, "o": hits}

    def chay_thu(self, thu: dict) -> dict:
        notes: list[str] = []
        got = validate([{**thu, "reason": thu.get("reason", "")}], self.h, self.tpl.names, self.r, self.mapping, self.masker, notes)
        self.trace.append(f"Chạy thử {got[0]['target'] if got else thu.get('target', '')}")
        if not got:
            return {"tool": "chay_thu", "cot_mau": thu.get("target", ""), "bi_loai": [self.masker.mask(n) for n in notes] or ["đề xuất không hợp lệ (cột, rule hoặc bước không có thật)"]}
        self.tried.add(self._key(got[0]))
        v = preview_view(got[0], self.h, self.r, self.masker, 5)
        return {"tool": "chay_thu", **v, "dong_co_du_lieu": got[0]["filled"], "dong_canh_bao": got[0]["warn_count"]}


def preview_view(c: dict, headers: list[str], records: list[dict], masker: Masker, n: int = 3) -> dict:
    """Kết quả chạy thử của một đề xuất trên 3 dòng có dữ liệu, gửi lại cho AI ở vòng tự kiểm."""
    m = {"target": c["target"], "source": c.get("source"), "sources": c.get("sources"), "transform": c["transform"]}
    try:
        outs = _outputs(headers, records, m)
    except ValueError:
        outs = []
    srcs = c.get("sources") or [c.get("source")]
    ex = []
    for r, o in zip(records, outs):
        v = " ‖ ".join((r.get(s) or "").strip() for s in srcs if s)
        if v and len(ex) < n:
            ex.append({"nguon": masker.mask(_cut(v)), "ra": masker.mask(_cut(o))})
    return {"cot_mau": c["target"], "cach_doi": masker.mask(json.dumps(c["transform"], ensure_ascii=False)[:400]), "vi_du": ex}
