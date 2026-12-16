"""Tổng hợp chỉ số chất lượng trích xuất E1–E6. Xem mục Kết quả trong README.

Đọc các file kết quả của pipeline, không chạy lại OCR. README lấy số từ file JSON này,
không gõ tay. E7 (thời gian OCR) đo từ log chạy nên không tính ở đây.

Chạy: python -m eval.extraction_metrics
"""
import json

import pandas as pd

from src import config

STATEMENTS = {"CDKT", "KQKD", "LCTT"}
OUT_PATH = config.ROOT / "eval" / "results" / "extraction_metrics.json"


def page_coverage(pages: pd.DataFrame, tickers: list[str]) -> dict:
    """E1: công ty tìm đủ 3 báo cáo."""
    found = pages.groupby("ticker")["statement"].apply(set).to_dict()
    complete = [t for t in tickers if found.get(t, set()) >= STATEMENTS]
    return {"complete": len(complete), "total": len(tickers),
            "missing": {t: sorted(STATEMENTS - found.get(t, set())) for t in tickers if t not in complete}}


def constraint_pass_rate(validation: pd.DataFrame) -> dict:
    """E2: ràng buộc đạt / ràng buộc kiểm được (bỏ ràng buộc thiếu vế trái), tổng và theo công ty."""
    checked = validation[validation["status"].isin(["pass", "fail"])]
    by_ticker = checked.groupby("ticker")["status"].apply(lambda s: f"{(s == 'pass').sum()}/{len(s)}")
    passed = int((checked["status"] == "pass").sum())
    return {"passed": passed, "checked": len(checked),
            "rate": round(passed / len(checked), 4) if len(checked) else None,
            "by_ticker": by_ticker.to_dict()}


def readable_cell_rate(raw_rows: pd.DataFrame, errors: pd.DataFrame) -> dict:
    """E3: 1 − ô sai mẫu số / tổng ô có chữ (ô trống không tính)."""
    cells = int(raw_rows[["value_cur_raw", "value_prev_raw"]].notna().sum().sum())
    bad = len(errors)
    return {"unreadable": bad, "cells": cells, "rate": round(1 - bad / cells, 4) if cells else None}


def main() -> None:
    tickers = pd.read_csv(config.TICKERS_PATH)["ticker"].tolist()
    pages = pd.read_csv(config.PAGES_PATH)
    raw = pd.read_csv(config.RAW_ROWS_PATH, dtype=str)
    errors = pd.read_csv(config.NORMALIZE_ERRORS_PATH) if config.NORMALIZE_ERRORS_PATH.stat().st_size > 2 else pd.DataFrame()
    validation = pd.read_csv(config.VALIDATION_PATH)
    log = pd.read_csv(config.EXTRACT_LOG_PATH) if config.EXTRACT_LOG_PATH.stat().st_size > 2 else pd.DataFrame(columns=["issue"])
    log_path = config.PROCESSED_DIR / "corrections_log.csv"  # do src.normalize ghi
    correction_log = pd.read_csv(log_path) if log_path.exists() else pd.DataFrame(columns=["status"])
    status_counts = correction_log["status"].value_counts().to_dict()

    metrics = {
        "E1_page_coverage": page_coverage(pages, tickers),
        "E2_constraint_pass": constraint_pass_rate(validation),
        "E3_readable_cells": readable_cell_rate(raw, errors),
        # E4: số ô người sửa tay đã áp dụng (applied: sửa số OCR sai; added: thêm dòng OCR bỏ sót)
        "E4_manual_corrections": {
            "applied": int(status_counts.get("applied", 0)),
            "added": int(status_counts.get("added", 0)),
            "not_applied": int(sum(v for k, v in status_counts.items() if k not in ("applied", "added"))),
        },
        "E6_extract_warnings": log["issue"].value_counts().to_dict(),
        "rows_extracted": len(raw),
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(metrics, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
