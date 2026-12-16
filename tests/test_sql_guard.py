import pytest

from src.sql_guard import is_safe_select


@pytest.mark.parametrize("sql", [
    "SELECT value FROM v_ratios WHERE ticker = 'FPT' AND ratio_name = 'roe'",
    "SELECT ticker, value_bn FROM line_items WHERE item_code = '10' ORDER BY value_bn DESC LIMIT 3",
    "WITH x AS (SELECT * FROM v_ratios) SELECT * FROM x",
    "SELECT ticker FROM companies UNION SELECT ticker FROM line_items",
    "SELECT l.value_bn, d.standard_name FROM line_items l JOIN item_dictionary d "
    "ON l.statement = d.statement AND l.item_code = d.item_code",
])
def test_safe(sql):
    ok, reason = is_safe_select(sql)
    assert ok, reason


@pytest.mark.parametrize("sql", [
    "",
    "DROP TABLE line_items",
    "DELETE FROM line_items",
    "UPDATE line_items SET value_bn = 0",
    "INSERT INTO companies VALUES ('X', 'X', 'X', 'X')",
    "SELECT 1; DROP TABLE line_items",          # hai câu lệnh
    "SELECT * FROM sqlite_master",              # bảng hệ thống
    "PRAGMA table_info(line_items)",
    "ATTACH DATABASE 'x.db' AS x",
    "SELECT * FROM line_items WHERE",           # lỗi cú pháp
])
def test_unsafe(sql):
    ok, _ = is_safe_select(sql)
    assert not ok
