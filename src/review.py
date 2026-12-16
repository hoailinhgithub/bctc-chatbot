"""Tạo danh sách ô cần duyệt tay kèm ảnh cắt từ PDF (bước A3).

Nguồn ô nghi lỗi:
  - ràng buộc kế toán không đạt (validation_report.csv): mọi mã số trong ràng buộc đó
  - ô không đọc được số (normalize_errors.csv)
  - chỉ tiêu trùng mã khác giá trị (duplicates.csv)

Kết quả:
  - data/review/<ticker>_<statement>_<mã>_p<trang>.png: ảnh dòng đó trên PDF
  - data/review/review_list.csv: danh sách ô, giá trị OCR, lý do, đường dẫn ảnh
Người duyệt mở ảnh, so với số OCR; ô nào sai thì ghi một dòng vào data/corrections.csv.

Chạy: python -m src.review
"""
import re

import pandas as pd

from src import config
from src.normalize import CORRECTION_COLUMNS

CROP_MARGIN = 45  # pixel thêm trên/dưới dòng để thấy cả dòng kề khi đối chiếu


def codes_in_rule(rule: str) -> list[tuple[str, str]]:
    """Lấy các (báo cáo, mã số) trong tên ràng buộc.

    "20=10-11" -> mã 20, 10, 11 (báo cáo lấy từ dòng báo cáo);
    ràng buộc chéo "LCTT70=CDKT110" -> (LCTT, 70), (CDKT, 110).
    """
    cross = re.findall(r"(CDKT|KQKD|LCTT)(\d{2,3}[a-z]?)", rule)
    if cross:
        return cross
    return [("", code) for code in re.findall(r"\d{2,3}[a-z]?", rule)]


def collect_review_items(validation: pd.DataFrame, errors: pd.DataFrame,
                         duplicates: pd.DataFrame) -> pd.DataFrame:
    """Gom các (ticker, statement, item_code, fiscal_year) cần duyệt, kèm lý do. Hàm thuần."""
    items = []
    for r in validation[validation["status"] == "fail"].itertuples(index=False):
        for statement, code in codes_in_rule(r.rule):
            items.append({"ticker": r.ticker, "statement": statement or r.statement,
                          "item_code": code, "fiscal_year": int(r.fiscal_year),
                          "reason": f"ràng buộc {r.rule} lệch {r.diff_pct:.1%}"})
    for r in errors.itertuples(index=False):
        items.append({"ticker": r.ticker, "statement": r.statement, "item_code": str(r.item_code),
                      "fiscal_year": int(r.fiscal_year), "reason": "không đọc được số"})
    for r in duplicates.itertuples(index=False):
        items.append({"ticker": r.ticker, "statement": r.statement, "item_code": str(r.item_code),
                      "fiscal_year": int(r.fiscal_year), "reason": "trùng mã, khác giá trị"})
    if not items:
        return pd.DataFrame(columns=["ticker", "statement", "item_code", "fiscal_year", "reason"])
    df = pd.DataFrame(items)
    # một ô có thể bị nhiều lý do: gộp lý do lại
    key = ["ticker", "statement", "item_code", "fiscal_year"]
    return df.groupby(key, as_index=False)["reason"].agg(lambda s: "; ".join(sorted(set(s))))


def crop_row_image(pdf_path, page_no: int, y0: int, y1: int, out_path) -> None:
    """Cắt dải ngang chứa dòng (y0..y1, pixel ở TABLE_DPI) từ trang PDF và lưu PNG."""
    import pdfplumber
    from src.extract_pdf import TABLE_DPI

    with pdfplumber.open(pdf_path) as pdf:
        image = pdf.pages[page_no - 1].to_image(resolution=TABLE_DPI).original
    top, bottom = max(0, y0 - CROP_MARGIN), min(image.height, y1 + CROP_MARGIN)
    image.crop((0, top, image.width, bottom)).save(out_path)


def main() -> None:
    validation = pd.read_csv(config.VALIDATION_PATH)
    errors = pd.read_csv(config.NORMALIZE_ERRORS_PATH, dtype={"item_code": str}) if config.NORMALIZE_ERRORS_PATH.stat().st_size > 2 else pd.DataFrame()
    dup_path = config.PROCESSED_DIR / "duplicates.csv"
    duplicates = pd.read_csv(dup_path, dtype={"item_code": str}) if dup_path.exists() and dup_path.stat().st_size > 2 else pd.DataFrame()
    raw = pd.read_csv(config.RAW_ROWS_PATH, dtype={"item_code": str, "value_cur_raw": str,
                                                   "value_prev_raw": str})

    items = collect_review_items(validation, errors if len(errors) else pd.DataFrame(columns=["ticker"]),
                                 duplicates if len(duplicates) else pd.DataFrame(columns=["ticker"]))
    config.REVIEW_DIR.mkdir(parents=True, exist_ok=True)
    out, missing = [], 0
    for it in items.itertuples(index=False):
        rows = raw[(raw.ticker == it.ticker) & (raw.statement == it.statement) & (raw.item_code == it.item_code)]
        if rows.empty:
            missing += 1  # mã không có trong bảng (OCR sót cả dòng): ghi để người tìm trên PDF
            out.append({**it._asdict(), "page": None, "ocr_raw": None, "image": None,
                        "reason": it.reason + "; KHÔNG có dòng này trong kết quả OCR"})
            continue
        column = "value_cur_raw" if it.fiscal_year == config.CURRENT_YEAR else "value_prev_raw"
        for r in rows.itertuples(index=False):
            image = config.REVIEW_DIR / f"{it.ticker}_{it.statement}_{it.item_code}_p{r.page}_y{int(r.y0)}.png"
            if not image.exists():
                crop_row_image(config.PDF_DIR / r.source_file, int(r.page), int(r.y0), int(r.y1), image)
            out.append({**it._asdict(), "page": int(r.page), "ocr_raw": getattr(r, column),
                        "image": image.relative_to(config.ROOT).as_posix()})

    review = pd.DataFrame(out)
    review["page"] = review["page"].astype("Int64")  # ghi "9" thay vì "9.0" (có ô trống nên cần Int64)
    review.to_csv(config.REVIEW_DIR / "review_list.csv", index=False)
    if not config.CORRECTIONS_PATH.exists():
        pd.DataFrame(columns=CORRECTION_COLUMNS).to_csv(config.CORRECTIONS_PATH, index=False)
    print(f"Ô cần duyệt: {len(out)} (không có trong OCR: {missing}) -> {config.REVIEW_DIR / 'review_list.csv'}")
    print(f"Ghi bản sửa vào: {config.CORRECTIONS_PATH}")


if __name__ == "__main__":
    main()
