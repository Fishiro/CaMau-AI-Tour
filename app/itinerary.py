"""Tách khối ```itinerary (JSON) khỏi câu trả lời của model, kiểm tra và đối chiếu với dữ liệu địa phương."""
import json
import re

from .tools import PLACES_BY_ID

BLOCK_RE = re.compile(r"```itinerary\s*(.*?)```", re.DOTALL)
BUOI = ("sang", "trua", "chieu", "toi")
LOAI = ("tham_quan", "an_uong", "luu_tru", "di_chuyen")
MAX_DAYS = 7
MAX_ACTIVITIES = 12


def _s(v, limit: int) -> str:
    s = "" if v is None else str(v).strip()
    return s if len(s) <= limit else s[:limit] + "…"


def _activity(a) -> dict | None:
    if not isinstance(a, dict):
        return None
    pid = _s(a.get("id"), 20).upper()
    out = {
        "buoi": a.get("buoi") if a.get("buoi") in BUOI else "",
        "loai": a.get("loai") if a.get("loai") in LOAI else "tham_quan",
        "ten": _s(a.get("ten"), 120),
        "dia_chi": _s(a.get("dia_chi"), 200),
        "sdt": "",
        "mo_ta": _s(a.get("mo_ta"), 300),
        "id": "",
        "khu_vuc": "",
    }
    if pid:
        p = PLACES_BY_ID.get(pid)
        if not p:  # id không có trong dữ liệu → nhiều khả năng là bịa, bỏ
            return None
        # Tên/địa chỉ/SĐT luôn lấy từ dữ liệu thật, không tin bản model viết lại
        out.update(id=pid, ten=p["ten_co_so"], dia_chi=p["dia_chi"], sdt=p["sdt"], khu_vuc=p["xa_phuong"])
    return out if out["ten"] else None


def _validate(data) -> dict | None:
    if not isinstance(data, dict) or not isinstance(data.get("ngay"), list):
        return None
    days = []
    for i, d in enumerate(data["ngay"][:MAX_DAYS], start=1):
        if not isinstance(d, dict) or not isinstance(d.get("hoat_dong"), list):
            continue
        acts = [a for a in map(_activity, d["hoat_dong"][:MAX_ACTIVITIES]) if a]
        if acts:
            days.append({"ngay": i, "chu_de": _s(d.get("chu_de"), 120), "hoat_dong": acts})
    if not days:
        return None
    notes = data.get("ghi_chu") if isinstance(data.get("ghi_chu"), list) else []
    return {
        "tieu_de": _s(data.get("tieu_de"), 150),
        "so_ngay": len(days),
        "ghi_chu": [_s(n, 300) for n in notes[:6] if str(n).strip()],
        "ngay": days,
    }


def extract_itinerary(text: str) -> tuple[str, dict | None]:
    """Trả (text đã bỏ khối, lịch trình hoặc None). JSON hỏng → giữ nguyên text để frontend hiện markdown."""
    m = BLOCK_RE.search(text or "")
    if not m:
        return text, None
    try:
        itinerary = _validate(json.loads(m.group(1)))
    except ValueError:
        return text, None
    if not itinerary:
        return text, None
    return (text[: m.start()] + text[m.end():]).strip(), itinerary
