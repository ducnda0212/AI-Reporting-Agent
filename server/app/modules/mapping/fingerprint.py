"""Column-set fingerprints so a saved mapping can be recognised when the same kind of file comes again."""
import hashlib
import re
import unicodedata


def norm_col(name: str) -> str:
    s = unicodedata.normalize("NFKD", name or "").replace("đ", "d").replace("Đ", "D")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", s.casefold()).strip()


def _set(cols: list[str]) -> frozenset[str]:
    return frozenset(n for n in map(norm_col, cols) if n)


def fingerprint(src_cols: list[str], tgt_cols: list[str]) -> str:
    """Order-insensitive hash of (source columns, target columns)."""
    raw = "|".join(sorted(_set(src_cols))) + "##" + "|".join(sorted(_set(tgt_cols)))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def similarity(a: list[str], b: list[str]) -> float:
    """Jaccard overlap of normalised column names, 0..1 (1 = same set)."""
    sa, sb = _set(a), _set(b)
    return len(sa & sb) / len(sa | sb) if sa | sb else 0.0


def diff_columns(saved: list[str], new: list[str]) -> dict[str, list[str]]:
    """What changed between a saved source and a new one: same / added / removed (by normalised name, new spelling kept)."""
    s, n = {norm_col(c): c for c in saved if norm_col(c)}, {norm_col(c): c for c in new if norm_col(c)}
    return {"same": [n[k] for k in n if k in s], "added": [n[k] for k in n if k not in s], "removed": [s[k] for k in s if k not in n]}
