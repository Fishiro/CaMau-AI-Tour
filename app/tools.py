"""Dữ liệu địa phương chuẩn hóa + các công cụ để Gemini gọi (function calling).
Dữ liệu sinh bởi scripts/build_knowledge.py từ rag_data_input/: data/places.jsonl và data/knowledge.jsonl."""
import json
import math

from .config import DATA_DIR
from .text import norm

# --------------------------------------------------------------------------- #
# Dữ liệu địa phương + công cụ truy vấn
# --------------------------------------------------------------------------- #


def _read_jsonl(name: str) -> list[dict]:
    path = DATA_DIR / name
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict):
            rows.append(r)
    return rows


def _load_places() -> list[dict]:
    rows = _read_jsonl("places.jsonl")
    for r in rows:
        r["_name"] = norm(r["ten_co_so"])
        r["_all"] = norm(" ".join([r["ten_co_so"], r["loai_hinh_chuan"], r["loai_hinh_goc"], r["xa_phuong"], r["dia_chi"], r["mo_ta"]]))
        r["_cat"] = norm(r["loai_hinh_chuan"])
        r["_area"] = norm(r["xa_phuong"])
    return rows


def render_chunk(r: dict) -> str:
    """Một dòng knowledge.jsonl → đoạn văn trả cho Gemini: tiêu đề | mục (nhãn thận trọng): nội dung (Nguồn: tối đa 3 URL, ngày đăng).
    URL ở cuối nên nếu đoạn bị cắt ở 1200 ký tự thì mất nguồn phụ trước, không mất nội dung."""
    head = " | ".join(x for x in (r.get("title"), r.get("section")) if x)
    if r.get("label"):
        head += f" ({r['label']})"
    sep = " " if r.get("kind") == "qa" else ": "  # hỏi-đáp: câu hỏi rồi trả lời
    out = f"{head}{sep}{r['text']}" if head else r["text"]
    tail = "; ".join((r.get("sources") or [])[:3])
    if r.get("published"):
        tail = f"{tail}, đăng {r['published']}" if tail else f"đăng {r['published']}"
    return f"{out} (Nguồn: {tail})" if tail else out


def _load_chunks() -> list[dict]:
    # ref: tri thức chuẩn có nguồn (hỏi-đáp kiểm chứng, cổng chính thống, báo cáo, dữ kiện) được ưu tiên nhẹ khi tra cứu
    return [{"text": render_chunk(r), "_n": norm(f"{r.get('title', '')} {r.get('section', '')} {r['text']}"), "ref": bool(r.get("ref"))}
            for r in _read_jsonl("knowledge.jsonl") if r.get("text")]


PLACES = _load_places()
CHUNKS = _load_chunks()
PLACES_BY_ID = {p["id"]: p for p in PLACES}
CATEGORIES = sorted({p["loai_hinh_chuan"] for p in PLACES})
AREAS = sorted({p["xa_phuong"] for p in PLACES})


def _public(p: dict, full: bool = False) -> dict:
    out = {
        "id": p["id"],
        "ten": p["ten_co_so"],
        "loai_hinh": p["loai_hinh_chuan"],
        "khu_vuc": p["xa_phuong"],
        "dia_chi": p["dia_chi"],
        "sdt": p["sdt"],
        "do_day_du": p["do_day_du"],
    }
    mo_ta = p["mo_ta"]
    out["mo_ta"] = mo_ta if full or len(mo_ta) <= 300 else mo_ta[:300] + "…"
    return out


def _score(tokens: list[str], p: dict) -> int:
    return sum(3 * (t in p["_name"]) + (t in p["_all"]) for t in tokens)


def tool_search_places(query: str = "", category: str = "", area: str = "", limit: int = 8) -> dict:
    limit = max(1, min(int(limit or 8), 15))
    cat, ar = norm(category), norm(area)
    tokens = [t for t in norm(query).split() if len(t) > 1]
    hits = []
    for p in PLACES:
        if cat and cat not in p["_cat"]:
            continue
        if ar and ar not in p["_area"]:
            continue
        s = _score(tokens, p) if tokens else 1
        if tokens and s == 0:
            continue
        # ưu tiên bản ghi đầy đủ thông tin
        hits.append((s, int(p["do_day_du"][:1] or 0), p))
    hits.sort(key=lambda x: (-x[0], -x[1]))
    return {"tong_so_khop": len(hits), "ket_qua": [_public(p) for _, _, p in hits[:limit]]}


def tool_get_place(id: str) -> dict:
    p = PLACES_BY_ID.get(id.strip().upper())
    return _public(p, full=True) if p else {"loi": f"Không có cơ sở với id {id}"}


def tool_list_filters() -> dict:
    return {"loai_hinh": CATEGORIES, "khu_vuc": AREAS, "tong_so_co_so": len(PLACES)}


def _idf_table() -> dict[str, float]:
    df: dict[str, int] = {}
    for c in CHUNKS:
        c["_w"] = set(c["_n"].split())
        c["_p"] = f" {c['_n']} "
        for w in c["_w"]:
            df[w] = df.get(w, 0) + 1
    n = len(CHUNKS) or 1
    return {w: math.log((n + 1) / (d + 0.5)) for w, d in df.items()}


IDF = _idf_table()


def tool_search_knowledge(query: str, limit: int = 4) -> dict:
    limit = max(1, min(int(limit or 4), 8))
    tokens = [t for t in norm(query).split() if len(t) > 1]
    if not tokens:
        return {"ket_qua": []}
    # Khớp nguyên từ, từ hiếm nặng ký hơn (IDF); cộng thêm khi khớp cụm 2 từ liền nhau ("dan so", "san bay")
    weights = [IDF.get(t, 0.0) for t in tokens]
    total = sum(weights) or 1.0
    bigrams = [f" {a} {b} " for a, b in zip(tokens, tokens[1:])]
    scored = []
    for c in CHUNKS:
        s = sum(w for t, w in zip(tokens, weights) if t in c["_w"])
        if s:
            s = s / total + 0.15 * sum(bg in c["_p"] for bg in bigrams) / max(len(bigrams), 1)
            scored.append((s + (0.05 if c.get("ref") else 0), c["text"]))
    scored.sort(key=lambda x: -x[0])
    return {"ket_qua": [t[:1200] for _, t in scored[:limit]]}


TOOL_IMPL = {
    "search_places": tool_search_places,
    "get_place": tool_get_place,
    "list_filters": tool_list_filters,
    "search_knowledge": tool_search_knowledge,
}

TOOL_DECLARATIONS = [
    {
        "name": "search_places",
        "description": "Tìm cơ sở/địa điểm ở Cà Mau (quán ăn, cà phê, lưu trú, điểm tham quan, chợ, khu sinh thái, vui chơi) "
        "trong dữ liệu địa phương đã chuẩn hóa. Dùng khi người dùng hỏi về địa điểm, ăn gì ở đâu, nơi ở, tham quan.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Từ khóa: tên quán, món ăn, đặc điểm. Có thể để trống nếu chỉ lọc."},
                "category": {"type": "string", "description": "Loại hình. Gọi list_filters để biết giá trị hợp lệ."},
                "area": {"type": "string", "description": "Xã/phường, ví dụ 'Đất Mũi', 'An Xuyên'."},
                "limit": {"type": "integer", "description": "Số kết quả tối đa (mặc định 8, tối đa 15)."},
            },
        },
    },
    {
        "name": "get_place",
        "description": "Lấy đầy đủ thông tin một cơ sở theo id (ví dụ CM0002) sau khi đã tìm bằng search_places.",
        "parameters": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]},
    },
    {
        "name": "list_filters",
        "description": "Liệt kê các loại hình và khu vực (xã/phường) có trong dữ liệu, để chọn bộ lọc cho search_places.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "search_knowledge",
        "description": "Tìm trong kho bài viết/tư liệu: tin tức, số liệu, sự kiện, lễ hội, phong tục, ẩm thực, lịch sử, di tích, giới thiệu chi tiết khu du lịch (vd Cà Mau-ECO), "
        "hành chính và sáp nhập Bạc Liêu - Cà Mau, số liệu kinh tế - xã hội (dân số, GRDP, ngân sách, đầu tư, thủy sản, điện gió, cao tốc, sân bay, cảng, y tế, giáo dục, môi trường). "
        "Dùng cho câu hỏi kiến thức và khi search_places không có kết quả phù hợp.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}},
            "required": ["query"],
        },
    },
]
