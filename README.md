# 🦀 Cà Mau AI Tour Guide

Trợ lý ảo du lịch Cà Mau: hỏi đáp về địa điểm, ẩm thực, lưu trú, lễ hội, phong tục bằng tiếng Việt và tiếng Anh.
Website: [huongdanvienaocamau.io.vn](https://huongdanvienaocamau.io.vn)

## Kiến trúc

```
Trình duyệt ──► Vercel (public/index.html, vercel.json rewrite /api/*)
                    │
                    ▼
              Render: FastAPI (app/) ──► Gemini API (gemini-3.5-flash, xoay vòng nhiều key)
                    │                          │
                    └── công cụ truy vấn ◄─────┘  (model tự gọi function calling)
                        data/local_data_normalize.csv  (453 cơ sở đã chuẩn hóa)
                        data/knowledge.json            (960 đoạn tri thức RAG)
                        data/reference_knowledge.csv   (150 mục hỏi-đáp chuẩn có nguồn)
                        data/web_knowledge.csv         (16 mục từ cổng thông tin tỉnh Cà Mau: sáp nhập Bạc Liêu, Cà Mau ECO, cua, di tích)
```

- **Không chạy model local** (không Ollama/Qwen, không GPU), server chỉ là API mỏng nên chạy được trên Render free.
- Model **không trả lời theo trí nhớ**: nó gọi công cụ để tra dữ liệu rồi mới trả lời; không có dữ liệu thì nói là chưa có thông tin.
- Truy vấn là tìm theo từ khóa (bỏ dấu, không phân biệt hoa thường), không dùng vector/embedding.

### Công cụ Gemini được gọi

| Công cụ | Dùng để |
|---|---|
| `search_places` | Tìm quán ăn, cà phê, lưu trú, điểm tham quan, chợ, khu sinh thái, vui chơi theo từ khóa / loại hình / xã-phường |
| `get_place` | Lấy đầy đủ thông tin một cơ sở theo mã (vd `CM0002`) |
| `list_filters` | Liệt kê loại hình và khu vực hợp lệ |
| `search_knowledge` | Tra tri thức văn hóa, lễ hội, phong tục, ẩm thực, tin tức (RAG) |

### Xoay vòng API key

`GEMINI_API_KEYS` chứa nhiều key phân tách bằng dấu phẩy. Mỗi request lấy key kế tiếp (round-robin):
lỗi 429 → key nghỉ 60 giây; lỗi 5xx/mạng → nghỉ 5 giây; 401/403 → loại khỏi vòng. Nếu cả vòng đều lỗi tạm thời,
chờ vài giây rồi thử lại một lần, sau đó trả 503 cho frontend. Có thể đặt `GEMINI_FALLBACK_MODEL` để đổi model khi quá tải.
Quota Gemini tính theo Google Cloud project, nên các key nên thuộc project khác nhau.

## Cấu trúc thư mục

```
app/
  config.py        đọc biến môi trường / .env
  gemini.py        client Gemini REST + KeyPool
  tools.py         nạp dữ liệu + 4 công cụ truy vấn
  prompt.py        system prompt
  main.py          /api/chat, /api/feedback, /api/health
data/
  local_data_normalize.csv   dữ liệu địa phương chuẩn hóa (cột: id, loai_hinh_chuan, xa_phuong, ten_co_so, dia_chi, sdt, mo_ta...)
  knowledge.json             tri thức RAG đã cắt đoạn (≤2000 ký tự/đoạn), sinh từ rag_data_input/
  reference_knowledge.csv    tri thức chuẩn đã kiểm chứng (cột: id, nhom, cau_hoi, thong_tin, nguon_url), được ưu tiên nhẹ khi tra cứu
  web_knowledge.csv          tri thức từ trang chính thống (cột: id, chu_de, tieu_de, noi_dung, nguon_url, ngay_dang), cũng được ưu tiên nhẹ
rag_data_input/    dữ liệu nguồn (CSV/XLSX: ẩm thực, lễ hội, phong tục Khmer, tin tức...) — giữ để cập nhật tri thức
public/            frontend tĩnh (index.html, ảnh)
vercel.json        rewrite /api/chat, /api/feedback, /api/health sang Render
render.yaml        Blueprint Render
requirements.txt   fastapi, uvicorn, httpx
```

## API

| Endpoint | Mô tả |
|---|---|
| `POST /api/chat` | Body `{"message": "...", "language": "vi", "history": [{"role":"user\|assistant","text":"..."}]}` → `{"response": "...", "tools_used": [...]}` |
| `POST /api/feedback` | Ghi đánh giá (chỉ khi `consent_given=true`) vào `ai_telemetry_insights.jsonl` |
| `GET /api/health` (cũng nhận `HEAD`) | Chỉ trả `{"status":"ok"}`, dùng cho UptimeRobot / Render health check |
| `GET /api/config` | Trả `recaptcha_site_key` (công khai) để frontend bật reCAPTCHA; trống nếu đang tắt |

Lỗi: `429` hỏi quá nhanh (kèm `Retry-After`), `403` reCAPTCHA thất bại, `413` body quá lớn, `422` dữ liệu sai, `503` Gemini quá tải hoặc hết trần ngày, `502` dịch vụ AI lỗi khác.

## Biến môi trường

| Biến | Ý nghĩa |
|---|---|
| `GEMINI_API_KEYS` | Danh sách key, phân tách bằng dấu phẩy (bắt buộc, **không commit**) |
| `GEMINI_MODEL` | Mặc định `gemini-3.5-flash` |
| `GEMINI_FALLBACK_MODEL` | Model dự phòng khi quá tải (để trống = tắt) |
| `GEMINI_TIMEOUT` | Timeout mỗi lần gọi, giây (mặc định 30) |
| `CORS_ORIGINS` | Các origin được gọi API, phân tách bằng dấu phẩy |
| `CORS_ORIGIN_REGEX` | Regex origin bổ sung (vd preview Vercel của đúng project) |
| `TELEMETRY_PATH` | Đường dẫn file feedback |
| `RECAPTCHA_SITE_KEY` / `RECAPTCHA_SECRET_KEY` | Cặp khóa reCAPTCHA v3. Thiếu secret = tắt xác minh |
| `RECAPTCHA_MIN_SCORE` | Điểm tối thiểu 0–1 (mặc định 0.5) |
| `RECAPTCHA_HOSTNAMES` | (tuỳ chọn) chỉ nhận token tạo ở các hostname này, phân tách bằng dấu phẩy |
| `RATE_CHAT_PER_MIN` / `RATE_CHAT_PER_HOUR` | Giới hạn chat mỗi IP (mặc định 6 / 40) |
| `RATE_FEEDBACK_PER_HOUR` | Giới hạn đánh giá mỗi IP (mặc định 10) |
| `GLOBAL_CHAT_PER_DAY` | Trần tổng lượt gọi AI mỗi ngày UTC (mặc định 1500) |
| `MAX_CONCURRENT_CHATS` | Số request gọi Gemini cùng lúc (mặc định 4); quá thì chờ tối đa `QUEUE_WAIT_SECONDS` (15) |
| `CACHE_TTL` / `CACHE_MAX` | Cache câu hỏi lặp không kèm lịch sử (600 giây / 500 mục) |
| `MAX_MESSAGE_CHARS` / `MAX_BODY_BYTES` | Giới hạn độ dài câu hỏi (500) và kích thước body (16384) |
| `CAPTCHA_BAN_THRESHOLD` / `CAPTCHA_BAN_WINDOW` | Chặn tạm IP thất bại captcha ≥5 lần trong 300 giây |
| `DOCS_ENABLED` | `true` để bật `/docs`; mặc định tắt |

## Bảo mật và chống lạm dụng

Nhiều lớp độc lập (lớp này vượt được thì lớp sau vẫn chặn), thực hiện trong `app/security.py` và `app/main.py`:

1. **CORS whitelist** (`CORS_ORIGINS`, `CORS_ORIGIN_REGEX`), chỉ domain frontend được gọi từ trình duyệt.
2. **Giới hạn theo IP**: 6 câu/phút và 40 câu/giờ mỗi IP; IP lấy từ `CF-Connecting-IP` hoặc `X-Forwarded-For`.
3. **reCAPTCHA v3 vô hình** (action `chat` và `feedback`, điểm ≥ 0.5). Google lỗi tạm thời thì cho qua (fail-open); IP thất bại ≥5 lần trong 5 phút bị chặn tạm.
4. **Cache** câu hỏi lặp: không tốn key Gemini, không tính vào trần ngày.
5. **Trần toàn hệ thống** `GLOBAL_CHAT_PER_DAY` và **hàng đợi** `MAX_CONCURRENT_CHATS` để không cạn quota key hay quá tải CPU của gói free.
6. **Giới hạn đầu vào**: câu hỏi ≤500 ký tự, lịch sử ≤6 lượt, body ≤16 KB, feedback ≤1000 ký tự và file feedback ≤5 MB.
7. **Header bảo mật** (nosniff, DENY frame, HSTS, no-store), tắt `/docs`, health check không lộ model/số key, lỗi nội bộ không trả traceback.
8. **Frontend**: nội dung markdown của AI được lọc bằng DOMPurify, thư viện ghim phiên bản có SRI, `vercel.json` thêm header bảo mật, `.vercelignore` chỉ để lại frontend.

Thiết lập reCAPTCHA: tạo khóa **v3** tại <https://www.google.com/recaptcha/admin>, thêm đủ domain (`huongdanvienaocamau.io.vn`, `www.huongdanvienaocamau.io.vn`, `huongdandulich-camau-website.vercel.app`, và `localhost` khi test),
rồi đặt `RECAPTCHA_SITE_KEY` + `RECAPTCHA_SECRET_KEY` trên Render. Frontend tự lấy site key qua `/api/config`, không cần sửa HTML.
Chưa đặt secret thì xác minh bị tắt, các lớp còn lại vẫn hoạt động.

Kiểm thử: `python tests/test_protection.py` (mock Gemini và Google, không tốn quota).

## Giờ chạy Render free (750 giờ/tháng)

- Một service chạy 24/7 tốn 24×31 = 744 giờ, vừa đủ 750 giờ **nếu workspace chỉ có một service free**. Thêm service free thứ hai sẽ vượt hạn mức và bị tạm ngưng.
- UptimeRobot ping mỗi 5 phút khiến service không bao giờ ngủ. Muốn tiết kiệm giờ, tăng chu kỳ hoặc dùng cửa sổ bảo trì ban đêm để service được ngủ (lần gọi đầu sau khi ngủ mất khoảng 1 phút).
- Frontend chỉ kiểm tra trạng thái khi mở trang rồi mỗi 5 phút khi tab đang hiển thị, không còn ping 30 giây một lần trên mỗi tab.

## Chạy local

```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # điền GEMINI_API_KEYS
uvicorn app.main:app --reload --port 8080
curl localhost:8080/api/health
```

## Deploy

**Render (backend):** New → Blueprint → chọn repo. Nhập `GEMINI_API_KEYS` và `CORS_ORIGINS` khi được hỏi (`sync: false`).
Service tên `ca-mau-ai-backend`, health check `/api/health`, start `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
Gói free: spin-down sau 15 phút không có request (gọi đầu tiên chậm ~1 phút) và filesystem tạm thời, nên file feedback
mất khi redeploy/restart.

**Vercel (frontend):** import repo, thư mục gốc phục vụ `public/`. Frontend gọi cùng origin (`API_BASE = ""`) và `vercel.json`
rewrite `/api/chat|health|feedback|config` sang `https://ca-mau-ai-backend.onrender.com`, nên không cần subdomain `api.` và không cần CORS.
DNS chỉ giữ `@` và `www` (CNAME về Vercel). `CORS_ORIGINS` vẫn nên đặt đủ origin cho trường hợp gọi trực tiếp Render.

## Cập nhật tri thức

Thêm/sửa dòng trong `data/local_data_normalize.csv` (giữ nguyên tên cột) hoặc đoạn trong `data/knowledge.json`
(object `{"0": "đoạn văn", ...}`), hoặc thêm dòng vào `data/reference_knowledge.csv` (thông tin chuẩn kèm URL nguồn), commit và push; Render tự deploy. Không cần dựng lại vector.
