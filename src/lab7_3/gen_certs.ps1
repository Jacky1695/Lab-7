# Lab 7.3 – Bước 1: tạo CA nội bộ, CSR của server và chứng chỉ server có subjectAltName.
# Chạy từ thư mục gốc dự án:
#   powershell -ExecutionPolicy Bypass -File src/lab7_3/gen_certs.ps1
#   powershell -ExecutionPolicy Bypass -File src/lab7_3/gen_certs.ps1 -SanIp 192.168.1.10 -SanDns may-chu-chat
# (thêm IP/tên LAN của máy chạy server để client trên máy khác kiểm tra tên máy chủ được)
param(
    [string[]]$SanDns = @(),
    [string[]]$SanIp = @(),
    [string]$Out = "certs",
    [int]$Days = 365
)
$ErrorActionPreference = "Stop"

$openssl = (Get-Command openssl -ErrorAction SilentlyContinue).Source
if (-not $openssl) {
    $gitOpenssl = "C:\Program Files\Git\usr\bin\openssl.exe"
    if (Test-Path $gitOpenssl) { $openssl = $gitOpenssl }
    else { throw "Không tìm thấy openssl. Cài Git for Windows hoặc thêm openssl vào PATH." }
}

foreach ($ip in $SanIp) {
    $parsed = $null
    if (-not [System.Net.IPAddress]::TryParse($ip, [ref]$parsed)) { throw "IP không hợp lệ: $ip" }
}
foreach ($d in $SanDns) {
    if ($d -notmatch '^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$') { throw "Tên DNS không hợp lệ: $d" }
}

New-Item -ItemType Directory -Force $Out | Out-Null

function Invoke-Ssl {
    & $openssl @args
    if ($LASTEXITCODE -ne 0) { throw "openssl lỗi (exit $LASTEXITCODE): $args" }
}

$san = @("DNS:localhost") + ($SanDns | ForEach-Object { "DNS:$_" }) + @("IP:127.0.0.1") + ($SanIp | ForEach-Object { "IP:$_" })
$sanLine = "subjectAltName=" + ($san -join ",")

$ext = Join-Path $Out "server.ext"
@"
basicConstraints=CA:FALSE
keyUsage=digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
$sanLine
"@ | Set-Content -Encoding ascii $ext

Write-Host "1) Tạo khóa và chứng chỉ CA nội bộ"
Invoke-Ssl req -x509 -newkey rsa:2048 -nodes -sha256 -days $Days `
    -keyout "$Out/ca.key" -out "$Out/ca.crt" -subj "/CN=Lab7 Nhom2 Internal CA" `
    -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign"

Write-Host "2) Tạo khóa và yêu cầu ký chứng chỉ (CSR) cho server"
Invoke-Ssl req -newkey rsa:2048 -nodes -sha256 -keyout "$Out/server.key" -out "$Out/server.csr" -subj "/CN=localhost"

Write-Host "3) CA ký chứng chỉ server ($sanLine)"
Invoke-Ssl x509 -req -in "$Out/server.csr" -CA "$Out/ca.crt" -CAkey "$Out/ca.key" -CAcreateserial `
    -out "$Out/server.crt" -days $Days -sha256 -extfile $ext

Invoke-Ssl x509 -in "$Out/server.crt" -noout -subject -issuer -ext subjectAltName
Invoke-Ssl verify -CAfile "$Out/ca.crt" "$Out/server.crt"
Write-Host "Xong. Thư mục '$Out' đã nằm trong .gitignore – KHÔNG commit *.key."
Write-Host "Cài CA lên máy client (không cần quyền quản trị):  certutil -user -addstore Root $Out\ca.crt"
