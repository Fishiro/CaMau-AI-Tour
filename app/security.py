"""Bảo vệ API: giới hạn tốc độ, trần theo ngày, cache, reCAPTCHA v3, header bảo mật.

Tất cả nằm trong bộ nhớ của một tiến trình (Render free chạy 1 instance), nên không cần Redis.
"""
import time
from collections import OrderedDict, deque
from datetime import datetime, timezone

import httpx
from fastapi import Request

from . import config

RECAPTCHA_VERIFY_URL = "https://www.google.com/recaptcha/api/siteverify"


def client_ip(request: Request) -> str:
    """IP khách. Ưu tiên Cloudflare, rồi X-Forwarded-For (mục đầu), cuối cùng là IP kết nối."""
    h = request.headers
    ip = h.get("cf-connecting-ip") or (h.get("x-forwarded-for") or "").split(",")[0].strip()
    return ip or (request.client.host if request.client else "unknown")


class RateLimiter:
    """Cửa sổ trượt theo khóa (IP). rules = [(số_lần, số_giây), ...]; vi phạm bất kỳ luật nào là bị chặn."""

    def __init__(self, rules: list[tuple[int, int]], max_keys: int = 20000):
        self.rules = rules
        self.max_window = max(w for _, w in rules)
        self.hits: dict[str, deque] = {}
        self.max_keys = max_keys

    def check(self, key: str) -> int:
        """Trả 0 nếu cho qua (và ghi nhận), ngược lại trả số giây cần chờ."""
        now = time.time()
        if len(self.hits) > self.max_keys:  # dọn khóa cũ, tránh phình bộ nhớ khi bị quét IP
            for k in [k for k, d in self.hits.items() if not d or now - d[-1] > self.max_window]:
                del self.hits[k]
        dq = self.hits.setdefault(key, deque())
        while dq and now - dq[0] > self.max_window:
            dq.popleft()
        for limit, window in self.rules:
            recent = [t for t in dq if now - t <= window]
            if len(recent) >= limit:
                return max(1, int(window - (now - recent[0])) + 1)
        dq.append(now)
        return 0


class DailyCounter:
    """Trần số lượt gọi AI mỗi ngày (UTC) cho toàn hệ thống, để không cạn quota key."""

    def __init__(self, limit: int):
        self.limit = limit
        self.day = ""
        self.count = 0

    def take(self) -> bool:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if today != self.day:
            self.day, self.count = today, 0
        if self.count >= self.limit:
            return False
        self.count += 1
        return True


class TTLCache:
    def __init__(self, ttl: int, max_items: int):
        self.ttl, self.max_items = ttl, max_items
        self.data: OrderedDict[str, tuple[float, dict]] = OrderedDict()

    def get(self, key: str):
        item = self.data.get(key)
        if not item:
            return None
        if time.time() - item[0] > self.ttl:
            del self.data[key]
            return None
        self.data.move_to_end(key)
        return item[1]

    def set(self, key: str, value: dict) -> None:
        self.data[key] = (time.time(), value)
        self.data.move_to_end(key)
        while len(self.data) > self.max_items:
            self.data.popitem(last=False)


class CaptchaBans:
    """Chặn tạm IP thất bại captcha liên tiếp (chống dò/brute-force token)."""

    def __init__(self, threshold: int, window: int):
        self.threshold, self.window = threshold, window
        self.fails: dict[str, deque] = {}

    def _recent(self, ip: str) -> deque:
        now = time.time()
        dq = self.fails.setdefault(ip, deque())
        while dq and now - dq[0] > self.window:
            dq.popleft()
        if not dq:
            self.fails.pop(ip, None)
        return dq

    def banned_for(self, ip: str) -> int:
        """Số giây còn bị chặn (0 = không bị chặn)."""
        dq = self._recent(ip)
        if len(dq) >= self.threshold:
            return max(1, int(self.window - (time.time() - dq[0])) + 1)
        return 0

    def record_failure(self, ip: str) -> None:
        if len(self.fails) > 20000:
            self.fails.clear()
        self.fails.setdefault(ip, deque()).append(time.time())

    def clear(self, ip: str) -> None:
        self.fails.pop(ip, None)


chat_limiter = RateLimiter([(config.RATE_CHAT_PER_MIN, 60), (config.RATE_CHAT_PER_HOUR, 3600)])
feedback_limiter = RateLimiter([(config.RATE_FEEDBACK_PER_HOUR, 3600)])
daily_chats = DailyCounter(config.GLOBAL_CHAT_PER_DAY)
answer_cache = TTLCache(config.CACHE_TTL, config.CACHE_MAX)
captcha_bans = CaptchaBans(config.CAPTCHA_BAN_THRESHOLD, config.CAPTCHA_BAN_WINDOW)


async def verify_recaptcha(client: httpx.AsyncClient, token: str | None, action: str, ip: str) -> tuple[bool, str]:
    """(ok, lý do). Chỉ gọi khi đã cấu hình RECAPTCHA_SECRET_KEY."""
    if not token:
        return False, "missing"
    try:
        r = await client.post(
            RECAPTCHA_VERIFY_URL,
            data={"secret": config.RECAPTCHA_SECRET_KEY, "response": token, "remoteip": ip},
            timeout=8,
        )
        d = r.json()
    except (httpx.HTTPError, ValueError):
        return False, "unreachable"
    if not d.get("success"):
        return False, "invalid"
    if d.get("action") != action:
        return False, "action"
    if float(d.get("score", 0)) < config.RECAPTCHA_MIN_SCORE:
        return False, "score"
    if config.RECAPTCHA_HOSTNAMES and d.get("hostname") not in config.RECAPTCHA_HOSTNAMES:
        return False, "hostname"
    return True, "ok"


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}
