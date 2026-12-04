"""Gióng giá trị ví dụ của cột mẫu vào các ô của cột nguồn để biết CẮT TỪ ĐÂU TỚI ĐÂU (playbook B2: mở giá trị thật, so hai đầu).

Mẫu báo cáo thường có vài dòng ví dụ do người làm tay (Mã DA = "I.A.3.1", Công việc = "Điều phối thí điểm"). Nếu ví dụ đó xuất hiện trong
file nguồn thì ta biết chính xác quan hệ, không cần đoán theo tên cột:
- nguyen_o : ví dụ trùng hẳn một ô nguồn               -> copy
- lay_dau_o: ví dụ là phần ĐẦU của ô nguồn ("I.A.3.1 Điều phối…") -> cut_code với regex học từ hình dạng các ví dụ
- bo_ma_dau: ví dụ là phần SAU mã ở đầu ô               -> drop_code với regex học từ hình dạng phần mã bị bỏ
Chỉ ĐO và đề xuất; người quyết định vẫn là bộ chấm điểm và AI.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

MIN_LEN = 3         # ví dụ ngắn hơn thế (vd "Task") quá dễ trùng ngẫu nhiên
MIN_SHARE = 0.6     # tỉ lệ ví dụ phải gióng được
SEPS = " -–—:_.\t"  # dấu ngăn giữa mã và phần tên
_TOK = re.compile(r"[^\W\d_]+|\d+|[^\w\s]|\s+|_")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s)).strip().casefold()


def shape(v: str) -> str:
    """'I.A.3.1' -> 'A.A.9.9': chữ thành A, số thành 9, giữ dấu."""
    return re.sub(r"\d+", "9", re.sub(r"[^\W\d_]+", "A", v.strip()))


def _sig(tokens: list[str]) -> tuple:
    return tuple("L" if t[0].isalpha() else "D" if t.isdigit() else t for t in tokens)


def learn_pattern(examples: list[str]) -> str | None:
    """Regex mô tả HÌNH DẠNG của các chuỗi ví dụ (chữ / số / dấu), gắn đầu chuỗi. None nếu các ví dụ không cùng một dạng."""
    exs = [e.strip() for e in examples if e and e.strip()]
    if not exs:
        return None
    groups: dict[tuple, list[list[str]]] = {}
    for e in exs:
        toks = _TOK.findall(e)
        if "".join(toks) != e or any(t.isspace() for t in toks):
            return None  # có khoảng trắng bên trong: không phải một "mã"
        groups.setdefault(_sig(toks), []).append(toks)
    top = Counter({k: len(v) for k, v in groups.items()}).most_common(3)
    if sum(n for _, n in top) < MIN_SHARE * len(exs):
        return None
    alts = []
    for sig, _ in top:
        rows = groups[sig]
        parts = []
        for i, s in enumerate(sig):
            if s == "L":
                lens = {len(r[i]) for r in rows}
                parts.append(r"[^\W\d_]" + (f"{{{lens.pop()}}}" if len(lens) == 1 else "+"))
            elif s == "D":
                parts.append(r"\d+")
            else:
                parts.append(re.escape(s))
        alts.append("".join(parts))
    body = alts[0] if len(alts) == 1 else "(?:" + "|".join(alts) + ")"
    return "^" + body + r"(?![^\W_])"


@dataclass
class Alignment:
    mode: str        # nguyen_o | lay_dau_o | bo_ma_dau
    score: float
    hit: int         # số ví dụ gióng được
    total: int       # số ví dụ có xét
    regex: str       # chỉ có với lay_dau_o, bo_ma_dau
    cell: str        # một ô nguồn minh họa
    reason: str

    @property
    def transform(self) -> dict:
        if self.mode == "lay_dau_o":
            return {"kind": "cut_code", "code_re": self.regex}
        if self.mode == "bo_ma_dau":
            return {"kind": "drop_code", "code_re": self.regex}
        return {"kind": "copy"}


def _usable(examples: list[str]) -> list[str]:
    return list(dict.fromkeys(e.strip() for e in examples if e and len(e.strip()) >= MIN_LEN))


def align(examples: list[str], src_vals: list[str]) -> Alignment | None:
    """Gióng ví dụ mẫu vào các ô của một cột nguồn. None nếu không đủ ví dụ trùng."""
    exs = _usable(examples)
    cells = [v for v in dict.fromkeys(s.strip() for s in src_vals) if v]
    if not exs or not cells:
        return None
    n = len(exs)
    need = max(1, round(MIN_SHARE * n))
    ncell = {norm(c): c for c in cells}

    same = [e for e in exs if norm(e) in ncell]
    if len(same) >= need:
        score = (0.97 if n >= 2 else 0.9) if len(same) == n or len(same) >= 3 else 0.7  # chỉ 1/2 ví dụ trùng: có thể là trùng tình cờ
        return Alignment("nguyen_o", score, len(same), n, "", ncell[norm(same[0])],
                         f"{len(same)}/{n} ví dụ của mẫu trùng nguyên một ô của cột này")

    # ví dụ là phần đầu của ô: "I.A.3.1" nằm đầu "I.A.3.1 Điều phối…"
    heads = []
    for e in exs:
        ne = norm(e)
        c = next((c for c in cells if norm(c).startswith(ne) and len(norm(c)) > len(ne) and not norm(c)[len(ne)].isalnum()), None)
        if c:
            heads.append((e, c))
    if len(heads) >= need:
        pat = learn_pattern([e for e, _ in heads])
        if pat:
            ok = sum(1 for c in cells if re.match(pat, c))
            if ok / len(cells) >= 0.3:  # cột nguồn thật sự có dạng này ở nhiều ô (không phải trùng ngẫu nhiên)
                return Alignment("lay_dau_o", 0.97 if n >= 2 else 0.9, len(heads), n, pat, heads[0][1],
                                 f"{len(heads)}/{n} ví dụ của mẫu là phần đầu ô của cột này (ví dụ “{heads[0][0]}” ở “{heads[0][1][:40]}”); dạng mã học từ ví dụ, khớp {ok}/{len(cells)} ô")

    # ví dụ là phần SAU một mã ở đầu ô: "Điều phối…" nằm sau "I.A.3.1 " trong ô nguồn
    tails, prefixes = [], []
    for e in exs:
        ne = norm(e)
        for c in cells:
            nc = norm(c)
            if nc.endswith(ne) and len(nc) > len(ne):
                p = unicodedata.normalize("NFC", c).strip()
                p = p[: len(p) - len(ne)] if norm(p[len(p) - len(ne):]) == ne else ""
                p = p.rstrip(SEPS)
                if p and not any(ch.isspace() for ch in p):
                    tails.append((e, c))
                    prefixes.append(p)
                    break
    if len(tails) >= need:
        pat = learn_pattern(prefixes)
        if pat:
            ok = sum(1 for c in cells if re.match(pat, c))
            if ok / len(cells) >= 0.3:
                return Alignment("bo_ma_dau", 0.97 if n >= 2 else 0.9, len(tails), n, pat, tails[0][1],
                                 f"{len(tails)}/{n} ví dụ của mẫu là phần tên sau mã ở đầu ô của cột này (ví dụ “{tails[0][0][:30]}” sau “{prefixes[0]}”); bỏ mã khớp {ok}/{len(cells)} ô")
    return None


def codelike(examples: list[str]) -> bool:
    """Các ví dụ ngắn, không có khoảng trắng (mã, khóa): hình dạng của chúng đáng tin để loại cột nguồn khác dạng."""
    exs = _usable(examples)
    return len(exs) >= 2 and all(len(e) <= 24 and " " not in e for e in exs)


def shape_overlap(examples: list[str], src_vals: list[str]) -> float:
    """Tỉ lệ ô nguồn có hình dạng trùng một hình dạng ví dụ của mẫu (0 = không ô nào giống dạng mẫu)."""
    ex_shapes = {shape(e) for e in _usable(examples)}
    vals = [v for v in src_vals if v]
    return sum(1 for v in vals if shape(v) in ex_shapes) / len(vals) if vals else 0.0


# ---------------- học khuôn đổi dạng từ ví dụ (ví dụ không nằm trong file nguồn) ----------------
_ALNUM = re.compile(r"[^\W_]+")


def synth_reformat(examples: list[str], src_vals: list[str]) -> dict | None:
    """Mẫu có ví dụ "HCM / APP #0098" mà file nguồn có "GSM-HN-APP-2026-0142 (Khẩn)" (ví dụ là kỳ trước, không trùng dòng nào): tìm xem
    từng mảnh chữ/số của ví dụ ứng với mảnh thứ mấy của mã nguồn (theo tập giá trị, hoặc cùng hình dạng), rồi dựng regex + khuôn ghép.
    Không chép cứng giá trị ví dụ: khuôn chỉ giữ dấu ngăn của ví dụ, mọi chữ/số lấy từ ô nguồn. -> {pattern, template, hit, reason} hoặc None."""
    exs = [e.strip() for e in examples if e and e.strip()]
    cells = [v.strip() for v in src_vals if v and v.strip()]
    if len(exs) < 2 or len(cells) < 2 or max(map(len, exs)) > 40:
        return None
    toks = [_ALNUM.findall(c) for c in cells]
    k, cnt = Counter(len(t) for t in toks).most_common(1)[0]
    if k < 2 or cnt / len(cells) < 0.7:
        return None
    rows = [t for t in toks if len(t) == k]
    cols = [[r[i] for r in rows] for i in range(k)]
    skeletons = []
    for e in exs:
        parts = re.split(r"([^\W_]+)", e)  # [sep, tok, sep, tok, ..., sep]
        skeletons.append((tuple(parts[0::2]), parts[1::2]))
    if len({s for s, _ in skeletons}) != 1:
        return None  # các ví dụ không cùng một khuôn
    seps = skeletons[0][0]
    n_tok = len(skeletons[0][1])
    if n_tok == 0 or n_tok > k:
        return None
    pick, n_exact = [], 0
    for j in range(n_tok):
        ex_j = [t[j] for _, t in skeletons]
        exact = [i for i in range(k) if all(x in set(cols[i]) for x in ex_j)]
        same_shape = [i for i in range(k) if len(set(cols[i])) > 1 and all(shape(x) in {shape(v) for v in cols[i]} for x in ex_j)
                      and all(len(x) == len(cols[i][0]) for x in ex_j if x.isdigit())]
        cand = exact or same_shape
        cand = [i for i in cand if i not in pick] or cand
        if not cand:
            return None
        n_exact += bool(exact)
        pick.append(cand[0])
    if n_exact * 2 < n_tok:
        return None  # phần lớn mảnh chỉ "cùng hình dạng" (tên người, câu chữ): không đủ bằng chứng là cùng một mã
    pattern = r"^[\W_]*" + r"[\W_]+".join(r"([^\W_]+)" for _ in range(k))
    template = "".join(seps[j] + "{" + str(pick[j] + 1) + "}" for j in range(n_tok)) + seps[n_tok]
    outs = []
    for c in cells:
        m = re.match(pattern, c)
        if m:
            outs.append(re.sub(r"\{(\d+)\}", lambda g: m.group(int(g.group(1))), template))
    ex_shapes = {shape(e) for e in exs}
    ok = sum(1 for o in outs if shape(o) in ex_shapes)
    if not outs or ok / len(cells) < 0.8:
        return None
    return {"pattern": pattern, "template": template, "hit": ok, "total": len(cells),
            "reason": f"Học khuôn từ ví dụ mẫu “{exs[0]}”: mảnh {', '.join(str(i + 1) for i in pick)} của mã nguồn ghép theo “{template}”; "
                      f"{ok}/{len(cells)} ô ra cùng dạng ví dụ"}
