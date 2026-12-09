"""Lab 7.2 – Ghi nhật ký thông điệp JSON-RPC (tools/list, tools/call) trên cả hai kênh truyền.

Gửi thông điệp thô theo đặc tả MCP 2026-07-28 (phi trạng thái: không có initialize,
mỗi yêu cầu tự mang phiên bản giao thức trong _meta; kênh HTTP có thêm tiêu đề
MCP-Protocol-Version, Mcp-Method, Mcp-Name).

Chạy:
    python src/lab7_2/jsonrpc_logger.py stdio
    python src/lab7_2/jsonrpc_logger.py http --url http://127.0.0.1:9002/mcp   # server HTTP đã chạy
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx

PROTOCOL_VERSION = "2026-07-28"
SERVER = Path(__file__).with_name("mcp_net_server.py")

# (method, params) – ca hợp lệ trước, ca tấn công sau (Bước 5)
CALLS: list[tuple[str, dict[str, Any] | None]] = [
    ("tools/list", None),
    ("tools/call", {"name": "ping_host", "arguments": {"host": "127.0.0.1", "count": 1}}),
    ("tools/call", {"name": "dns_lookup", "arguments": {"name": "localhost"}}),
    ("tools/call", {"name": "check_port", "arguments": {"host": "127.0.0.1", "port": 9002}}),
    ("tools/call", {"name": "ping_host", "arguments": {"host": "8.8.8.8"}}),
    ("tools/call", {"name": "check_port", "arguments": {"host": "1.1.1.1", "port": 443}}),
    ("tools/call", {"name": "ping_host", "arguments": {"host": "127.0.0.1; whoami"}}),
    ("tools/call", {"name": "ping_host", "arguments": {"host": "127.0.0.1 && dir"}}),
    ("tools/call", {"name": "dns_lookup", "arguments": {"name": "localhost | calc"}}),
]


def make_request(req_id: int, method: str, params: dict[str, Any] | None) -> dict[str, Any]:
    p: dict[str, Any] = dict(params or {})
    p["_meta"] = {
        "io.modelcontextprotocol/protocolVersion": PROTOCOL_VERSION,
        "io.modelcontextprotocol/clientInfo": {"name": "lab7-jsonrpc-logger", "version": "1.0"},
        "io.modelcontextprotocol/clientCapabilities": {},
    }
    return {"jsonrpc": "2.0", "id": req_id, "method": method, "params": p}


def dump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)


def run_stdio() -> None:
    err_path = Path("stdio_server.log")
    with err_path.open("w", encoding="utf-8") as err:
        proc = subprocess.Popen([sys.executable, str(SERVER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=err, text=True, encoding="utf-8")
        assert proc.stdin is not None and proc.stdout is not None
        try:
            for i, (method, params) in enumerate(CALLS, start=1):
                req = make_request(i, method, params)
                print("→ " + dump(req))
                proc.stdin.write(json.dumps(req) + "\n")
                proc.stdin.flush()
                line = proc.stdout.readline()
                if not line:
                    raise RuntimeError("Server đóng stdout bất ngờ – xem stdio_server.log")
                print("← " + dump(json.loads(line)))
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
    print("\n--- log server (stderr) ---")
    print(err_path.read_text(encoding="utf-8"))
    err_path.unlink()


def run_http(url: str) -> None:
    with httpx.Client(timeout=30) as http:
        for i, (method, params) in enumerate(CALLS, start=1):
            req = make_request(i, method, params)
            headers = {
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
                "MCP-Protocol-Version": PROTOCOL_VERSION,
                "Mcp-Method": method,
            }
            if params and "name" in params:
                headers["Mcp-Name"] = params["name"]
            try:
                resp = http.post(url, headers=headers, json=req)
            except httpx.HTTPError as exc:
                raise SystemExit(f"Không gọi được {url}: {exc} – đã chạy server với --transport streamable-http chưa?")
            print(f"POST {resp.request.url.raw_path.decode()} HTTP/1.1")
            for k, v in resp.request.headers.items():
                print(f"{k}: {v}")
            print(dump(req))
            print(f"\nHTTP/1.1 {resp.status_code} {resp.reason_phrase}")
            for k, v in resp.headers.items():
                print(f"{k}: {v}")
            print(resp.text.strip())
            print("-" * 60)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("transport", choices=["stdio", "http"])
    p.add_argument("--url", default="http://127.0.0.1:9002/mcp")
    a = p.parse_args()
    run_stdio() if a.transport == "stdio" else run_http(a.url)


if __name__ == "__main__":
    main()
