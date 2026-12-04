"""Ẩn tên người trước khi gửi AI và trả lại tên thật trong kết quả."""
from __future__ import annotations

import re

_EMAIL = re.compile(r'[\w.+-]+@[\w-]+\.[\w.-]+')
_PHONE = re.compile(r'(?<![\d])(?:\+?84|0)[\d\s.\-]{8,11}\d(?![\d])')


def shape_phone(m: re.Match) -> str:
    """Số điện thoại -> cùng dạng nhưng chữ số bị che (0922-472-728 -> 0xxx-xxx-xxx): AI vẫn thấy cách viết (dấu cách, gạch, +84) mà không thấy số thật."""
    t = m.group(0)
    return t[0] + re.sub(r'\d', 'x', t[1:]) if t[0] != '+' else '+' + re.sub(r'\d', 'x', t[1:])


def hide_contact(text: str) -> str:
    """Email (giữ lại một điểm: có chữ hoa hay không) và số điện thoại luôn bị ẩn trước khi gửi AI (đặc tả AI-P06), kể cả khi không bật ẩn tên; V-LLM còn có bộ lọc nội dung chặn cả lượt khi thấy số điện thoại thật."""
    return _PHONE.sub(shape_phone, _EMAIL.sub(lambda m: '[email]' if m.group(0) == m.group(0).lower() else '[EMAIL: có chữ hoa]', text or ''))


class Masker:
    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self.fwd: dict[str, str] = {}
        self.back: dict[str, str] = {}

    def add(self, *names: str | None) -> None:
        for raw in names:
            for n in re.split(r'[,;/\n]+', raw or ''):
                n = re.sub(r'\s*\(.*?\)\s*$', '', n).strip()
                if len(n) < 3 or n in self.fwd or '@' in n:
                    continue
                tag = f'[Người {len(self.fwd) + 1}]'
                self.fwd[n] = tag
                self.back[tag] = n

    def mask(self, text: str) -> str:
        if not text:
            return text or ''
        if self.enabled:
            for n in sorted(self.fwd, key=len, reverse=True):
                text = re.sub(re.escape(n), self.fwd[n], text, flags=re.I)
        return hide_contact(text)  # email và số điện thoại luôn bị ẩn

    def unmask(self, value):
        if not self.enabled:
            return value
        if isinstance(value, str):
            for tag, n in self.back.items():
                value = value.replace(tag, n)
            return value
        if isinstance(value, list):
            return [self.unmask(v) for v in value]
        if isinstance(value, dict):
            return {(self.unmask(k) if isinstance(k, str) else k): self.unmask(v) for k, v in value.items()}   # khoá cũng có thể là tên người (đếm theo người phụ trách)
        return value
