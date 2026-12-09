# Lab 7.3 – Bổ sung TLS cho ứng dụng chat và kiểm tra an toàn

Ứng dụng: chat server/client theo giao thức Lab 5.1 (Bảng 5.2: `NICK`, `MSG`, `PM`, `LIST`, `QUIT`; thêm `JOIN <phòng>`). Server dùng `asyncio`; mỗi phiên có hàng đợi gửi `asyncio.Queue(maxsize=100)`, client quá chậm bị ngắt và mọi người nhận `LEFT`. TLS được bọc bằng `ssl.SSLContext` qua `asyncio.start_server(ssl=...)` và `asyncio.open_connection(ssl=..., server_hostname=...)`. Phần xử lý giao thức không phải thay đổi gì.

Log chạy thật: [logs/](logs/) (`lab7_3_gen_certs.log`, `lab7_3_server_tls.log`, `lab7_3_client_tls.log`, `lab7_3_server_plain.log`, `lab7_3_client_plain.log`).

## 1. Bước 1 – CA nội bộ, CSR và chứng chỉ server có subjectAltName
```powershell
powershell -ExecutionPolicy Bypass -File src/lab7_3/gen_certs.ps1                  # chỉ localhost / 127.0.0.1
powershell -ExecutionPolicy Bypass -File src/lab7_3/gen_certs.ps1 -SanIp 192.168.1.10 # thêm IP LAN máy server
```
Script gọi OpenSSL 3.2 theo đúng 3 bước: (1) tạo khóa và chứng chỉ CA tự ký, có `basicConstraints=CA:TRUE`; (2) tạo khóa và **CSR** cho server; (3) dùng CA ký CSR thành chứng chỉ server có `subjectAltName` và `extendedKeyUsage=serverAuth`. Cuối cùng chạy `openssl verify` để kiểm tra.
```text
1) Tạo khóa và chứng chỉ CA nội bộ
2) Tạo khóa và yêu cầu ký chứng chỉ (CSR) cho server
3) CA ký chứng chỉ server (subjectAltName=DNS:localhost,IP:127.0.0.1)
subject=CN=localhost
issuer=CN=Lab7 Nhom2 Internal CA
X509v3 Subject Alternative Name:
    DNS:localhost, IP Address:127.0.0.1
certs/server.crt: OK
```
**Cài chứng chỉ CA lên máy client:**
- Cách 1, dùng trong bài: client chỉ tin đúng tệp CA nội bộ: `--ca certs/ca.crt` (`ssl.create_default_context(cafile=...)`).
- Cách 2: cài CA vào kho tin cậy của Windows (người dùng hiện tại, không cần quyền quản trị): `certutil -user -addstore Root certs\ca.crt`. Sau đó chạy client với `--ca ""` để dùng kho của hệ điều hành. Gỡ ra bằng `certutil -user -delstore Root "Lab7 Nhom2 Internal CA"`.
- Chỉ chép **`ca.crt`** sang máy client. `ca.key` và `server.key` không bao giờ rời máy tạo ra chúng và nằm trong `.gitignore`.

## 2. Bước 2–3 – Kết nối TLS, kiểm tra tên máy chủ
Cấu hình:
| | Server | Client |
|---|---|---|
| Phiên bản | `minimum_version = TLSv1_2`, `maximum_version = TLSv1_3` | `minimum_version = TLSv1_2` |
| Chứng chỉ | `load_cert_chain(server.crt, server.key)` | Chỉ tin CA nội bộ; `verify_mode = CERT_REQUIRED`, `check_hostname = True` (mặc định của `create_default_context`, **không bị tắt**) |

**Đúng tên** (`--host localhost`) – trích `logs/lab7_3_client_tls.log`:
```text
Đã kết nối localhost:9443 – TLSv1.3 TLS_AES_256_GCM_SHA384
WELCOME TLSv1.3
OK
USERS an
FROM an: Xin chào, đây là tin nhắn qua TLS!
PM an: tự gửi riêng cho mình
OK
OK JOIN mang
FROM an: tin trong phòng mang
BYE
```
Server ghi log có thời điểm, địa chỉ client và sự kiện:
```text
2026-12-09 14:00:43,755 INFO Kết nối mới 127.0.0.1:43430 (TLSv1.3 TLS_AES_256_GCM_SHA384)
2026-12-09 14:00:43,756 INFO 127.0.0.1:43430 đăng ký tên an
2026-12-09 14:00:43,757 INFO MSG an@lobby: 'Xin chào, đây là tin nhắn qua TLS!'
```
**Sai tên** (kết nối 127.0.0.1 nhưng kiểm tra theo tên `sai.example.com`):
```text
$ python src/lab7_3/chat_tls_client.py --host 127.0.0.1 --server-name sai.example.com --ca certs/ca.crt
Xác thực chứng chỉ THẤT BẠI: Hostname mismatch, certificate is not valid for 'sai.example.com'.
```

Kết quả kiểm thử tự động (`tests/test_lab7_3.py`, tất cả đều đạt):
| Kịch bản | Kết quả mong đợi |
|---|---|
| Đúng tên `localhost`, CA nội bộ | Bắt tay thành công, **TLSv1.3** |
| Client giới hạn tối đa TLS 1.2 | Thành công, **TLSv1.2** (mức tối thiểu được phép) |
| Sai tên `sai.example.com` | `SSLCertVerificationError: Hostname mismatch` |
| Client tin một CA khác | `SSLCertVerificationError: unable to get local issuer certificate` |
| Cấu hình client | `CERT_REQUIRED`, `check_hostname=True`, tối thiểu TLS 1.2 |
| NICK / MSG / PM / LIST / QUIT qua TLS, tiếng Việt có dấu | Đúng giao thức Bảng 5.2 |
| JOIN phòng | Chỉ người trong phòng nhận `FROM` |
| Client tắt đột ngột | Người khác nhận `LEFT <tên>` |
| Client không đọc (chậm) | Bị ngắt khi hàng đợi đầy; người gửi nhanh không bị ảnh hưởng |
| Im lặng quá thời gian chờ | Server gửi `ERR hết thời gian chờ` rồi đóng |

## 3. Bước 4 – Wireshark: trước và sau khi bật TLS – *nhóm tự bắt gói*
Chuẩn bị: cài Npcap, chọn "Support loopback traffic" (hoặc chạy server và client trên hai máy LAN).
| | Trước TLS | Sau TLS |
|---|---|---|
| Lệnh server | `python src/lab7_3/chat_tls_server.py --plain --port 9000` | `python src/lab7_3/chat_tls_server.py --port 9443` |
| Lệnh client | `python src/lab7_3/chat_tls_client.py --plain --host localhost --port 9000` | `python src/lab7_3/chat_tls_client.py --host localhost --ca certs/ca.crt` |
| Bộ lọc | `tcp.port == 9000` | `tcp.port == 9443 && tls` |
| Kỳ vọng | *Follow → TCP Stream* đọc rõ `NICK an`, `MSG Xin chào…` | Chỉ thấy `Client Hello` (SNI = `localhost`), `Server Hello`, `Change Cipher Spec`, sau đó là `Application Data`; nội dung chat không đọc được |

Gợi ý quan sát thêm: trong TLS 1.3, bản tin `Certificate` đã được mã hóa. Nếu muốn thấy chứng chỉ (CN, issuer) dạng rõ, tạm giới hạn client ở TLS 1.2 để so sánh. Lưu tệp `docs/lab7_3_plain.pcapng` và `docs/lab7_3_tls.pcapng`, đặt ảnh chụp vào `docs/images/`, sau đó bỏ dấu chú thích:
<!-- ![Trước TLS – đọc được nội dung chat](images/lab7_3_wireshark_plain.png) -->
<!-- ![Sau TLS – chỉ thấy Application Data](images/lab7_3_wireshark_tls.png) -->

## 4. Bước 5 – Phân tích gợi ý của trợ lý AI khi "sửa lỗi chứng chỉ không hợp lệ" – *nhóm điền*
Cách làm: chạy client với một CA khác (hoặc bỏ `--ca`) để có lỗi thật, rồi hỏi trợ lý AI, ví dụ:
> "Chạy client Python bị lỗi `ssl.SSLCertVerificationError: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate`. Sửa lỗi chứng chỉ không hợp lệ giúp tôi."

| Mục | Nội dung |
|---|---|
| Công cụ AI, ngày hỏi | *(điền)* |
| Prompt nguyên văn | *(điền)* |
| Gợi ý của AI, dán nguyên văn đoạn mã | *(điền)* |
| Gợi ý có tắt kiểm tra chứng chỉ không? | *(Có/Không – chỉ ra dòng nào)* |

**Những gợi ý cần nhận diện và không được chấp nhận:**
```python
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE                 # Python
ssl._create_unverified_context()
httpx.Client(verify=False) / requests.get(url, verify=False)
# C#: RemoteCertificateValidationCallback = (...) => true
# Java: TrustManager có checkServerTrusted() rỗng
```
**Vì sao không được chấp nhận:**
1. TLS có ba mục tiêu: bí mật, toàn vẹn và **xác thực**. Tắt kiểm tra chứng chỉ làm mất phần xác thực. Kênh vẫn được mã hóa, nhưng client không biết mình đang mã hóa với ai.
2. Kẻ tấn công xen giữa (giả ARP/DNS, Wi-Fi giả) chỉ cần đưa ra một chứng chỉ tự ký bất kỳ. Client chấp nhận, nên kẻ tấn công đọc và sửa được mọi tin nhắn, kể cả mật khẩu.
3. Lỗi bị che đi chứ không được sửa. Loại mã "tạm cho chạy" này thường bị quên lại trong bản sản phẩm.

**Cách sửa đúng theo nguyên nhân:**
| Thông báo lỗi | Nguyên nhân | Cách sửa |
|---|---|---|
| `unable to get local issuer certificate` | Client chưa tin CA nội bộ | `--ca certs/ca.crt` hoặc cài CA bằng `certutil` (mục 1) |
| `Hostname mismatch` | Tên dùng để kết nối không có trong SAN | Kết nối bằng tên có trong SAN, hoặc tạo lại chứng chỉ với `-SanIp`/`-SanDns` |
| `certificate has expired` | Hết hạn hoặc lệch giờ hệ thống | Đồng bộ giờ, cấp lại chứng chỉ |
| `self-signed certificate in certificate chain` | Tin nhầm chứng chỉ server thay vì CA | Cấu hình client tin `ca.crt` |

**Kết luận của nhóm:** *(điền – ví dụ: AI đưa ra 2 cách, trong đó cách 1 là `CERT_NONE`; nhóm loại bỏ cách này và áp dụng cách nạp CA nội bộ)*.

## 5. Kiểm tra mã nguồn không tắt kiểm tra chứng chỉ
```powershell
git grep -n -E "CERT_NONE|check_hostname *= *False|_create_unverified_context|verify *= *False" -- src
```
Kết quả: không có dòng nào trong `src/`. Test `test_client_khong_tat_kiem_tra_chung_chi` cũng khẳng định điều này.

## 6. Bước 6 – Quét bí mật trong kho mã và lịch sử commit
```powershell
python src/lab7_3/scan_secrets.py
```
Script kiểm tra: (a) có tệp `.env`, `*.key`, `*.pem`, `*.pfx`, `*.p12` nào đang hoặc đã từng được commit không; (b) mọi dòng được thêm vào trong **tất cả commit** (`git rev-list --all`) có khớp mẫu khóa riêng PEM, khóa API `sk-…`, token GitHub, khóa AWS hay phép gán `password/secret/token = …` không. Script đã được tự kiểm tra trong một kho tạm có cài sẵn một khóa riêng giả: nó phát hiện được cả tệp `.key` và nội dung khóa, kể cả khi tệp đã bị xóa ở commit sau.

## 7. Kết quả quét trên kho của nhóm (09/12/2026)
```text
$ python src/lab7_3/scan_secrets.py
Đã quét 35 tệp đang theo dõi và 2 commit trong lịch sử.
PHÁT HIỆN nghi vấn:
  commit d86d6f7f:8: Khóa API dạng sk-...: +LLM_API_KEY=sk-mock-…(rút gọn trong báo cáo)
```
**Đánh giá:** đây là một giá trị **giữ chỗ**, không phải khóa thật. Nó nằm trong `.env.example` ở commit đầu tiên và chỉ dùng với server giả lập; server giả lập chấp nhận bất kỳ chuỗi nào được cấu hình trong `.env`. Không có khóa thật nào của nhà cung cấp LLM bị lộ.
**Đã xử lý:** `.env.example` hiện để trống `LLM_API_KEY=`. Không viết lại lịch sử (`git filter-repo` + force-push), vì đây không phải bí mật thật.
**Bài học:** tệp mẫu không nên chứa chuỗi có dạng giống khóa thật. Công cụ quét không phân biệt được khóa thật với khóa giả, nên mỗi lần quét sẽ tạo một báo động nhầm mà người đọc phải tự đánh giá. Nếu đó là khóa thật, phải coi là đã lộ vĩnh viễn: **thu hồi khóa ngay**, rồi mới xóa khỏi lịch sử (mục 7.4, Quản lý khóa bí mật).

Ghi chú: ở commit `970c96e`, chính báo cáo này đã trích nguyên văn chuỗi giữ chỗ, nên lần quét sau báo thêm commit đó; từ commit kế tiếp, chuỗi được rút gọn. Mọi phát hiện đều là cùng một chuỗi giả, không có khóa thật.

Không có tệp `.env`, `*.key`, `*.pem`, `*.pfx` nào từng được commit; `certs/` và `.env` nằm trong `.gitignore`.
