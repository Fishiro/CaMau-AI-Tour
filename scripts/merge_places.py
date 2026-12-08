"""Gộp file cơ sở mới (CSV do ChatGPT/agent thu thập) vào rag_data_input/curated/local_data_normalize.csv.

  python scripts/merge_places.py <file.csv>            xem trước: in cơ sở mới, cơ sở trùng, chỗ mâu thuẫn; không ghi gì
  python scripts/merge_places.py <file.csv> --apply    ghi: thêm cơ sở mới, điền ô còn trống của cơ sở trùng

Cột file mới: ten_co_so, loai_hinh_goc, loai_hinh_chuan, xa_phuong, dia_chi, sdt, mo_ta, nguon_url, ghi_chu_chuan_hoa.
Cơ sở trùng (tên gần giống và cùng xã/phường hoặc cùng số điện thoại) không bị ghi đè: ô đang có dữ liệu mà khác
giá trị mới thì in ra mục "mâu thuẫn" để người duyệt quyết định rồi sửa tay. Chạy build_knowledge.py sau khi --apply.
"""
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.text import norm  # noqa: E402

TARGET = ROOT / "rag_data_input" / "curated" / "local_data_normalize.csv"
CATEGORIES = {"Nhà hàng/Quán ăn", "Quán cà phê", "Lưu trú", "Điểm tham quan/di tích", "Chợ/Mua sắm", "Khu du lịch sinh thái", "Vui chơi"}
# Câu/vế chỉ nói về việc tra nguồn ("không thấy giá", "website công bố số liên hệ"): bỏ khỏi mô tả hiển thị cho khách
META = re.compile(r"không thấy|chưa thấy|không nêu|chưa tìm thấy|không tìm thấy|không công bố|chưa xác minh|không đưa giá|"
                  r"đã kiểm tra|cần kiểm tra|công khai số|công bố (hai )?số|số liên hệ (công khai|kinh doanh)", re.I)
FIELDS = ["ten_co_so", "loai_hinh_goc", "loai_hinh_chuan", "xa_phuong", "dia_chi", "sdt", "mo_ta"]


def clean_desc(s: str) -> str:
    parts = [p.strip() for p in re.split(r"(?<=[.;])\s+", s.strip()) if p.strip()]
    keep = [p for p in parts if not META.search(p)]
    out = " ".join(keep).strip()
    return re.sub(r";$", ".", out)


def phones(s: str) -> set[str]:
    return {re.sub(r"\D", "", p) for p in re.split(r"[;,/]", s or "") if len(re.sub(r"\D", "", p)) >= 9}


# Từ chung của tên loại hình, bỏ khi so tên để "Khu du lịch Hương Tràm" khớp "Điểm du lịch sinh thái Hương Tràm U Minh"
GENERIC = {"khu", "du", "lich", "diem", "sinh", "thai", "cong", "dong", "kdl", "homestay", "farmstay", "quoc", "gia", "di", "tich", "su"}
TOURISM = {"Khu du lịch sinh thái", "Điểm tham quan/di tích", "Vui chơi"}


def core(name: str) -> set[str]:
    words = norm(name.replace("Khải", "Khai")).split()
    return {w for w in words if w not in GENERIC} or set(words)


# Chữ chỉ loại cơ sở hoặc tên tỉnh: tên chỉ còn những chữ này ("Nhà Hàng", "Mũi Cà Mau") quá chung, không đem so khớp
TYPE_WORDS = {"nha", "hang", "khach", "san", "quan", "an", "resort", "ca", "mau", "phe"}


def similar(a: str, b: str) -> bool:
    ca, cb = core(a), core(b)
    if len(ca - TYPE_WORDS) < 2 or len(cb - TYPE_WORDS) < 2:
        return norm(a) == norm(b)
    return ca <= cb or cb <= ca or len(ca & cb) / max(len(ca | cb), 1) >= 0.7


def same_kind(a: str, b: str) -> bool:
    return a == b or (a in TOURISM and b in TOURISM)


def more_specific(new: str, cur: str) -> bool:
    """Địa chỉ mới chứa đủ các từ của địa chỉ cũ (chỉ thêm số nhà/ấp) thì thay luôn, không coi là mâu thuẫn."""
    return set(norm(cur).split()) - {"tinh", "duong"} <= set(norm(new).split())


def completeness(r: dict) -> str:
    return f"{sum(bool(r[k]) for k in ('ten_co_so', 'loai_hinh_chuan', 'dia_chi', 'sdt', 'mo_ta'))}/5"


def main() -> None:
    src, apply = Path(sys.argv[1]), "--apply" in sys.argv
    with open(TARGET, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        cols, rows = list(reader.fieldnames), list(reader)
    if "nguon_url" not in cols:
        cols.append("nguon_url")
    with open(src, encoding="utf-8-sig", newline="") as f:
        incoming = list(csv.DictReader(f))
    next_id = max(int(r["id"][2:]) for r in rows) + 1
    added, enriched, conflicts, skipped = [], [], [], []
    for n, r in enumerate(incoming, 2):
        r = {k: (v or "").strip() for k, v in r.items()}
        if not r.get("ten_co_so") or r.get("loai_hinh_chuan") not in CATEGORIES or not r.get("nguon_url"):
            skipped.append(f"dòng {n}: thiếu tên/nguồn hoặc loại hình không hợp lệ ({r.get('loai_hinh_chuan')})")
            continue
        r["mo_ta"] = clean_desc(r.get("mo_ta", ""))
        area = r["xa_phuong"].replace("Xã ", "").replace("Phường ", "")
        if r["dia_chi"] and norm(area) not in norm(r["dia_chi"]):
            r["dia_chi"] = f"{r['dia_chi']}, {r['xa_phuong']}, Cà Mau"
        cands = [o for o in rows if same_kind(o["loai_hinh_chuan"], r["loai_hinh_chuan"]) and similar(o["ten_co_so"], r["ten_co_so"])]
        matches = [o for o in cands if o["xa_phuong"] == r["xa_phuong"] or phones(o["sdt"]) & phones(r["sdt"])]
        if cands and not matches:  # cùng tên khác xã/phường: có thể là cùng nơi ghi sai địa bàn, để người duyệt chọn
            conflicts.append(f"«{r['ten_co_so']}» ({r['xa_phuong']}) giống {', '.join(o['id'] + ' ' + o['ten_co_so'] + ' (' + o['xa_phuong'] + ')' for o in cands)}"
                             f" nhưng khác xã/phường: CHƯA thêm  (nguồn: {r['nguon_url'][:90]})")
            continue
        if not matches:
            rec = {c: "" for c in cols}
            rec.update({k: r.get(k, "") for k in FIELDS}, id=f"CM{next_id:04d}", nhom="bo_sung", nguon_file=f"{src.name}:dòng {n}",
                       nguon_url=r["nguon_url"], ghi_chu_chuan_hoa=r.get("ghi_chu_chuan_hoa", ""))
            rec["do_day_du"] = completeness(rec)
            next_id += 1
            rows.append(rec)
            added.append(rec)
            continue
        if len(matches) > 1:
            conflicts.append(f"«{r['ten_co_so']}» khớp nhiều cơ sở đang có (có thể trùng nhau): {', '.join(o['id'] for o in matches)}")
        o = max(matches, key=lambda m: m["do_day_du"])  # chỉ bổ sung vào bản đầy đủ nhất
        changed = []
        for k in ("dia_chi", "sdt", "mo_ta", "nguon_url"):
            new, cur = r.get(k, ""), o.get(k, "")
            if not new or norm(new) == norm(cur):
                continue
            if k == "nguon_url":  # gộp thêm nguồn
                urls = [u.strip() for u in f"{cur};{new}".split(";") if u.strip()]
                o[k] = " ; ".join(dict.fromkeys(urls))
                changed.append(k)
            elif not cur or (k == "dia_chi" and more_specific(new, cur)):
                o[k] = new
                changed.append(k)
            elif k == "sdt" and phones(new) <= phones(cur):
                continue
            elif k != "mo_ta" and not (k == "dia_chi" and more_specific(cur, new)):  # mô tả khác nhau là bình thường
                conflicts.append(f"{o['id']} {o['ten_co_so']} | {k}: đang có «{cur}» ↔ mới «{new}»  (nguồn: {r['nguon_url'][:90]})")
        if changed:
            o["do_day_du"] = completeness(o)
            enriched.append(f"{o['id']} {o['ten_co_so']} ← «{r['ten_co_so']}»: điền {', '.join(changed)}")
    print(f"Thêm mới ({len(added)}):")
    for a in added:
        print(f"  + {a['id']} {a['ten_co_so']} | {a['loai_hinh_chuan']} | {a['xa_phuong']} | {a['do_day_du']}")
    for title, items in (("Bổ sung ô trống", enriched), ("Mâu thuẫn cần duyệt", conflicts), ("Bỏ qua", skipped)):
        print(f"\n{title} ({len(items)}):")
        for it in items:
            print("  -", it)
    if apply:
        for r in rows:
            r.setdefault("nguon_url", "")
        with open(TARGET, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, quoting=csv.QUOTE_ALL)
            w.writeheader()
            w.writerows(rows)
        print(f"\nĐã ghi {TARGET.relative_to(ROOT)} ({len(rows)} cơ sở). Chạy tiếp: python scripts/build_knowledge.py")
    else:
        print("\n(Xem trước; thêm --apply để ghi)")


if __name__ == "__main__":
    main()
