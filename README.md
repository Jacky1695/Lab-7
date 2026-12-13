# Lab 7 – Lập trình mạng cho ứng dụng AI và an toàn bảo mật (Nhóm 2)

| Mục | Giá trị |
|---|---|
| Ngôn ngữ | **Python 3.11.5** |
| Thư viện | `httpx` 0.29, `mcp` 2.3 (lớp `MCPServer`), `python-dotenv` 1.2, `pytest` 9.2, `cryptography` 51 (chỉ dùng để tạo chứng chỉ trong test) |
| Công cụ | OpenSSL 3.2 (có sẵn trong Git for Windows), Wireshark + Npcap, Node.js (`npx`) cho MCP Inspector |
| Hệ điều hành đã chạy thử | Windows 11, PowerShell 5.1 |

Cổng mặc định nằm trong dải 9000–9999 và đọc được từ tham số dòng lệnh hoặc `.env`; không có cổng/IP nào gán cứng trong mã.

## 1. Cài đặt
```powershell
git clone https://github.com/Jacky1695/Lab-7.git
cd Lab-7
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env        # điền LLM_API_KEY, bảng giá, ALLOWED_NETS – KHÔNG commit .env
```
Với server giả lập (Lab 7.1), `LLM_API_KEY` điền **chuỗi bất kỳ** (ví dụ `LLM_API_KEY=thu-nghiem`): server giả lập và client cùng đọc khóa từ `.env`. Để trống thì server giả lập báo lỗi và dừng.

Thư mục `certs/` không có trên Git (chứa khóa riêng): mỗi máy tự tạo bằng `gen_certs.ps1` (mục 4) trước khi chạy Lab 7.3. Riêng `pytest` tự tạo chứng chỉ tạm, không cần bước này.

## 2. Lab 7.1 – Gọi API LLM có truyền luồng và thử lại
```powershell
# Terminal 1 – server giả lập (OpenAI-compatible), trả ngẫu nhiên 429/503 kèm Retry-After
python src/lab7_1/mock_llm_server.py --port 9001 --fail-rate 0.3
# Terminal 2 – client
python src/lab7_1/llm_client.py --mode nonstream --prompt "Cổng 443 dùng cho dịch vụ gì?"   # Bước 1
python src/lab7_1/llm_client.py --mode stream                                               # Bước 2
python src/lab7_1/llm_client.py --mode bench --runs 5                                       # bảng số đo
```
Muốn gọi dịch vụ thật do giảng viên chỉ định: đổi `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` và bảng giá trong `.env`.
Kết quả: [docs/lab7_1_metrics.md](docs/lab7_1_metrics.md).

## 3. Lab 7.2 – MCP server cung cấp công cụ mạng
```powershell
# Kênh stdio + MCP Inspector
npx @modelcontextprotocol/inspector .venv\Scripts\python.exe src/lab7_2/mcp_net_server.py
# Kênh Streamable HTTP (endpoint http://127.0.0.1:9002/mcp)
python src/lab7_2/mcp_net_server.py --transport streamable-http --port 9002
# Ghi nhật ký JSON-RPC tools/list, tools/call (kể cả ca tấn công) cho từng kênh
python src/lab7_2/jsonrpc_logger.py stdio
python src/lab7_2/jsonrpc_logger.py http --url http://127.0.0.1:9002/mcp
```
Dải mạng được phép đặt trong `ALLOWED_NETS` (`.env`) – sửa thành dải của phòng thực hành.
Kết quả: [docs/lab7_2_jsonrpc_log.md](docs/lab7_2_jsonrpc_log.md).

## 4. Lab 7.3 – Bổ sung TLS cho ứng dụng chat (Lab 5.1)
```powershell
# Bước 1: CA nội bộ + CSR + chứng chỉ server có subjectAltName
powershell -ExecutionPolicy Bypass -File src/lab7_3/gen_certs.ps1
#   thử trên 2 máy: thêm IP LAN của máy server, ví dụ  -SanIp 192.168.1.10
# Bước 2–3: server và client TLS
python src/lab7_3/chat_tls_server.py --port 9443
python src/lab7_3/chat_tls_client.py --host localhost --port 9443 --ca certs/ca.crt
python src/lab7_3/chat_tls_client.py --host 127.0.0.1 --server-name sai.example.com --ca certs/ca.crt   # thấy lỗi
# Bước 4: bản KHÔNG mã hóa để so sánh trên Wireshark
python src/lab7_3/chat_tls_server.py --plain --port 9000
python src/lab7_3/chat_tls_client.py --plain --host localhost --port 9000
# Bước 6: quét bí mật trong kho và lịch sử commit
python src/lab7_3/scan_secrets.py
```
Lệnh chat (Bảng 5.2 + Lab 5.1): `NICK <tên>`, `MSG <nội dung>`, `PM <tên> <nội dung>`, `LIST`, `JOIN <phòng>`, `QUIT`.
Kết quả: [docs/lab7_3_security.md](docs/lab7_3_security.md).

## 5. Kiểm thử
```powershell
python -m pytest -v
```

## 6. Cấu trúc thư mục
```text
Lab7_Nhom2/
├── README.md
├── .gitignore  .env.example  requirements.txt
├── src/lab7_1/               # mock_llm_server.py, llm_client.py
├── src/lab7_2/               # mcp_net_server.py, jsonrpc_logger.py
├── src/lab7_3/               # gen_certs.ps1, chat_tls_server.py, chat_tls_client.py, scan_secrets.py
├── tests/                    # test_lab7_1.py, test_lab7_2.py, test_lab7_3.py
└── docs/                     # báo cáo, logs/ (nhật ký chạy thật), images/ (ảnh), *.pcapng
```
