"""FastAPI: /api/chat (Gemini + tools), /api/feedback, /api/health."""
import asyncio
import json
import os
import time
from datetime import datetime
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import config, security
from .gemini import GeminiError, gemini_generate
from .itinerary import extract_itinerary
from .prompt import SYSTEM_PROMPT
from .tools import TOOL_DECLARATIONS, TOOL_IMPL, norm

docs_on = config.DOCS_ENABLED
app = FastAPI(
    title="Cà Mau AI Guide",
    docs_url="/docs" if docs_on else None,
    redoc_url=None,
    openapi_url="/openapi.json" if docs_on else None,
)

STARTED_AT = time.monotonic()
chat_slots = asyncio.Semaphore(config.MAX_CONCURRENT_CHATS)
FEEDBACK_MAX_FILE_BYTES = 5 * 1024 * 1024


# --- Middleware (thêm trước CORS để CORS nằm ngoài cùng, lỗi 413/429 vẫn có header CORS) ---
@app.middleware("http")
async def limit_body_and_add_headers(request: Request, call_next):
    if request.method in ("POST", "PUT", "PATCH"):
        length = request.headers.get("content-length")
        if length is None:
            return JSONResponse({"detail": "Thiếu Content-Length."}, status_code=411)
        if not length.isdigit() or int(length) > config.MAX_BODY_BYTES:
            return JSONResponse({"detail": "Nội dung gửi lên quá lớn."}, status_code=413)
    response = await call_next(request)
    for k, v in security.SECURITY_HEADERS.items():
        response.headers.setdefault(k, v)
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_origin_regex=config.CORS_ORIGIN_REGEX,
    allow_credentials=False,
    allow_methods=["GET", "HEAD", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
    expose_headers=["X-Uptime"],
    max_age=600,
)


class Turn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    text: str = Field(max_length=1000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=config.MAX_MESSAGE_CHARS)
    language: str = Field(default="vi", max_length=8)
    history: list[Turn] = Field(default_factory=list, max_length=6)
    recaptcha_token: str | None = Field(default=None, max_length=4096)


class FeedbackRequest(BaseModel):
    user_message: str = Field(max_length=2000)
    ai_response: str = Field(max_length=8000)
    is_like: bool
    feedback_text: str = Field(max_length=1000)
    consent_given: bool
    recaptcha_token: str | None = Field(default=None, max_length=4096)


def too_many(retry_after: int, message: str) -> HTTPException:
    return HTTPException(status_code=429, detail=message, headers={"Retry-After": str(retry_after)})


async def require_recaptcha(token: str | None, action: str, ip: str) -> None:
    if not (config.RECAPTCHA_SECRET_KEY and config.RECAPTCHA_SITE_KEY):  # chưa cấu hình đủ → bỏ qua
        return
    ban = security.captcha_bans.banned_for(ip)
    if ban:
        raise too_many(ban, "Quá nhiều lần xác minh thất bại, vui lòng thử lại sau.")
    async with httpx.AsyncClient() as client:
        ok, reason = await security.verify_recaptcha(client, token, action, ip)
    if ok:
        security.captcha_bans.clear(ip)
        return
    if reason == "unreachable":  # Google lỗi tạm thời: cho qua (fail-open), các lớp giới hạn khác vẫn chặn lạm dụng
        print(f"[recaptcha] không liên lạc được Google, cho qua ip={ip}")
        return
    security.captcha_bans.record_failure(ip)
    print(f"[recaptcha] từ chối ({reason}) ip={ip}")
    raise HTTPException(status_code=403, detail="Xác minh bảo mật thất bại, vui lòng tải lại trang và thử lại.")


# Health check chỉ trả tối thiểu (UptimeRobot dùng HEAD hoặc GET); không lộ model/số key.
# X-Uptime (giây từ lúc tiến trình khởi động) để trang hiện "online bao lâu" bằng HEAD, không cần body.
@app.api_route("/api/health", methods=["GET", "HEAD"])
def health_check(response: Response):
    response.headers["X-Uptime"] = str(int(time.monotonic() - STARTED_AT))
    response.headers["Cache-Control"] = "no-store"
    return {"status": "ok"}


# Frontend lấy site key (công khai) từ đây; trống = reCAPTCHA đang tắt.
@app.get("/api/config")
def public_config():
    enabled = bool(config.RECAPTCHA_SECRET_KEY and config.RECAPTCHA_SITE_KEY)
    return {"recaptcha_site_key": config.RECAPTCHA_SITE_KEY if enabled else ""}


LANG_NAMES = {"en": "English"}

MSG = {
    "vi": {
        "blocked": "Xin lỗi, tôi không thể trả lời câu hỏi này.",
        "nodata": "Xin lỗi, tôi chưa có thông tin về vấn đề này trong cơ sở dữ liệu.",
        "itin_fail": "Xin lỗi, lịch trình chưa tạo xong. Bạn thử hỏi lại hoặc rút ngắn số ngày nhé.",
        "unfinished": "Xin lỗi, tôi chưa thể hoàn tất câu trả lời. Bạn thử hỏi lại nhé.",
    },
    "en": {
        "blocked": "Sorry, I can't answer this question.",
        "nodata": "Sorry, I don't have information about this in my database.",
        "itin_fail": "Sorry, the itinerary wasn't completed. Please try again or ask for fewer days.",
        "unfinished": "Sorry, I couldn't finish the answer. Please try again.",
    },
}


def language_directive(language: str) -> str:
    """Ép model trả lời (kể cả mọi chuỗi trong khối itinerary) bằng ngôn ngữ giao diện đang chọn."""
    name = LANG_NAMES.get(language)
    if not name:
        return ""
    return (
        f"\n\nNGÔN NGỮ BẮT BUỘC: người dùng đang dùng giao diện {name}. Viết TOÀN BỘ câu trả lời bằng {name}, kể cả khối ```itinerary: "
        f'dịch sang {name} các trường "tieu_de", "chu_de", "ghi_chu", "mo_ta" (không để sót tiếng Việt). '
        'Chỉ giữ nguyên tiếng Việt ở tên riêng của cơ sở/địa danh ("ten", "dia_chi"), các khóa JSON và giá trị "buoi"/"loai". '
        f"Dữ liệu công cụ bằng tiếng Việt thì tự dịch nội dung sang {name} khi trả lời; "
        f"câu từ chối/không có thông tin ở quy tắc 3 cũng nói bằng {name}."
    )


async def run_chat(contents: list[dict[str, Any]], language: str = "vi") -> tuple[dict, bool]:
    """Chạy vòng hội thoại Gemini + công cụ. Trả (kết quả, có_thể_cache)."""
    tools_used: list[str] = []
    msg = MSG.get(language, MSG["vi"])
    system_text = SYSTEM_PROMPT + language_directive(language)
    async with httpx.AsyncClient() as client:
        for round_no in range(config.MAX_TOOL_ROUNDS + 1):
            body: dict[str, Any] = {
                "systemInstruction": {"parts": [{"text": system_text}]},
                "contents": contents,
                "generationConfig": {"temperature": 0.3, "maxOutputTokens": 8192},  # lịch trình dài hơn câu trả lời thường
            }
            if round_no < config.MAX_TOOL_ROUNDS:  # vòng cuối: bắt buộc trả lời bằng chữ
                body["tools"] = [{"functionDeclarations": TOOL_DECLARATIONS}]
            data = await gemini_generate(client, body)

            cands = data.get("candidates") or []
            if not cands or "content" not in cands[0]:
                reason = (data.get("promptFeedback") or {}).get("blockReason") or (cands[0].get("finishReason") if cands else "EMPTY")
                return {"response": msg["blocked"], "note": reason}, False
            content = cands[0]["content"]
            parts = content.get("parts", [])
            calls = [p["functionCall"] for p in parts if "functionCall" in p]

            if not calls:
                text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
                if not text:
                    return {"response": msg["nodata"], "tools_used": tools_used}, False
                text, itinerary = extract_itinerary(text)
                if itinerary:
                    return {"response": text, "itinerary": itinerary, "tools_used": tools_used}, True
                if "```itinerary" in text:  # khối bị cắt (MAX_TOKENS) hoặc JSON hỏng: không hiện JSON thô
                    text = text.split("```itinerary")[0].strip() + "\n\n" + msg["itin_fail"]
                    return {"response": text.strip(), "tools_used": tools_used}, False
                return {"response": text, "tools_used": tools_used}, True

            contents.append(content)  # giữ nguyên parts (kể cả thought signature)
            responses = []
            for c in calls:
                name, args = c.get("name", ""), c.get("args") or {}
                tools_used.append(name)
                fn = TOOL_IMPL.get(name)
                try:
                    result = fn(**args) if fn else {"loi": f"Công cụ {name} không tồn tại"}
                except Exception as e:  # tham số sai từ model → báo lại để nó tự sửa
                    result = {"loi": f"{type(e).__name__}: {e}"}
                responses.append({"functionResponse": {"name": name, "response": {"result": result}}})
            contents.append({"role": "user", "parts": responses})
    return {"response": msg["unfinished"], "tools_used": tools_used}, False


@app.post("/api/chat")
async def chat(request: ChatRequest, http: Request):
    ip = security.client_ip(http)

    # 1) Giới hạn theo IP (rẻ nhất, làm trước)
    wait = security.chat_limiter.check(ip)
    if wait:
        raise too_many(wait, "Bạn hỏi quá nhanh, vui lòng thử lại sau ít phút.")

    # 2) reCAPTCHA v3
    await require_recaptcha(request.recaptcha_token, "chat", ip)

    # 3) Cache câu hỏi lặp (chỉ khi không có lịch sử) — không tốn key, không tính vào trần ngày
    cache_key = None
    if not request.history:
        cache_key = f"{request.language}|{norm(request.message)}"
        hit = security.answer_cache.get(cache_key)
        if hit:
            return {**hit, "cached": True}

    # 4) Trần tổng mỗi ngày để không cạn quota key
    if not security.daily_chats.take():
        raise HTTPException(status_code=503, detail="Hệ thống đã đạt giới hạn hôm nay, vui lòng quay lại sau.", headers={"Retry-After": "3600"})

    contents: list[dict[str, Any]] = [
        {"role": "model" if t.role == "assistant" else "user", "parts": [{"text": t.text}]} for t in request.history
    ]
    contents.append({"role": "user", "parts": [{"text": request.message}]})

    # 5) Giới hạn số request gọi Gemini đồng thời
    try:
        await asyncio.wait_for(chat_slots.acquire(), timeout=config.QUEUE_WAIT_SECONDS)
    except asyncio.TimeoutError:
        raise HTTPException(status_code=503, detail="Máy chủ đang bận, vui lòng thử lại sau ít giây.", headers={"Retry-After": "10"})
    try:
        result, cacheable = await run_chat(contents, request.language)
    except GeminiError as e:
        print(f"LỖI GEMINI: {e.status} {e}")
        if e.status in (429, 503):
            raise HTTPException(status_code=503, detail="AI đang quá tải, vui lòng thử lại sau ít giây.", headers={"Retry-After": "10"})
        raise HTTPException(status_code=502, detail="Dịch vụ AI tạm thời không khả dụng.")
    finally:
        chat_slots.release()

    if cache_key and cacheable:
        security.answer_cache.set(cache_key, result)
    return result


@app.post("/api/feedback")
async def submit_feedback(request: FeedbackRequest, http: Request):
    ip = security.client_ip(http)
    wait = security.feedback_limiter.check(ip)
    if wait:
        raise too_many(wait, "Bạn gửi đánh giá quá nhiều, vui lòng thử lại sau.")
    await require_recaptcha(request.recaptcha_token, "feedback", ip)
    if request.consent_given:
        try:
            if os.path.exists(config.TELEMETRY_PATH) and os.path.getsize(config.TELEMETRY_PATH) > FEEDBACK_MAX_FILE_BYTES:
                raise HTTPException(status_code=503, detail="Tạm thời không nhận thêm đánh giá.")
            feedback_data = {
                "timestamp": datetime.now().isoformat(),
                "user_message": request.user_message,
                "ai_response": request.ai_response,
                "rating": "LIKE" if request.is_like else "DISLIKE",
                "user_feedback": request.feedback_text,
            }
            with open(config.TELEMETRY_PATH, "a", encoding="utf-8") as f:
                f.write(json.dumps(feedback_data, ensure_ascii=False) + "\n")
        except HTTPException:
            raise
        except OSError:
            raise HTTPException(status_code=500, detail="Không lưu được đánh giá.")
    return {"status": "success", "message": "Đã ghi nhận đóng góp"}
