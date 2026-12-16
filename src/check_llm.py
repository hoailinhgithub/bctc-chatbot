"""Gọi thử model đã chọn trong .env một lần, để chắc key và tên model đúng.

Chạy: python -m src.check_llm
"""
import time

from dotenv import load_dotenv

from src.llm import call_llm, get_provider


def main() -> None:
    load_dotenv()  # đọc file .env ở thư mục gốc dự án
    try:
        provider, _, model = get_provider()
    except RuntimeError as exc:
        print(exc)
        return
    start = time.time()
    answer = call_llm("Trả lời đúng một câu: 1 + 1 bằng mấy?")
    print(f"Nhà cung cấp: {provider} | Model: {model} | {time.time() - start:.1f} s")
    print(f"Trả lời: {answer}")


if __name__ == "__main__":
    main()
