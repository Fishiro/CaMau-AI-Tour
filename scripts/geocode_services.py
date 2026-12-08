"""Điền tọa độ cho cơ sở thiết yếu (rag_data_input/curated/co_so_thiet_yeu_*.csv) từ OpenStreetMap.

  python scripts/geocode_services.py              xem trước cơ sở ghép được, không ghi gì
  python scripts/geocode_services.py --apply      ghi vi_do, kinh_do, do_tin_cay_toa_do, ghi_chu vào file nguồn

Tải một lần các điểm bệnh viện, trạm y tế, công an, UBND, bến xe, sân bay... trong vùng Cà Mau từ Overpass API
(lưu đệm ở rag_data_input/osm_cache.json, chạy lại không tải nữa; xóa file đệm để tải mới) rồi ghép theo tên:
cùng loại cơ sở, cùng cấp (tỉnh/xã/phường...), phần tên riêng trùng hoàn toàn; nhiều điểm cách xa nhau thì bỏ.
Chỉ điền dòng chưa có tọa độ. Dữ liệu © OpenStreetMap contributors, giấy phép ODbL (ghi công trong popup Bản quyền).
Sau khi --apply: python scripts/build_knowledge.py
"""
import csv
import json
import math
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.text import norm  # noqa: E402

CURATED = ROOT / "rag_data_input" / "curated"
CACHE = ROOT / "rag_data_input" / "osm_cache.json"
BBOX = "8.5,104.7,9.65,105.95"
QUERY = (f'[out:json][timeout:120];(nwr["amenity"~"hospital|clinic|doctors|police|townhall|fire_station|bus_station|ferry_terminal|post_office"]({BBOX});'
         f'nwr["aeroway"="aerodrome"]({BBOX});nwr["office"="government"]({BBOX});nwr["healthcare"]({BBOX}););out center tags;')
# Chữ bắt buộc có trong tên OSM theo loại cơ sở của mình
TYPE_WORDS = {"Bệnh viện": ["benh vien"], "Trạm y tế": ["tram y te"], "Phòng khám": ["phong kham"], "UBND xã/phường": ["uy ban nhan dan", "ubnd"],
              "Công an": ["cong an"], "Bến xe": ["ben xe"], "Sân bay": ["san bay", "cang hang khong"], "Hành chính công": ["hanh chinh cong", "hcc"]}
LEVEL = re.compile(r"\b(thi xa|thanh pho|thi tran|khu vuc|tinh|xa|phuong|huyen|tp|tt)\b")
FILLER = re.compile(r"\b(benh vien|tram y te|phong kham|uy ban nhan dan|ubnd|cong an|ben xe khach|ben xe|san bay|cang hang khong|trung tam phuc vu"
                    r"|hanh chinh cong|hcc|da khoa|chuyen khoa|va|ca mau)\b")
# Ranh giới gần đúng: bỏ điểm thuộc Sóc Trăng/Kiên Giang lọt vào khung tải (phía đông 105,86 hoặc phía bắc 9,62)
IN_PROVINCE = lambda lat, lon: lat <= 9.62 and lon <= 105.86  # noqa: E731


def fetch() -> list[dict]:
    if not CACHE.exists():
        req = urllib.request.Request("https://overpass-api.de/api/interpreter", data=urllib.parse.urlencode({"data": QUERY}).encode(),
                                     headers={"User-Agent": "CaMauAITour-geocode/1.0"})
        with urllib.request.urlopen(req, timeout=180) as r:
            CACHE.write_bytes(r.read())
    return json.loads(CACHE.read_text(encoding="utf-8"))["elements"]


LOCAL_KINDS = {"Trạm y tế", "Công an", "UBND xã/phường", "Hành chính công"}


def parts(name: str, kind: str, area: str = "") -> tuple[frozenset, frozenset]:
    n = norm(name)
    levels = set(LEVEL.findall(n)) - ({"tinh"} if kind == "Bệnh viện" else set())  # "BV Quân dân y tỉnh Cà Mau" = "BV Quân dân y Cà Mau"
    if not levels and kind in LOCAL_KINDS and area:  # "Trạm Y tế Định Thành" thuộc Xã Định Thành = "Trạm Y Tế xã Định Thành"
        levels = set(LEVEL.findall(norm(area.split(" ")[0])))
    rest = LEVEL.sub(" ", n)
    proper = set(FILLER.sub(" ", rest).split())
    if not proper:  # "Bến xe Cà Mau", "Sân bay Cà Mau": giữ chữ Cà Mau làm tên riêng
        proper = set(re.sub(r"\b(ca mau)\b", "camau", rest).split()) & {"camau"}
    return frozenset(levels), frozenset(proper)


def dist_m(a: tuple, b: tuple) -> float:
    return math.dist((a[0] * 111_000, a[1] * 109_000), (b[0] * 111_000, b[1] * 109_000))


def main() -> None:
    apply = "--apply" in sys.argv
    osm = []
    for e in fetch():
        t = e["tags"]
        lat, lon = e.get("lat") or e.get("center", {}).get("lat"), e.get("lon") or e.get("center", {}).get("lon")
        if t.get("name") and lat and IN_PROVINCE(lat, lon):
            osm.append({"name": t["name"], "n": norm(t["name"]), "ref": f"{e['type']}/{e['id']}", "pt": (round(lat, 6), round(lon, 6))})
    total = done = 0
    for path in sorted(CURATED.glob("co_so_thiet_yeu_*.csv")):
        with open(path, encoding="utf-8-sig", newline="") as f:
            rd = csv.DictReader(f)
            cols, rows = rd.fieldnames, list(rd)
        for r in rows:
            words = TYPE_WORDS.get(r["loai_hinh_chuan"])
            if not words or r["vi_do"]:
                continue
            total += 1
            mine = parts(r["ten_co_so"], r["loai_hinh_chuan"], r["xa_phuong"])
            if not mine[1]:
                continue
            found = [o for o in osm if any(re.search(rf"\b{w}\b", o["n"]) for w in words)
                     and parts(o["name"], r["loai_hinh_chuan"], r["xa_phuong"]) == mine]
            if not found or any(dist_m(found[0]["pt"], o["pt"]) > 300 for o in found[1:]):
                continue
            o = found[0]
            done += 1
            print(f"  {r['ten_co_so']} ({r['xa_phuong']}) ← OSM «{o['name']}» {o['pt'][0]}, {o['pt'][1]}")
            if apply:
                r["vi_do"], r["kinh_do"], r["do_tin_cay_toa_do"] = f"{o['pt'][0]:.6f}", f"{o['pt'][1]:.6f}", "trung bình"
                note = f"Tọa độ: OpenStreetMap {o['ref']} «{o['name']}» (© OpenStreetMap contributors, ODbL)."
                r["ghi_chu"] = f"{r['ghi_chu']} {note}".strip()
        if apply:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=cols, quoting=csv.QUOTE_ALL)
                w.writeheader()
                w.writerows(rows)
    print(f"\nGhép được {done}/{total} cơ sở chưa có tọa độ (thuộc loại có thể ghép).", "Đã ghi." if apply else "(Xem trước; thêm --apply để ghi)")


if __name__ == "__main__":
    main()
