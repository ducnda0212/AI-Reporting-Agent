"""Chạy cả bộ test chuyển mẫu trong server/evals/cases với V-LLM đang cấu hình trong server/.env, rồi nén kết quả để gửi lại.

    python server\\evals\\run_cases.py                (tất cả case, cả mẫu không ví dụ và có ví dụ)
    python server\\evals\\run_cases.py TC3 TC6        (chỉ các case có tên bắt đầu như vậy)
    python server\\evals\\run_cases.py --only-noex    (chỉ mẫu không ví dụ)

Kết quả: server/evals/out/<case>__<khong|co>.json (kết quả từng cột) và .prompt.json (đúng những gì gửi cho AI),
cùng server/evals/out/ketqua_cases.zip để gửi lại.
"""
from __future__ import annotations

import io
import sys
import zipfile
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
from server.evals import convert_cases  # noqa: E402


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    only_noex = "--only-noex" in sys.argv
    out = HERE / "out"; out.mkdir(exist_ok=True)
    rows = []
    for d in sorted((HERE / "cases").iterdir()):
        if not d.is_dir() or (args and not any(d.name.startswith(a) for a in args)):
            continue
        for tag, label in (("KHONG", "khong"), ("CO", "co")):
            if only_noex and tag == "CO":
                continue
            base = d / d.name
            argv = [f"{base}_Input-A.xlsx", f"{base}_Template-B_{tag}-VI-DU.xlsx", f"{base}_Dap-an.xlsx",
                    "--dump", str(out / f"{d.name}__{label}.prompt.json"), "--json", str(out / f"{d.name}__{label}.json")]
            skip_f = d / "KHONG-VI-DU_bo-qua.txt"
            if tag == "KHONG" and skip_f.exists():  # cột mà mẫu không ví dụ thì không thể biết: không chấm
                argv += ["--skip", "|".join(x for x in skip_f.read_text(encoding="utf-8").splitlines() if x)]
            buf = io.StringIO()
            try:
                with redirect_stdout(buf):
                    convert_cases.main(argv)
                text = buf.getvalue()
            except Exception as e:  # noqa: BLE001 - một case lỗi không làm hỏng các case còn lại
                text = buf.getvalue() + f"\nLỖI: {type(e).__name__}: {e}\n"
            (out / f"{d.name}__{label}.txt").write_text(text, encoding="utf-8")
            last = [ln for ln in text.splitlines() if ln.startswith("ĐẠT") or ln.startswith("LỖI")]
            rows.append(f"{d.name:<30} {('không ví dụ' if tag == 'KHONG' else 'có ví dụ'):<12} {last[-1] if last else '?'}")
            print(rows[-1], flush=True)
    summary = out / "tong-ket.txt"
    summary.write_text("\n".join(rows) + "\n", encoding="utf-8")
    zp = out / "ketqua_cases.zip"
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(out.iterdir()):
            if f.suffix in (".json", ".txt"):
                z.write(f, f.name)
    print(f"\nĐã nén kết quả: {zp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
