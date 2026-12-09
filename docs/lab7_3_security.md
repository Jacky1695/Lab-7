# Lab 7.3 – Chat TLS: kết quả, phân tích gợi ý AI và bắt gói Wireshark

## 1. Tạo CA nội bộ và chứng chỉ server
```powershell
powershell -ExecutionPolicy Bypass -File src/lab7_3/gen_certs.ps1
```
Kết quả thật:
```text
subject=CN=localhost
issuer=CN=Lab7 Nhom2 Internal CA
X509v3 Subject Alternative Name:
    DNS:localhost, IP Address:127.0.0.1
```
Các file `certs/ca.key` và `certs/server.key` là **khóa bí mật**. Thư mục `certs/` đã nằm trong `.gitignore`, nên không bị đưa lên GitHub.

## 2. Kết quả chạy thật
**Đúng hostname** (`--host localhost`):
```text
Đã kết nối TLSv1.3 cipher=TLS_AES_256_GCM_SHA384; gõ tin nhắn, Ctrl+C để thoát
[server] Chào 127.0.0.1:34887 (TLSv1.3)
[echo] xin chao TLS
```
Log server: `('127.0.0.1', 34887) kết nối: TLSv1.3, cipher=TLS_AES_256_GCM_SHA384`

**Sai hostname** (`--server-name evil.example.com`):
```text
Xác thực chứng chỉ THẤT BẠI: Hostname mismatch, certificate is not valid for 'evil.example.com'.
```

Kết quả test tự động (`tests/test_lab7_3.py`):

| Kịch bản | Kết quả |
|---|---|
| `localhost`, CA nội bộ | Bắt tay thành công, **TLSv1.3** |
| `127.0.0.1` (khớp SAN IP) | Thành công |
| Client giới hạn tối đa TLS 1.2 | Thành công, **TLSv1.2** (tối thiểu được phép) |
| Hostname sai `evil.example.com` | `SSLCertVerificationError: Hostname mismatch` |
| Client tin một CA khác | `SSLCertVerificationError: unable to get local issuer certificate` |
| Client chỉ dùng TLS 1.1 | Bị từ chối (server `minimum_version = TLSv1_2`) |

## 3. Phân tích gợi ý của AI khi gặp lỗi chứng chỉ
Khi gặp `CERTIFICATE_VERIFY_FAILED`, trợ lý AI (và nhiều bài trên mạng) hay gợi ý:
```python
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE          # hoặc ssl._create_unverified_context()
# requests.get(url, verify=False) / httpx.Client(verify=False)
```
**Không chấp nhận gợi ý này**, vì các lý do sau:
- Nó làm mất **xác thực** server, một trong ba mục tiêu của TLS. Kết nối vẫn được mã hóa nhưng không biết mã hóa với ai, nên kẻ tấn công MITM (ARP spoofing, DNS giả, Wi-Fi giả) chỉ cần đưa ra một chứng chỉ tự ký bất kỳ là đọc và sửa được toàn bộ tin nhắn.
- Lỗi được che đi thay vì sửa tận gốc. Đoạn code này thường bị quên lại và đi vào production.

**Cách sửa đúng** tùy theo nguyên nhân:
| Nguyên nhân | Cách sửa |
|---|---|
| Client không tin CA tự tạo | `ctx.load_verify_locations("certs/ca.crt")`. Chỉ thêm đúng CA này. |
| `Hostname mismatch` | Kết nối bằng tên có trong SAN (`localhost`/`127.0.0.1`), hoặc tạo lại cert có SAN đúng. Không dùng CN. |
| Cert hết hạn / sai giờ hệ thống | Đồng bộ giờ, cấp lại cert. |
| Thiếu cert trung gian | Server gửi đủ chuỗi (fullchain). |

**Kết luận:** gợi ý của AI về bảo mật cần được kiểm chứng lại. Chỉ dùng phần giúp tìm ra nguyên nhân, và bỏ phần tắt kiểm tra.

## 4. Một lỗi thực tế gặp khi làm bài: race với TLS 1.3
Phiên bản đầu của client tạo thread đọc ngay sau khi bắt tay. Khi dữ liệu được pipe vào stdin, tin nhắn đầu tiên bị **mất**: server không bao giờ nhận được. Nguyên nhân: với TLS 1.3, server gửi `NewSessionTicket` sau bắt tay, đúng lúc luồng đọc đang ở trong `SSL_read` còn luồng chính gọi `SSL_write` trên cùng đối tượng SSL. OpenSSL không hỗ trợ đọc/ghi đồng thời theo kiểu này. Cách sửa: đọc lời chào từ server một cách đồng bộ trước khi tạo thread (xem `chat_tls_client.py`).

## 5. Bắt gói bằng Wireshark
Traffic chạy trên loopback, nên trên Windows cần **Npcap** với tùy chọn "Support loopback traffic".
1. Mở Wireshark, chọn interface **Adapter for loopback traffic capture**.
2. Display filter: `tcp.port == 8443`, sau đó dùng `tls`.
3. Chạy server và client, gửi vài tin nhắn.
4. Quan sát:
   - `Client Hello`: SNI = `localhost`, danh sách `supported_versions` có TLS 1.3.
   - `Server Hello`: chọn TLS 1.3. Từ đây chứng chỉ đã bị **mã hóa** (TLS 1.3 không gửi certificate dạng rõ như TLS 1.2).
   - Tin chat xuất hiện dưới dạng `Application Data`. Payload là dữ liệu mã hóa, không đọc được nội dung `xin chao TLS`.
5. Để so sánh với TLS 1.2: tạm đặt `ctx.maximum_version = ssl.TLSVersion.TLSv1_2` ở client. Khi đó thấy được bản tin `Certificate` dạng rõ, chứa `CN=localhost` và issuer `Lab7 Nhom2 Internal CA`.
6. (Tùy chọn) Giải mã để học: đặt biến môi trường `SSLKEYLOGFILE=keys.log` trước khi chạy client, rồi trong Wireshark vào *Preferences → Protocols → TLS → (Pre)-Master-Secret log filename*. Không commit file `keys.log`.
