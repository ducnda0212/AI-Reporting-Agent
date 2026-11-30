"""Đặt tiêu đề ngắn cho một cuộc trò chuyện của Trợ lý AI (giống ChatGPT): đọc 1–3 câu hỏi đầu, V-LLM viết 3–7 chữ nêu chủ đề.

Chỉ gửi câu hỏi của người dùng (không gửi bảng dữ liệu); email luôn được ẩn. V-LLM tắt / lỗi thì dùng luật: bỏ từ đệm, viết hoa chữ đầu.
"""
from __future__ import annotations

import re

from .llm import VllmError, client
from .masking import Masker
from .settings import settings

MAX_LEN = 48

SYSTEM = (
    'Bạn đặt tiêu đề cho cuộc trò chuyện trong công cụ báo cáo PMO (dự án, tiến độ, rủi ro, báo cáo tuần). '
    'Đọc các câu hỏi của người dùng và viết MỘT tiêu đề tiếng Việt có dấu, 3 đến 7 chữ, nêu đúng chủ đề họ đang hỏi. '
    'Giữ nguyên mã dự án (ví dụ I.A.4.1) và số tuần nếu có. Không dùng dấu ngoặc kép, không dấu chấm cuối câu, không giải thích, không thêm chữ "Tiêu đề". '
    'Ví dụ: "Dự án chậm tiến độ tuần 4", "So sánh báo cáo tuần 3 và 4", "Rủi ro lớn của I.A.4.1", "Đổi tiến độ I.A.3.1".'
)

_LEAD = re.compile(r'^(?:(?:ê|ơi|bạn ơi|agent ơi|làm ơn|vui lòng|hãy|(?:cho|giúp) (?:tôi|mình|em|t)(?: biết| xem| hỏi)?)\s+)+', re.I)
_TAIL = re.compile(r'(?:\s+(?:cho (?:tôi|mình|em|t)|giúp (?:tôi|mình|em|t)|với|nhé|nha|nhá|đi|ạ|vậy|thế))+\s*$', re.I)


def _cap(t: str) -> str:
    return t[:1].upper() + t[1:] if t else t


def _cut(t: str, n: int = MAX_LEN) -> str:
    if len(t) <= n:
        return t
    head = t[: n - 1].rsplit(' ', 1)[0] if ' ' in t[: n - 1] else t[: n - 1]
    return head.rstrip(' ,;:-') + '…'


def rule_title(questions: list[str]) -> str:
    """Tiêu đề theo luật từ câu hỏi đầu tiên: bỏ từ đệm đầu/cuối và dấu câu cuối, viết hoa chữ đầu."""
    q = next((re.sub(r'\s+', ' ', str(x)).strip() for x in questions if str(x).strip()), '')
    if not q:
        return 'Cuộc trò chuyện mới'
    t = _TAIL.sub('', _LEAD.sub('', q.strip(' ?!.,;:'))).strip(' ?!.,;:') or q.strip(' ?!.,;:') or q
    return _cut(_cap(t))


def clean_title(raw: str) -> str:
    """Làm sạch chữ V-LLM trả: bỏ phần suy nghĩ, nhãn "Tiêu đề:", ngoặc kép, dấu cuối; chỉ lấy dòng đầu. Rỗng = không dùng được."""
    t = re.sub(r'<think>.*?</think>', '', raw or '', flags=re.S | re.I)
    t = next((x.strip() for x in t.splitlines() if x.strip()), '')
    t = re.sub(r'^(?:tiêu đề|title)\s*[:：-]\s*', '', t, flags=re.I)
    t = re.sub(r'^[#*\-•\s]+', '', t).strip().strip('"“”\'‘’`*').strip()
    t = re.sub(r'\s+', ' ', t).rstrip(' .。!?;:,')
    if not t or len(t) > 120 or len(t.split()) > 14:
        return ''
    return _cut(_cap(t))


def _ai_ready() -> bool:
    return settings.mode == 'vllm' and not settings.problems()


def make_title(questions: list[str]) -> dict:
    """{'title', 'source': 'ai' | 'rule'}. Không ném lỗi: V-LLM lỗi thì trả tiêu đề theo luật."""
    qs = [re.sub(r'\s+', ' ', str(q)).strip()[:300] for q in questions if str(q).strip()][:3]
    fallback = rule_title(qs)
    if not qs or not _ai_ready():
        return {'title': fallback, 'source': 'rule'}
    m = Masker()
    user = 'Các câu hỏi:\n' + '\n'.join(f'- {m.mask(q)}' for q in qs) + '\n\nTiêu đề:'
    try:
        out = client.chat([{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': user}], max_tokens=40, temperature=0.2)
    except VllmError:
        return {'title': fallback, 'source': 'rule'}
    t = clean_title(out.get('content') or '')
    return {'title': t, 'source': 'ai'} if t else {'title': fallback, 'source': 'rule'}
