"""Lab 7.1 – Ứng dụng console gọi API LLM có truyền luồng và thử lại.

Bước 1: gửi yêu cầu không truyền luồng, in kết quả và số token.
Bước 2: bật truyền luồng, đọc từng dòng data: của SSE và in dần; đo TTFT và tổng thời gian.
Bước 3: thử lại 429/500/502/503/504 và lỗi kết nối bằng exponential backoff + jitter,
        tôn trọng Retry-After; không thử lại 400/401/403.
Bước 4: ghi log số token và ước tính chi phí cho mỗi yêu cầu.

Khóa đọc từ biến môi trường LLM_API_KEY (có thể đặt trong .env – không commit).

Chạy:
    python src/lab7_1/llm_client.py --mode nonstream --prompt "Cổng 443 dùng cho dịch vụ gì?"
    python src/lab7_1/llm_client.py --mode stream
    python src/lab7_1/llm_client.py --mode bench --runs 5      # bảng số đo
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import random
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

import httpx
from dotenv import load_dotenv

log = logging.getLogger("llm_client")

TRANSIENT_STATUS = {429, 500, 502, 503, 504}
SYSTEM_PROMPT = "Bạn là trợ lý quản trị mạng, trả lời ngắn gọn."


class LLMError(Exception):
    """Lỗi không thử lại được, hoặc đã hết số lần thử."""


class _Transient(Exception):
    def __init__(self, status: int, retry_after: str | None) -> None:
        super().__init__(f"HTTP {status}")
        self.status = status
        self.retry_after = retry_after


@dataclass
class CallResult:
    text: str
    ttft: float | None          # giây; chỉ có ở chế độ truyền luồng
    total_time: float           # giây, tính từ lần gửi đầu tiên (gồm cả thời gian thử lại)
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    attempts: int = 1
    errors: list[int] = field(default_factory=list)


def compute_cost(prompt_tokens: int, completion_tokens: int, price_in_1m: float, price_out_1m: float) -> float:
    return (prompt_tokens * price_in_1m + completion_tokens * price_out_1m) / 1_000_000


def retry_delay(attempt: int, retry_after: str | None, base: float = 0.5, jitter: float = 0.25,
                rand: Callable[[float, float], float] = random.uniform) -> float:
    """Ưu tiên Retry-After của server; nếu không có thì base × 2^attempt + nhiễu ngẫu nhiên (mục 7.2.4)."""
    if retry_after is not None:
        try:
            return max(0.0, float(retry_after))
        except ValueError:
            log.warning("Retry-After không phải số giây: %r – dùng backoff", retry_after)
    return base * (2 ** attempt) + rand(0, jitter)


def iter_sse_data(lines: Iterator[str]) -> Iterator[dict[str, Any]]:
    """Đọc các dòng SSE; trả về JSON của mỗi dòng data:, dừng ở data: [DONE]."""
    for line in lines:
        if not line.startswith("data:"):
            continue  # bỏ dòng trống, comment
        data = line[5:].strip()
        if data == "[DONE]":
            return
        try:
            yield json.loads(data)
        except json.JSONDecodeError as exc:
            log.warning("Bỏ qua sự kiện SSE không phải JSON: %.80s (%s)", data, exc)


class LLMClient:
    def __init__(self, base_url: str, api_key: str, model: str, price_in_1m: float, price_out_1m: float,
                 max_tokens: int = 300, max_retries: int = 4, backoff_base: float = 0.5,
                 timeout: float = 30.0) -> None:
        if not api_key:
            raise ValueError("Chưa cấu hình LLM_API_KEY")
        self.model = model
        self.price_in = price_in_1m
        self.price_out = price_out_1m
        self.max_tokens = max_tokens
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self._http = httpx.Client(base_url=base_url, timeout=timeout,
                                  headers={"Authorization": f"Bearer {api_key}"})

    @classmethod
    def from_env(cls) -> "LLMClient":
        load_dotenv()
        try:
            return cls(base_url=os.environ.get("LLM_BASE_URL", "http://127.0.0.1:9001"),
                       api_key=os.environ.get("LLM_API_KEY", ""),
                       model=os.environ.get("LLM_MODEL", "mock-model"),
                       price_in_1m=float(os.environ.get("PRICE_INPUT_PER_1M", "0.15")),
                       price_out_1m=float(os.environ.get("PRICE_OUTPUT_PER_1M", "0.60")),
                       max_tokens=int(os.environ.get("LLM_MAX_TOKENS", "300")))
        except ValueError as exc:
            raise SystemExit(f"Cấu hình môi trường không hợp lệ: {exc}")

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "LLMClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def chat(self, prompt: str, stream: bool = False,
             on_text: Callable[[str], None] | None = None) -> CallResult:
        body = {
            "model": self.model, "stream": stream, "max_tokens": self.max_tokens, "temperature": 0.2,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}],
        }
        start = time.perf_counter()
        errors: list[int] = []
        for attempt in range(self.max_retries + 1):
            try:
                res = self._stream_once(body, start, on_text) if stream else self._once(body, start)
                res.attempts, res.errors = attempt + 1, errors
                log.info("usage model=%s stream=%s attempts=%d prompt_tokens=%d completion_tokens=%d "
                         "cost_usd=%.8f ttft=%s total=%.3fs", self.model, stream, res.attempts,
                         res.prompt_tokens, res.completion_tokens, res.cost_usd,
                         f"{res.ttft:.3f}s" if res.ttft is not None else "-", res.total_time)
                return res
            except _Transient as t:
                errors.append(t.status)
                retry_after = t.retry_after
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                errors.append(0)
                retry_after = None
                log.warning("Lỗi kết nối/hết thời gian chờ: %s", exc)
            if attempt == self.max_retries:
                raise LLMError(f"Thất bại sau {attempt + 1} lần gửi, các lỗi: {errors}")
            delay = retry_delay(attempt, retry_after, self.backoff_base)
            log.warning("Lần %d lỗi %s (Retry-After=%s) – chờ %.2fs rồi thử lại",
                        attempt + 1, errors[-1] or "kết nối", retry_after, delay)
            time.sleep(delay)
        raise LLMError("không thể tới đây")

    def _check(self, resp: httpx.Response) -> None:
        if resp.status_code in TRANSIENT_STATUS:
            raise _Transient(resp.status_code, resp.headers.get("Retry-After"))
        if resp.status_code >= 400:  # 400/401/403...: gửi lại cũng không thành công
            raise LLMError(f"HTTP {resp.status_code}: {resp.text[:200]}")

    def _result(self, text: str, ttft: float | None, start: float, usage: dict[str, Any]) -> CallResult:
        p, c = int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))
        return CallResult(text, ttft, time.perf_counter() - start, p, c,
                          compute_cost(p, c, self.price_in, self.price_out))

    def _once(self, body: dict[str, Any], start: float) -> CallResult:
        resp = self._http.post("/v1/chat/completions", json=body)
        self._check(resp)
        try:
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError) as exc:
            raise LLMError(f"Phản hồi không đúng định dạng: {exc}") from exc
        return self._result(text, None, start, data.get("usage", {}))

    def _stream_once(self, body: dict[str, Any], start: float,
                     on_text: Callable[[str], None] | None) -> CallResult:
        parts: list[str] = []
        ttft: float | None = None
        usage: dict[str, Any] = {}
        with self._http.stream("POST", "/v1/chat/completions", json=body) as resp:
            if resp.status_code >= 400:
                resp.read()
            self._check(resp)
            for event in iter_sse_data(resp.iter_lines()):
                usage = event.get("usage") or usage
                for choice in event.get("choices", []):
                    piece = (choice.get("delta") or {}).get("content")
                    if piece:
                        if ttft is None:
                            ttft = time.perf_counter() - start
                        parts.append(piece)
                        if on_text:
                            on_text(piece)  # hiển thị dần
        if on_text:
            on_text("\n")  # xuống dòng sau khi in dần xong
        return self._result("".join(parts), ttft, start, usage)


def _print_piece(piece: str) -> None:
    sys.stdout.write(piece)
    sys.stdout.flush()


def _summary(r: CallResult) -> str:
    ttft = f"{r.ttft:.3f}s" if r.ttft is not None else "-"
    return (f"[token vào={r.prompt_tokens}, token ra={r.completion_tokens}, chi phí≈${r.cost_usd:.8f}, "
            f"TTFT={ttft}, tổng={r.total_time:.3f}s, số lần gửi={r.attempts}, lỗi={r.errors or '-'}]")


def bench(client: LLMClient, prompt: str, runs: int) -> None:
    rows = ["| Chế độ | Lần | Số lần gửi | Lỗi đã thử lại | TTFT (s) | Tổng (s) | Token vào | Token ra | Chi phí (USD) |",
            "|---|---|---|---|---|---|---|---|---|"]
    for mode in ("nonstream", "stream"):
        for i in range(1, runs + 1):
            try:
                r = client.chat(prompt, stream=(mode == "stream"))
            except LLMError as exc:
                log.error("%s lần %d: %s", mode, i, exc)
                rows.append(f"| {mode} | {i} | {client.max_retries + 1} | {exc} | - | - | - | - | - |")
                continue
            ttft = f"{r.ttft:.3f}" if r.ttft is not None else "-"
            rows.append(f"| {mode} | {i} | {r.attempts} | {r.errors or '-'} | {ttft} | {r.total_time:.3f} | "
                        f"{r.prompt_tokens} | {r.completion_tokens} | {r.cost_usd:.8f} |")
    print("\n".join(rows))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stderr)])
    logging.getLogger("httpx").setLevel(logging.WARNING)
    p = argparse.ArgumentParser(description="Gọi API LLM có truyền luồng và thử lại (Lab 7.1)")
    p.add_argument("--mode", choices=["nonstream", "stream", "bench"], default="stream")
    p.add_argument("--prompt", default="Giải thích ngắn gọn 3 bước bắt tay TCP.")
    p.add_argument("--runs", type=int, default=5)
    a = p.parse_args()
    with LLMClient.from_env() as client:
        try:
            if a.mode == "bench":
                bench(client, a.prompt, a.runs)
            elif a.mode == "nonstream":
                r = client.chat(a.prompt)
                print(r.text)
                print(_summary(r))
            else:
                r = client.chat(a.prompt, stream=True, on_text=_print_piece)
                print(_summary(r))
        except LLMError as exc:
            raise SystemExit(f"Lỗi: {exc}")


if __name__ == "__main__":
    main()
