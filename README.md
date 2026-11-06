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
| `GET /api/health` | Trạng thái, model, số key (tổng/chết/đang nghỉ), số cơ sở và đoạn tri thức |

Lỗi: `503` khi Gemini quá tải, `502` khi dịch vụ AI lỗi khác.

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

**Vercel (frontend):** import repo, thư mục gốc phục vụ `public/`. `vercel.json` rewrite `/api/*` sang
`https://ca-mau-ai-backend.onrender.com`. Frontend hiện gọi `https://api.huongdanvienaocamau.io.vn`, domain này cần trỏ
về service Render và có trong `CORS_ORIGINS`.

## Cập nhật tri thức

Thêm/sửa dòng trong `data/local_data_normalize.csv` (giữ nguyên tên cột) hoặc đoạn trong `data/knowledge.json`
(object `{"0": "đoạn văn", ...}`), hoặc thêm dòng vào `data/reference_knowledge.csv` (thông tin chuẩn kèm URL nguồn), commit và push; Render tự deploy. Không cần dựng lại vector.
