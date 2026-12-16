"""Gọi PaddleOCR trên một trang PDF, có lưu cache.

Chỉ dùng trên máy phát triển (cần paddleocr trong requirements-dev.txt).
Kết quả mỗi lần OCR được lưu thành JSON: chạy lại không phải OCR lại (mỗi trang mất ~40 giây).
"""
import json
import os
from pathlib import Path

import pdfplumber

from src import config

# Model nhẹ (mobile): thử trên trang CDKT của FPT đọc đúng 40/40 số, nhanh gấp ~3 lần model medium
DET_MODEL = "PP-OCRv5_mobile_det"
REC_MODEL = "PP-OCRv5_mobile_rec"

_engine = None
_rec_model = None


def _get_engine():
    """Tạo PaddleOCR một lần duy nhất (tạo mất vài giây)."""
    global _engine
    if _engine is None:
        from paddleocr import PaddleOCR  # import ở đây để module khác không cần cài paddle

        _engine = PaddleOCR(
            text_detection_model_name=DET_MODEL,
            text_recognition_model_name=REC_MODEL,
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
            # Paddle 3.3.1 trên CPU Windows lỗi khi bật oneDNN (NotImplementedError), nên tắt
            enable_mkldnn=False,
            cpu_threads=max(1, (os.cpu_count() or 4) - 2),
        )
    return _engine


def ocr_page(pdf_path: Path, page_no: int, dpi: int, top_fraction: float = 1.0) -> dict:
    """OCR một trang (đánh số từ 1). top_fraction < 1 thì chỉ OCR phần đầu trang.

    Trả về {"width", "height", "boxes"}; mỗi hộp chữ gồm text, score, x0, y0, x1, y1
    (pixel trên ảnh ở độ phân giải dpi).
    """
    config.OCR_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = config.OCR_CACHE_DIR / f"{pdf_path.stem}_p{page_no}_d{dpi}_t{int(top_fraction * 100)}.json"
    if cache_file.exists():
        return json.loads(cache_file.read_text(encoding="utf-8"))

    with pdfplumber.open(pdf_path) as pdf:
        image = pdf.pages[page_no - 1].to_image(resolution=dpi).original
    if top_fraction < 1.0:
        image = image.crop((0, 0, image.width, int(image.height * top_fraction)))
    image_path = config.OCR_CACHE_DIR / "_current_page.png"
    image.convert("RGB").save(image_path)

    result = _get_engine().predict(str(image_path))[0]
    boxes = [
        {"text": text, "score": round(float(score), 4),
         "x0": int(b[0]), "y0": int(b[1]), "x1": int(b[2]), "y1": int(b[3])}
        for text, score, b in zip(result["rec_texts"], result["rec_scores"], result["rec_boxes"])
    ]
    payload = {"width": image.width, "height": image.height, "boxes": boxes}
    cache_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return payload


def _get_rec_model():
    """Model chỉ nhận dạng chữ (không dò vùng chữ), dùng cho ô nhỏ đã cắt sẵn."""
    global _rec_model
    if _rec_model is None:
        from paddleocr import TextRecognition

        _rec_model = TextRecognition(model_name=REC_MODEL, enable_mkldnn=False)
    return _rec_model


def recognize_code_cells(pdf_path: Path, page_no: int, dpi: int, cells: list[tuple[int, int, int, int]]) -> list[dict]:
    """Nhận dạng lại từng ô mã số đã cắt (x0, y0, x1, y1).

    Lý do: khi các dòng sát nhau, bước dò vùng chữ gộp nhiều mã số thành một hộp cao
    (ví dụ '22242528' thay cho 21..26). Cắt riêng ô ở độ cao từng dòng tên chỉ tiêu
    rồi chỉ nhận dạng thì đọc đúng.
    """
    config.OCR_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = config.OCR_CACHE_DIR / f"{pdf_path.stem}_p{page_no}_d{dpi}_codes.json"
    if cache_file.exists():
        cached = json.loads(cache_file.read_text(encoding="utf-8"))
        if [tuple(c["cell"]) for c in cached] == [tuple(c) for c in cells]:
            return cached
    if not cells:
        return []

    import numpy as np

    with pdfplumber.open(pdf_path) as pdf:
        image = pdf.pages[page_no - 1].to_image(resolution=dpi).original.convert("RGB")
    # Paddle nhận ảnh numpy theo thứ tự kênh BGR
    crops = [np.array(image.crop(cell))[:, :, ::-1] for cell in cells]
    outputs = _get_rec_model().predict(crops, batch_size=16)
    result = [{"cell": list(cell), "text": out["rec_text"], "score": round(float(out["rec_score"]), 4)}
              for cell, out in zip(cells, outputs)]
    cache_file.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return result
