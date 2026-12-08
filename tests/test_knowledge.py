"""Kiểm thử dựng dữ liệu (scripts/build_knowledge.py) và tra cứu tri thức. Chạy: python -m pytest tests"""
import json

from app.tools import CHUNKS, PLACES, render_chunk, tool_search_knowledge
from scripts.build_knowledge import chunk, clean_body, fact_chunks, md_chunks

MD = """# Báo cáo thử

**Phạm vi:** dân số, kinh tế, mọi thứ.

## 1. Dân số

### 1.1. Quy mô

Quy mô dân số là 100 người. [Nghị quyết A](https://example.gov.vn/a).

| Chủ đề | Số liệu |
|---|---|
| Diện tích | 7.942,39 km² |

- [Nguồn thuần link](https://example.gov.vn/b).
"""


def test_md_chunks_sections_links_tables():
    chunks = md_chunks(MD)
    assert len(chunks) == 2  # bỏ phần mở đầu (chưa có mục) và danh mục nguồn thuần link
    first = render_chunk(chunks[0])
    assert first.startswith("Báo cáo thử | 1. Dân số > 1.1. Quy mô: Quy mô dân số là 100 người. Nghị quyết A.")
    assert first.endswith("(Nguồn: https://example.gov.vn/a)")
    assert "example" not in chunks[0]["text"]  # URL không nằm trong nội dung dùng để tra từ khóa
    assert "Chủ đề" in chunks[1]["text"] and "7.942,39 km²" in chunks[1]["text"] and "|" not in chunks[1]["text"]


def test_fact_chunks_labels_and_skips_editorial():
    raw = "\n".join(json.dumps(r, ensure_ascii=False) for r in [
        {"id": "a", "title": "Đề án", "text": "Chưa có hiệu lực.", "fact_type": "proposal_pending", "as_of": "2026-12-08",
         "sources": [{"url": "https://x.vn/1"}]},
        {"id": "b", "title": "Hướng dẫn", "text": "Cách bảo trì kho.", "scope": "knowledge_base"},
    ]) + "\nkhông phải json"
    out = fact_chunks(raw)
    assert [r["title"] for r in out] == ["Đề án"]
    assert render_chunk(out[0]) == "Đề án (đề xuất, chưa có hiệu lực; tính đến 2026-12-08): Chưa có hiệu lực. (Nguồn: https://x.vn/1)"


def test_article_cleaning_and_chunking():
    paras = clean_body("(CMO) Mở bài.\nNỔI BẬT 48 GIỜ\nThân bài dài.\nKết bài./. Lê Chí")
    assert paras == ["Mở bài.", "Thân bài dài.", "Kết bài."]
    parts = chunk(["Câu một. " * 150])
    assert len(parts) > 1 and all(len(p) <= 950 for p in parts)


def test_built_data_loaded():
    assert len(PLACES) > 400 and all(p["id"].startswith("CM") for p in PLACES)
    assert not any("NỔI BẬT 48 GIỜ" in c["text"] or "fbcdn" in c["text"] for c in CHUNKS)


def test_search_ranks_report_paragraphs():
    top = tool_search_knowledge("sân bay Cà Mau", 3)["ket_qua"]
    assert any("Sân bay Cà Mau được nâng cấp" in t for t in top)
    top = tool_search_knowledge("cao tốc Cần Thơ Cà Mau", 1)["ket_qua"]
    assert "110,85 km" in top[0]
    top = tool_search_knowledge("đề án chuyển xã thành phường", 1)["ket_qua"]
    assert "chưa có hiệu lực" in top[0]


def test_search_services_hospital_and_emergency_numbers():
    from app.tools import SERVICES, tool_search_services
    assert len(SERVICES) > 300
    res = tool_search_services("bệnh viện sản nhi")
    assert res["so_khan_cap"]["cap_cuu_y_te"] == "115"
    assert "Sản-Nhi" in res["ket_qua"][0]["ten"]
    res = tool_search_services(type="Công an", area="Năm Căn")
    assert res["ket_qua"] and all(r["loai"] == "Công an" for r in res["ket_qua"])
