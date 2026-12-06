"""Kiểm thử nạp báo cáo Markdown và tra cứu tri thức. Chạy: python -m pytest tests"""
from app.tools import _md_chunks, tool_search_knowledge

MD = """# Báo cáo thử
## Phần mở đầu bị bỏ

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
    chunks = _md_chunks(MD.replace("## Phần mở đầu bị bỏ\n\n", ""))
    texts = [c["text"] for c in chunks]
    assert len(chunks) == 2  # bỏ phần mở đầu (chưa có mục) và danh mục nguồn thuần link
    assert texts[0].startswith("Báo cáo thử | 1. Dân số > 1.1. Quy mô: Quy mô dân số là 100 người. Nghị quyết A.")
    assert texts[0].endswith("(Nguồn: https://example.gov.vn/a)")
    assert "example" not in chunks[0]["_n"]  # URL không tính khi tra từ khóa
    assert "Chủ đề" in texts[1] and "7.942,39 km²" in texts[1] and "|" not in texts[1].split(": ", 1)[1]


def test_search_ranks_report_paragraphs():
    top = tool_search_knowledge("sân bay Cà Mau", 3)["ket_qua"]
    assert any("Sân bay Cà Mau được nâng cấp" in t for t in top)
    top = tool_search_knowledge("cao tốc Cần Thơ Cà Mau", 1)["ket_qua"]
    assert "110,85 km" in top[0]
