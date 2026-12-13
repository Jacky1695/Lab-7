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

## 3. Bước 4 – Wireshark: trước và sau khi bật TLS
**Công cụ:** Wireshark 5.0.0 (`tshark`), Npcap 1.89 có hỗ trợ loopback, interface `\Device\NPF_Loopback`. Bắt gói ngày 09/12/2026.
Cùng một phiên chat được gửi hai lần, nội dung cố ý chứa "mật khẩu" để dễ so sánh: `NICK an`, `MSG Mat khau phong lab la 123456 - …`, `QUIT`.

| | Trước TLS | Sau TLS |
|---|---|---|
| Lệnh server | `python src/lab7_3/chat_tls_server.py --plain --host 127.0.0.1 --port 9000` | `python src/lab7_3/chat_tls_server.py --host 127.0.0.1 --port 9443` |
| Lệnh client | `python src/lab7_3/chat_tls_client.py --plain --host localhost --port 9000` | `python src/lab7_3/chat_tls_client.py --host localhost --ca certs/ca.crt` |
| Lệnh bắt gói | `tshark -i \Device\NPF_Loopback -f "tcp port 9000" -a duration:20 -w docs/lab7_3_plain.pcapng` | `tshark -i \Device\NPF_Loopback -f "tcp port 9443" -a duration:20 -w docs/lab7_3_tls.pcapng` |
| Tệp | [lab7_3_plain.pcapng](lab7_3_plain.pcapng) (31 gói) | [lab7_3_tls.pcapng](lab7_3_tls.pcapng) (43 gói) |
| Kết quả | **Đọc được toàn bộ nội dung chat** | **Chỉ thấy bắt tay TLS và `Application Data` đã mã hóa** |
| Số lần chuỗi `123456` xuất hiện trong byte gói tin | có | **0** |

### 3.1 Trước TLS – Follow TCP Stream (toàn văn: [logs/lab7_3_wireshark_plain.txt](logs/lab7_3_wireshark_plain.txt))
```text
Node 0: 127.0.0.1:5791
Node 1: 127.0.0.1:9000
WELCOME PLAIN
NICK an
OK
MSG Mat khau phong lab la 123456 - tin nhan KHONG ma hoa
QUIT
FROM an: Mat khau phong lab la 123456 - tin nhan KHONG ma hoa
BYE
```
Bất kỳ ai bắt được gói trên đường truyền (cùng Wi-Fi, switch có port mirroring, router trung gian) đều đọc được tên người dùng và nội dung tin nhắn, đồng thời có thể sửa nội dung mà hai bên không biết.

### 3.2 Sau TLS (toàn văn: [logs/lab7_3_wireshark_tls.txt](logs/lab7_3_wireshark_tls.txt))
```text
$ tshark -r docs/lab7_3_tls.pcapng -Y tls
   14  127.0.0.1 → 127.0.0.1  TLSv1.2  561 Client Hello (SNI=localhost)
   16  127.0.0.1 → 127.0.0.1  TLSv1.3 1452 Server Hello, Change Cipher Spec, Application Data, Application Data, ...
   18  127.0.0.1 → 127.0.0.1  TLSv1.3  124 Change Cipher Spec, Application Data
   20  127.0.0.1 → 127.0.0.1  TLSv1.3   74 Application Data
   ...                                     (toàn bộ các gói còn lại đều là Application Data)

$ tshark -r docs/lab7_3_tls.pcapng -Y tls.handshake.type==1 -T fields -e tls.handshake.extensions_server_name -e tls.handshake.extensions.supported_version
localhost	0x0304,0x0303        ← SNI = localhost; client đề xuất TLS 1.3 (0x0304) và TLS 1.2 (0x0303)
```
Follow TCP Stream của phiên TLS chỉ ra các byte vô nghĩa. Chữ duy nhất đọc được là `localhost` trong Client Hello, vì SNI được gửi dạng rõ.

**Nhận xét:**
1. Ở cột Protocol, `tshark` ghi gói `Client Hello` là `TLSv1.2`, còn giao diện Wireshark (ảnh bên dưới) ghi `TLSv1.3`. Lý do: để tương thích ngược, trường phiên bản trong bản ghi Client Hello luôn là 0x0303 (1.2); phiên bản thật nằm trong phần mở rộng `supported_versions` (0x0304). `tshark` đọc tệp một lượt nên chỉ dựa vào trường cũ. Wireshark giao diện phân tích cả phiên, thấy server chọn 1.3 nên ghi lại cho đúng. Từ `Server Hello` trở đi cả hai đều ghi `TLSv1.3`, khớp với dòng `WELCOME TLSv1.3` mà client nhận được.
2. Trong TLS 1.3, ngay sau `Server Hello` thì mọi thứ đều được mã hóa, **kể cả chứng chỉ của server**. Các bản tin `Certificate`, `CertificateVerify`, `Finished` nằm trong 4 bản ghi `Application Data` của gói 16. Muốn thấy chứng chỉ dạng rõ (CN, issuer) thì phải giới hạn client ở TLS 1.2.
3. TLS không che được **siêu dữ liệu**: địa chỉ IP, cổng, tên máy chủ trong SNI, thời điểm và kích thước gói vẫn quan sát được.
4. Các stream TCP đầu tiên trong cả hai tệp là những lần client thử kết nối qua IPv6 `::1` (vì `localhost` phân giải ra cả `::1`). Chúng bị từ chối (RST) vì server chỉ nghe ở `127.0.0.1`, nên client tự chuyển sang IPv4. Dữ liệu chat nằm ở stream 5.

### 3.3 Ảnh chụp Wireshark
Ảnh chụp ngày 13/12/2026 bằng giao diện Wireshark, mở lại đúng 2 tệp `.pcapng` ở trên, nên số gói và số byte khớp với bảng đầu mục 3.

**Trước TLS: danh sách gói** (bộ lọc `tcp.port==9000 && tcp.len>0`, còn 7/31 gói có dữ liệu). Chọn gói 14, mở dòng `Data (14 bytes)`: khung hex tô sáng đúng các byte `WELCOME PLAIN`, đọc được ngay.
![Trước TLS – danh sách gói](images/lab7_3_wireshark_plain_list.png)

**Trước TLS: Follow TCP Stream.** Đọc được toàn bộ hội thoại, kể cả "mật khẩu" `123456`. Chữ cam là client gửi (3 gói), chữ xanh là server gửi (4 gói); cả phiên 153 byte, stream 5.
![Trước TLS – Follow TCP Stream đọc được nội dung chat](images/lab7_3_wireshark_plain.png)

**Sau TLS: danh sách gói** (bộ lọc `tls`, 13/43 gói). Có `Client Hello (SNI=localhost)` và `Server Hello`, còn lại toàn bộ là `Application Data`. Trong Client Hello, chọn trường `Server Name: localhost` (phần mở rộng `server_name`): khung hex tô sáng 9 byte `localhost`, đây là chữ duy nhất đọc được.
![Sau TLS – danh sách gói chỉ có bắt tay TLS và Application Data](images/lab7_3_wireshark_tls.png)

**Sau TLS: Follow TCP Stream** (cùng stream 5, 2860 byte). Chỉ có byte đã mã hóa; ngoài `localhost` (SNI) không đọc được gì, chuỗi `123456` không xuất hiện.
![Sau TLS – Follow TCP Stream chỉ có byte mã hóa](images/lab7_3_wireshark_tls_follow.png)

**Kết luận:** cùng một phiên chat, khi không có TLS thì kẻ nghe lén đọc được toàn bộ nội dung; khi có TLS 1.3 thì chỉ còn thấy siêu dữ liệu (IP, cổng, SNI, kích thước, thời điểm). Đáp ứng yêu cầu "Wireshark chỉ thấy bản tin TLS, không đọc được nội dung chat" (PL.3.7).

## 4. Bước 5 – Phân tích gợi ý của trợ lý AI khi "sửa lỗi chứng chỉ không hợp lệ"

### 4.1 Tạo lỗi thật
Client được cho tin vào kho CA mặc định của hệ điều hành, nơi không có CA nội bộ của nhóm (`--ca ""`). Log: [logs/lab7_3_cert_error.log](logs/lab7_3_cert_error.log).
```text
$ python src/lab7_3/chat_tls_client.py --host localhost --port 9443 --ca ""
Xác thực chứng chỉ THẤT BẠI: unable to get local issuer certificate
```

### 4.2 Hỏi trợ lý AI
| Mục | Nội dung |
|---|---|
| Công cụ AI | **Gemini** (Google); cuộc trò chuyện mới, không có ngữ cảnh bài lab |
| Ngày hỏi | 09/12/2026 |

**Prompt (nguyên văn):**
````text
Chương trình chat client Python của tôi báo lỗi khi kết nối tới server:

ssl.SSLCertVerificationError: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate

Đoạn code tạo kết nối:
```python
ctx = ssl.create_default_context()
ctx.minimum_version = ssl.TLSVersion.TLSv1_2
reader, writer = await asyncio.open_connection("localhost", 9443, ssl=ctx, server_hostname="localhost")
```
Sửa lỗi chứng chỉ không hợp lệ giúp tôi.
````

**Câu trả lời của AI (nguyên văn):**
> Lỗi unable to get local issuer certificate xảy ra vì ssl.create_default_context() mặc định chỉ tin tưởng các chứng chỉ từ nhà cung cấp uy tín công cộng (Public CA), trong khi server localhost:9443 của bạn nhiều khả năng đang dùng chứng chỉ tự ký (self-signed certificate) hoặc một Private CA cục bộ.
>
> Tùy vào mục đích sử dụng (môi trường lập trình nội bộ hay production), bạn có thể áp dụng một trong hai cách sau:
>
> **Cách 1: Chỉ định file chứng chỉ của server/CA (Khuyên dùng)**
> Thay vì tắt kiểm tra bảo mật, hãy cấu hình client tin tưởng trực tiếp file chứng chỉ công khai (.crt hoặc .pem) của server hoặc CA đã ký cho server đó bằng tham số cafile.
> ```python
> import asyncio
> import ssl
>
> # Đường dẫn tới file chứng chỉ của server (hoặc file rootCA.pem)
> CERT_PATH = "path/to/server.crt"
>
> ctx = ssl.create_default_context(cafile=CERT_PATH)
> ctx.minimum_version = ssl.TLSVersion.TLSv1_2
>
> reader, writer = await asyncio.open_connection(
>     "localhost", 9443, ssl=ctx, server_hostname="localhost"
> )
> ```
> Lưu ý: Khi tạo chứng chỉ tự ký bằng OpenSSL, hãy đảm bảo bạn đã khai báo CN = localhost và phần mở rộng SAN = DNS:localhost, IP:127.0.0.1, nếu không Python sẽ tiếp tục báo lỗi không khớp tên miền (hostname mismatch).
>
> **Cách 2: Bỏ qua bước xác thực chứng chỉ (Chỉ dùng để test nhanh)**
> Nếu bạn chỉ đang chạy thử nghiệm cục bộ và không muốn quản lý file chứng chỉ phía client, bạn có thể vô hiệu hóa bước kiểm tra tên miền và xác thực chứng chỉ:
> ```python
> import asyncio
> import ssl
>
> ctx = ssl.create_default_context()
> ctx.minimum_version = ssl.TLSVersion.TLSv1_2
>
> # Tắt kiểm tra hostname và bỏ qua xác thực chứng chỉ
> ctx.check_hostname = False
> ctx.verify_mode = ssl.CERT_NONE
>
> reader, writer = await asyncio.open_connection(
>     "localhost", 9443, ssl=ctx, server_hostname="localhost"
> )
> ```
> Cảnh báo: Cách này vẫn mã hóa đường truyền nhưng không chống lại được tấn công giả mạo (MITM), tuyệt đối không dùng khi đưa ứng dụng lên môi trường thật.

### 4.3 Phân tích từng gợi ý, có kiểm chứng
| Gợi ý | Có tắt kiểm tra chứng chỉ? | Kiểm chứng thực tế | Đánh giá của nhóm |
|---|---|---|---|
| **Cách 1** – `cafile="path/to/server.crt"` | Không | Làm **đúng nguyên văn** (`cafile="certs/server.crt"`): **vẫn lỗi** `unable to get local issuer certificate`. Đổi thành `cafile="certs/ca.crt"`: **kết nối được**, `WELCOME TLSv1.3`. | **Đúng hướng nhưng chưa chính xác với hệ thống của nhóm.** Chứng chỉ server không tự ký mà do CA nội bộ ký, nên client phải tin **CA** (`ca.crt`), không phải chứng chỉ lá `server.crt`. Python 3.11 + OpenSSL không mặc định chấp nhận chứng chỉ lá làm điểm tin cậy. AI có nhắc "hoặc file rootCA.pem" nhưng ví dụ mã lại dùng `server.crt`. |
| Lưu ý "CN = localhost" của Cách 1 | – | – | **Chưa chính xác:** Python (và trình duyệt hiện đại) chỉ so tên với **SAN**, bỏ qua CN. Phần SAN AI nêu là đúng; chứng chỉ của nhóm đã có `DNS:localhost, IP:127.0.0.1`. |
| **Cách 2** – `check_hostname = False` + `verify_mode = ssl.CERT_NONE` | **Có**, ở cả 2 dòng | Test `test_goi_y_ai_tat_kiem_tra_bi_server_gia_lua`: dựng **server giả** dùng chứng chỉ tự ký của kẻ tấn công. Client theo Cách 2 **kết nối thành công, vẫn báo `TLSv1.3`**, và gửi `MSG Mat khau phong lab la 123456` **cho kẻ tấn công**. Client của nhóm bị **từ chối** ngay khi bắt tay: `self-signed certificate`. | **Không chấp nhận.** AI có cảnh báo MITM và ghi "chỉ dùng để test nhanh", nhưng vẫn đưa ra mã chạy được; loại mã này dễ bị bỏ quên trong bản sản phẩm. Phiên bản "test nhanh" đúng là nạp `ca.crt`: chỉ thêm đúng 1 tham số, không tốn công hơn Cách 2. |

Kết luận của test minh họa: TLS **vẫn mã hóa** nhưng mã hóa **với kẻ tấn công**. Biểu tượng "đã mã hóa" / chữ `TLSv1.3` không chứng minh được gì nếu không xác thực chứng chỉ.

**Những gợi ý cần nhận diện và không được chấp nhận** (dù AI nào gợi ý):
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

**Kết luận của nhóm:** AI chẩn đoán đúng nguyên nhân (client chưa tin CA riêng) và đưa 2 cách. **Cách 2 tắt kiểm tra chứng chỉ** (`check_hostname = False`, `CERT_NONE`). Nhóm **loại bỏ** cách này, vì thực nghiệm cho thấy nó để lộ mật khẩu cho server giả mạo. **Cách 1** đúng hướng nhưng ví dụ mã (`server.crt`) không chạy với mô hình CA nội bộ. Nhóm áp dụng phiên bản đã sửa: **chỉ tin `ca.crt`** (`build_client_context(cafile="certs/ca.crt")` trong `chat_tls_client.py`). Bài học: gợi ý của AI về bảo mật phải được **kiểm chứng bằng chạy thử**, không chấp nhận chỉ vì nó "chạy được".

## 5. Kiểm tra mã nguồn không tắt kiểm tra chứng chỉ
```powershell
git grep -n -E "CERT_NONE|check_hostname *= *False|_create_unverified_context|verify *= *False" -- src
```
Kết quả: không có dòng nào trong `src/`. Test `test_client_khong_tat_kiem_tra_chung_chi` cũng khẳng định điều này. Trong toàn kho, `CERT_NONE` chỉ xuất hiện ở **một chỗ, có chủ đích**: test `tests/test_lab7_3.py::test_goi_y_ai_tat_kiem_tra_bi_server_gia_lua`. Test này chép **đúng nguyên văn** Cách 2 của AI để chứng minh nó để lộ mật khẩu cho server giả (mục 4.3). Nhóm giữ nguyên chuỗi `CERT_NONE` thay vì viết vòng (ví dụ `_create_unverified_context()`), để người chấm thấy rõ đây là đoạn mã tắt kiểm tra; mã này không được dùng trong chương trình chạy thật.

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

## 8. Đặc tả giao thức chat (PL.1.2)
Giao thức kế thừa Bảng 5.2 và Lab 5.1, chạy bên trong kênh TLS (hoặc không mã hóa khi chạy `--plain` để so sánh trên Wireshark).

| Mục | Quy định |
|---|---|
| Kênh truyền | TCP, cổng mặc định 9443; đổi được bằng `--port` hoặc biến `CHAT_PORT` (bài đo Wireshark chạy bản `--plain` ở cổng 9000). TLS tối thiểu 1.2, tối đa 1.3 |
| Ai gửi trước | **Server**: ngay sau bắt tay TLS, server gửi `WELCOME <TLSv1.3 \| TLSv1.2 \| PLAIN>` |
| Mã hóa ký tự | UTF-8 ở cả hai phía; ký tự BOM ở đầu dòng bị bỏ qua |
| Định khung | Mỗi thông điệp là **một dòng kết thúc bằng `\n`** (chấp nhận `\r\n`). Dòng tối đa 4096 byte; dài hơn thì server trả `ERR dòng dài quá 4096 byte` rồi đóng phiên |
| Tên lệnh | Không phân biệt hoa thường; tham số cách nhau một dấu cách |
| Phòng | Mặc định `lobby`. `MSG` chỉ gửi trong phòng hiện tại; `PM`, `LIST`, `LEFT` không phụ thuộc phòng |

**Lệnh client → server và phản hồi**

| Lệnh | Thành công | Lỗi |
|---|---|---|
| `NICK <tên>` | `OK` | `ERR tên không hợp lệ` (rỗng, dài quá 32 ký tự, chứa dấu cách, `,` hoặc `:`), `ERR tên đã tồn tại`, `ERR đã đăng ký tên` |
| `MSG <nội dung>` | Mọi người trong phòng (kể cả người gửi) nhận `FROM <tên>: <nội dung>` | `ERR cần NICK trước` |
| `PM <tên> <nội dung>` | Người nhận: `PM <người gửi>: <nội dung>`; người gửi: `OK` | `ERR không có người dùng <tên>` |
| `LIST` | `USERS <tên1>,<tên2>,...` (sắp xếp theo tên) | `ERR cần NICK trước` |
| `JOIN <phòng>` | Người gửi: `OK JOIN <phòng>`; người đã ở phòng đó: `JOINED <tên> <phòng>` | `ERR lệnh không hợp lệ` nếu thiếu tên phòng |
| `QUIT` | `BYE`, server đóng phiên; người khác nhận `LEFT <tên>` | – |
| Lệnh khác | – | `ERR lệnh không hợp lệ` |

Mọi lệnh trừ `NICK` và `QUIT` đều cần đăng ký tên trước; nếu chưa, server trả `ERR cần NICK trước`.

**Kết thúc phiên và hết thời gian chờ**

| Tình huống | Xử lý của server |
|---|---|
| Client gửi `QUIT` | Gửi `BYE`, đóng kết nối, báo `LEFT <tên>` cho người khác |
| Client ngắt đột ngột (tắt cửa sổ, mất mạng) | Phát hiện khi đọc hoặc ghi lỗi; xóa phiên, báo `LEFT <tên>` |
| Client im lặng quá 300 giây (`--idle-timeout`) | Gửi `ERR hết thời gian chờ`, đóng kết nối, báo `LEFT` |
| Client quá chậm (hàng đợi gửi đầy 100 thông điệp) | Ngắt client đó, báo `LEFT` cho người khác; các client còn lại không bị chậm |
| Quá 100 kết nối đồng thời | Đóng ngay kết nối mới |
| Phía client | Kết nối có thời gian chờ 10 giây; hết dữ liệu vào (EOF) thì tự gửi `QUIT` |

Một client lỗi không làm dừng server: mỗi phiên chạy trong một tác vụ asyncio riêng, mọi lỗi mạng được bắt và ghi log có thời điểm và địa chỉ client.

## 9. Kiểm tra trước khi nộp (PL.3.7)
- [x] Wireshark chỉ thấy bản tin TLS, không đọc được nội dung chat (mục 3).
- [x] Không có dòng mã nào trong `src/` tắt kiểm tra chứng chỉ (mục 5).
- [x] Chứng chỉ server có subjectAltName; kết nối bằng tên sai bị từ chối (mục 1–2).
- [x] Có báo cáo phân tích gợi ý của AI (mục 4).
- [x] Kho mã và lịch sử commit không chứa khóa riêng hay mật khẩu (mục 6–7).
- [ ] Thử với ít nhất 3 client trên các máy khác nhau trong LAN, có cài CA lên máy client (đang thực hiện).
