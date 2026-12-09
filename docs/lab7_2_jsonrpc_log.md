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

## 5. Kiểm thử bằng MCP Inspector (Bước 3) – *nhóm tự chụp*
```powershell
npx @modelcontextprotocol/inspector .venv\Scripts\python.exe src/lab7_2/mcp_net_server.py
```
Đặt ảnh vào `docs/images/`, sau đó bỏ dấu chú thích ở các dòng dưới:
<!-- ![Inspector – Tools/List](images/lab7_2_inspector_list.png) -->
<!-- ![Inspector – gọi ping_host hợp lệ](images/lab7_2_inspector_call_ok.png) -->
<!-- ![Inspector – ca tấn công bị từ chối](images/lab7_2_inspector_call_blocked.png) -->
<!-- ![Inspector – kênh Streamable HTTP](images/lab7_2_inspector_http.png) -->

## 6. Kiểm tra trước khi nộp (PL.3.7)
- [x] Nhật ký JSON-RPC đầy đủ cho cả hai kênh truyền (`logs/lab7_2_stdio.log`, `logs/lab7_2_http.log`).
- [x] Mọi ca tấn công đều bị từ chối và được ghi log.
- [ ] Ảnh MCP Inspector (nhóm chụp và đặt vào `docs/images/`).
