"""Mock LLM server (OpenAI-compatible) cho Lab 7.1.

- POST /v1/chat/completions, hỗ trợ "stream": true (SSE) và non-stream.
- Trả lỗi ngẫu nhiên 429/503 kèm header Retry-After theo tỉ lệ cấu hình.
- Kiểm tra header Authorization: Bearer <LLM_API_KEY>.

Chạy: python src/lab7_1/mock_llm_server.py --port 9001 --fail-rate 0.3
"""
from __future__ import annotations

import argparse
import json
import os
import random
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from dotenv import load_dotenv

REPLY_TEXT = (
    "Bắt tay ba bước của TCP: (1) client gửi SYN, (2) server trả SYN-ACK, "
    "(3) client gửi ACK; sau đó kết nối được thiết lập và hai bên truyền dữ liệu."
)


def count_tokens(text: str) -> int:
    """Ước lượng token đơn giản: tách theo khoảng trắng."""
    return max(1, len(text.split()))


class MockLLMServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        addr: tuple[str, int],
        api_key: str,
        fail_rate: float = 0.0,
        fail_first_n: int = 0,
        retry_after: int = 1,
        token_delay: float = 0.03,
        first_token_delay: float = 0.2,
    ) -> None:
        super().__init__(addr, MockHandler)
        self.api_key = api_key
        self.fail_rate = fail_rate
        self.fail_first_n = fail_first_n  # lỗi xác định cho N request đầu (dùng trong test)
        self.retry_after = retry_after
        self.token_delay = token_delay
        self.first_token_delay = first_token_delay
        self.request_count = 0
        self._lock = threading.Lock()

    def next_request_no(self) -> int:
        with self._lock:
            self.request_count += 1
            return self.request_count


class MockHandler(BaseHTTPRequestHandler):
    server: MockLLMServer

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[mock] {self.address_string()} - {fmt % args}", flush=True)

    def _send_json(self, status: int, body: dict[str, Any], headers: dict[str, str] | None = None) -> None:
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/v1/chat/completions":
            self._send_json(404, {"error": {"message": "not found"}})
            return

        auth = self.headers.get("Authorization", "")
        if auth != f"Bearer {self.server.api_key}":
            self._send_json(401, {"error": {"message": "invalid api key"}})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload: dict[str, Any] = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json(400, {"error": {"message": f"bad request: {exc}"}})
            return

        n = self.server.next_request_no()
        if n <= self.server.fail_first_n or random.random() < self.server.fail_rate:
            status = random.choice([429, 503])
            self._send_json(
                status,
                {"error": {"message": "rate limited" if status == 429 else "service unavailable"}},
                {"Retry-After": str(self.server.retry_after)},
            )
            return

        messages = payload.get("messages", [])
        prompt_text = " ".join(str(m.get("content", "")) for m in messages if isinstance(m, dict))
        prompt_tokens = count_tokens(prompt_text)
        tokens = REPLY_TEXT.split(" ")
        max_tokens = payload.get("max_tokens")
        if isinstance(max_tokens, int) and max_tokens > 0:
            tokens = tokens[:max_tokens]
        usage = {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": len(tokens),
            "total_tokens": prompt_tokens + len(tokens),
        }
        model = payload.get("model", "mock-model")

        if payload.get("stream"):
            self._stream(tokens, usage, model)
        else:
            time.sleep(self.server.first_token_delay + self.server.token_delay * len(tokens))
            self._send_json(200, {
                "id": f"chatcmpl-{n}",
                "object": "chat.completion",
                "model": model,
                "choices": [{"index": 0, "message": {"role": "assistant", "content": " ".join(tokens)},
                             "finish_reason": "stop"}],
                "usage": usage,
            })

    def _stream(self, tokens: list[str], usage: dict[str, int], model: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            time.sleep(self.server.first_token_delay)
            for i, tok in enumerate(tokens):
                piece = tok if i == 0 else " " + tok
                chunk = {"object": "chat.completion.chunk", "model": model,
                         "choices": [{"index": 0, "delta": {"content": piece}, "finish_reason": None}]}
                self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
                self.wfile.flush()
                time.sleep(self.server.token_delay)
            final = {"object": "chat.completion.chunk", "model": model,
                     "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": usage}
            self.wfile.write(f"data: {json.dumps(final)}\n\n".encode("utf-8"))
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError) as exc:
            print(f"[mock] client ngắt kết nối khi stream: {exc}")
        self.close_connection = True


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Mock LLM SSE server")
    parser.add_argument("--host", default=os.getenv("MOCK_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("MOCK_PORT", "9001")))
    parser.add_argument("--fail-rate", type=float, default=0.3)
    parser.add_argument("--retry-after", type=int, default=1)
    args = parser.parse_args()

    api_key = os.getenv("LLM_API_KEY")
    if not api_key:
        raise SystemExit("Thiếu biến môi trường LLM_API_KEY (xem .env.example)")

    server = MockLLMServer((args.host, args.port), api_key, args.fail_rate, retry_after=args.retry_after)
    print(f"Mock LLM server: http://{args.host}:{args.port}  fail_rate={args.fail_rate}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Dừng server")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
