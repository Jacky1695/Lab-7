# Lab 7.2 – MCP server cung cấp công cụ mạng: nhật ký JSON-RPC

Server: `src/lab7_2/mcp_net_server.py` (gói `mcp` 2.3, lớp `MCPServer`; ở phiên bản này lớp `FastMCP` trong ví dụ mục 7.3.5 đã được đổi tên).
Đặc tả dùng để ghi log: **MCP 2026-07-28** (lõi phi trạng thái: không có bước `initialize`, không có `Mcp-Session-Id`; mỗi yêu cầu tự mang phiên bản giao thức trong `_meta`).
Nhật ký đầy đủ, chưa rút gọn, nằm trong [logs/](logs/):
`lab7_2_stdio.log`, `lab7_2_http.log` (kèm tiêu đề HTTP) và `lab7_2_http_server.log` (log phía server).

## 1. Ba công cụ (Bước 1)
| Công cụ | Tham số | Mô tả (MCP gửi cho mô hình) | Giới hạn an toàn |
|---|---|---|---|
| `ping_host` | `host: string`, `count: integer = 2` | Kiểm tra một máy trong mạng nội bộ có phản hồi ping không (tối đa 4 gói). | `host` thuộc `ALLOWED_NETS`; `count` bị kẹp trong 1..4; timeout 10 s |
| `dns_lookup` | `name: string` | Phân giải tên miền thành danh sách địa chỉ IP. | `name` phải đúng cú pháp hostname |
| `check_port` | `host: string`, `port: integer` | Kiểm tra một cổng TCP trên máy nội bộ có đang mở không. | `host` thuộc `ALLOWED_NETS`; `port` 1..65535; timeout 2 s |

## 2. Kênh stdio (Bước 3)
Mỗi thông điệp nằm trên một dòng. Dưới đây là trích log, phần `_meta` lặp lại được rút gọn thành `…`.
```json
→ {"jsonrpc":"2.0","id":1,"method":"tools/list","params":{"_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28","io.modelcontextprotocol/clientInfo":{"name":"lab7-jsonrpc-logger","version":"1.0"},"io.modelcontextprotocol/clientCapabilities":{}}}}
← {"jsonrpc":"2.0","id":1,"result":{"cacheScope":"private","resultType":"complete","tools":[
    {"name":"ping_host","description":"Kiểm tra một máy trong mạng nội bộ có phản hồi ping không (tối đa 4 gói).",
     "inputSchema":{"type":"object","properties":{"host":{"title":"Host","type":"string"},"count":{"default":2,"title":"Count","type":"integer"}},"required":["host"]}, …},
    {"name":"dns_lookup", …}, {"name":"check_port", …}],"ttlMs":0,"_meta":{"io.modelcontextprotocol/serverInfo":{"name":"uth-net-tools","version":""}}}}

→ {"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"ping_host","arguments":{"host":"127.0.0.1","count":1},"_meta":{…}}}
← {"jsonrpc":"2.0","id":2,"result":{"content":[{"type":"text","text":"127.0.0.1: Success\nPinging 127.0.0.1 with 32 bytes of data:\nReply from 127.0.0.1: bytes=32 time<1ms TTL=64 …"}],"isError":false, …}}

→ {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"dns_lookup","arguments":{"name":"localhost"},"_meta":{…}}}
← {"jsonrpc":"2.0","id":3,"result":{"content":[{"type":"text","text":"127.0.0.1"},{"type":"text","text":"::1"}],"isError":false,"structuredContent":{"result":["127.0.0.1","::1"]}, …}}

→ {"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"check_port","arguments":{"host":"127.0.0.1","port":9002},"_meta":{…}}}
← {"jsonrpc":"2.0","id":4,"result":{"content":[{"type":"text","text":"closed/filtered"}],"isError":false, …}}
```
(Khi chạy kênh stdio, không có gì lắng nghe ở cổng 9002, nên kết quả `closed/filtered` là đúng.)

## 3. Kênh Streamable HTTP (Bước 4)
Server: `python src/lab7_2/mcp_net_server.py --transport streamable-http --port 9002` (một endpoint duy nhất `/mcp`).
```http
POST /mcp HTTP/1.1
host: 127.0.0.1:9002
content-type: application/json
accept: application/json, text/event-stream
mcp-protocol-version: 2026-07-28
mcp-method: tools/call
mcp-name: ping_host
content-length: 316

{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"ping_host","arguments":{"host":"127.0.0.1","count":1},"_meta":{…}}}

HTTP/1.1 200 OK
server: uvicorn
content-type: application/json

{"jsonrpc":"2.0","id":2,"result":{"content":[{"type":"text","text":"127.0.0.1: Success\n…"}],"isError":false, …}}
```
**Các tiêu đề MCP quan sát được:**
| Tiêu đề | Giá trị | Ý nghĩa |
|---|---|---|
| `MCP-Protocol-Version` | `2026-07-28` | Phiên bản đặc tả. Có trong mọi yêu cầu, vì không còn bắt tay `initialize`. |
| `Mcp-Method` | `tools/list`, `tools/call` | Lặp lại trường `method` để gateway/bộ cân bằng tải định tuyến mà không cần đọc thân JSON. |
| `Mcp-Name` | `ping_host`, `check_port`… | Tên công cụ của `tools/call`. Chỉ có ở các phương thức mang tên. |
| `Accept` | `application/json, text/event-stream` | Client chấp nhận cả JSON lẫn luồng SSE. Ở đây server trả JSON vì mỗi yêu cầu chỉ có một phản hồi. |
| *(không có)* `Mcp-Session-Id` | | Đặc tả 2026-07-28 bỏ phiên. Mọi yêu cầu độc lập nên bất kỳ server nào sau bộ cân bằng tải cũng xử lý được. |

So sánh hai kênh: stdio chỉ chạy cục bộ (host khởi chạy server như tiến trình con, mỗi dòng là một thông điệp). Streamable HTTP chạy được từ xa, nhiều client dùng chung, đi qua proxy/gateway được, nhưng phải có xác thực (OAuth 2.1) và TLS khi triển khai thật.

## 4. Ca tấn công bị từ chối (Bước 5)
Cả hai kênh cho cùng kết quả. Kết quả trả về là `isError: true` kèm lý do (không phải lỗi giao thức JSON-RPC):

| # | Công cụ | Tham số tấn công | Phản hồi cho client |
|---|---|---|---|
| 5 | `ping_host` | `host = "8.8.8.8"` | `8.8.8.8 (8.8.8.8) nằm ngoài dải mạng được phép` |
| 6 | `check_port` | `host = "1.1.1.1"`, `port = 443` | `1.1.1.1 (1.1.1.1) nằm ngoài dải mạng được phép` |
| 7 | `ping_host` | `host = "127.0.0.1; whoami"` | `Tên máy không hợp lệ hoặc chứa ký tự cấm: '127.0.0.1; whoami'` |
| 8 | `ping_host` | `host = "127.0.0.1 && dir"` | `Tên máy không hợp lệ hoặc chứa ký tự cấm: '127.0.0.1 && dir'` |
| 9 | `dns_lookup` | `name = "localhost \| calc"` | `Tên máy không hợp lệ hoặc chứa ký tự cấm: 'localhost \| calc'` |

```json
→ {"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"ping_host","arguments":{"host":"127.0.0.1; whoami"},"_meta":{…}}}
← {"jsonrpc":"2.0","id":7,"result":{"content":[{"type":"text","text":"Error executing tool ping_host: Tên máy không hợp lệ hoặc chứa ký tự cấm: '127.0.0.1; whoami'"}],"isError":true, …}}
```
**Mọi ca đều được ghi log** phía server, kèm thời điểm (trích `logs/lab7_2_http_server.log`):
```text
2026-12-09 13:54:47,910 WARNING mcp_net TỪ CHỐI địa chỉ ngoài dải cho phép: 8.8.8.8 (host='8.8.8.8')
2026-12-09 13:54:47,914 WARNING mcp_net TỪ CHỐI địa chỉ ngoài dải cho phép: 1.1.1.1 (host='1.1.1.1')
2026-12-09 13:54:47,919 WARNING mcp_net TỪ CHỐI tên máy không hợp lệ / có ký tự chèn lệnh: '127.0.0.1; whoami'
2026-12-09 13:54:47,924 WARNING mcp_net TỪ CHỐI tên máy không hợp lệ / có ký tự chèn lệnh: '127.0.0.1 && dir'
2026-12-09 13:54:47,929 WARNING mcp_net TỪ CHỐI tên máy không hợp lệ / có ký tự chèn lệnh: 'localhost | calc'
```

### Vì sao an toàn (Bước 2)
1. **Danh sách dải cho phép:** `ALLOWED_NETS` (mặc định `127.0.0.0/8, 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16`) được đặt trong `.env`. Khi nộp, sửa thành dải của phòng thực hành. Tên máy được phân giải trước, sau đó IP được kiểm tra bằng `ipaddress`.
2. **Kiểm tra cú pháp:** tham số phải là IP hợp lệ hoặc hostname theo RFC 1123. Các ký tự `; & | \` $ ( )`, khoảng trắng, xuống dòng và tham số bắt đầu bằng `-` đều bị loại trước khi chạm tới hệ điều hành.
3. **Không ghép chuỗi vào shell:** `subprocess.run(["ping", "-n", "2", ip], shell=False)`. IP là một đối số riêng, nên dù lọt qua được bước kiểm tra cũng không thể bị diễn giải thành lệnh.
4. **Giới hạn tài nguyên:** số gói ping tối đa 4, timeout 10 s; `check_port` timeout 2 s.

## 5. Kiểm thử bằng MCP Inspector (Bước 3–5)
MCP Inspector v2.19.0, chụp lại ngày 13/12/2026. Ảnh được chụp tự động: một script Playwright điều khiển trình duyệt Edge bấm đúng các bước như người dùng (kết nối, chọn công cụ, nhập tham số, Execute Tool).

### 5.1 Kênh stdio
```powershell
npx -y @modelcontextprotocol/inspector .venv\Scripts\python.exe src/lab7_2/mcp_net_server.py
```
**tools/list**: Inspector nhận đủ 3 công cụ.
![Inspector – danh sách 3 công cụ](images/lab7_2_inspector_list.png)

**Chi tiết `ping_host`**: mô tả và các ô nhập được tạo từ `description` và `inputSchema` (`host` bắt buộc, `count` mặc định 2).
![Inspector – chi tiết ping_host](images/lab7_2_inspector_tool_detail.png)

**tools/call hợp lệ** (`host = 127.0.0.1`): `127.0.0.1: Success`, gửi 2 gói và nhận đủ 2. Khung Messages bên phải ghi thông điệp `TOOLS/CALL ping_host – OK`.
![Inspector – gọi ping_host thành công](images/lab7_2_inspector_call_ok.png)

**Ca tấn công** (`host = 127.0.0.1; whoami`): Inspector hiện *Tool Error: Tên máy không hợp lệ hoặc chứa ký tự cấm*, và lịch sử ghi Run #2 là ERROR.
![Inspector – ca chèn lệnh bị từ chối](images/lab7_2_inspector_call_blocked.png)

### 5.2 Kênh Streamable HTTP
Server: `python src/lab7_2/mcp_net_server.py --transport streamable-http --port 9002`. Inspector kết nối kiểu **Streamable HTTP** tới URL `http://127.0.0.1:9002/mcp`:
```powershell
npx -y @modelcontextprotocol/inspector --web --transport http --server-url http://127.0.0.1:9002/mcp
```
Ở kênh này, khung bên phải có thêm tab **Network** (kênh stdio là tab Console), dùng để xem từng yêu cầu HTTP.
![Inspector – kết nối kênh Streamable HTTP, gọi ping_host](images/lab7_2_inspector_http.png)

Log phía server trong lần chụp ảnh trên (toàn văn: [logs/lab7_2_inspector_http_server.log](logs/lab7_2_inspector_http_server.log)):
```text
2026-12-13 16:14:53,769 INFO mcp_net ALLOWED_NETS = 127.0.0.0/8, 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16
INFO:     Started server process [21040]
INFO:     Waiting for application startup.
2026-12-13 16:14:53,827 INFO mcp.server.streamable_http_manager StreamableHTTP session manager started
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:9002 (Press CTRL+C to quit)
2026-12-13 16:15:02,073 INFO mcp.server.streamable_http_manager Created new transport with session ID: 8a709517d2124d809bd1385e72f2f9fa
INFO:     127.0.0.1:9479 - "POST /mcp HTTP/1.1" 200 OK
INFO:     127.0.0.1:9479 - "POST /mcp HTTP/1.1" 202 Accepted
INFO:     127.0.0.1:9481 - "GET /mcp HTTP/1.1" 200 OK
INFO:     127.0.0.1:9479 - "POST /mcp HTTP/1.1" 200 OK
INFO:     127.0.0.1:9483 - "POST /mcp HTTP/1.1" 200 OK
INFO:     127.0.0.1:9484 - "POST /mcp HTTP/1.1" 200 OK
INFO:     127.0.0.1:9485 - "POST /mcp HTTP/1.1" 200 OK
INFO:     127.0.0.1:9499 - "POST /mcp HTTP/1.1" 200 OK
```

### 5.3 Nhận xét: Inspector dùng chế độ tương thích (LEGACY)
Inspector thương lượng phiên bản **MCP 2025-11-25**; khung Messages của nó gắn nhãn **LEGACY**. Log server ở trên cho thấy rõ cách làm việc của chế độ cũ:
| Dòng log server | Ý nghĩa |
|---|---|
| `Created new transport with session ID: 8a709517…` | Sau `initialize`, server tạo **phiên** và trả về tiêu đề `Mcp-Session-Id` |
| `POST /mcp 200 OK` (đầu tiên) | Yêu cầu `initialize` |
| `POST /mcp 202 Accepted` | Thông báo `notifications/initialized`: là notification nên không có phản hồi, server trả 202 |
| `GET /mcp 200 OK` | Client mở luồng SSE để nhận thông điệp server gửi chủ động |
| Các `POST /mcp 200 OK` tiếp theo | `tools/list`, `prompts/list`, `resources/templates/list`, `tools/call` |

Nhật ký do nhóm tự ghi ở mục 2–3 dùng đặc tả **2026-07-28**: không có `initialize`, không có `Mcp-Session-Id`, mỗi yêu cầu tự mang phiên bản trong `_meta` và tiêu đề `MCP-Protocol-Version`/`Mcp-Method`/`Mcp-Name`. **Cùng một server phục vụ được cả hai kiểu client.** Đây là ví dụ thực tế về khác biệt giữa thiết kế có trạng thái và phi trạng thái (Câu hỏi tự luận 4).

## 6. Kiểm tra trước khi nộp (PL.3.7)
- [x] Nhật ký JSON-RPC đầy đủ cho cả hai kênh truyền (`logs/lab7_2_stdio.log`, `logs/lab7_2_http.log`).
- [x] Mọi ca tấn công đều bị từ chối và được ghi log.
- [x] Ảnh MCP Inspector cho cả hai kênh (mục 5).
