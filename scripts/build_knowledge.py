"""Dựng dữ liệu chatbot từ nguồn trong rag_data_input/ ra hai file JSONL mà backend nạp lúc chạy:

  data/knowledge.jsonl  mỗi dòng một đoạn tri thức (bài báo đã làm sạch và cắt đoạn, hỏi-đáp chuẩn, trang chính thống,
                        báo cáo Markdown, dữ kiện có nguồn)
  data/places.jsonl     mỗi dòng một cơ sở/địa điểm du lịch
  data/services.jsonl   mỗi dòng một cơ sở thiết yếu (y tế, hành chính, công an, PCCC, bến xe/cảng)

Chạy lại sau khi thêm/sửa nguồn:  python scripts/build_knowledge.py
Nguồn:
  rag_data_input/*.csv, *.xlsx      bài báo thô (cột tên bài/tóm tắt/nội dung/ngày/URL, tên cột tiếng Việt có hoặc không dấu)
  rag_data_input/curated/*.md       báo cáo Markdown (mỗi đoạn/dòng bảng một mục, kèm tiêu đề mục)
  rag_data_input/curated/*.jsonl    dữ kiện có nguồn (id, title, text, as_of, fact_type, scope, sources[])
  rag_data_input/curated/reference_knowledge.csv, web_knowledge.csv, local_data_normalize.csv, co_so_thiet_yeu_*.csv
"""
import csv
import datetime as dt
import hashlib
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.text import norm  # noqa: E402

SRC = ROOT / "rag_data_input"
CURATED = SRC / "curated"
OUT = ROOT / "data"
csv.field_size_limit(10**8)

CHUNK = 900  # ký tự thân mỗi đoạn: đủ ngữ cảnh, dưới ngưỡng 1200 ký tự công cụ tra cứu trả về
# Bài phải nhắc tới Cà Mau/Bạc Liêu, địa danh trong tỉnh (cả tên huyện/xã cũ) hoặc là bài Báo Cà Mau;
# bài Báo Cà Mau nêu rõ tỉnh/vùng khác mà không nhắc gì tới Cà Mau là lạc đề (Truyện Kiều, Trà Vinh, Cần Thơ, Huế...)
LOCAL = re.compile(r"\b(ca mau|bac lieu|u minh|nam can|dat mui|song doc|ngoc hien|dam doi|thoi binh|cai nuoc|tran van thoi"
                   r"|phu tan|gia rai|hong dan|vinh loi|dong hai|phuoc long|rach goc|ganh hao|khanh hoi|hon khoai|minh hai"
                   r"|tran hoi|khanh binh|tan loc|tri phai|bien bach|cai doi vam|tam giang|phan ngoc hien|ho thi ky|vinh trach"
                   r"|lang tron|hiep thanh|ly van lam|an xuyen|tac van|khanh lam|nguyen phich|vien an)\b")
ELSEWHERE = re.compile(r"\b(hue|ha tinh|can tho|bac ha|vu dai|hoi an|nghe an|khanh hoa|tra vinh|soc trang|vinh chau|buon ma thuot"
                       r"|ninh binh|bac ninh|song da|ha noi|an giang|vinh long|kien giang|thu tuong|quoc hoi|ba mien)\b")
# Tên cột theo nghĩa; cột tóm tắt tự động (chữ thường, mất từ) bị bỏ vì sai lệch nội dung
COLS = {
    "title": ["Tên bài", "Ten bai", "Tieu_de", "Tiêu đề", "Tựa bài"],
    "summary": ["Tóm tắt", "Mo ta", "Tom_tat"],
    "body": ["Nội dung", "Noi dung", "Noi_dung", "Noi_dung_day_du"],
    "date": ["Ngày đăng", "Thoi_gian_dang", "Thời gian đăng", "Thoi_gian"],
    "url": ["URL"],
}
# Dòng rác của trang báo và chữ ký tác giả cuối bài
JUNK = re.compile(r"^(NỔI BẬT 48 GIỜ|Không có tóm tắt( riêng)?\.?|Không tóm tắt được\.?)$", re.I)
GLUED_PLACE = re.compile(r"^(Cà Mau|Bạc Liêu)(?=[A-ZĐÀ-Ỹ])")  # tin VnExpress: "Cà MauNgười dân..."
JUNK_PREFIX = re.compile(r"^(\(CMO\)|NỔI BẬT 48 GIỜ)\s*\|?\s*", re.I)
FACT_LABELS = {"proposal_pending": "đề xuất, chưa có hiệu lực", "hypothesis": "giả thuyết", "official_statistic_estimate": "số liệu ước tính"}
log: dict[str, list[str]] = {"bỏ": [], "trùng": []}


def clean(s: str) -> str:
    s = unicodedata.normalize("NFC", s or "").replace("Ð", "Đ").replace("ð", "đ").replace("\xa0", " ").replace("\r", "")
    return re.sub(r"[ \t]+", " ", s).strip()


def record(kind, origin, title, text, section="", published=None, label="", sources=(), ref=False, **meta) -> dict:
    return {"kind": kind, "origin": origin, "title": title, "section": section, "text": text, "published": published,
            "label": label, "sources": list(sources), "ref": ref, **meta}


# ------------------------------------------------------------------ bài báo thô


def read_xlsx(path: Path) -> list[dict]:
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    z = zipfile.ZipFile(path)
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        shared = ["".join(t.text or "" for t in si.iter(ns + "t")) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(ns + "si")]
    rows = []
    for row in ET.fromstring(z.read("xl/worksheets/sheet1.xml")).iter(ns + "row"):
        cells = {}
        for c in row.iter(ns + "c"):
            col = re.match(r"[A-Z]+", c.get("r")).group()
            v = c.find(ns + "v")
            if c.get("t") == "s" and v is not None:
                cells[col] = shared[int(v.text)]
            elif c.get("t") == "inlineStr":
                cells[col] = "".join(t.text or "" for t in c.iter(ns + "t"))
            else:
                cells[col] = v.text if v is not None else ""
        rows.append(cells)
    head = rows[0]
    return [{head[k]: v for k, v in r.items() if head.get(k)} for r in rows[1:]]


def pick(row: dict, field: str) -> str:
    return next((clean(row[c]) for c in COLS[field] if clean(row.get(c, ""))), "")


def parse_date(s: str):
    s = s.strip()
    if re.fullmatch(r"\d{5}(\.\d+)?", s):  # số ngày kiểu Excel
        return (dt.date(1899, 12, 30) + dt.timedelta(days=int(float(s)))).isoformat()
    m = re.search(r"(\d{1,2}) tháng (\d{1,2}) (\d{4})", s) or re.search(r"(\d{1,2})-(\d{1,2})-(\d{2,4})\b", s)
    if not m:
        return None
    d, mo, y = (int(x) for x in m.groups())
    try:
        return dt.date(y + 2000 if y < 100 else y, mo, d).isoformat()
    except ValueError:
        return None


def clean_body(body: str) -> list[str]:
    paras = []
    for p in re.split(r"\n+", body):
        p = GLUED_PLACE.sub(r"(\1) ", JUNK_PREFIX.sub("", p.strip()))
        if p and not JUNK.match(p):
            paras.append(p)
    if paras:  # chữ ký tác giả sau dấu kết bài "./." hoặc dòng cuối chỉ là tên người
        paras[-1] = re.sub(r"\s*\./\s?\.\s*.{0,60}$", ".", paras[-1])
        if len(paras) > 1 and len(paras[-1]) < 45 and not re.search(r"[.!?…:]", paras[-1]):
            paras.pop()
    return paras


def split_long(p: str) -> list[str]:
    if len(p) <= CHUNK:
        return [p]
    out, cur = [], ""
    for s in re.split(r"(?<=[.!?…])\s+", p):
        if cur and len(cur) + len(s) > CHUNK:
            out.append(cur)
            cur = ""
        cur = f"{cur} {s}".strip()
    return out + [cur] if cur else out


def chunk(paras: list[str]) -> list[str]:
    out, cur = [], ""
    for piece in (s for p in paras for s in split_long(p)):
        if cur and len(cur) + len(piece) > CHUNK:
            out.append(cur)
            cur = ""
        cur = f"{cur}\n{piece}".strip()
    if cur:
        out.append(cur if len(cur) > 200 or not out else out.pop() + "\n" + cur)  # đuôi quá ngắn gộp vào đoạn trước
    return out


def is_local(title: str, summary: str, body: str, url: str, origin: str) -> bool:
    if LOCAL.search(norm(f"{title} {summary} {body}")):
        return True
    # Bài Báo Cà Mau: chỉ loại khi tiêu đề/tóm tắt nêu nơi khác (thân bài không đáng tin: "hỏi ăn" chuẩn hóa thành "hoi an")
    from_cmo = origin.startswith("BaoCaMau") or "baocamau.vn" in url or "(CMO)" in body[:200] or "(CMO)" in summary[:200]
    return from_cmo and not ELSEWHERE.search(norm(f"{title} {summary}"))


def same_article(a: list[str], b: list[str]) -> bool:
    wa, wb = set(norm(" ".join(a)).split()), set(norm(" ".join(b)).split())
    return len(wa & wb) / max(len(wa | wb), 1) > 0.5


def articles() -> list[dict]:
    seen: dict[str, list[int]] = {}
    arts = []
    for path in sorted([*SRC.glob("*.csv"), *SRC.glob("*.xlsx")]):
        if path.suffix == ".csv":
            with open(path, encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
        else:
            rows = read_xlsx(path)
        if rows and not pick(rows[0], "body") and "Comment" in rows[0]:
            log["bỏ"].append(f"{path.name}: bình luận Facebook (tên, ID người dùng), không phải tư liệu")
            continue
        dates = [pick(r, "date") for r in rows]
        crawl_date = max(set(dates), key=dates.count) if dates else ""
        if dates.count(crawl_date) < 0.8 * len(dates):
            crawl_date = ""  # cả file cùng một ngày là ngày thu thập, không phải ngày đăng
        for row in rows:
            title, summary, body = pick(row, "title"), pick(row, "summary"), pick(row, "body")
            if not body and not summary:
                continue
            if "?" in title and re.search(r"\w\?\w", title):  # file lưu sai bảng mã, dấu tiếng Việt thành "?"
                log["bỏ"].append(f"{path.name}: lỗi bảng mã, không khôi phục được ({title[:50]})")
                continue
            if not is_local(title, summary, body, pick(row, "url"), path.name):
                log["bỏ"].append(f"{path.name}: lạc đề ({title[:60]})")
                continue
            paras = clean_body(body)
            summary = "" if JUNK.match(summary) else GLUED_PLACE.sub(r"(\1) ", JUNK_PREFIX.sub("", summary))
            if summary and not (paras and norm(paras[0]).startswith(norm(summary)[:80])):
                paras.insert(0, summary)
            if not paras:
                continue
            date = pick(row, "date")
            a = {"title": title, "paras": paras, "date": None if date == crawl_date else parse_date(date), "url": pick(row, "url"), "origin": path.name}
            key = norm(title)
            dup = next((i for i in seen.get(key, []) if same_article(arts[i]["paras"], paras)), None)
            if dup is not None:  # cùng bài ở nhiều file: giữ bản dài hơn, bổ sung URL/ngày còn thiếu
                old = arts[dup]
                log["trùng"].append(f"{path.name} ↔ {old['origin']}: {title[:50]}")
                a["url"], a["date"] = a["url"] or old["url"], a["date"] or old["date"]
                if len(" ".join(a["paras"])) >= len(" ".join(old["paras"])):
                    arts[dup] = a
                else:
                    old["url"], old["date"] = a["url"], a["date"]
                continue
            seen.setdefault(key, []).append(len(arts))
            arts.append(a)
    out = []
    for a in arts:
        for part in chunk(a["paras"]):
            out.append(record("article", a["origin"], a["title"], part, published=a["date"], sources=[a["url"]] if a["url"] else []))
    return out


# ------------------------------------------------------------------ tri thức chuẩn


def curated_csv() -> list[dict]:
    out = []
    ref = CURATED / "reference_knowledge.csv"
    if ref.exists():
        with open(ref, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                out.append(record("qa", ref.name, clean(r["cau_hoi"]), clean(r["thong_tin"]),
                                  sources=[r["nguon_url"]] if r.get("nguon_url") else [], ref=True))
    web = CURATED / "web_knowledge.csv"
    if web.exists():
        with open(web, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                out.append(record("web", web.name, clean(r["tieu_de"]), clean(r["noi_dung"]), section=clean(r.get("chu_de", "")),
                                  published=parse_date(r.get("ngay_dang", "")) or (r.get("ngay_dang") or None),
                                  sources=[r["nguon_url"]] if r.get("nguon_url") else [], ref=True))
    return out


MD_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")


def md_chunks(md: str, origin: str = "") -> list[dict]:
    """Báo cáo Markdown → mỗi đoạn/dòng bảng là một mục, kèm tiêu đề mục và tên báo cáo.
    Link [tên](url) đổi thành tên trong câu, URL đưa vào sources (không tính khi tra từ khóa)."""
    md = clean(md)
    lines = md.splitlines()
    title = next((l.lstrip("# ").strip() for l in lines if l.startswith("# ")), "")
    heads: dict[int, str] = {}
    chunks, header_row = [], ""
    for block in re.split(r"\n\s*\n", md):
        block = block.strip()
        m = re.match(r"^(#{1,6})\s+(.*)", block)
        if m:
            level = len(m.group(1))
            heads = {k: v for k, v in heads.items() if k < level}
            heads[level] = m.group(2).strip()
            continue
        if not block or block == "---" or block.startswith("- ["):  # bỏ danh mục nguồn thuần link
            continue
        section = " > ".join(heads[k] for k in sorted(heads) if k > 1)
        if not section:  # phần mở đầu (phiên bản, phạm vi) liệt kê đủ mọi chủ đề nên khớp mọi câu hỏi: bỏ
            continue
        rows = [block]
        if block.startswith("|"):  # bảng: mỗi dòng dữ liệu một mục, kèm dòng tiêu đề cột
            table = [r for r in block.splitlines() if r.startswith("|") and not re.match(r"^\|[\s:|-]+\|$", r)]
            header_row, rows = table[0], table[1:]
        for row in rows:
            urls = [u for _, u in MD_LINK.findall(row)]
            body = MD_LINK.sub(r"\1", row).replace("**", "").strip()
            if row.startswith("|"):
                body = f"{header_row} {body}".replace("|", " ")
            chunks.append(record("report", origin, title, re.sub(r"\s+", " ", body).strip(), section=section, sources=urls, ref=True))
    return chunks


def fact_chunks(raw: str, origin: str = "") -> list[dict]:
    """Dữ kiện JSONL có nguồn. Bỏ mục hướng dẫn biên tập kho (scope knowledge_base) vì không phải dữ kiện để trả lời."""
    out = []
    for n, line in enumerate(raw.splitlines(), 1):
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except ValueError:
            log["bỏ"].append(f"{origin}: dòng {n} không phải JSON")
            continue
        if not isinstance(r, dict) or not r.get("text"):
            continue
        if r.get("scope") == "knowledge_base":
            log["bỏ"].append(f"{origin}: {r.get('id')} là hướng dẫn biên tập kho, không phải dữ kiện")
            continue
        label = "; ".join(t for t in (FACT_LABELS.get(r.get("fact_type")), r.get("as_of") and f"tính đến {r['as_of']}") if t)
        sources = [s["url"] for s in r.get("sources") or [] if isinstance(s, dict) and s.get("url")]
        out.append(record("fact", origin, clean(r.get("title", "")), clean(r["text"]), label=label, sources=sources, ref=True,
                          fact_id=r.get("id"), as_of=r.get("as_of"), fact_type=r.get("fact_type"), scope=r.get("scope"),
                          confidence=r.get("confidence")))
    return out


def places() -> list[dict]:
    path = CURATED / "local_data_normalize.csv"
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [{k: clean(v) for k, v in r.items()} for r in csv.DictReader(f)]


# Vế câu chỉ nói về việc tra nguồn ("chưa xác minh cấp cứu 24/7", "nguồn không nêu..."): bỏ khỏi phần mô tả dịch vụ hiển thị
SERVICE_META = re.compile(r"chưa xác minh|không xác nhận|nguồn (không|chưa)|không có địa chỉ|không phải điểm|theo (danh mục|quyết định|quy hoạch)", re.I)


def services() -> list[dict]:
    """Cơ sở thiết yếu (y tế, hành chính, công an, PCCC, giao thông) từ curated/co_so_thiet_yeu_*.csv → data/services.jsonl.
    Bỏ cột ghi_chu (ghi chú nội bộ của người thu thập); địa chỉ ghép thêm xã/phường; tọa độ chỉ giữ khi nằm trong tỉnh."""
    out, seen = [], set()
    for path in sorted(CURATED.glob("co_so_thiet_yeu_*.csv")):
        with open(path, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                r = {k: clean(v) for k, v in r.items()}
                key = norm(f"{r['ten_co_so']} {r['xa_phuong']}")
                if not r["ten_co_so"] or key in seen:
                    continue
                seen.add(key)
                addr = r["dia_chi"]
                if r["xa_phuong"] and norm(r["xa_phuong"].split(" ", 1)[-1]) not in norm(addr):
                    addr = ", ".join(x for x in (addr, r["xa_phuong"]) if x)
                parts = [p for p in re.split(r"(?<=[.;])\s+", r["dich_vu"]) if p and not SERVICE_META.search(p)]
                try:
                    lat, lng = float(r["vi_do"]), float(r["kinh_do"])
                    coords = [lat, lng] if 8.5 <= lat <= 9.6 and 104.7 <= lng <= 105.9 else None
                except ValueError:
                    coords = None
                out.append({"id": f"DV{len(out) + 1:04d}", "ten": r["ten_co_so"], "nhom": r["nhom"], "loai": r["loai_hinh_chuan"], "cap": r["cap"],
                            "xa_phuong": r["xa_phuong"], "dia_chi": f"{addr}, Cà Mau" if addr else "", "sdt": r["sdt"],
                            "sdt_khan_cap": r["sdt_khan_cap"], "gio_lam_viec": r["gio_lam_viec"],
                            "cap_cuu_24_7": r["cap_cuu_24_7"] if r["cap_cuu_24_7"] in ("có", "không") else "",
                            "dich_vu": re.sub(r";$", ".", " ".join(parts)), "ten_cu": r["ten_cu_dia_chi_cu"], "toa_do": coords,
                            "nguon": [u.strip() for u in r["nguon_url"].split(";") if u.strip()][:2], "ngay_nguon": r["ngay_nguon"] or None})
    return out


# ------------------------------------------------------------------ ghi file


def write_jsonl(path: Path, rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")


def main() -> None:
    know = curated_csv()
    for md in sorted(CURATED.glob("*.md")):
        know += md_chunks(md.read_text(encoding="utf-8"), md.name)
    for jl in sorted(CURATED.glob("*.jsonl")):
        know += fact_chunks(jl.read_text(encoding="utf-8"), jl.name)
    know += articles()
    ids: dict[str, int] = {}
    for r in know:  # id ổn định theo nội dung để diff git dễ đọc
        base = r.pop("fact_id", None) or hashlib.md5(f"{r['origin']}|{r['title']}|{r['text']}".encode()).hexdigest()[:10]
        ids[base] = ids.get(base, 0) + 1
        r["id"] = base if ids[base] == 1 else f"{base}-{ids[base]}"
    know = [{"id": r.pop("id"), **r} for r in know]
    write_jsonl(OUT / "knowledge.jsonl", know)
    pl = places()
    write_jsonl(OUT / "places.jsonl", pl)
    sv = services()
    write_jsonl(OUT / "services.jsonl", sv)
    kinds: dict[str, int] = {}
    for r in know:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    print(f"knowledge.jsonl: {len(know)} mục {kinds}; places.jsonl: {len(pl)} cơ sở; services.jsonl: {len(sv)} cơ sở thiết yếu")
    for k, items in log.items():
        print(f"\n{k} ({len(items)}):")
        for it in items:
            print("  -", it)


if __name__ == "__main__":
    main()
