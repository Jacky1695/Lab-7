# Lab 7.1 – Số đo LLM API Streaming & Retry

## Cách đo
- Server: `python src/lab7_1/mock_llm_server.py --port 8001 --fail-rate 0.3` (30% request trả ngẫu nhiên `429`/`503` kèm `Retry-After: 1`).
- Client: `python src/lab7_1/llm_client.py --mode both --runs 5`
- Prompt: `"Giải thích ngắn gọn SSE là gì?"`. Giá trong `.env`: input $0.15/1M token, output $0.60/1M token.
- Retry: tối đa 5 lần; backoff = `max(Retry-After, uniform(0, min(8, 0.5·2^attempt)))` (exponential backoff + full jitter).
- **TTFT** = thời gian từ lúc gửi request đầu tiên (tính cả các lần retry) đến khi nhận được token nội dung đầu tiên. Chỉ có ở chế độ stream.

## Kết quả (chạy ngày 09/12/2026 trên máy cục bộ)

| Chế độ | Lần | Attempts | Lỗi retry | TTFT (s) | Tổng (s) | Token in | Token out | Chi phí (USD) |
|---|---|---|---|---|---|---|---|---|
| nonstream | 1 | 2 | [503] | - | 1.975 | 7 | 25 | 0.00001605 |
| nonstream | 2 | 3 | [429, 429] | - | 2.976 | 7 | 25 | 0.00001605 |
| nonstream | 3 | 1 | - | - | 0.955 | 7 | 25 | 0.00001605 |
| nonstream | 4 | 1 | - | - | 0.964 | 7 | 25 | 0.00001605 |
| nonstream | 5 | 2 | [503] | - | 1.969 | 7 | 25 | 0.00001605 |
| stream | 1 | 1 | - | 0.213 | 0.984 | 7 | 25 | 0.00001605 |
| stream | 2 | 1 | - | 0.203 | 0.973 | 7 | 25 | 0.00001605 |
| stream | 3 | 6 | [429, 429, 503, 429, 429, 503] | - | - | - | - | **FAIL** |
| stream | 4 | 1 | - | 0.204 | 0.970 | 7 | 25 | 0.00001605 |
| stream | 5 | 1 | - | 0.203 | 0.970 | 7 | 25 | 0.00001605 |

Chi phí mỗi lượt thành công: 7 × 0.15/1e6 + 25 × 0.60/1e6 = **$0.00001605**.

## Nhận xét
- **Streaming cải thiện cảm nhận độ trễ:** TTFT khoảng 0.20 s, trong khi non-stream phải chờ trọn ~0.96 s mới thấy chữ đầu tiên. Tổng thời gian của hai chế độ gần như bằng nhau, vì server sinh token với cùng tốc độ.
- **Retry hoạt động:** mỗi lần lỗi cộng thêm khoảng 1 s, đúng bằng `Retry-After` (non-stream lần 1 và 5: +1 s; lần 2: +2 s).
- **Hết lượt retry:** ở lượt stream 3, mock server trả lỗi 6 lần liên tiếp (xác suất 0.3⁶ ≈ 0.07%). Client dừng sau 5 lần retry và báo `LLMError` chứ không lặp vô hạn. Từ lần 4 trở đi, backoff (3.36 s, 1.54 s) lớn hơn `Retry-After` nên jitter mới có tác dụng.
- Lỗi 401 (sai API key) **không** được retry, vì retry không thể sửa được lỗi này (xem `test_wrong_key_not_retried`).
- Token được mock ước lượng bằng cách tách khoảng trắng. Với API thật, lấy số token từ trường `usage` mà nhà cung cấp trả về.
