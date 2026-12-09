"""LLM client cho Lab 7.1: non-stream & SSE stream, đo TTFT, retry backoff + jitter, log token & chi phí.

Chạy (sau khi bật mock server):
    python src/lab7_1/llm_client.py --mode both --runs 5
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import random
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

import httpx
from dotenv import load_dotenv

log = logging.getLogger("llm_client")

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class LLMError(Exception):
    """Lỗi không thể retry hoặc đã hết số lần retry."""


@dataclass
class CallResult:
    text: str
    ttft: float | None  # giây, chỉ có ở chế độ stream
    total_time: float
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    attempts: int
    retry_statuses: list[int] = field(default_factory=list)


def compute_cost(prompt_tokens: int, completion_tokens: int,
                 price_in_per_1m: float, price_out_per_1m: float) -> float:
    return prompt_tokens * price_in_per_1m / 1_000_000 + completion_tokens * price_out_per_1m / 1_000_000


def backoff_delay(attempt: int, base: float, cap: float, retry_after: str | None,
                  rand: Callable[[float, float], float] = random.uniform) -> float:
    """Exponential backoff + full jitter; tôn trọng Retry-After nếu server gửi."""
    exp = min(cap, base * (2 ** attempt))
    delay = rand(0, exp)
    if retry_after is not None:
        try:
            delay = max(delay, float(retry_after))
        except ValueError:
            log.warning("Retry-After không hợp lệ: %r", retry_after)
    return delay


def parse_sse_lines(lines: Iterator[str]) -> Iterator[dict[str, Any]]:
    """Đọc từng dòng SSE, trả về các object JSON trong trường data:."""
    for line in lines:
        if not line or not line.startswith("data:"):
            continue
        data = line[len("data:"):].strip()
        if data == "[DONE]":
            return
        try:
            yield json.loads(data)
        except json.JSONDecodeError as exc:
            log.warning("Bỏ qua chunk SSE lỗi: %s (%s)", data[:80], exc)


class LLMClient:
    def __init__(self, base_url: str, api_key: str, model: str,
                 price_in_per_1m: float, price_out_per_1m: float,
                 max_retries: int = 5, backoff_base: float = 0.5, backoff_cap: float = 8.0,
                 timeout: float = 30.0) -> None:
        if not api_key:
            raise ValueError("api_key rỗng – đặt LLM_API_KEY trong môi trường")
        self.model = model
        self.price_in = price_in_per_1m
        self.price_out = price_out_per_1m
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.backoff_cap = backoff_cap
        self._http = httpx.Client(base_url=base_url, timeout=timeout,
                                  headers={"Authorization": f"Bearer {api_key}"})

    @classmethod
    def from_env(cls, **kwargs: Any) -> "LLMClient":
        load_dotenv()
        return cls(
            base_url=os.getenv("LLM_BASE_URL", "http://127.0.0.1:8001"),
            api_key=os.getenv("LLM_API_KEY", ""),
            model=os.getenv("LLM_MODEL", "mock-gpt"),
            price_in_per_1m=float(os.getenv("PRICE_INPUT_PER_1M", "0.15")),
            price_out_per_1m=float(os.getenv("PRICE_OUTPUT_PER_1M", "0.60")),
            **kwargs,
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "LLMClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def chat(self, prompt: str, stream: bool = False) -> CallResult:
        body = {"model": self.model, "stream": stream,
                "messages": [{"role": "user", "content": prompt}]}
        statuses: list[int] = []
        start = time.perf_counter()
        for attempt in range(self.max_retries + 1):
            try:
                result = self._stream_once(body, start) if stream else self._once(body, start)
                result.attempts = attempt + 1
                result.retry_statuses = statuses
                log.info("OK attempts=%d ttft=%s total=%.3fs tokens(in=%d,out=%d) cost=$%.8f",
                         result.attempts, f"{result.ttft:.3f}s" if result.ttft is not None else "-",
                         result.total_time, result.prompt_tokens, result.completion_tokens, result.cost_usd)
                return result
            except _Retryable as r:
                statuses.append(r.status)
                if attempt >= self.max_retries:
                    raise LLMError(f"Hết {self.max_retries} lần retry, lỗi cuối: {r.status}") from None
                delay = backoff_delay(attempt, self.backoff_base, self.backoff_cap, r.retry_after)
                log.warning("HTTP %s (lần %d) – Retry-After=%s – chờ %.2fs",
                            r.status, attempt + 1, r.retry_after, delay)
                time.sleep(delay)
            except httpx.TransportError as exc:
                statuses.append(0)
                if attempt >= self.max_retries:
                    raise LLMError(f"Lỗi mạng sau {self.max_retries} lần retry: {exc}") from exc
                delay = backoff_delay(attempt, self.backoff_base, self.backoff_cap, None)
                log.warning("Lỗi mạng %s – chờ %.2fs", exc, delay)
                time.sleep(delay)
        raise LLMError("unreachable")

    def _check(self, resp: httpx.Response) -> None:
        if resp.status_code in RETRYABLE_STATUS:
            raise _Retryable(resp.status_code, resp.headers.get("Retry-After"))
        if resp.status_code >= 400:
            raise LLMError(f"HTTP {resp.status_code}: {resp.text[:200]}")

    def _make_result(self, text: str, ttft: float | None, start: float, usage: dict[str, Any]) -> CallResult:
        p = int(usage.get("prompt_tokens", 0))
        c = int(usage.get("completion_tokens", 0))
        return CallResult(text=text, ttft=ttft, total_time=time.perf_counter() - start,
                          prompt_tokens=p, completion_tokens=c,
                          cost_usd=compute_cost(p, c, self.price_in, self.price_out), attempts=1)

    def _once(self, body: dict[str, Any], start: float) -> CallResult:
        resp = self._http.post("/v1/chat/completions", json=body)
        self._check(resp)
        try:
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError) as exc:
            raise LLMError(f"Phản hồi không hợp lệ: {exc}") from exc
        return self._make_result(text, None, start, data.get("usage", {}))

    def _stream_once(self, body: dict[str, Any], start: float) -> CallResult:
        parts: list[str] = []
        ttft: float | None = None
        usage: dict[str, Any] = {}
        with self._http.stream("POST", "/v1/chat/completions", json=body) as resp:
            if resp.status_code >= 400:
                resp.read()
            self._check(resp)
            for chunk in parse_sse_lines(resp.iter_lines()):
                if chunk.get("usage"):
                    usage = chunk["usage"]
                for choice in chunk.get("choices", []):
                    piece = choice.get("delta", {}).get("content")
                    if piece:
                        if ttft is None:
                            ttft = time.perf_counter() - start
                        parts.append(piece)
        return self._make_result("".join(parts), ttft, start, usage)


class _Retryable(Exception):
    def __init__(self, status: int, retry_after: str | None) -> None:
        super().__init__(status)
        self.status = status
        self.retry_after = retry_after


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["stream", "nonstream", "both"], default="both")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--prompt", default="Giải thích ngắn gọn SSE là gì?")
    args = parser.parse_args()

    modes = ["nonstream", "stream"] if args.mode == "both" else [args.mode]
    rows: list[str] = ["| Chế độ | Lần | Attempts | Lỗi retry | TTFT (s) | Tổng (s) | Token in | Token out | Chi phí (USD) |",
                       "|---|---|---|---|---|---|---|---|---|"]
    with LLMClient.from_env() as client:
        for mode in modes:
            for i in range(1, args.runs + 1):
                try:
                    r = client.chat(args.prompt, stream=(mode == "stream"))
                except LLMError as exc:
                    log.error("%s lần %d thất bại: %s", mode, i, exc)
                    rows.append(f"| {mode} | {i} | - | FAIL | - | - | - | - | - |")
                    continue
                ttft = f"{r.ttft:.3f}" if r.ttft is not None else "-"
                rows.append(f"| {mode} | {i} | {r.attempts} | {r.retry_statuses or '-'} | {ttft} | "
                            f"{r.total_time:.3f} | {r.prompt_tokens} | {r.completion_tokens} | {r.cost_usd:.8f} |")
    print("\n".join(rows))


if __name__ == "__main__":
    main()
