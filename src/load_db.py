"""Bước 5: nạp dữ liệu đã kiểm tra vào SQLite và tạo view v_ratios.

Chạy: python -m src.load_db
Đầu ra: bctc.db (tạo mới hoàn toàn mỗi lần chạy).
"""
import sqlite3

import pandas as pd
import yaml

from src import config

ITEM_DICTIONARY_PATH = config.ROOT / "data" / "item_dictionary.csv"
SEMANTIC_LAYER_PATH = config.ROOT / "semantic_layer.yaml"

SCHEMA = """
CREATE TABLE companies (
  ticker TEXT PRIMARY KEY, name TEXT, exchange TEXT, industry TEXT,
  aliases TEXT  -- tên gọi thường dùng, cách nhau bằng dấu ;
);
CREATE TABLE item_dictionary (
  statement TEXT, item_code TEXT, standard_name TEXT, parent_code TEXT,
  PRIMARY KEY (statement, item_code)
);
CREATE TABLE line_items (
  ticker TEXT, fiscal_year INTEGER, statement TEXT, item_code TEXT,
  item_name TEXT, value_bn REAL, source_file TEXT, page INTEGER,
  PRIMARY KEY (ticker, fiscal_year, statement, item_code)
);
"""


def item_value_sql(statement: str, code: str, year_offset: int = 0) -> str:
    """Câu SQL con lấy giá trị một chỉ tiêu của công ty t ở năm t.fiscal_year + year_offset."""
    return (f"(SELECT value_bn FROM line_items WHERE ticker = t.ticker "
            f"AND fiscal_year = t.fiscal_year + {year_offset} "
            f"AND statement = '{statement}' AND item_code = '{code}')")


def item_exists_sql(statement: str, code: str) -> str:
    """Điều kiện SQL: công ty t có dòng chỉ tiêu này ở năm t."""
    return (f"EXISTS (SELECT 1 FROM line_items WHERE ticker = t.ticker "
            f"AND fiscal_year = t.fiscal_year AND statement = '{statement}' AND item_code = '{code}')")


def term_sql(term: dict) -> str:
    """Một vế của công thức; nếu average thì lấy trung bình năm t và năm t-1.

    Thiếu năm trước thì kết quả là NULL (SQLite: NULL cộng gì cũng ra NULL), nên chỉ số
    bình quân của năm sớm nhất tự động không có — đúng với giới hạn dữ liệu.

    fallback: chỉ tiêu thay thế khi chỉ tiêu chính không có, CHỈ KHI mọi chỉ tiêu trong
    fallback_if_absent cũng không có (quy tắc kế toán định nghĩa sẵn, không phải đoán).
    """
    current = item_value_sql(term["statement"], term["code"])
    if "fallback" in term:
        fb = term["fallback"]
        absent = " AND ".join(f"NOT {item_exists_sql(c['statement'], c['code'])}"
                              for c in term.get("fallback_if_absent", [])) or "1"
        current = (f"COALESCE({current}, CASE WHEN {absent} "
                   f"THEN {item_value_sql(fb['statement'], fb['code'])} END)")
    if term.get("average"):
        previous = item_value_sql(term["statement"], term["code"], -1)
        return f"(({current} + {previous}) / 2.0)"
    return current


def ratio_select_sql(ratio: dict) -> str:
    """Một khối SELECT tính một chỉ số cho mọi (công ty, năm)."""
    if ratio["type"] == "ratio":
        value = f"{term_sql(ratio['numerator'])} / {term_sql(ratio['denominator'])}"
    elif ratio["type"] == "growth":
        num = ratio["numerator"]
        value = (f"{item_value_sql(num['statement'], num['code'])} / "
                 f"{item_value_sql(num['statement'], num['code'], -1)} - 1")
    else:
        raise ValueError(f"Loại chỉ số chưa hỗ trợ: {ratio['type']}")
    return (f"SELECT t.ticker, t.fiscal_year, '{ratio['name']}' AS ratio_name, "
            f"'{ratio['unit']}' AS unit, {value} AS value "
            f"FROM (SELECT DISTINCT ticker, fiscal_year FROM line_items) t")


def build_ratio_view_sql(ratios: list[dict]) -> str:
    """View v_ratios: ghép các khối SELECT, bỏ dòng không tính được (NULL)."""
    union = "\nUNION ALL\n".join(ratio_select_sql(r) for r in ratios)
    return f"CREATE VIEW v_ratios AS SELECT * FROM (\n{union}\n) WHERE value IS NOT NULL;"


def main() -> None:
    companies = pd.read_csv(config.TICKERS_PATH)
    dictionary = pd.read_csv(ITEM_DICTIONARY_PATH, dtype=str)
    line_items = pd.read_csv(config.LINE_ITEMS_PATH, dtype={"item_code": str})
    ratios = yaml.safe_load(SEMANTIC_LAYER_PATH.read_text(encoding="utf-8"))["ratios"]

    if config.DB_PATH.exists():
        config.DB_PATH.unlink()  # tạo mới để không lẫn dữ liệu cũ
    with sqlite3.connect(config.DB_PATH) as conn:
        conn.executescript(SCHEMA)
        companies.to_sql("companies", conn, if_exists="append", index=False)
        dictionary.to_sql("item_dictionary", conn, if_exists="append", index=False)
        line_items.to_sql("line_items", conn, if_exists="append", index=False)
        conn.execute(build_ratio_view_sql(ratios))
        n_ratios = conn.execute("SELECT COUNT(*) FROM v_ratios").fetchone()[0]

    print(f"companies: {len(companies)}, item_dictionary: {len(dictionary)}, line_items: {len(line_items)}")
    print(f"v_ratios: {n_ratios} giá trị ({len(ratios)} chỉ số) -> {config.DB_PATH}")


if __name__ == "__main__":
    main()
