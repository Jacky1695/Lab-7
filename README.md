# Lab 7 – Lập trình mạng cho ứng dụng AI và an toàn bảo mật (Nhóm 2)

**Python 3.11.5**, Windows (PowerShell). Thư viện dùng: `httpx`, `mcp` (2.x), `python-dotenv`, `pytest`, `cryptography` (chỉ để tạo cert trong test).

## Cài đặt
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env      # điền LLM_API_KEY; KHÔNG commit .env
```

## Lab 7.1 – LLM API Streaming & Retry
```powershell
python src/lab7_1/mock_llm_server.py --port 8001 --fail-rate 0.3     # terminal 1
python src/lab7_1/llm_client.py --mode both --runs 5                # terminal 2
```
Client hỗ trợ cả non-stream và SSE stream. Client đo TTFT và tổng thời gian, retry các lỗi 429/503 bằng exponential backoff + jitter (có tôn trọng `Retry-After`), đồng thời ghi log số token và chi phí. Kết quả: [docs/lab7_1_metrics.md](docs/lab7_1_metrics.md).

## Lab 7.2 – MCP Server công cụ mạng
```powershell
python src/lab7_2/mcp_net_server.py                                         # stdio
npx @modelcontextprotocol/inspector .venv\Scripts\python.exe src/lab7_2/mcp_net_server.py
python src/lab7_2/mcp_net_server.py --transport streamable-http --port 8002  # http://127.0.0.1:8002/mcp
```
Server có 3 công cụ `ping_host`, `dns_lookup`, `check_port`. Chỉ cho phép đích là IP nội bộ, chặn command injection và không dùng `shell=True`. Log: [docs/lab7_2_jsonrpc_log.md](docs/lab7_2_jsonrpc_log.md).

## Lab 7.3 – Chat TLS
```powershell
powershell -ExecutionPolicy Bypass -File src/lab7_3/gen_certs.ps1          # tạo certs/ (cần openssl; Git for Windows có sẵn)
python src/lab7_3/chat_tls_server.py --port 8443                           # terminal 1
python src/lab7_3/chat_tls_client.py --ca certs/ca.crt --host localhost    # terminal 2
python src/lab7_3/chat_tls_client.py --ca certs/ca.crt --host 127.0.0.1 --server-name evil.example.com   # thử sai hostname -> bị từ chối
```
Báo cáo: [docs/lab7_3_security.md](docs/lab7_3_security.md).

## Kiểm thử
```powershell
python -m pytest -v
```
