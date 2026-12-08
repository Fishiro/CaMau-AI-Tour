"""Chuẩn hóa chữ tiếng Việt dùng chung cho tra cứu (app/tools.py) và dựng dữ liệu (scripts/build_knowledge.py)."""
import re
import unicodedata


def norm(s: str) -> str:
    s = unicodedata.normalize("NFD", (s or "").lower().replace("đ", "d").replace("ð", "d"))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", s)).strip()
