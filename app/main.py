"""FastAPI: /api/chat (Gemini + tools), /api/feedback, /api/health."""
import json
from datetime import datetime
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .config import CORS_ORIGIN_REGEX, CORS_ORIGINS, GEMINI_MODEL, MAX_TOOL_ROUNDS, TELEMETRY_PATH
from .gemini import GeminiError, gemini_generate, pool
from .prompt import SYSTEM_PROMPT
from .tools import CHUNKS, PLACES, TOOL_DECLARATIONS, TOOL_IMPL


app = FastAPI(title="Cà Mau AI Guide")

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_origin_regex=CORS_ORIGIN_REGEX,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


class Turn(BaseModel):
    role: str  # "user" | "assistant"
    text: str = Field(max_length=4000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    language: str = "vi"
    history: list[Turn] = Field(default_factory=list, max_length=20)


class FeedbackRequest(BaseModel):
    user_message: str
    ai_response: str
    is_like: bool
    feedback_text: str
    consent_given: bool


@app.get("/api/health")
def health_check():
    return {"status": "ok", "model": GEMINI_MODEL, "keys": pool.status(), "places": len(PLACES), "chunks": len(CHUNKS)}


@app.post("/api/chat")
async def chat(request: ChatRequest):
    contents: list[dict[str, Any]] = [
        {"role": "model" if t.role == "assistant" else "user", "parts": [{"text": t.text}]} for t in request.history[-10:]
    ]
    contents.append({"role": "user", "parts": [{"text": request.message}]})
    tools_used: list[str] = []

    try:
        async with httpx.AsyncClient() as client:
            for round_no in range(MAX_TOOL_ROUNDS + 1):
                body: dict[str, Any] = {
                    "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                    "contents": contents,
                    "generationConfig": {"temperature": 0.3},
                }
                if round_no < MAX_TOOL_ROUNDS:  # vòng cuối: bắt buộc trả lời bằng chữ
                    body["tools"] = [{"functionDeclarations": TOOL_DECLARATIONS}]
                data = await gemini_generate(client, body)

                cands = data.get("candidates") or []
                if not cands or "content" not in cands[0]:
                    reason = (data.get("promptFeedback") or {}).get("blockReason") or (cands[0].get("finishReason") if cands else "EMPTY")
                    return {"response": "Xin lỗi, tôi không thể trả lời câu hỏi này.", "note": reason}
                content = cands[0]["content"]
                parts = content.get("parts", [])
                calls = [p["functionCall"] for p in parts if "functionCall" in p]

                if not calls:
                    text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
                    return {"response": text or "Xin lỗi, tôi chưa có thông tin về vấn đề này trong cơ sở dữ liệu.", "tools_used": tools_used}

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
            return {"response": "Xin lỗi, tôi chưa thể hoàn tất câu trả lời. Bạn thử hỏi lại nhé.", "tools_used": tools_used}
    except GeminiError as e:
        print(f"LỖI GEMINI: {e.status} {e}")
        if e.status in (429, 503):
            raise HTTPException(status_code=503, detail="AI đang quá tải, vui lòng thử lại sau ít giây.")
        raise HTTPException(status_code=502, detail="Dịch vụ AI tạm thời không khả dụng.")


@app.post("/api/feedback")
def submit_feedback(request: FeedbackRequest):
    try:
        if request.consent_given:
            feedback_data = {
                "timestamp": datetime.now().isoformat(),
                "user_message": request.user_message,
                "ai_response": request.ai_response,
                "rating": "LIKE" if request.is_like else "DISLIKE",
                "user_feedback": request.feedback_text,
            }
            with open(TELEMETRY_PATH, "a", encoding="utf-8") as f:
                f.write(json.dumps(feedback_data, ensure_ascii=False) + "\n")
        return {"status": "success", "message": "Đã ghi nhận đóng góp"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
