"""Lab 7.1 – kiểm thử SSE, đo TTFT, thử lại 429/503 với Retry-After, không thử lại 401, tính chi phí."""
import threading
from typing import Iterator

import pytest

from llm_client import LLMClient, LLMError, compute_cost, iter_sse_data, retry_delay
from mock_llm_server import REPLY_TEXT, MockLLMServer

API_KEY = "test-key"


@pytest.fixture
def server() -> Iterator[MockLLMServer]:
    srv = MockLLMServer(("127.0.0.1", 0), API_KEY, fail_rate=0.0, retry_after=0,
                        token_delay=0.001, first_token_delay=0.05)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def make_client(srv: MockLLMServer, **kw) -> LLMClient:
    return LLMClient(f"http://127.0.0.1:{srv.server_address[1]}", API_KEY, "mock-model", 0.15, 0.60,
                     backoff_base=0.01, **kw)


def test_buoc1_non_stream_in_ket_qua_va_token(server: MockLLMServer) -> None:
    with make_client(server) as c:
        r = c.chat("Cổng 443 dùng cho dịch vụ gì?")
    assert r.text == REPLY_TEXT
    assert r.ttft is None
    assert r.prompt_tokens > 0 and r.completion_tokens == len(REPLY_TEXT.split())


def test_buoc2_stream_in_dan_va_do_ttft(server: MockLLMServer) -> None:
    pieces: list[str] = []
    with make_client(server) as c:
        r = c.chat("hi", stream=True, on_text=pieces.append)
    assert pieces[-1] == "\n"                           # xuống dòng khi in dần xong
    assert len(pieces) - 1 == len(REPLY_TEXT.split())  # nhận nhiều phần, không phải một khối
    assert "".join(pieces[:-1]) == r.text == REPLY_TEXT
    assert r.ttft is not None and 0 < r.ttft < r.total_time


def test_max_tokens_gioi_han_cau_tra_loi(server: MockLLMServer) -> None:
    with make_client(server, max_tokens=5) as c:
        r = c.chat("hi", stream=True)
    assert r.completion_tokens == 5


@pytest.mark.parametrize("stream", [False, True])
def test_buoc3_thu_lai_429_503(server: MockLLMServer, stream: bool) -> None:
    server.fail_first_n = 2
    with make_client(server) as c:
        r = c.chat("hi", stream=stream)
    assert r.attempts == 3
    assert len(r.errors) == 2 and set(r.errors) <= {429, 503}


def test_buoc3_het_so_lan_thu(server: MockLLMServer) -> None:
    server.fail_first_n = 100
    with make_client(server, max_retries=2) as c, pytest.raises(LLMError, match="3 lần"):
        c.chat("hi")


def test_khong_thu_lai_401(server: MockLLMServer) -> None:
    url = f"http://127.0.0.1:{server.server_address[1]}"
    with LLMClient(url, "sai-khoa", "m", 0, 0) as c, pytest.raises(LLMError) as ei:
        c.chat("hi")
    assert str(ei.value).startswith("HTTP 401")   # lỗi trả ngay, không phải "Thất bại sau N lần gửi"


def test_retry_delay_uu_tien_retry_after_roi_backoff_jitter() -> None:
    assert retry_delay(0, "3") == 3.0
    assert retry_delay(2, None, base=0.5, rand=lambda a, b: 0) == 2.0       # 0.5 * 2^2
    assert retry_delay(2, None, base=0.5, rand=lambda a, b: b) == 2.25      # + jitter tối đa
    assert retry_delay(1, "abc", base=0.5, rand=lambda a, b: 0) == 1.0      # Retry-After hỏng -> backoff


def test_buoc4_chi_phi() -> None:
    assert compute_cost(1_000_000, 1_000_000, 0.15, 0.60) == pytest.approx(0.75)
    assert compute_cost(38, 14, 0.15, 0.60) == pytest.approx(0.0000141)


def test_doc_sse() -> None:
    lines = iter(['data: {"a": 1}', "", ": comment", "data: [DONE]", 'data: {"b": 2}'])
    assert list(iter_sse_data(lines)) == [{"a": 1}]
