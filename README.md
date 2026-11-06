# Cà Mau AI Guide — backend

FastAPI chạy thuần cloud trên **Render**, gọi **Gemini API** (xoay vòng nhiều key) và cho phép model
gọi công cụ truy vấn dữ liệu địa phương (`data/local_data_normalize.csv`, `data/knowledge.json`).
Frontend nằm trên **Vercel**, gọi `POST /api/chat`.

```
app/
  config.py   biến môi trường / .env
  gemini.py   client Gemini + KeyPool (xoay key, cooldown 429/5xx, loại key 401/403)
  tools.py    search_places, get_place, list_filters, search_knowledge
  prompt.py   system prompt
  main.py     endpoint /api/chat, /api/feedback, /api/health
data/         dữ liệu chuẩn hóa (đọc lúc khởi động)
render.yaml   Blueprint cho Render
```

## Chạy local
```
python -m venv venv && source venv/bin/activate && pip install -r requirements.txt
cp .env.example .env   # điền GEMINI_API_KEYS
uvicorn app.main:app --reload --port 8080
```

## Deploy Render
1. Render → New → Blueprint → chọn repo này. Nhập `GEMINI_API_KEYS` (phân tách bằng dấu phẩy) và `CORS_ORIGINS` khi được hỏi.
2. Health check: `/api/health`. Gói free spin-down sau 15 phút không truy cập (lần gọi đầu mất ~1 phút) và filesystem tạm thời
   (feedback ghi vào file sẽ mất khi redeploy).

## Vercel (frontend)
Thêm domain Vercel vào `CORS_ORIGINS`. Hoặc dùng rewrite trong `vercel.json` của frontend để tránh CORS:
`{"rewrites":[{"source":"/api/:path*","destination":"https://<tên-service>.onrender.com/api/:path*"}]}`
