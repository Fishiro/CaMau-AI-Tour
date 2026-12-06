"""Kiểm thử tách/kiểm tra lịch trình (không gọi Gemini thật). Chạy: python -m pytest tests"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.itinerary import extract_itinerary  # noqa: E402
from app.tools import PLACES  # noqa: E402

REAL = PLACES[0]


def wrap(obj) -> str:
    return "Đây là lịch trình gợi ý.\n```itinerary\n" + json.dumps(obj, ensure_ascii=False) + "\n```"


def plan(*acts):
    return {"tieu_de": "Cà Mau 1 ngày", "so_ngay": 1, "ghi_chu": ["Xuất phát từ TP. Cà Mau"],
            "ngay": [{"ngay": 1, "chu_de": "Đất Mũi", "hoat_dong": list(acts)}]}


def test_valid_block_is_extracted_and_overridden_from_data():
    text, it = extract_itinerary(wrap(plan(
        {"buoi": "trua", "loai": "an_uong", "ten": "Tên model viết sai", "dia_chi": "x", "sdt": "0000", "mo_ta": "Ngon", "id": REAL["id"].lower()},
        {"buoi": "sang", "loai": "tham_quan", "ten": "Mũi Cà Mau", "sdt": "0123", "mo_ta": "Cực Nam", "id": ""},
    )))
    assert text == "Đây là lịch trình gợi ý."
    acts = it["ngay"][0]["hoat_dong"]
    assert acts[0]["ten"] == REAL["ten_co_so"] and acts[0]["sdt"] == REAL["sdt"] and acts[0]["id"] == REAL["id"]
    assert acts[0]["khu_vuc"] == REAL["xa_phuong"] and acts[1]["khu_vuc"] == ""
    assert acts[1]["ten"] == "Mũi Cà Mau" and acts[1]["sdt"] == ""  # không có id → không giữ SĐT model tự viết
    assert it["so_ngay"] == 1 and it["ghi_chu"] == ["Xuất phát từ TP. Cà Mau"]


def test_unknown_id_is_dropped():
    _, it = extract_itinerary(wrap(plan(
        {"buoi": "toi", "loai": "luu_tru", "ten": "Khách sạn bịa", "id": "CM9999999"},
        {"buoi": "sang", "loai": "tham_quan", "ten": "Mũi Cà Mau", "id": ""},
    )))
    assert [a["ten"] for a in it["ngay"][0]["hoat_dong"]] == ["Mũi Cà Mau"]


def test_invalid_enums_are_normalized():
    _, it = extract_itinerary(wrap(plan({"buoi": "dem", "loai": "khac", "ten": "Chợ nổi"})))
    a = it["ngay"][0]["hoat_dong"][0]
    assert a["buoi"] == "" and a["loai"] == "tham_quan"


def test_broken_json_keeps_original_text():
    raw = "Lịch trình:\n```itinerary\n{\"ngay\": [ \n```"
    assert extract_itinerary(raw) == (raw, None)


def test_text_without_block_unchanged():
    assert extract_itinerary("Quán cua ngon ở Cà Mau...") == ("Quán cua ngon ở Cà Mau...", None)


def test_all_activities_invalid_returns_none():
    raw = wrap(plan({"ten": "Bịa", "id": "XX1"}))
    assert extract_itinerary(raw) == (raw, None)


def test_days_are_capped():
    obj = plan({"ten": "Mũi Cà Mau"})
    obj["ngay"] = obj["ngay"] * 10
    _, it = extract_itinerary(wrap(obj))
    assert it["so_ngay"] == 7 and [d["ngay"] for d in it["ngay"]] == list(range(1, 8))
