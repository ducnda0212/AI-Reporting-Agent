"""Kiểm tra nhanh đường nối tới V-LLM khi câu trả lời chậm: lỗi kết nối, token, hay chính V-LLM trả lời lâu.

Chạy (trong thư mục server, venv của bạn):  python -m evals.ping_vllm
Không đọc hay in khoá; chỉ đo thời gian từng bước: lấy token, liệt kê model, một câu chat ngắn, một lượt gọi công cụ.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from server.app.ai.llm import VllmError, client  # noqa: E402
from server.app.ai.settings import settings  # noqa: E402


def step(name: str, fn):
    t0 = time.time()
    try:
        out = fn()
        print(f'  [OK ] {name}: {time.time() - t0:.1f}s' + (f' · {out}' if out else ''))
        return True
    except VllmError as e:
        print(f'  [LỖI] {name}: {time.time() - t0:.1f}s · {e}')
        return False


def main() -> int:
    print(f'V-LLM: {settings.base_url} · model {settings.agent_model} · hết giờ chờ {int(client.cfg.timeout)}s')
    msgs = [{'role': 'user', 'content': 'Trả lời đúng một chữ: ok'}]
    tool = [{'name': 'ping', 'description': 'Gọi công cụ này', 'parameters': {'type': 'object', 'properties': {}}}]
    ok = [
        step('lấy token', lambda: bool(client._get_token()) and ''),
        step('liệt kê model', lambda: f'{len(client.models())} model'),
        step('chat ngắn', lambda: f"{client.chat(msgs, max_tokens=8, model=settings.agent_model)['ms']} ms"),
        step('chat + công cụ', lambda: f"{client.chat_tools(msgs, tool, max_tokens=64, model=settings.agent_model, tool_choice='auto')['ms']} ms"),
    ]
    d = client.diagnose(time.time() - 120)
    print('Kết luận:', d['ket_luan'] if not all(ok) or d['loai'] != 'may_chu' else 'đường nối ổn; nếu câu hỏi thật vẫn chậm thì do số lượt gọi (xem log [agent] câu trả lời chậm).')
    return 0 if all(ok) else 1


if __name__ == '__main__':
    raise SystemExit(main())
