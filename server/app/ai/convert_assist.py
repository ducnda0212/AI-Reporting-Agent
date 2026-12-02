"""Trợ lý nối cột cho luồng "chuyển sang mẫu báo cáo khác".

V-LLM đọc TÊN và GIÁ TRỊ MẪU của từng cột trong file nguồn và từng cột của mẫu báo cáo, hiểu ý nghĩa rồi hướng dẫn và đề xuất nối.
Code quyết định: chỉ nhận cột có thật, chỉ nhận 6 phép biến đổi có sẵn, tự chạy thử để cho thấy trước → sau. Không bao giờ tự ghi:
đề xuất chỉ có hiệu lực khi người dùng bấm Áp dụng. Tên người và email được che trước khi gửi (AI_MASK_NAMES).
"""
from __future__ import annotations

import json
import re

from server.app.modules.mapping import ai_matcher
from server.app.modules.mapping.convert_run import run as run_mapping
from server.app.modules.mapping.fingerprint import norm_col
from server.app.modules.mapping.template_reader import TemplateSchema

from .llm import VllmError, client
from .masking import Masker
from .settings import settings

KINDS = ("copy", "cut_code", "drop_code", "value_map", "date", "empty")  # không có join (1 cột nguồn) và email_to_name (cần bảng tên)
MAX_COLS, MAX_SAMPLES, MAX_CELL, MAX_CHANGES, MAX_HISTORY = 120, 6, 60, 60, 6
_PERSON = re.compile(r"assignee|reporter|creator|owner|\bpic\b|người|nguoi|phụ trách|phu trach|lead|manager|reviewer|nhân sự|nhan su", re.I)

SYSTEM = """Bạn là trợ lý nối cột trong công cụ chuyển dữ liệu từ một file bất kỳ sang một mẫu báo cáo.
Việc của bạn: ĐỌC TÊN và GIÁ TRỊ MẪU của từng cột trong file nguồn (cot_nguon) và từng cột của mẫu báo cáo (cot_mau), hiểu ý nghĩa của giá trị rồi hướng dẫn người dùng và đề xuất cột nguồn nào điền vào cột mẫu nào.

Cách làm:
- So giá trị, không chỉ so tên: cột có giá trị như "2026-03-04" là ngày; "Done/In Progress" là tình trạng; "KD.2.4 CRM bán lẻ" là mã gắn với tên; "[Người 1]" là tên người; "[email]" là email.
- Mỗi cột mẫu nhận tối đa một cột nguồn. Một cột nguồn có thể điền cho nhiều cột mẫu nếu hợp lý.
- Chỉ dùng tên cột có trong danh sách, chép đúng từng ký tự. Không chắc thì để source rỗng (""), đừng đoán.
- Chọn "kind" trong: copy (lấy nguyên văn), cut_code (chỉ lấy mã ở đầu ô, vd "KD.2.4"), drop_code (bỏ mã ở đầu, giữ phần tên), value_map (đổi giá trị theo bảng), date (đổi định dạng ngày; fmt kiểu Python như "%d/%m/%Y"), empty (để trống).
- value_map: ghi bảng "table" gồm các cặp from/to. "from" phải là giá trị THẤY trong mẫu của cột nguồn; "to" phải là một giá trị trong "cho_phep" của cột mẫu nếu cột mẫu có danh sách đó. Không bịa giá trị.
- "reason": một câu ngắn tiếng Việt nêu giá trị nào khiến bạn nối như vậy.
- Người dùng có thể ra lệnh ("Mã DA lấy từ Epic Key", "Tình trạng Chờ duyệt thành Tạm dừng") hoặc nhờ đề xuất cho các cột chưa nối. Chỉ đề xuất những cột liên quan; bỏ qua cột đã nối ổn trừ khi được nhờ.
- "reply": 1–3 câu tiếng Việt hướng dẫn người dùng: bạn đã đọc ra gì, đề xuất nào cần họ xem kỹ, còn chỗ nào bạn không chắc và cần họ chọn.
Trả về đúng một đối tượng JSON theo schema."""

SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "changes": {"type": "array", "items": {"type": "object", "properties": {
            "target": {"type": "string"}, "source": {"type": "string"},
            "kind": {"type": "string", "enum": list(KINDS)},
            "table": {"type": "array", "items": {"type": "object", "properties": {"from": {"type": "string"}, "to": {"type": "string"}}, "required": ["from", "to"]}},
            "fmt": {"type": "string"}, "reason": {"type": "string"},
        }, "required": ["target", "source", "kind", "table", "fmt", "reason"]}},
    },
    "required": ["reply", "changes"],
}


def _cut(v: str) -> str:
    v = re.sub(r"\s+", " ", v).strip()
    return v if len(v) <= MAX_CELL else v[:MAX_CELL] + "…"


def profile_source(headers: list[str], records: list[dict], masker: Masker) -> list[dict]:
    """Mỗi cột nguồn: tên, tỷ lệ có dữ liệu, số giá trị khác nhau, vài giá trị mẫu (đã che tên người và email)."""
    out = []
    for h in headers[:MAX_COLS]:
        vals = [(r.get(h) or "").strip() for r in records]
        vals = [v for v in vals if v]
        distinct = list(dict.fromkeys(vals))
        out.append({"ten": h, "co_du_lieu": f"{round(100 * len(vals) / len(records)) if records else 0}%", "so_gia_tri_khac_nhau": len(distinct),
                    "gia_tri_mau": [masker.mask(_cut(v)) for v in distinct[:MAX_SAMPLES]]})
    return out


def profile_template(tpl: TemplateSchema, masker: Masker) -> list[dict]:
    out = []
    for c in tpl.columns[:MAX_COLS]:
        d = {"ten": c.name, "kieu": c.kind}
        if c.allowed:
            d["cho_phep"] = [masker.mask(_cut(v)) for v in c.allowed]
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
    if kind == "value_map":
        table = {p["from"]: p["to"] for p in c.get("table") or [] if p.get("from") and p.get("to")}
        return {"kind": kind, "table": table} if table else None
    if kind == "date":
        fmt = (c.get("fmt") or "").strip()
        return {"kind": kind, "fmt": fmt} if fmt and "%" in fmt else {"kind": kind}
    return {"kind": kind}


def validate(raw: list[dict], headers: list[str], tpl_names: list[str], records: list[dict], current: dict[str, dict], masker: Masker) -> list[dict]:
    """Giữ đề xuất hợp lệ, tự chạy thử từng cái. Cột mẫu hoặc cột nguồn không có thật, đề xuất trùng cái đang có đều bị bỏ."""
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
        pre = c.get("_tf")  # bộ so khớp bằng luật (chế độ mock) đã có sẵn phép biến đổi đầy đủ
        kind = (pre["kind"] if pre else c["kind"]) if src else "empty"
        c = {**c, "kind": kind}
        tf = (pre if pre and src else None) or _transform(c)
        if tf is None:
            continue
        now = current.get(target) or {}
        if (now.get("source") or "") == src and (now.get("transform") or {}).get("kind", "copy") == tf["kind"] and kind not in ("value_map", "date"):
            continue
        try:
            run = run_mapping(headers, records, [{"target": target, "source": src or None, "transform": tf}])["columns"][0]
        except ValueError:
            continue
        ex = next((p for p in run["preview"] if p["before"] or p["after"]), {"before": "", "after": ""})
        seen.add(target)
        out.append({"target": target, "source": src or None, "transform": tf, "reason": masker.unmask(str(c.get("reason") or ""))[:240],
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


def assist(headers: list[str], records: list[dict], tpl: TemplateSchema, mapping: list[dict], message: str, history: list[dict] | None = None) -> dict:
    """-> {mode, reply, changes}. Ném VllmError nếu gọi V-LLM lỗi (route đổi thành 502)."""
    current = {m["target"]: m for m in mapping}
    masker = make_masker(headers, records)
    msg = (message or "").strip() or "Đọc giá trị các cột rồi đề xuất nối cho những cột mẫu còn trống hoặc nên xem lại."
    if settings.mode != "vllm":
        m = _mock(headers, records, tpl, current)
        return {"mode": "mock", "reply": m["reply"], "changes": validate(m["raw"], headers, tpl.names, records, current, masker)}
    if settings.problems():
        raise VllmError("; ".join(settings.problems()))
    payload = {
        "yeu_cau": masker.mask(msg),
        "cot_nguon": profile_source(headers, records, masker),
        "cot_mau": profile_template(tpl, masker),
        "dang_noi": [{"cot_mau": m["target"], "cot_nguon": m.get("source") or "", "kind": (m.get("transform") or {}).get("kind", "copy")} for m in mapping][:MAX_COLS],
        "so_dong": len(records),
    }
    messages = [{"role": "system", "content": SYSTEM}]
    for h in (history or [])[-MAX_HISTORY:]:
        if isinstance(h, dict) and h.get("role") in ("user", "assistant") and isinstance(h.get("text"), str):
            messages.append({"role": h["role"], "content": masker.mask(h["text"])[:600]})
    messages.append({"role": "user", "content": json.dumps(payload, ensure_ascii=False)})
    res = client.chat_json(messages, SCHEMA, max_tokens=min(settings.max_tokens * 3, 6000), model=settings.agent_model, repair=True, temperature=0.0)
    data = res["data"] if isinstance(res.get("data"), dict) else {}
    raw = [c for c in data.get("changes") or [] if isinstance(c, dict)]
    changes = validate([{**c, "reason": c.get("reason", "")} for c in raw], headers, tpl.names, records, current, masker)
    reply = masker.unmask(str(data.get("reply") or "").strip()) or ("Mình chưa thấy chỗ nào nên đổi thêm." if not changes else f"Mình đề xuất {len(changes)} thay đổi, bạn xem rồi bấm Áp dụng.")
    return {"mode": "vllm", "reply": reply[:1200], "changes": changes}
