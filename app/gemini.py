"""Client Gemini REST + xoay vòng API key."""
import asyncio
import os

import time

import httpx

from .config import GEMINI_FALLBACK_MODEL, GEMINI_MODEL, GEMINI_TIMEOUT, GEMINI_URL

# --------------------------------------------------------------------------- #
# Xoay vòng API key
# --------------------------------------------------------------------------- #


class KeyPool:
    """Round-robin có cooldown. 429 → nghỉ lâu, 5xx → nghỉ ngắn, 401/403 → loại."""

    def __init__(self, keys: list[str]):
        self.keys = keys
        self.cooldown_until = [0.0] * len(keys)
        self.dead = [False] * len(keys)
        self.cursor = 0

    def candidates(self) -> list[int]:
        """Thứ tự key nên thử, bắt đầu từ key kế tiếp; key đang nghỉ xếp cuối."""
        n = len(self.keys)
        now = time.time()
        order = [(self.cursor + i) % n for i in range(n)]
        order = [i for i in order if not self.dead[i]]
        ready = [i for i in order if self.cooldown_until[i] <= now]
        resting = sorted((i for i in order if i not in ready), key=lambda i: self.cooldown_until[i])
        if order:
            self.cursor = (order[0] + 1) % n
        return ready + resting

    def mark(self, idx: int, status: int) -> None:
        if status in (401, 403):
            self.dead[idx] = True
        elif status == 429:
            self.cooldown_until[idx] = time.time() + 60
        elif status >= 500:
            self.cooldown_until[idx] = time.time() + 5

    def status(self) -> dict:
        now = time.time()
        return {
            "total": len(self.keys),
            "dead": sum(self.dead),
            "resting": sum(1 for i, t in enumerate(self.cooldown_until) if t > now and not self.dead[i]),
        }


def _parse_keys() -> list[str]:
    raw = os.getenv("GEMINI_API_KEYS") or os.getenv("GEMINI_API_KEY") or ""
    return [k.strip() for k in raw.split(",") if k.strip()]


pool = KeyPool(_parse_keys())


class GeminiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


async def gemini_generate(client: httpx.AsyncClient, body: dict) -> dict:
    if not pool.keys:
        raise GeminiError(500, "Chưa cấu hình GEMINI_API_KEYS")
    models = [GEMINI_MODEL] + ([GEMINI_FALLBACK_MODEL] if GEMINI_FALLBACK_MODEL else [])
    last = GeminiError(503, "Không có key khả dụng")
    for model, attempt in [(m, a) for m in models for a in range(2)]:
        if attempt:  # cả vòng key đều lỗi tạm thời → chờ rồi thử lại cùng model
            if last.status not in (429, 503):
                continue
            await asyncio.sleep(3 * attempt)
        for idx in pool.candidates():
            try:
                r = await client.post(
                    GEMINI_URL.format(model=model),
                    json=body,
                    headers={"x-goog-api-key": pool.keys[idx], "Content-Type": "application/json"},
                    timeout=GEMINI_TIMEOUT,
                )
            except httpx.HTTPError as e:
                pool.mark(idx, 503)
                last = GeminiError(503, f"Lỗi mạng: {type(e).__name__}")
                print(f"[gemini] key#{idx + 1} model={model} -> network {type(e).__name__}")
                continue
            if r.status_code == 200:
                return r.json()
            pool.mark(idx, r.status_code)
            try:
                msg = r.json().get("error", {}).get("message", "")[:200]
            except ValueError:
                msg = ""
            print(f"[gemini] key#{idx + 1} model={model} -> {r.status_code} {msg}")  # không log giá trị key
            last = GeminiError(r.status_code, msg)
            if r.status_code == 400:  # lỗi request, đổi key vô ích
                raise last
    raise last

