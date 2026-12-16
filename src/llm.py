"""Nơi DUY NHẤT trong dự án gọi API mô hình ngôn ngữ (LLM).

- Chọn nhà cung cấp bằng LLM_PROVIDER trong .env: "gemini" (mặc định) hoặc "openai".
  Mỗi nhà cung cấp có key và tên model riêng (xem .env.example).
- Cache: cùng (nhà cung cấp, model, system, prompt) thì trả lại kết quả cũ, không tốn lượt gọi.
- Chỉ MỘT lớp thử lại (của mình): tắt cơ chế tự thử lại của thư viện,
  vì hai lớp chồng nhau từng làm một câu hỏi treo 736 giây.
- Hết hạn mức (429 trong ngày, hoặc hết tiền với OpenAI): báo lỗi ngay, không thử lại.
- Máy chủ quá tải (503, 504) hoặc vượt giới hạn mỗi phút (429 khác): thử lại, chờ tăng dần.
"""
import hashlib
import json
import os
import time

from src import config

RETRY_WAITS = (10, 30)  # giây chờ trước mỗi lần thử lại khi quá tải hoặc vượt giới hạn mỗi phút
TIMEOUT_S = 60  # mỗi lần gọi tối đa 60 giây
QUOTA_MARKERS = ("429", "RESOURCE_EXHAUSTED")
# 429 không hết được bằng cách chờ: hết hạn mức trong ngày (Gemini) hoặc hết tiền (OpenAI).
# Định dạng thông báo lỗi do nhà cung cấp quyết định; chưa kiểm chứng hết mọi trường hợp.
HARD_QUOTA_MARKERS = ("PerDay", "per day", "insufficient_quota")
OVERLOAD_MARKERS = ("500", "502", "503", "UNAVAILABLE", "504", "DEADLINE_EXCEEDED", "timed out")

PROVIDERS = {  # nhà cung cấp -> (biến môi trường của key, biến môi trường của tên model)
    "gemini": ("GEMINI_API_KEY", "GEMINI_MODEL"),
    "openai": ("OPENAI_API_KEY", "OPENAI_MODEL"),
}


class QuotaExceededError(RuntimeError):
    """Hết hạn mức gọi API (trong ngày, hoặc hết tiền trong tài khoản)."""


def classify_error(message: str) -> str:
    """Phân loại lỗi API.

    'quota'    : hết hạn mức trong ngày hoặc hết tiền, báo ngay (thử lại cũng không hết).
    'overload' : máy chủ quá tải, hết giờ, hoặc 429 vượt giới hạn mỗi phút, thử lại.
    'other'    : lỗi khác (sai tham số, sai key, sai tên model...), báo ngay.
    """
    if any(m in message for m in QUOTA_MARKERS):
        return "quota" if any(m in message for m in HARD_QUOTA_MARKERS) else "overload"
    if "insufficient_quota" in message:
        return "quota"
    if any(m in message for m in OVERLOAD_MARKERS):
        return "overload"
    return "other"


def get_provider(provider: str | None = None, model: str | None = None) -> tuple[str, str, str]:
    """Trả về (nhà cung cấp, tên biến key, tên model).

    Mặc định đọc LLM_PROVIDER và tên model trong .env; truyền provider/model để dùng model khác
    (ví dụ kiểm tra chéo bằng nhà cung cấp khác với chatbot).
    """
    provider = (provider or os.getenv("LLM_PROVIDER") or "gemini").strip().lower()
    if provider not in PROVIDERS:
        raise RuntimeError(f"LLM_PROVIDER={provider!r} không hợp lệ, chọn một trong {sorted(PROVIDERS)}")
    key_var, model_var = PROVIDERS[provider]
    model = model or os.getenv(model_var)
    if not os.getenv(key_var) or not model:
        raise RuntimeError(f"Thiếu {key_var} hoặc {model_var} trong file .env")
    return provider, key_var, model


_clients: dict = {}
_cache: dict[str, str] | None = None


def _get_client(provider: str, key_var: str):
    if provider not in _clients:
        api_key = os.getenv(key_var)
        if provider == "gemini":
            from google import genai
            from google.genai import types
            # attempts=1: thư viện không tự thử lại; việc thử lại do call_llm quyết định
            _clients[provider] = genai.Client(api_key=api_key, http_options=types.HttpOptions(
                timeout=TIMEOUT_S * 1000, retry_options=types.HttpRetryOptions(attempts=1)))
        else:
            from openai import OpenAI
            # max_retries=0: tắt thử lại của thư viện, cùng lý do như trên
            _clients[provider] = OpenAI(api_key=api_key, timeout=TIMEOUT_S, max_retries=0)
    return _clients[provider]


def _load_cache() -> dict[str, str]:
    global _cache
    if _cache is None:
        _cache = {}
        if config.LLM_CACHE_PATH.exists():
            for line in config.LLM_CACHE_PATH.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    entry = json.loads(line)
                    _cache[entry["key"]] = entry["response"]
    return _cache


def _save_to_cache(key: str, response: str) -> None:
    _load_cache()[key] = response
    config.LLM_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with config.LLM_CACHE_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"key": key, "response": response}, ensure_ascii=False) + "\n")


def cache_key(provider: str, model: str, system: str, prompt: str, json_output: bool, fast: bool) -> str:
    """Khóa cache. Gemini giữ khóa cũ (không có tên nhà cung cấp) để dùng lại cache đã có."""
    parts = [model, system, prompt, json_output, fast]
    if provider != "gemini":
        parts = [provider, *parts]
    return hashlib.sha256(json.dumps(parts).encode("utf-8")).hexdigest()


def _call_gemini(client, model: str, prompt: str, system: str, json_output: bool, fast: bool) -> str:
    from google.genai import types
    generation_config = types.GenerateContentConfig(
        temperature=0,
        system_instruction=system or None,
        response_mime_type="application/json" if json_output else None,
        # fast=True tắt chế độ "suy nghĩ", dùng cho việc đơn giản như viết câu trả lời
        thinking_config=types.ThinkingConfig(thinking_budget=0) if fast else None,
    )
    response = client.models.generate_content(model=model, contents=prompt, config=generation_config)
    return response.text or ""


def _call_openai(client, model: str, prompt: str, system: str, json_output: bool) -> str:
    messages = ([{"role": "system", "content": system}] if system else []) + [
        {"role": "user", "content": prompt}]
    kwargs = {"model": model, "messages": messages, "temperature": 0}
    if json_output:
        kwargs["response_format"] = {"type": "json_object"}
    try:
        response = client.chat.completions.create(**kwargs)
    except Exception as exc:
        # Một số model OpenAI không nhận temperature=0: gọi lại một lần với giá trị mặc định
        if "temperature" not in str(exc):
            raise
        kwargs.pop("temperature")
        response = client.chat.completions.create(**kwargs)
    return response.choices[0].message.content or ""


def call_llm(prompt: str, system: str = "", json_output: bool = False, fast: bool = False,
             provider: str | None = None, model: str | None = None) -> str:
    """Gọi model đã chọn trong .env, nhiệt độ 0 (ít ngẫu nhiên nhất), trả về văn bản.

    fast=True chỉ có tác dụng với Gemini (tắt chế độ suy nghĩ); với OpenAI bị bỏ qua.
    """
    provider, key_var, model = get_provider(provider, model)
    key = cache_key(provider, model, system, prompt, json_output, fast)
    cache = _load_cache()
    if key in cache:
        return cache[key]

    client = _get_client(provider, key_var)
    last_error = None
    for wait in (0, *RETRY_WAITS):
        if wait:
            time.sleep(wait)
        try:
            if provider == "gemini":
                text = _call_gemini(client, model, prompt, system, json_output, fast)
            else:
                text = _call_openai(client, model, prompt, system, json_output)
            _save_to_cache(key, text)
            return text
        except Exception as exc:
            kind = classify_error(str(exc))
            if kind == "quota":
                raise QuotaExceededError(
                    f"Đã hết hạn mức {provider} của model {model}. Thử lại sau, đổi model, "
                    "hoặc đổi LLM_PROVIDER trong .env.") from exc
            if kind == "other":
                raise
            last_error = exc  # quá tải tạm thời: thử lại
    raise RuntimeError(f"{provider} quá tải sau {len(RETRY_WAITS)} lần thử lại: {last_error}")
