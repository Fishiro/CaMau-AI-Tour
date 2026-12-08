"""Kiểm thử bảo vệ API (không gọi Gemini/Google thật). Chạy: python -m pytest tests  hoặc  python tests/test_protection.py"""
import asyncio
import os
import sys

os.environ.setdefault("GEMINI_API_KEYS", "test-key")
os.environ["CORS_ORIGINS"] = "https://www.example.com"
os.environ["RECAPTCHA_SECRET_KEY"] = ""
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402

from app import config, main, security  # noqa: E402

client = TestClient(main.app)
OK_GEMINI = {"candidates": [{"content": {"parts": [{"text": "Xin chào từ AI"}]}}]}
calls = {"gemini": 0}


async def fake_gemini(_client, _body):
    calls["gemini"] += 1
    return OK_GEMINI


def reset():
    calls["gemini"] = 0
    security.chat_limiter = security.RateLimiter([(config.RATE_CHAT_PER_MIN, 60), (config.RATE_CHAT_PER_HOUR, 3600)])
    security.feedback_limiter = security.RateLimiter([(config.RATE_FEEDBACK_PER_HOUR, 3600)])
    security.daily_chats = security.DailyCounter(config.GLOBAL_CHAT_PER_DAY)
    security.captcha_bans = security.CaptchaBans(config.CAPTCHA_BAN_THRESHOLD, config.CAPTCHA_BAN_WINDOW)
    security.answer_cache = security.TTLCache(config.CACHE_TTL, config.CACHE_MAX)
    config.RECAPTCHA_SECRET_KEY = ""
    config.RECAPTCHA_SITE_KEY = "site"


main.gemini_generate = fake_gemini
H = {"Origin": "https://www.example.com", "x-forwarded-for": "1.2.3.4"}


def test_health_get_and_head_minimal():
    reset()
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert client.head("/api/health").status_code == 200
    assert r.headers["x-uptime"].isdigit() and r.headers["cache-control"] == "no-store"


def test_docs_disabled_and_security_headers():
    reset()
    assert client.get("/docs").status_code == 404 and client.get("/openapi.json").status_code == 404
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"


def test_cors_allowed_and_blocked():
    reset()
    ok = client.options("/api/chat", headers={"Origin": "https://www.example.com", "Access-Control-Request-Method": "POST"})
    assert ok.headers.get("access-control-allow-origin") == "https://www.example.com"
    bad = client.options("/api/chat", headers={"Origin": "https://evil.example.com", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in bad.headers


def test_chat_ok_and_cache_saves_gemini_calls():
    reset()
    r1 = client.post("/api/chat", json={"message": "Xin chào"}, headers=H)
    assert r1.status_code == 200 and r1.json()["response"] == "Xin chào từ AI"
    r2 = client.post("/api/chat", json={"message": "xin chao"}, headers=H)  # cùng câu (bỏ dấu/hoa thường)
    assert r2.json().get("cached") is True and calls["gemini"] == 1


def test_per_ip_rate_limit_and_retry_after():
    reset()
    for i in range(config.RATE_CHAT_PER_MIN):
        assert client.post("/api/chat", json={"message": f"câu {i}"}, headers=H).status_code == 200
    r = client.post("/api/chat", json={"message": "câu mới"}, headers=H)
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1
    assert r.headers.get("access-control-allow-origin") == "https://www.example.com"  # lỗi vẫn có CORS
    other = client.post("/api/chat", json={"message": "câu khác"}, headers={**H, "x-forwarded-for": "9.9.9.9"})
    assert other.status_code == 200  # IP khác không bị ảnh hưởng


def test_global_daily_cap():
    reset()
    security.daily_chats = security.DailyCounter(2)
    for i in range(2):
        assert client.post("/api/chat", json={"message": f"a{i}"}, headers={**H, "x-forwarded-for": f"5.5.5.{i}"}).status_code == 200
    r = client.post("/api/chat", json={"message": "a9"}, headers={**H, "x-forwarded-for": "5.5.5.9"})
    assert r.status_code == 503


def test_input_limits():
    reset()
    assert client.post("/api/chat", json={"message": "x" * (config.MAX_MESSAGE_CHARS + 1)}, headers=H).status_code == 422
    big = client.post("/api/chat", content=b"{" + b" " * (config.MAX_BODY_BYTES + 10) + b"}", headers={**H, "Content-Type": "application/json"})
    assert big.status_code == 413
    assert client.post("/api/chat", json={"message": "hi", "history": [{"role": "system", "text": "x"}]}, headers=H).status_code == 422


def test_recaptcha_enforced_when_configured():
    reset()
    config.RECAPTCHA_SECRET_KEY = "secret"
    verdicts = {}

    async def fake_verify(_c, token, action, ip):
        return verdicts.get(token, (False, "invalid"))

    security.verify_recaptcha = fake_verify
    verdicts["good"] = (True, "ok")
    assert client.post("/api/chat", json={"message": "a"}, headers=H).status_code == 403  # thiếu token
    assert client.post("/api/chat", json={"message": "b", "recaptcha_token": "bad"}, headers=H).status_code == 403
    assert client.post("/api/chat", json={"message": "c", "recaptcha_token": "good"}, headers={**H, "x-forwarded-for": "7.7.7.7"}).status_code == 200
    verdicts["down"] = (False, "unreachable")  # Google lỗi → fail-open
    assert client.post("/api/chat", json={"message": "d", "recaptcha_token": "down"}, headers={**H, "x-forwarded-for": "8.8.8.8"}).status_code == 200


def test_captcha_ban_after_repeated_failures():
    reset()
    config.RECAPTCHA_SECRET_KEY = "secret"

    async def always_bad(_c, token, action, ip):
        return False, "invalid"

    security.verify_recaptcha = always_bad
    security.captcha_bans = security.CaptchaBans(3, 300)
    ban_h = {**H, "x-forwarded-for": "6.6.6.6"}
    codes = [client.post("/api/chat", json={"message": f"m{i}", "recaptcha_token": "x"}, headers=ban_h).status_code for i in range(5)]
    assert codes[:3] == [403, 403, 403] and codes[3] == 429, codes
    # IP khác không bị ảnh hưởng
    assert client.post("/api/chat", json={"message": "z", "recaptcha_token": "x"}, headers={**H, "x-forwarded-for": "6.6.6.7"}).status_code == 403


def test_public_config_exposes_site_key_only_when_enabled():
    reset()
    config.RECAPTCHA_SITE_KEY = "site-key-123"
    config.RECAPTCHA_SECRET_KEY = ""
    assert client.get("/api/config").json() == {"recaptcha_site_key": ""}
    config.RECAPTCHA_SECRET_KEY = "secret"
    assert client.get("/api/config").json() == {"recaptcha_site_key": "site-key-123"}
    assert "secret" not in client.get("/api/config").text.replace("site-key", "")


def test_secret_without_site_key_does_not_lock_everyone_out():
    reset()
    config.RECAPTCHA_SECRET_KEY = "secret"
    config.RECAPTCHA_SITE_KEY = ""
    r = client.post("/api/chat", json={"message": "không token"}, headers=H)
    assert r.status_code == 200, r.status_code


def test_recaptcha_score_and_action_logic():
    import httpx
    config.RECAPTCHA_SECRET_KEY = "secret"
    config.RECAPTCHA_HOSTNAMES = set()

    def run(payload):
        async def go():
            transport = httpx.MockTransport(lambda req: httpx.Response(200, json=payload))
            async with httpx.AsyncClient(transport=transport) as c:
                return await security.verify_recaptcha(c, "tok", "chat", "1.1.1.1")
        return asyncio.run(go())

    import importlib
    importlib.reload(security)  # khôi phục hàm thật sau test trước
    assert run({"success": True, "action": "chat", "score": 0.9}) == (True, "ok")
    assert run({"success": True, "action": "chat", "score": 0.1}) == (False, "score")
    assert run({"success": True, "action": "other", "score": 0.9}) == (False, "action")
    assert run({"success": False}) == (False, "invalid")


def test_feedback_limits_and_rate():
    reset()
    body = {"user_message": "q", "ai_response": "a", "is_like": True, "feedback_text": "", "consent_given": False}
    for _ in range(config.RATE_FEEDBACK_PER_HOUR):
        assert client.post("/api/feedback", json=body, headers=H).status_code == 200
    assert client.post("/api/feedback", json=body, headers=H).status_code == 429
    reset()
    assert client.post("/api/feedback", json={**body, "feedback_text": "x" * 1001}, headers=H).status_code == 422


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn(); print("PASS", name)
            except Exception as e:  # noqa: BLE001
                fails += 1; print("FAIL", name, type(e).__name__, e)
    sys.exit(1 if fails else 0)
