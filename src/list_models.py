"""Liệt kê các model mà key trong .env được dùng, để chọn tên điền vào OPENAI_MODEL/GEMINI_MODEL.

Chỉ cần có key, chưa cần tên model. Chạy: python -m src.list_models
"""
import os

from dotenv import load_dotenv


def main() -> None:
    load_dotenv()
    provider = (os.getenv("LLM_PROVIDER") or "gemini").strip().lower()
    if provider == "openai":
        if not os.getenv("OPENAI_API_KEY"):
            print("Thiếu OPENAI_API_KEY trong file .env")
            return
        from openai import OpenAI
        client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"), timeout=30, max_retries=0)
        names = sorted(m.id for m in client.models.list())
    else:
        if not os.getenv("GEMINI_API_KEY"):
            print("Thiếu GEMINI_API_KEY trong file .env")
            return
        from google import genai
        client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
        names = sorted(m.name.removeprefix("models/") for m in client.models.list()
                       if "generateContent" in (getattr(m, "supported_actions", None) or []))
    print(f"Nhà cung cấp: {provider} | {len(names)} model")
    for name in names:
        print(" ", name)


if __name__ == "__main__":
    main()
