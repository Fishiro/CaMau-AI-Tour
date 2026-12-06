"""Đặt biến môi trường test trước khi bất kỳ file test nào import app.config."""
import os
import sys

os.environ.setdefault("GEMINI_API_KEYS", "test-key")
os.environ["CORS_ORIGINS"] = "https://www.example.com"
os.environ["RECAPTCHA_SECRET_KEY"] = ""
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
