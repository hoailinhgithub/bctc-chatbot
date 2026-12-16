# Image chỉ chứa phần trả lời câu hỏi: app.py, src/, bctc.db (tạo sẵn bằng pipeline trên máy phát triển).
# Không chứa PDF, không chứa API key: key truyền vào lúc chạy (docker compose đọc từ .env).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DB_PATH=/app/bctc.db \
    LLM_CACHE_PATH=/tmp/llm_cache.jsonl \
    MAX_QUESTIONS_PER_SESSION=20

WORKDIR /app

# Cài thư viện trước, chép code sau: sửa code không phải cài lại thư viện
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Chạy bằng người dùng thường, không dùng root
RUN useradd --create-home appuser
USER appuser

EXPOSE 8501

# Streamlit có sẵn địa chỉ kiểm tra sức khỏe /_stcore/health; image slim không có curl nên dùng Python
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"

CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
