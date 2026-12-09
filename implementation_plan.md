# Kế hoạch triển khai Lab 7 – Lập trình mạng cho ứng dụng AI và an toàn bảo mật (`Lab7_Nhom2`)

- **Repository GitHub:** `https://github.com/Jacky1695/Lab-7.git`
- **Ngôn ngữ:** Python 3.11.5

## 1. Cấu trúc thư mục dự án
```text
Lab7_Nhom2/
├── README.md                  # Hướng dẫn cài đặt, phiên bản Python và lệnh chạy từng bài
├── requirements.txt           # Các thư viện: httpx, mcp, python-dotenv, pytest
├── .gitignore                 # Loại trừ .env, *.key, *.crt, *.pem, *.pfx, .venv/, __pycache__/
├── src/
│   ├── lab7_1/                # Lab 7.1: LLM API Streaming & Retry
│   │   ├── mock_llm_server.py # Server giả lập SSE + lỗi ngẫu nhiên 429/503 + Retry-After
│   │   └── llm_client.py      # Client gọi API (non-stream & SSE stream), đo TTFT, retry backoff+jitter, log token & chi phí
│   ├── lab7_2/                # Lab 7.2: MCP Server công cụ mạng
│   │   └── mcp_net_server.py  # MCPServer với ping_host, dns_lookup, check_port (hỗ trợ stdio & Streamable HTTP)
│   └── lab7_3/                # Lab 7.3: Chat Server/Client với TLS 1.2/1.3
│       ├── gen_certs.ps1      # Script tạo CA nội bộ và chứng chỉ server (subjectAltName=DNS:localhost,IP:127.0.0.1)
│       ├── chat_tls_server.py # Chat server bọc socket bằng TLS (>= TLS 1.2, ưu tiên TLS 1.3)
│       └── chat_tls_client.py # Chat client chỉ tin cậy CA nội bộ và kiểm tra server_hostname
├── tests/
│   ├── test_lab7_1.py         # Kiểm thử SSE streaming, retry 429/503 và tính chi phí
│   ├── test_lab7_2.py         # Kiểm thử whitelist IP nội bộ và chặn command injection (;, &&)
│   └── test_lab7_3.py         # Kiểm thử bắt tay TLS thành công (đúng hostname) và từ chối (sai hostname)
└── docs/
    ├── lab7_1_metrics.md      # Bảng số đo TTFT, tổng thời gian, token và chi phí
    ├── lab7_2_jsonrpc_log.md  # Nhật ký JSON-RPC (tools/list, tools/call) và log chặn tấn công
    └── lab7_3_security.md     # Báo cáo phân tích gợi ý AI về lỗi chứng chỉ & hướng dẫn bắt gói Wireshark
```

## 2. Chi tiết triển khai
- **Lab 7.1:** Đọc `LLM_API_KEY` từ biến môi trường; hỗ trợ non-stream & SSE stream; đo TTFT + tổng thời gian; mock server trả `429`/`503` + `Retry-After`; retry exponential backoff + jitter; log token & chi phí.
- **Lab 7.2:** Cài đặt `MCPServer` với `ping_host`, `dns_lookup`, `check_port`; whitelist IP nội bộ bằng `ipaddress`; không dùng `shell=True`; hỗ trợ `stdio` (MCP Inspector) và `streamable-http`; test ca tấn công (`;`, `&&`, IP ngoài dải).
- **Lab 7.3:** Tạo CA nội bộ & chứng chỉ server có `subjectAltName` bằng OpenSSL; bọc socket TLS >= 1.2 (ưu tiên TLS 1.3); client chỉ tin cậy CA nội bộ & kiểm tra hostname; hướng dẫn Wireshark và phân tích gợi ý AI tắt kiểm tra chứng chỉ.

## 3. Kiểm chứng & Nộp bài
- Chạy `pytest -v` cho toàn bộ `tests/`.
- Kiểm tra `.gitignore` không để lộ `.env`, `*.key`, `*.crt`, `.venv/`.
- `git init`, `git commit`, và `git push -u origin main` lên `https://github.com/Jacky1695/Lab-7.git`.
