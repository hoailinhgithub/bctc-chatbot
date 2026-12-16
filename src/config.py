"""Cấu hình chung: đường dẫn, năm, ngưỡng. Giá trị có thể đổi bằng biến môi trường."""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent

CURRENT_YEAR = 2025

# Dữ liệu
PDF_DIR = ROOT / "data" / "raw" / "pdf"
PROCESSED_DIR = ROOT / "data" / "processed"
OCR_CACHE_DIR = PROCESSED_DIR / "ocr_cache"
PAGES_PATH = PROCESSED_DIR / "pages.csv"
RAW_ROWS_PATH = PROCESSED_DIR / "raw_rows.csv"
EXTRACT_LOG_PATH = PROCESSED_DIR / "extract_log.csv"
LINE_ITEMS_PATH = PROCESSED_DIR / "line_items.csv"
NORMALIZE_ERRORS_PATH = PROCESSED_DIR / "normalize_errors.csv"
VALIDATION_PATH = ROOT / "eval" / "results" / "validation_report.csv"
# Ô do người duyệt tay sửa (có ảnh đối chiếu trong data/review/); được commit để truy vết
CORRECTIONS_PATH = ROOT / "data" / "corrections.csv"
REVIEW_DIR = ROOT / "data" / "review"
TICKERS_PATH = ROOT / "tickers.csv"

# Database và chatbot
DB_PATH = Path(os.getenv("DB_PATH", ROOT / "bctc.db"))
LLM_CACHE_PATH = Path(os.getenv("LLM_CACHE_PATH", ROOT / "data" / "cache" / "llm_cache.jsonl"))
MAX_QUESTIONS_PER_SESSION = int(os.getenv("MAX_QUESTIONS_PER_SESSION", "20"))

# Ngưỡng
CONSTRAINT_TOLERANCE = 0.001  # ràng buộc kế toán: lệch <= 0,1%
ANSWER_TOLERANCE = 0.005      # đánh giá chatbot: lệch <= 0,5%
