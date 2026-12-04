"""Cột "AI đọc hiểu": phân loại / tóm tắt / trích ý từ chữ tự do của từng dòng (bình luận khách hàng, phản hồi, ghi chú…).

Đây là chỗ duy nhất trong luồng chuyển mẫu mà V-LLM tự viết ra GIÁ TRỊ ô (các phép khác chỉ chọn cách lấy, code chạy). Nên:
- Mỗi lượt gửi một lô dòng (đã che tên người, email, số điện thoại), V-LLM trả đúng một giá trị cho mỗi dòng theo số dòng.
- Phân loại: nhãn bắt buộc thuộc danh sách `labels` (lấy từ ví dụ / danh sách chọn của mẫu). Mẫu không cho nhãn thì V-LLM đặt một bộ nhãn
  ngắn MỘT LẦN cho cả cột (đọc mẫu nhiều dòng) rồi mới gắn, để các dòng dùng chung bộ nhãn.
- Kết quả nhớ theo (yêu cầu, nội dung dòng): chạy thử / rà soát / xuất file nhiều lần không gọi lại V-LLM.
- Chưa có V-LLM (chế độ mock) hoặc V-LLM lỗi: đoán bằng từ khoá (phân loại) hoặc câu đầu (tóm tắt) và gắn cảnh báo để người dùng biết.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import unicodedata
from collections import OrderedDict

from .llm import VllmError, client
from .masking import Masker
from .settings import settings

TASKS = ("phan_loai", "tom_tat", "trich_y")
TASK_NAME = {"phan_loai": "phân loại", "tom_tat": "tóm tắt", "trich_y": "trích ý"}
BATCH = 15
MAX_ROWS = 1000          # quá số dòng này thì phần sau để trống kèm cảnh báo (tránh hàng trăm lượt gọi)
MAX_IN = 1200            # ký tự mỗi dòng gửi đi
MAX_OUT = 300
MAX_LABELS = 12
_CACHE: OrderedDict[str, str] = OrderedDict()
_CACHE_MAX = 20000
_LOCK = threading.Lock()

SYSTEM = """Bạn đọc nội dung chữ của từng dòng trong một bảng và điền MỘT ô kết quả cho mỗi dòng.
- "viec" cho biết cần làm gì: phan_loai (gắn nhãn), tom_tat (tóm tắt ngắn), trich_y (rút ý chính theo hướng dẫn).
- phan_loai: chỉ dùng nhãn trong "nhan" (chép đúng chữ). "nhieu_nhan" = true thì được ghi 1–3 nhãn cách nhau "; ", nhãn quan trọng nhất trước.
  Dòng không đủ thông tin để gắn thì để "".
- tom_tat: một câu tiếng Việt ≤ 25 từ, giữ ý chính và con số quan trọng; không mở đầu kiểu "Khách hàng nói rằng".
- trich_y: làm đúng "huong_dan", ngắn gọn.
- Chỉ dựa trên nội dung của chính dòng đó, không bịa. Tên người đã thay bằng [Người n]: giữ nguyên dạng đó nếu cần nhắc.
- "vi_du" (nếu có) là cách người làm báo cáo đã điền: theo đúng giọng và độ dài đó.
Trả về đúng JSON theo schema, đủ mọi "dong" đã gửi."""

SCHEMA = {"type": "object", "properties": {"ket_qua": {"type": "array", "items": {"type": "object", "properties": {
    "dong": {"type": "integer"}, "gia_tri": {"type": "string"}}, "required": ["dong", "gia_tri"]}}}, "required": ["ket_qua"]}

LABEL_SYSTEM = """Bạn đọc mẫu các dòng chữ tự do (phản hồi, bình luận, ghi chú) và đặt MỘT bộ nhãn phân loại ngắn dùng chung cho cả cột.
- 3–8 nhãn, mỗi nhãn 1–4 chữ tiếng Việt, không trùng nghĩa nhau, bao được phần lớn các dòng; có thể thêm nhãn "Khác".
- Bám "huong_dan" và tên cột cần điền. Trả về đúng JSON theo schema."""
LABEL_SCHEMA = {"type": "object", "properties": {"nhan": {"type": "array", "items": {"type": "string"}}}, "required": ["nhan"]}


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s or "").lower().replace("đ", "d"))
    return re.sub(r"\s+", " ", "".join(c for c in s if unicodedata.category(c) != "Mn")).strip()


def spec(tf: dict) -> dict:
    """Chuẩn hoá tham số cột AI: task, labels, guide, many, target, examples."""
    task = tf.get("task") if tf.get("task") in TASKS else "tom_tat"
    raw = tf.get("labels") or []
    if isinstance(raw, str):
        raw = re.split(r"\s*[;\n|]\s*", raw)
    labels = [str(x).strip()[:60] for x in raw if str(x or "").strip()][:MAX_LABELS]
    ex = [str(x).strip()[:200] for x in (tf.get("examples") or []) if str(x or "").strip()][:4]
    return {"task": task, "labels": list(dict.fromkeys(labels)), "guide": str(tf.get("guide") or "").strip()[:400],
            "many": bool(tf.get("many")), "target": str(tf.get("target") or "").strip()[:120], "examples": ex}


def _text(values: list[str], names: list[str]) -> str:
    vals = [(v or "").strip() for v in values]
    if len([v for v in vals if v]) <= 1:
        return next((v for v in vals if v), "")
    return "\n".join(f"{n}: {v}" for n, v in zip(names or [f"Cột {i + 1}" for i in range(len(vals))], vals) if v)


def _key(sp: dict, text: str) -> str:
    raw = json.dumps([sp["task"], sp["labels"], sp["guide"], sp["many"], sp["target"], text], ensure_ascii=False)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _remember(k: str, v: str) -> None:
    with _LOCK:
        _CACHE[k] = v
        _CACHE.move_to_end(k)
        while len(_CACHE) > _CACHE_MAX:
            _CACHE.popitem(last=False)


def _recall(k: str) -> str | None:
    with _LOCK:
        return _CACHE.get(k)


def clear_cache() -> None:
    with _LOCK:
        _CACHE.clear()


def guess(sp: dict, text: str) -> str:
    """Không có V-LLM: phân loại theo từ khoá của nhãn, tóm tắt = câu đầu. Kèm cảnh báo ở nơi gọi."""
    t = (text or "").strip()
    if not t:
        return ""
    if sp["task"] == "phan_loai":
        f = _fold(t)
        scored = []
        for lb in sp["labels"]:
            words = [w for w in re.split(r"[\s/,&()\-]+", _fold(lb)) if len(w) >= 3]
            hit = sum(1 for w in words if w in f)
            if hit:
                scored.append((hit / max(1, len(words)), lb))
        scored.sort(key=lambda x: -x[0])
        if not scored:
            return "Khác" if any(_fold(x) == "khac" for x in sp["labels"]) else ""
        return "; ".join(lb for _s, lb in scored[:3]) if sp["many"] else scored[0][1]
    first = re.split(r"(?<=[.!?])\s+|\n", t)[0].strip()
    return first if len(first) <= 160 else first[:157].rstrip() + "…"


def _labels_for(sp: dict, texts: list[str], masker: Masker) -> list[str]:
    """Mẫu không cho nhãn: V-LLM đặt một bộ nhãn cho cả cột (nhớ lại theo nội dung)."""
    sample = [masker.mask(t)[:400] for t in texts if t][:40]
    if not sample:
        return []
    k = _key({**sp, "task": "_nhan"}, "\x1f".join(sample))
    got = _recall(k)
    if got is not None:
        return json.loads(got)
    res = client.chat_json([{"role": "system", "content": LABEL_SYSTEM},
                            {"role": "user", "content": json.dumps({"cot_can_dien": sp["target"], "huong_dan": sp["guide"], "mau_dong": sample}, ensure_ascii=False)}],
                           LABEL_SCHEMA, max_tokens=400)
    labels = [str(x).strip()[:60] for x in (res.get("data") or {}).get("nhan") or [] if str(x or "").strip()][:MAX_LABELS]
    _remember(k, json.dumps(labels, ensure_ascii=False))
    return labels


def _ask(sp: dict, batch: list[tuple[int, str]], masker: Masker) -> dict[int, str]:
    body = {"viec": sp["task"], "cot_can_dien": sp["target"], "huong_dan": sp["guide"], "nhieu_nhan": sp["many"],
            **({"nhan": sp["labels"]} if sp["task"] == "phan_loai" else {}), **({"vi_du": sp["examples"]} if sp["examples"] else {}),
            "dong": [{"dong": i + 1, "noi_dung": masker.mask(t)[:MAX_IN]} for i, t in batch]}
    res = client.chat_json([{"role": "system", "content": SYSTEM}, {"role": "user", "content": json.dumps(body, ensure_ascii=False)}],
                           SCHEMA, max_tokens=min(4000, 200 + 120 * len(batch)), repair=True)
    out = {}
    for x in (res.get("data") or {}).get("ket_qua") or []:
        if isinstance(x, dict) and isinstance(x.get("dong"), int):
            out[x["dong"] - 1] = str(masker.unmask(str(x.get("gia_tri") or ""))).strip()[:MAX_OUT]
    return out


def _keep_label(sp: dict, v: str) -> str:
    """Nhãn V-LLM trả phải thuộc bộ nhãn (so không phân biệt hoa thường / dấu); nhãn lạ bỏ."""
    if sp["task"] != "phan_loai" or not sp["labels"] or not v:
        return v
    by = {_fold(lb): lb for lb in sp["labels"]}
    parts = [by.get(_fold(p)) for p in re.split(r"\s*[;,]\s*", v)]
    parts = [p for p in dict.fromkeys(parts) if p]
    if not parts:  # V-LLM nêu nhãn ngoài danh sách (vd "Không có vấn đề"): giữ nguyên chữ ngắn thay vì xoá, người duyệt vẫn thấy
        return v if len(v) <= 40 else ""
    return "; ".join(parts[:3] if sp["many"] else parts[:1])


def run_column(tf: dict, inputs: list[list[str]], names: list[str] | None = None, masker: Masker | None = None,
               offline: bool = False) -> list[tuple[str, str | None]]:
    """inputs[i] = các ô nguồn của dòng i. Trả [(giá trị, cảnh báo)] đúng thứ tự dòng.
    offline=True: không gọi V-LLM (xem trước lẻ từng ô khi so khớp): chỉ dùng kết quả đã nhớ, chưa có thì để trống."""
    sp = spec(tf)
    masker = masker or Masker(settings.mask_names)
    texts = [_text(v, names or []) for v in inputs]
    out: list[tuple[str, str | None]] = [("", None)] * len(texts)
    live = settings.mode == "vllm" and not settings.problems()
    if offline and live:
        return [((_recall(_key(sp, t)) or ""), None if not t or _recall(_key(sp, t)) is not None else "AI đọc ô này khi chạy thử") for t in texts]
    if sp["task"] == "phan_loai" and not sp["labels"] and live:
        try:
            sp["labels"] = _labels_for(sp, texts, masker)
        except VllmError:
            live = False
    todo: list[tuple[int, str]] = []
    for i, t in enumerate(texts):
        if not t:
            continue
        if i >= MAX_ROWS:
            out[i] = ("", f"quá {MAX_ROWS} dòng, AI chưa đọc dòng này")
            continue
        got = _recall(_key(sp, t))
        if got is not None:
            out[i] = (got, None)
        else:
            todo.append((i, t))
    if not live:
        for i, t in todo:
            out[i] = (guess(sp, t), f"chưa có V-LLM: {TASK_NAME[sp['task']]} tạm bằng từ khoá, cần xem lại")
        return out
    for s in range(0, len(todo), BATCH):
        batch = todo[s:s + BATCH]
        try:
            got = _ask(sp, batch, masker)
        except VllmError as e:
            for i, t in batch:
                out[i] = (guess(sp, t), f"V-LLM lỗi ({str(e)[:60]}): tạm đoán bằng từ khoá")
            continue
        for i, t in batch:
            v = _keep_label(sp, got.get(i, ""))
            if i in got:
                _remember(_key(sp, t), v)
                out[i] = (v, None if v or sp["task"] != "phan_loai" else None)
            else:
                out[i] = (guess(sp, t), "AI bỏ sót dòng này, tạm đoán bằng từ khoá")
    return out


def describe(tf: dict) -> str:
    sp = spec(tf)
    what = TASK_NAME[sp["task"]]
    if sp["task"] == "phan_loai" and sp["labels"]:
        what += " theo nhãn: " + ", ".join(sp["labels"][:6]) + ("…" if len(sp["labels"]) > 6 else "")
    return "AI đọc nội dung từng dòng để " + what + (f" ({sp['guide']})" if sp["guide"] else "")
