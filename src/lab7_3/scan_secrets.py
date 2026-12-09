"""Lab 7.3 – Bước 6: quét kho mã (kể cả lịch sử commit) tìm khóa riêng, khóa API, mật khẩu.

Không thay thế công cụ chuyên dụng (gitleaks, GitHub secret scanning) nhưng không cần cài thêm gì.

Chạy từ thư mục gốc kho Git:
    python src/lab7_3/scan_secrets.py
Mã thoát 0 = không phát hiện; 1 = có phát hiện; 2 = lỗi.
"""
from __future__ import annotations

import re
import subprocess
import sys

PATTERNS: dict[str, re.Pattern[str]] = {
    "Khóa riêng PEM": re.compile(r"-----BEGIN (?:RSA |EC |ENCRYPTED |OPENSSH )?PRIVATE KEY-----"),
    "Khóa API dạng sk-...": re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "Gán khóa/mật khẩu có giá trị": re.compile(
        r"(?i)\b(?:api[_-]?key|secret|password|passwd|token)\s*[:=]\s*['\"]?[A-Za-z0-9_\-/+=]{12,}"),
}
FORBIDDEN_FILES = re.compile(r"(^|/)(\.env|.*\.(key|pem|pfx|p12))$")


def git(*args: str) -> str:
    try:
        r = subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", check=True)
    except FileNotFoundError:
        print("Không tìm thấy git", file=sys.stderr)
        sys.exit(2)
    except subprocess.CalledProcessError as exc:
        print(f"git {' '.join(args)} lỗi: {exc.stderr.strip()}", file=sys.stderr)
        sys.exit(2)
    return r.stdout


def scan_text(text: str, where: str) -> list[str]:
    hits: list[str] = []
    for line_no, line in enumerate(text.splitlines(), 1):
        if line.startswith("-") and not line.startswith("--- "):
            continue  # dòng bị xóa trong diff vẫn quét ở commit gốc của nó (dòng "+")
        for label, pat in PATTERNS.items():
            if pat.search(line):
                hits.append(f"{where}:{line_no}: {label}: {line.strip()[:100]}")
    return hits


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    hits: list[str] = []

    tracked = git("ls-files").splitlines()
    history_files = set(git("log", "--all", "--pretty=format:", "--name-only").split())
    for f in sorted(set(tracked) | history_files):
        if FORBIDDEN_FILES.search(f):
            hits.append(f"{f}: tệp bí mật đang/đã từng được commit")

    commits = git("rev-list", "--all").split()
    for c in commits:
        hits += scan_text(git("show", "--format=", "--unified=0", c), f"commit {c[:8]}")

    print(f"Đã quét {len(tracked)} tệp đang theo dõi và {len(commits)} commit trong lịch sử.")
    if hits:
        print("PHÁT HIỆN nghi vấn:")
        print("\n".join(f"  {h}" for h in hits))
        return 1
    print("Không phát hiện khóa riêng, khóa API, mật khẩu hay tệp .env/.key/.pem/.pfx.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
