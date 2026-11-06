"""Cấu hình từ biến môi trường (Render) hoặc .env (local)."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"


def _load_dotenv() -> None:
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
GEMINI_FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "").strip()
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GEMINI_TIMEOUT = float(os.getenv("GEMINI_TIMEOUT", "30"))
MAX_TOOL_ROUNDS = 5
# Free plan của Render có filesystem tạm thời: file này mất khi redeploy/spin-down.
TELEMETRY_PATH = os.getenv("TELEMETRY_PATH", str(BASE_DIR / "ai_telemetry_insights.jsonl"))
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
CORS_ORIGIN_REGEX = os.getenv("CORS_ORIGIN_REGEX") or None


# --- Bảo vệ & giới hạn tải (có thể chỉnh bằng biến môi trường) ---
def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


RATE_CHAT_PER_MIN = _int("RATE_CHAT_PER_MIN", 6)          # mỗi IP
RATE_CHAT_PER_HOUR = _int("RATE_CHAT_PER_HOUR", 40)       # mỗi IP
RATE_FEEDBACK_PER_HOUR = _int("RATE_FEEDBACK_PER_HOUR", 10)
GLOBAL_CHAT_PER_DAY = _int("GLOBAL_CHAT_PER_DAY", 1500)   # tổng lượt gọi AI/ngày (UTC), bảo vệ quota key
MAX_CONCURRENT_CHATS = _int("MAX_CONCURRENT_CHATS", 4)    # số request đang gọi Gemini cùng lúc
QUEUE_WAIT_SECONDS = _int("QUEUE_WAIT_SECONDS", 15)       # chờ tối đa khi hàng đợi đầy
CACHE_TTL = _int("CACHE_TTL", 600)                        # giây; cache câu hỏi lặp (không kèm lịch sử)
CACHE_MAX = _int("CACHE_MAX", 500)
MAX_BODY_BYTES = _int("MAX_BODY_BYTES", 16384)
MAX_MESSAGE_CHARS = _int("MAX_MESSAGE_CHARS", 500)

# reCAPTCHA v3: để trống RECAPTCHA_SECRET_KEY = tắt kiểm tra (chỉ nên tắt khi test).
RECAPTCHA_SECRET_KEY = os.getenv("RECAPTCHA_SECRET_KEY", "").strip()
RECAPTCHA_SITE_KEY = os.getenv("RECAPTCHA_SITE_KEY", "").strip()  # công khai; frontend lấy qua /api/config
# Chỉ bắt buộc reCAPTCHA khi có ĐỦ cả secret và site key; thiếu một trong hai thì tắt để không khóa nhầm toàn bộ người dùng.
RECAPTCHA_ENABLED = bool(RECAPTCHA_SECRET_KEY and RECAPTCHA_SITE_KEY)
if RECAPTCHA_SECRET_KEY and not RECAPTCHA_SITE_KEY:
    print("[cảnh báo] Có RECAPTCHA_SECRET_KEY nhưng thiếu RECAPTCHA_SITE_KEY: reCAPTCHA đang TẮT.")
CAPTCHA_BAN_THRESHOLD = _int("CAPTCHA_BAN_THRESHOLD", 5)   # số lần thất bại liên tiếp...
CAPTCHA_BAN_WINDOW = _int("CAPTCHA_BAN_WINDOW", 300)       # ...trong ngần này giây thì chặn IP tạm thời
RECAPTCHA_MIN_SCORE = float(os.getenv("RECAPTCHA_MIN_SCORE", "0.5") or 0.5)
RECAPTCHA_HOSTNAMES = {h.strip() for h in os.getenv("RECAPTCHA_HOSTNAMES", "").split(",") if h.strip()}

# Trang /docs và /openapi.json mặc định tắt trên production.
DOCS_ENABLED = os.getenv("DOCS_ENABLED", "false").lower() == "true"
