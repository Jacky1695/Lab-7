# Lab 7.2 – Nhật ký JSON-RPC của MCP Server công cụ mạng

Log ghi thật qua transport **stdio** (mỗi dòng là một JSON-RPC message) với server `src/lab7_2/mcp_net_server.py` (thư viện `mcp` 2.3, lớp `MCPServer`). `>>>` là client gửi, `<<<` là server trả. Một số chuỗi dài đã được rút gọn bằng `…`.

## 1. Khởi tạo phiên
```json
>>> {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"lab7-log","version":"1"}}}
<<< {"jsonrpc":"2.0","id":1,"result":{"capabilities":{"prompts":{"listChanged":false},"resources":{"listChanged":false,"subscribe":false},"tools":{"listChanged":false}},"protocolVersion":"2025-06-18","serverInfo":{"name":"lab7-net-tools","version":""}}}
>>> {"jsonrpc":"2.0","method":"notifications/initialized"}
```

## 2. `tools/list`
```json
>>> {"jsonrpc":"2.0","id":2,"method":"tools/list"}
<<< {"jsonrpc":"2.0","id":2,"result":{"tools":[
  {"name":"ping_host","description":"Ping một host trong mạng nội bộ (IP private/loopback).",
   "inputSchema":{"properties":{"target":{"type":"string"},"count":{"default":2,"type":"integer"}},"required":["target"],"type":"object"}, …},
  {"name":"dns_lookup","description":"Phân giải tên miền thành danh sách địa chỉ IP.",
   "inputSchema":{"properties":{"hostname":{"type":"string"}},"required":["hostname"],"type":"object"}, …},
  {"name":"check_port","description":"Kiểm tra cổng TCP có mở trên host nội bộ hay không.",
   "inputSchema":{"properties":{"target":{"type":"string"},"port":{"type":"integer"}},"required":["target","port"],"type":"object"}, …}]}}
```

## 3. `tools/call` hợp lệ
```json
>>> {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"ping_host","arguments":{"target":"127.0.0.1","count":1}}}
<<< {"jsonrpc":"2.0","id":3,"result":{"content":[{"type":"text","text":"127.0.0.1: reachable\nPinging 127.0.0.1 with 32 bytes of data:\nReply from 127.0.0.1: bytes=32 time<1ms TTL=64\n…Packets: Sent = 1, Received = 1, Lost = 0 (0% loss)…"}],"isError":false, …}}

>>> {"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"dns_lookup","arguments":{"hostname":"localhost"}}}
<<< {"jsonrpc":"2.0","id":4,"result":{"content":[…],"isError":false,"structuredContent":{"hostname":"localhost","addresses":["127.0.0.1","::1"]}}}

>>> {"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"check_port","arguments":{"target":"127.0.0.1","port":1}}}
<<< {"jsonrpc":"2.0","id":5,"result":{"content":[…],"isError":false,"structuredContent":{"host":"127.0.0.1","port":1,"open":false}}}
```

## 4. Ca tấn công bị chặn
```json
>>> {"jsonrpc":"2.0","id":6,"method":"tools/call","params":{"name":"ping_host","arguments":{"target":"127.0.0.1; whoami"}}}
<<< {"jsonrpc":"2.0","id":6,"result":{"content":[{"type":"text","text":"Error executing tool ping_host: Hostname không hợp lệ hoặc chứa ký tự cấm: '127.0.0.1; whoami'"}],"isError":true}}

>>> {"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"ping_host","arguments":{"target":"127.0.0.1 && dir"}}}
<<< {"jsonrpc":"2.0","id":7,"result":{"content":[{"type":"text","text":"Error executing tool ping_host: Hostname không hợp lệ hoặc chứa ký tự cấm: '127.0.0.1 && dir'"}],"isError":true}}

>>> {"jsonrpc":"2.0","id":8,"method":"tools/call","params":{"name":"check_port","arguments":{"target":"8.8.8.8","port":53}}}
<<< {"jsonrpc":"2.0","id":8,"result":{"content":[{"type":"text","text":"Error executing tool check_port: IP 8.8.8.8 không thuộc dải nội bộ được phép"}],"isError":true}}
```

Log phía server (stderr):
```text
BLOCKED hostname không hợp lệ: '127.0.0.1; whoami'
BLOCKED hostname không hợp lệ: '127.0.0.1 && dir'
BLOCKED IP ngoài whitelist: 8.8.8.8
```

## 5. Vì sao an toàn
| Lớp phòng thủ | Cách làm |
|---|---|
| Whitelist đích | `ipaddress.ip_address(...)`: chỉ chấp nhận `is_private` hoặc `is_loopback`, loại `0.0.0.0` và multicast. Hostname được phân giải trước, và **mọi** IP trả về đều phải là IP nội bộ (chặn trường hợp tên miền trỏ ra ngoài). |
| Kiểm tra cú pháp | Hostname phải khớp regex RFC 1123, nên các ký tự `; & \| \` $ ( )`, khoảng trắng, xuống dòng và tham số bắt đầu bằng `-` đều bị từ chối. |
| Không qua shell | `subprocess.run(["ping", "-n", "2", ip], shell=False)`: IP được truyền như một tham số riêng, không bao giờ được shell diễn giải. |
| Giới hạn tài nguyên | `count` trong khoảng 1..5, `timeout=15s`, `port` trong khoảng 1..65535. |
| Không lộ nội bộ | Chỉ trả cho client thông báo lỗi do mình chủ động đặt (`ToolError`). Lỗi bất ngờ chỉ trả về câu chung "Error executing tool". |

## 6. Cách chạy với MCP Inspector / Streamable HTTP
```powershell
npx @modelcontextprotocol/inspector .venv\Scripts\python.exe src/lab7_2/mcp_net_server.py   # stdio
python src/lab7_2/mcp_net_server.py --transport streamable-http --port 8002                # http://127.0.0.1:8002/mcp
```
