"""Bộ nhớ hiểu cột (RAG nhỏ) cho luồng "chuyển sang mẫu báo cáo khác".

Mỗi lần AI đọc hiểu một cột (nghĩa của cột, cách viết giá trị, các phần trong ô, cột mẫu cần gì) và mỗi lần người dùng lưu một cấu hình nối
đã duyệt, ta ghi lại một "mẩu tri thức" theo tên cột. Lần sau gặp cột cùng tên hoặc gần tên (file kỳ sau, mẫu khác cùng nghiệp vụ), các mẩu
tri thức này được tìm lại và gửi kèm cho AI ("da_biet"), để AI không phải đoán lại từ đầu và giữ cách làm nhất quán giữa các kỳ.

- Lưu ở STORAGE_DIR/knowledge/convert_columns.json (một file JSON nhỏ, tối đa MAX_ITEMS mẩu, mẩu cũ ít dùng bị bỏ trước).
- KHÔNG lưu giá trị ô (tránh lộ dữ liệu cá nhân): chỉ lưu tên cột, nghĩa, cách viết, cách lấy, phép đổi đã duyệt.
- Tìm lại: trùng tên (đã chuẩn hóa) trước, rồi gần tên (Jaccard theo từ ≥ 0.5). Nếu V-LLM có model embeddings (AI_EMBED_MODEL) thì
  thêm tìm theo nghĩa (cosine ≥ 0.82); lỗi embeddings thì lặng lẽ dùng tìm theo từ.
"""
from __future__ import annotations

import json
import math
import threading
import time
from pathlib import Path

from server.app.modules.mapping.fingerprint import norm_col

MAX_ITEMS = 2000
_LOCK = threading.Lock()
_CACHE: dict | None = None


def _file() -> Path:
    from server.app.core.config import settings
    return Path(settings.STORAGE_DIR) / "knowledge" / "convert_columns.json"


def _load() -> dict:
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    p = _file()
    try:
        _CACHE = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    except (OSError, ValueError):
        _CACHE = {}
    _CACHE.setdefault("items", {})
    return _CACHE


def _save(data: dict) -> None:
    p = _file()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=0), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        pass  # bộ nhớ chỉ là trợ giúp: không ghi được thì vẫn chạy bình thường


def reset_cache() -> None:
    global _CACHE
    _CACHE = None


def _key(side: str, header: str) -> str:
    return f"{side}:{norm_col(header)}"


def remember(side: str, header: str, **facts) -> None:
    """side = nguon | mau. facts: y_nghia, cach_viet, cac_phan, can, cach_lam, phep_doi (đã duyệt), tu (ai | nguoi_dung)."""
    if not norm_col(header):
        return
    clean = {k: v for k, v in facts.items() if v not in (None, "", [], {})}
    if not clean:
        return
    with _LOCK:
        data = _load()
        items = data["items"]
        k = _key(side, header)
        old = items.get(k, {})
        if old.get("tu") == "nguoi_dung" and clean.get("tu") == "ai":
            clean = {kk: vv for kk, vv in clean.items() if kk not in ("phep_doi", "cach_lam")}  # điều người dùng đã duyệt thắng lời AI
        items[k] = {**old, **clean, "side": side, "ten": header, "lan": old.get("lan", 0) + 1, "luc": int(time.time())}
        if "y_nghia" in clean:
            items[k].pop("vec", None)  # nghĩa đổi thì tính lại vector
        if len(items) > MAX_ITEMS:
            for kk, _ in sorted(items.items(), key=lambda x: (x[1].get("lan", 0), x[1].get("luc", 0)))[: len(items) - MAX_ITEMS]:
                items.pop(kk, None)
        _save(data)


def _jac(a: str, b: str) -> float:
    ta, tb = set(a.split()), set(b.split())
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def _embed(texts: list[str]) -> list[list[float]] | None:
    try:
        from .llm import client
        from .settings import settings
        if settings.mode != "vllm" or not settings.embed_model or not settings.rag_embeddings:
            return None
        return client.embed(texts)
    except Exception:  # noqa: BLE001 - embeddings chỉ là phần thêm
        return None


def _cos(a: list[float], b: list[float]) -> float:
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b)) / (na * nb) if na and nb else 0.0


def recall(side: str, headers: list[str], semantic: bool = False) -> dict[str, dict]:
    """Tên cột -> mẩu tri thức gần nhất đã biết (bỏ trường nội bộ). Chỉ trả cột có mẩu đủ gần."""
    with _LOCK:
        items = {k: v for k, v in _load()["items"].items() if v.get("side") == side}
    if not items:
        return {}
    out: dict[str, dict] = {}
    rest = []
    for h in headers:
        n = norm_col(h)
        hit = items.get(f"{side}:{n}")
        if hit is None:
            best = max(items.values(), key=lambda v: _jac(n, norm_col(v.get("ten", ""))), default=None)
            if best is not None and _jac(n, norm_col(best.get("ten", ""))) >= 0.5:
                hit = {**best, "gan_ten": True}
        if hit is not None:
            out[h] = {k: v for k, v in hit.items() if k not in ("vec", "luc", "side")}
        else:
            rest.append(h)
    if semantic and rest:
        known = [v for v in items.values() if v.get("y_nghia")]
        if known:
            need = [v for v in known if "vec" not in v]
            vecs = _embed([f"{v['ten']}: {v['y_nghia']}" for v in need]) if need else []
            if vecs is not None:
                for v, vec in zip(need, vecs):
                    v["vec"] = vec
                q = _embed(rest)
                if q:
                    for h, qv in zip(rest, q):
                        best = max(known, key=lambda v: _cos(qv, v.get("vec") or []), default=None)
                        if best is not None and _cos(qv, best.get("vec") or []) >= 0.82:
                            out[h] = {**{k: v for k, v in best.items() if k not in ("vec", "luc", "side")}, "gan_nghia": True}
    return out


def remember_mapping(items: list[dict], tpl_meaning: dict[str, str] | None = None) -> int:
    """Người dùng lưu cấu hình nối đã duyệt: ghi cách làm của từng cột mẫu (nguồn, phép đổi) để lần sau AI tái dùng. -> số cột đã ghi."""
    n = 0
    for it in items:
        tf = it.get("transform") or {}
        if not it.get("target") or tf.get("kind") in (None, "empty"):
            continue
        srcs = it.get("sources") or ([it["source"]] if it.get("source") else [])
        remember("mau", it["target"], phep_doi={k: v for k, v in tf.items() if k in ("kind", "rule", "args", "fmt", "steps", "code_re")},
                 nguon_da_duyet=srcs, y_nghia=(tpl_meaning or {}).get(it["target"]), tu="nguoi_dung")
        n += 1
    return n
