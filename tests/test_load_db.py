import sqlite3

from src.load_db import SCHEMA, build_ratio_view_sql

ROE = {"name": "roe", "type": "ratio", "unit": "percent",
       "numerator": {"statement": "KQKD", "code": "61",
                     "fallback": {"statement": "KQKD", "code": "60"},
                     "fallback_if_absent": [{"statement": "KQKD", "code": "62"},
                                            {"statement": "CDKT", "code": "429"}]},
       "denominator": {"statement": "CDKT", "code": "400"}}


def roe_of(rows: list[tuple]) -> float | None:
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA)
    conn.executemany("INSERT INTO line_items (ticker, fiscal_year, statement, item_code, value_bn) "
                     "VALUES ('X', 2025, ?, ?, ?)", rows)
    conn.execute(build_ratio_view_sql([ROE]))
    row = conn.execute("SELECT value FROM v_ratios").fetchone()
    return row[0] if row else None


def test_roe_uses_code_61_when_present():
    assert roe_of([("KQKD", "61", 8), ("KQKD", "60", 10), ("CDKT", "400", 100)]) == 0.08


def test_roe_falls_back_to_60_without_minority_interest():
    assert roe_of([("KQKD", "60", 10), ("CDKT", "400", 100)]) == 0.10


def test_roe_no_fallback_when_minority_interest_exists():
    # có 62 (cổ đông thiểu số) mà thiếu 61: không được dùng 60
    assert roe_of([("KQKD", "60", 10), ("KQKD", "62", 2), ("CDKT", "400", 100)]) is None
    assert roe_of([("KQKD", "60", 10), ("CDKT", "429", 5), ("CDKT", "400", 100)]) is None
