import threading
from typing import Iterator

import pytest

from llm_client import LLMClient, LLMError, backoff_delay, compute_cost, parse_sse_lines
from mock_llm_server import REPLY_TEXT, MockLLMServer

API_KEY = "test-key"


@pytest.fixture
def server() -> Iterator[MockLLMServer]:
    srv = MockLLMServer(("127.0.0.1", 0), API_KEY, fail_rate=0.0, retry_after=0,
                        token_delay=0.001, first_token_delay=0.05)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def make_client(srv: MockLLMServer, **kw) -> LLMClient:
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    return LLMClient(url, API_KEY, "mock-gpt", 0.15, 0.60, backoff_base=0.01, backoff_cap=0.05, **kw)


def test_non_stream(server: MockLLMServer) -> None:
    with make_client(server) as c:
        r = c.chat("xin chao")
    assert r.text == REPLY_TEXT
    assert r.ttft is None
    assert r.completion_tokens == len(REPLY_TEXT.split())


def test_sse_stream_ttft(server: MockLLMServer) -> None:
    with make_client(server) as c:
        r = c.chat("xin chao", stream=True)
    assert r.text == REPLY_TEXT
    assert r.ttft is not None and 0 < r.ttft <= r.total_time
    assert r.prompt_tokens == 2 and r.completion_tokens > 0


@pytest.mark.parametrize("stream", [False, True])
def test_retry_429_503(server: MockLLMServer, stream: bool) -> None:
    server.fail_first_n = 2
    with make_client(server) as c:
        r = c.chat("hi", stream=stream)
    assert r.attempts == 3
    assert all(s in (429, 503) for s in r.retry_statuses)


def test_retry_exhausted(server: MockLLMServer) -> None:
    server.fail_first_n = 100
    with make_client(server, max_retries=2) as c, pytest.raises(LLMError):
        c.chat("hi")


def test_wrong_key_not_retried(server: MockLLMServer) -> None:
    url = f"http://127.0.0.1:{server.server_address[1]}"
    with LLMClient(url, "bad", "m", 0, 0) as c, pytest.raises(LLMError, match="401"):
        c.chat("hi")


def test_cost() -> None:
    assert compute_cost(1_000_000, 1_000_000, 0.15, 0.60) == pytest.approx(0.75)
    assert compute_cost(100, 20, 0.15, 0.60) == pytest.approx(0.000027)


def test_backoff_respects_retry_after_and_cap() -> None:
    assert backoff_delay(10, 0.5, 8.0, None, rand=lambda a, b: b) == 8.0
    assert backoff_delay(0, 0.5, 8.0, "3", rand=lambda a, b: b) == 3.0


def test_parse_sse() -> None:
    lines = iter(['data: {"a": 1}', "", ": comment", "data: [DONE]", 'data: {"b": 2}'])
    assert list(parse_sse_lines(lines)) == [{"a": 1}]
