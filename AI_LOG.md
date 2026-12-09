# Nhật ký sử dụng AI – Lab 7 (Nhóm 2)

Theo mẫu Bảng PL.2 (Phụ lục PL.1.4). Giáo trình lưu ý: phần nào không giải thích được thì không được tính điểm. Vì vậy nhóm khai báo đầy đủ phần AI hỗ trợ, và với mỗi phần đều ghi **cách nhóm đã kiểm chứng**.

## Thông tin chung
| Mục | Nội dung |
|---|---|
| Công cụ | Claude Code (trợ lý lập trình AI trong IDE, mô hình Claude Opus 5.5); Gemini (chỉ dùng cho Lab 7.3 Bước 5) |
| Thời gian | 09/12/2026 |
| AI hỗ trợ | Sinh mã ban đầu cho cả 3 Lab, viết test, soạn khung tài liệu |
| Nhóm tự làm | Định hướng và đối chiếu với giáo trình; chạy MCP Inspector; bắt gói Wireshark; hỏi Gemini và đánh giá câu trả lời; test chat 3 máy trong LAN; quản lý khóa và chứng chỉ |
| Bản ghi đầy đủ | Bảng dưới chỉ tóm tắt các mốc chính. Toàn bộ phiên làm việc được Claude Code lưu lại và có thể xuất trình khi giảng viên yêu cầu |

## Tóm tắt kết quả kiểm chứng
| Chỉ số | Giá trị |
|---|---|
| Lỗi hoặc thiếu sót của AI được phát hiện và sửa | 12 (dòng 1–4, 7–13 và các mục thiếu ở dòng 5) |
| Gợi ý bảo mật nguy hiểm của AI bị nhóm **bác bỏ có chứng minh** | 1 (Gemini đề nghị tắt kiểm tra chứng chỉ, dòng 13) |
| Test tự động | 46/46 đạt |
| Bằng chứng chạy thật | Log trong `docs/logs/`, 10 ảnh trong `docs/images/`, 2 tệp bắt gói `.pcapng` |
| Khóa bí mật bị lộ trên GitHub | 0 (đã quét toàn bộ lịch sử commit, xem `docs/lab7_3_security.md` mục 6–7) |

## Bảng nhật ký
| # | Prompt chính (nguyên văn) | Phần được hỗ trợ | Phần đã sửa (AI sai/chưa đủ → cách sửa) | Cách kiểm chứng |
|---|---|---|---|---|
| 1 | Gửi tệp `implementation_plan.md` rồi yêu cầu: *"có triển khai theo kế hoạch và bạn có tự push được không"* | Toàn bộ `src/`, `tests/`, `.gitignore`, `.env.example` (phiên bản đầu) | AI viết theo API cũ `from mcp.server.fastmcp import FastMCP` (như ví dụ mục 7.3.5), nhưng gói `mcp` 2.3 đã đổi tên lớp thành `MCPServer`. Sửa theo thông báo lỗi `ModuleNotFoundError` của SDK và tài liệu hướng dẫn chuyển đổi. | `pytest` báo lỗi lúc import, sửa xong thì chạy được |
| 2 | (cùng phiên) | `mcp_net_server.py` – trả lỗi cho client | Phiên bản đầu ném `ValueError`; SDK chỉ trả câu chung "Error executing tool" và in cả traceback. Sửa bằng cách bọc lỗi thành `ToolError(lý do)` để client nhận được lý do từ chối. | Log JSON-RPC thật: `isError: true` kèm lý do (docs/logs/lab7_2_*.log) |
| 3 | (cùng phiên) | Script ghi log JSON-RPC qua stdio | AI cho stderr của tiến trình server vào `PIPE` nhưng không đọc, nên pipe đầy và chương trình **treo** ở yêu cầu thứ 7. Sửa: chuyển stderr ra tệp. | Chạy lại thì đủ 9 cặp yêu cầu/phản hồi |
| 4 | (cùng phiên) | `chat_tls_client.py` bản dùng thread | **Lỗi do AI gây ra:** thread đọc gọi `recv` song song với luồng chính gọi `sendall` trên cùng một `SSLSocket` ngay sau bắt tay TLS 1.3 (lúc server gửi NewSessionTicket), nên tin nhắn đầu tiên bị mất. Bản cuối viết lại client bằng `asyncio` (một luồng duy nhất), tránh hoàn toàn việc đọc/ghi đồng thời trên một đối tượng SSL. | Gắn log vào `sendall` cho thấy client có gửi nhưng server không nhận; sau khi sửa, log server có dòng `MSG …` |
| 5 | *"…kiểm lại xem nó đã đủ yêu cầu, lưu ý, cách trình bày hay chưa"* (nhóm gửi kèm tệp giáo trình) | Đối chiếu với Lab 7.1–7.3, PL.1.2–PL.1.4, PL.3.7 | Nhóm yêu cầu đối chiếu với giáo trình; kết quả đối chiếu cho thấy bản đầu còn thiếu: `AI_LOG.md`; stream chưa in dần; log chỉ có kênh stdio; chưa có chế độ không TLS để so sánh trên Wireshark; chưa quét lịch sử commit; chat chưa theo giao thức Lab 5.1; chưa có timeout đọc. | Liệt kê từng mục, mỗi mục kèm dòng tương ứng trong giáo trình |
| 6 | *"…tôi cần bạn làm theo chỉ dẫn của file"* (nhóm bỏ kế hoạch riêng, yêu cầu bám sát giáo trình) | Viết lại `llm_client.py`, `mcp_net_server.py`, `jsonrpc_logger.py`, `chat_tls_server.py`, `chat_tls_client.py`, `gen_certs.ps1`, `scan_secrets.py`, toàn bộ test và docs | Xem các dòng 7–10 | 46 test đạt (chạy nhiều lần liên tiếp), cùng log chạy thật trong `docs/logs/` |
| 7 | (cùng phiên) | `chat_tls_server.py` – đóng phiên | AI viết `_close()` xóa sạch hàng đợi gửi, nên dòng cuối (`BYE`, `ERR hết thời gian chờ`) không bao giờ tới client. Sửa: chỉ bỏ các thông điệp còn chờ khi hàng đợi đầy (client chậm). | `test_nick_msg_pm_list_quit`, `test_het_thoi_gian_cho` lỗi trước khi sửa, đạt sau khi sửa |
| 8 | (cùng phiên) | `test_lab7_1.py` | AI giả định server giả lập đếm cả yêu cầu bị 401; thực tế bộ đếm tăng sau bước xác thực. Sửa test để kiểm tra thông báo lỗi là `HTTP 401` (trả ngay, không phải "Thất bại sau N lần gửi"). | Test đạt; đọc lại mã `mock_llm_server.py` để xác nhận |
| 9 | (cùng phiên) | Kênh MCP | Giáo trình mô tả đặc tả **2026-07-28** (không có `initialize`, có tiêu đề `Mcp-Method`/`Mcp-Name`). Bản đầu ghi log theo 2025-06-18 có `initialize`. Sửa: gửi yêu cầu phi trạng thái với `_meta` và các tiêu đề HTTP mới. | Đọc mã SDK (`mcp/shared/inbound.py`) để lấy đúng tên tiêu đề; log HTTP thật cho thấy server trả 200 với đúng các tiêu đề |
| 10 | (cùng phiên) | `scan_secrets.py` | Lần quét đầu phát hiện chuỗi giữ chỗ `sk-mock-…` gán cho `LLM_API_KEY` trong commit đầu tiên (`.env.example`). Đây là **giá trị giữ chỗ do AI tự đặt**, không phải khóa thật, nhưng là thói quen xấu. Đã đổi `.env.example` để trống trường khóa. Không viết lại lịch sử vì không có khóa thật bị lộ. | Tự kiểm tra script trong một kho tạm có cài khóa riêng giả: phát hiện đúng cả tệp `.key` lẫn nội dung |
| 11 | (cùng phiên) | Báo cáo `lab7_2_jsonrpc_log.md` | Khi trích log, AI ghi sai `content-length` (304 thay vì 316). Sửa sau khi đối chiếu với `docs/logs/lab7_2_http.log`. | `grep content-length docs/logs/lab7_2_http.log` |
| 12 | (cùng phiên) | `gen_certs.ps1` | Tệp UTF-8 không có BOM khiến Windows PowerShell 5.1 hiển thị sai tiếng Việt. Sửa: lưu tệp dạng UTF-8 có BOM. | Chạy lại thì thông báo tiếng Việt hiển thị đúng |
| 13 | (prompt ở docs/lab7_3_security.md mục 4.2, nhóm tự gửi cho Gemini trong cuộc trò chuyện mới) | Lab 7.3 Bước 5 | AI đưa 2 cách: Cách 1 dùng `cafile="server.crt"` (sai với mô hình CA nội bộ, phải là `ca.crt`; còn nói nhầm Python kiểm tra CN); Cách 2 tắt kiểm tra (`check_hostname=False`, `CERT_NONE`): **bị nhóm loại bỏ**. | Chạy thử Cách 1 đúng nguyên văn: lỗi; đổi `ca.crt`: được. Test `test_goi_y_ai_tat_kiem_tra_bi_server_gia_lua`: Cách 2 gửi mật khẩu cho server giả |

## Phần nhóm tự thực hiện
| Việc | Kết quả | Bằng chứng |
|---|---|---|
| Kiểm tra server MCP bằng MCP Inspector (stdio và HTTP), thử gọi công cụ với IP hợp lệ và IP bị chặn | Công cụ chạy đúng; IP ngoài danh sách bị từ chối | `docs/lab7_2_jsonrpc_log.md` mục 5, 6 ảnh |
| Bắt gói Wireshark trước và sau khi bật TLS | Trước: đọc được nội dung chat. Sau: chỉ thấy dữ liệu mã hóa | `docs/lab7_3_security.md` mục 3, 4 ảnh, 2 tệp `.pcapng` |
| Hỏi Gemini về lỗi chứng chỉ, đánh giá và bác bỏ gợi ý không an toàn | Không áp dụng cách tắt kiểm tra chứng chỉ | `docs/lab7_3_security.md` mục 4 |
| Tạo và giữ khóa riêng của CA và server | `ca.key`, `server.key` chỉ nằm trên máy server, không commit, không gửi cho client | `.gitignore`, kết quả quét bí mật |
| Thử chat với 3 client trên 3 máy khác nhau trong LAN | *(đang thực hiện, bổ sung ảnh sau)* | `docs/lab7_3_security.md` |

Việc còn mở: nếu giảng viên cấp khóa API thật, chạy lại Lab 7.1 với dịch vụ thật và bổ sung số đo (hiện dùng server giả lập, giáo trình cho phép).

## Câu hỏi nhóm đã chuẩn bị để trả lời khi vấn đáp
1. Vì sao stream cho TTFT thấp hơn nhiều so với không stream, dù tổng thời gian gần như nhau?
2. Vì sao không thử lại khi gặp lỗi 400/401/403, nhưng có thử lại khi gặp 429/503? Jitter dùng để làm gì?
3. Server MCP chặn tấn công chèn lệnh (`google.com & ...`) bằng những lớp nào?
4. Vì sao client phải tin `ca.crt` chứ không phải `server.crt`? SAN dùng để làm gì?
5. Trên Wireshark, sau khi bật TLS người ngoài vẫn thấy được gì (IP, cổng, SNI, kích thước gói) và không thấy được gì?
6. Vì sao tắt `check_hostname` hoặc dùng `CERT_NONE` lại để lộ mật khẩu cho server giả?

## Bài học rút ra
1. Mã AI sinh theo API cũ của thư viện (FastMCP → MCPServer). Luôn đối chiếu với phiên bản đã cài và thông báo lỗi.
2. Lỗi đồng thời (stderr pipe đầy, đọc/ghi TLS song song) không lộ ra khi đọc mã, chỉ phát hiện được khi **chạy thật** với dữ liệu thật.
3. Số liệu trong báo cáo phải lấy từ log, không viết theo trí nhớ (xem dòng 11).
4. AI có thể đưa ra gợi ý **chạy được nhưng không an toàn** (dòng 13). Với phần bảo mật, phải kiểm chứng bằng thử nghiệm tấn công chứ không chỉ xem chương trình có chạy hay không.
