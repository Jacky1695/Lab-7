# Lab 7.1 – Gọi API LLM có truyền luồng và thử lại: bảng số đo

## 1. Môi trường đo
| Mục | Giá trị |
|---|---|
| Dịch vụ LLM | Server giả lập `src/lab7_1/mock_llm_server.py` (định dạng *chat completions*, cổng 9001) |
| Khóa API | Đọc từ biến môi trường `LLM_API_KEY` (tệp `.env` không commit) |
| Thân yêu cầu | `model`, `max_tokens=300`, `temperature=0.2`, `messages` = system + user (theo mẫu mục 7.2.1) |
| Bảng giá | $0.15 / 1 triệu token vào, $0.60 / 1 triệu token ra (`PRICE_INPUT_PER_1M`, `PRICE_OUTPUT_PER_1M`) |
| Thử lại | Tối đa 4 lần thử lại (5 lần gửi). Ưu tiên `Retry-After`; nếu không có thì chờ `0.5 × 2^k + ngẫu nhiên(0; 0.25)` giây. Không thử lại 400/401/403. |
| Ngày đo | 09/12/2026, máy cục bộ Windows 11 |

**Cách đo:** TTFT là thời gian từ lúc gửi yêu cầu đầu tiên (tính cả thời gian thử lại) đến khi nhận được phần văn bản đầu tiên. Tổng thời gian tính đến khi nhận `data: [DONE]` (stream) hoặc nhận xong thân JSON (non-stream).

## 2. Bước 1 và 2 – kết quả chạy (server không gây lỗi)
Toàn văn: [logs/lab7_1_buoc1_2.log](logs/lab7_1_buoc1_2.log)
```text
$ python src/lab7_1/llm_client.py --mode nonstream --prompt "Cổng 443 dùng cho dịch vụ gì?"
INFO usage model=mock-model stream=False attempts=1 prompt_tokens=18 completion_tokens=31 cost_usd=0.00002130 ttft=- total=1.139s
Bắt tay ba bước của TCP: (1) client gửi SYN, (2) server trả SYN-ACK, (3) client gửi ACK; ...
[token vào=18, token ra=31, chi phí≈$0.00002130, TTFT=-, tổng=1.139s, số lần gửi=1, lỗi=-]

$ python src/lab7_1/llm_client.py --mode stream
Bắt tay ba bước của TCP: (1) client gửi SYN, (2) server trả SYN-ACK, (3) client gửi ACK; ...   ← in dần từng phần
INFO usage model=mock-model stream=True attempts=1 prompt_tokens=20 completion_tokens=31 cost_usd=0.00002160 ttft=0.209s total=1.158s
[token vào=20, token ra=31, chi phí≈$0.00002160, TTFT=0.209s, tổng=1.158s, số lần gửi=1, lỗi=-]
```

## 3. Bước 3 và 4 – bảng số đo, server trả lỗi 429/503 ngẫu nhiên 30% (`--fail-rate 0.3`, `Retry-After: 1`)
Toàn văn: [logs/lab7_1_bench.log](logs/lab7_1_bench.log)

| Chế độ | Lần | Số lần gửi | Lỗi đã thử lại | TTFT (s) | Tổng (s) | Token vào | Token ra | Chi phí (USD) |
|---|---|---|---|---|---|---|---|---|
| nonstream | 1 | 5 | [503, 429, 429, 503] | - | 5.168 | 20 | 31 | 0.00002160 |
| nonstream | 2 | 2 | [429] | - | 2.139 | 20 | 31 | 0.00002160 |
| nonstream | 3 | 1 | - | - | 1.134 | 20 | 31 | 0.00002160 |
| nonstream | 4 | 1 | - | - | 1.134 | 20 | 31 | 0.00002160 |
| nonstream | 5 | 1 | - | - | 1.143 | 20 | 31 | 0.00002160 |
| stream | 1 | 2 | [503] | 1.220 | 2.172 | 20 | 31 | 0.00002160 |
| stream | 2 | 2 | [503] | 1.217 | 2.169 | 20 | 31 | 0.00002160 |
| stream | 3 | 1 | - | 0.203 | 1.155 | 20 | 31 | 0.00002160 |
| stream | 4 | 1 | - | 0.203 | 1.158 | 20 | 31 | 0.00002160 |
| stream | 5 | 1 | - | 0.203 | 1.154 | 20 | 31 | 0.00002160 |

Chi phí một yêu cầu = 20 × 0.15/10⁶ + 31 × 0.60/10⁶ = **$0.0000216**. Tổng 10 yêu cầu ≈ $0.000216.
Lưu ý: chỉ yêu cầu thành công mới tính token. Các lần bị 429/503 không sinh văn bản nên không có `usage`.

## 4. Nhận xét
1. **Truyền luồng giảm độ trễ cảm nhận:** khi không có lỗi, TTFT ≈ 0.20 s, trong khi non-stream phải chờ ≈ 1.13 s mới hiện chữ. Tổng thời gian của hai chế độ gần bằng nhau (≈ 1.15 s), vì tốc độ sinh token không đổi.
2. **Thử lại đúng `Retry-After`:** mỗi lần lỗi cộng thêm ≈ 1 s (đúng giá trị server gửi). Ví dụ non-stream lần 1: 4 lỗi + 1 lần thành công = 5.17 s. Với stream, thời gian thử lại cũng làm TTFT tăng lên ≈ 1.22 s.
3. **Không thử lại lỗi vĩnh viễn:** sai khóa (401) trả lỗi ngay mà không gửi lại (`test_khong_thu_lai_401`).
4. **Giới hạn số lần thử:** khi server lỗi liên tục, client dừng sau 5 lần gửi và báo lỗi rõ ràng chứ không lặp vô hạn (`test_buoc3_het_so_lan_thu`).
5. Server giả lập ước lượng token bằng cách tách theo khoảng trắng. Khi dùng dịch vụ thật, số token lấy từ trường `usage` mà nhà cung cấp trả về (client đã đọc trường này ở cả hai chế độ).

## 5. Kiểm tra trước khi nộp (PL.3.7)
- [x] Bảng số đo có thời gian đến token đầu tiên và tổng thời gian.
- [x] Kho mã không chứa khóa, kể cả lịch sử commit: xem kết quả `scan_secrets.py` trong [lab7_3_security.md](lab7_3_security.md#6-bước-6--quét-bí-mật-trong-kho-mã-và-lịch-sử-commit).
