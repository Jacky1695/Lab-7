# Tạo CA nội bộ và chứng chỉ server (SAN: DNS:localhost, IP:127.0.0.1) cho Lab 7.3
# Chạy từ thư mục gốc dự án:  powershell -ExecutionPolicy Bypass -File src/lab7_3/gen_certs.ps1
$ErrorActionPreference = "Stop"

$openssl = (Get-Command openssl -ErrorAction SilentlyContinue).Source
if (-not $openssl) {
    $gitOpenssl = "C:\Program Files\Git\usr\bin\openssl.exe"
    if (Test-Path $gitOpenssl) { $openssl = $gitOpenssl }
    else { throw "Không tìm thấy openssl. Cài Git for Windows hoặc thêm openssl vào PATH." }
}

$out = "certs"
New-Item -ItemType Directory -Force $out | Out-Null

function Invoke-Ssl {
    & $openssl @args
    if ($LASTEXITCODE -ne 0) { throw "openssl lỗi (exit $LASTEXITCODE): $args" }
}

$ext = Join-Path $out "server.ext"
@"
basicConstraints=CA:FALSE
keyUsage=digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=DNS:localhost,IP:127.0.0.1
"@ | Set-Content -Encoding ascii $ext

# 1. CA nội bộ
Invoke-Ssl req -x509 -newkey rsa:2048 -nodes -sha256 -days 365 `
    -keyout "$out/ca.key" -out "$out/ca.crt" -subj "/CN=Lab7 Nhom2 Internal CA" `
    -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign"

# 2. Khóa + CSR server
Invoke-Ssl req -newkey rsa:2048 -nodes -sha256 -keyout "$out/server.key" -out "$out/server.csr" -subj "/CN=localhost"

# 3. CA ký chứng chỉ server có SAN
Invoke-Ssl x509 -req -in "$out/server.csr" -CA "$out/ca.crt" -CAkey "$out/ca.key" -CAcreateserial `
    -out "$out/server.crt" -days 365 -sha256 -extfile $ext

Invoke-Ssl x509 -in "$out/server.crt" -noout -subject -issuer -ext subjectAltName
Write-Host "Đã tạo chứng chỉ trong thư mục '$out' (đã nằm trong .gitignore)."
