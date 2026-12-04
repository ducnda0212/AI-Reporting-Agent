"""Chấm luồng "chuyển sang mẫu báo cáo khác" trên một bộ file thật: file dữ liệu (A), mẫu báo cáo (B), đáp án kỳ vọng.

Chạy (từ thư mục gốc repo, cùng venv với server):
    python server/evals/convert_cases.py <input.xlsx> <template.xlsx> <dap_an.xlsx> [--json out.json]
Dùng đúng cấu hình server/.env (AI_MODE=vllm thì gọi V-LLM thật, AI_MODE=mock thì chỉ bộ luật).
  --replay answers.json : không gọi V-LLM, trả lời bằng câu trả lời đã ghi sẵn ({"understand": {...}, "map": {cột mẫu: mục}}) để kiểm phần code
                          phía sau AI (kiểm chạy thử, chấm điểm, quyết định). Không thay cho chạy V-LLM thật.
  --dump prompts.json   : ghi lại đúng các gói đã gửi cho AI (để xem AI thấy gì, hoặc làm câu trả lời replay).
In ra từng cột mẫu: nguồn + phép đổi đã chọn, mức (ok/wn/bd), số ô khớp đáp án, và các ô lệch.
Một cột "đạt" khi mọi ô khớp đáp án (so sau khi chuẩn hóa khoảng trắng; số so theo giá trị; công thức Excel của đáp án được tính ra số).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # gốc repo: import server.app...


def _num(s: str) -> float | None:
    s = (s or "").strip()
    if re.fullmatch(r"-?\d+(\.\d+)?", s):
        return float(s)
    return None


def same(got: str, want: str) -> bool:
    g, w = re.sub(r"\s+", " ", (got or "").strip()), re.sub(r"\s+", " ", (want or "").strip())
    if w == "{AI}":  # cột AI tự viết (tóm tắt, phân loại tự do): chỉ cần có nội dung, người chấm xem lại bằng mắt
        return bool(g)
    if g == w:
        return True
    if w.startswith("'") and g == w[1:]:  # đáp án ghi dấu nháy chống công thức: giá trị là phần sau dấu nháy
        return True
    a, b = _num(g), _num(w)
    return a is not None and b is not None and abs(a - b) < 1e-6


def _eval_formula(f: str, row: dict[str, str], letters: dict[str, str]) -> str:
    """Tính công thức đơn giản của đáp án (=G3-H3, =IF(G3=0,0,H3/G3)) trên chính dòng đáp án."""
    expr = f[1:]
    def val(ref: str) -> str:
        col = re.match(r"[A-Z]+", ref).group(0)
        return row.get(letters.get(col, ""), "") or "0"
    m = re.fullmatch(r"IF\(([A-Z]+\d+)=0,0,(.+)\)", expr)
    if m:
        if float(val(m.group(1))) == 0:
            return "0"
        expr = m.group(2)
    py = re.sub(r"[A-Z]+\d+", lambda x: val(x.group(0)), expr)
    if not re.fullmatch(r"[\d.+\-*/() ]+", py):
        return f
    try:
        return repr(round(eval(py), 6)).rstrip("0").rstrip(".") if "." in repr(eval(py)) else str(eval(py))  # noqa: S307 - chỉ số và + - * /
    except ZeroDivisionError:
        return "0"


def load_answer(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    from server.app.modules.mapping.generic_reader import read_generic
    t = read_generic(path.read_bytes(), path.name, 0, pivot=False)
    from openpyxl.utils import get_column_letter
    letters = {get_column_letter(i + 1): h for i, h in enumerate(t.headers)}
    rows = []
    for r in t.records:
        rows.append({h: (_eval_formula(v, r, letters) if str(v).startswith("=") else v) for h, v in r.items()})
    from datetime import date as _d
    today = _d.today().strftime("%d/%m/%Y")
    rows = [{h: (today if v == "{HOM_NAY}" else v) for h, v in r.items()} for r in rows]
    return t.headers, rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("source"); ap.add_argument("template"); ap.add_argument("answer"); ap.add_argument("--json")
    ap.add_argument("--replay"); ap.add_argument("--dump"); ap.add_argument("--skip", default="", help="tên cột bỏ qua, ngăn bằng |")
    a = ap.parse_args(argv)
    sent = []
    if a.replay or a.dump:
        from server.app.ai import convert_read
        from server.app.ai.settings import settings as ai_settings
        rec = json.loads(Path(a.replay).read_text(encoding="utf-8")) if a.replay else None
        real = convert_read.client.chat_json
        if a.replay:
            ai_settings.mode = "vllm"
            ai_settings.problems = lambda: []

        def chat_json(messages, schema, **kw):
            sent.append({"phase": "hieu_cot" if schema is convert_read.UNDERSTAND_SCHEMA else "tu_kiem" if schema is convert_read.CHECK_SCHEMA else "noi_cot", "payload": json.loads(messages[-1]["content"])})
            if rec is None:
                return real(messages, schema, **kw)
            if schema is convert_read.UNDERSTAND_SCHEMA:
                return {"data": rec.get("understand") or {"cot_nguon": [], "cot_mau": []}}
            if schema is convert_read.CHECK_SCHEMA:  # bản ghi cũ chưa có lượt tự kiểm: coi như mọi cột đạt
                return {"data": rec.get("check") or {"cot": []}}
            names = [c["ten"] for c in sent[-1]["payload"]["cot_mau"]]
            return {"data": {"cot": [rec["map"][n] for n in names if n in rec.get("map", {})]}}
        convert_read.client.chat_json = chat_json
    from server.app.modules.mapping.convert_router import _analysis, _load
    from server.app.modules.mapping.convert_run import run_full
    src_p, tpl_p, ans_p = Path(a.source), Path(a.template), Path(a.answer)
    src, meta, tpl = _load(src_p.read_bytes(), src_p.name, -1, tpl_p.read_bytes(), tpl_p.name, -1)
    res = _analysis(src, meta, tpl)
    mapping = [{"target": p["target"], "source": p["source"], "sources": p.get("sources") or None, "transform": p["transform"]} for p in res["proposals"]]
    out = run_full(src.headers, src.records, mapping)
    heads, want_rows = load_answer(ans_p)
    got_rows = [dict(zip(out["targets"], r)) for r in out["rows"]]
    report, passed = [], 0
    for p in res["proposals"]:
        t = p["target"]
        n = min(len(got_rows), len(want_rows))
        bad = [(i, got_rows[i].get(t, ""), want_rows[i].get(t, "")) for i in range(n) if not same(got_rows[i].get(t, ""), want_rows[i].get(t, ""))]
        skipped = t in {x for x in a.skip.split("|") if x}
        ok = skipped or (not bad and len(got_rows) == len(want_rows))
        passed += ok
        tf = p["transform"]
        how = tf.get("kind") + (f":{tf.get('rule')}" if tf.get("rule") else "") + (f":{tf.get('op')}" if tf.get("op") else "")
        report.append({"target": t, "pass": ok, "level": p["level"], "score": p["score"], "sources": p.get("sources") or ([p["source"]] if p["source"] else []),
                       "how": how, "transform": tf, "match": f"{n - len(bad)}/{len(want_rows)}", "diff": bad[:4], "reason": p["reason"][:200]})
    print(f"AI: {res['ai']}")
    print(f"Hàng ra {len(got_rows)} / đáp án {len(want_rows)}")
    for r in report:
        mark = "BỎ QUA" if r["target"] in {x for x in a.skip.split("|") if x} else "PASS" if r["pass"] else "FAIL"
        print(f"[{mark}] {r['target']:<22} {r['level']:<2} {r['score']:.2f}  <- {', '.join(r['sources']) or '(trống)'}  [{r['how']}]  {r['match']}")
        for i, g, w in r["diff"]:
            print(f"        dòng {i + 1}: ra «{g}»  đáp án «{w}»")
    print(f"\nĐẠT {passed}/{len(report)} cột")
    if a.dump:
        Path(a.dump).write_text(json.dumps(sent, ensure_ascii=False, indent=1), encoding="utf-8")
    if a.json:
        Path(a.json).write_text(json.dumps({"ai": res["ai"], "passed": passed, "total": len(report), "columns": report}, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if passed == len(report) else 1


if __name__ == "__main__":
    sys.exit(main())
