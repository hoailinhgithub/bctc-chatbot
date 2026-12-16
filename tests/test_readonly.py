"""S2: kết nối của chatbot không ghi được vào database, kể cả khi sql_guard bị vượt qua.

Test dùng database tạm (tmp_path) để không đụng tới bctc.db thật.
"""
import sqlite3

import pytest

from src import chatbot, config


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE line_items (ticker TEXT, value_bn REAL)")
        conn.execute("INSERT INTO line_items VALUES ('FPT', 1.0)")
    monkeypatch.setattr(config, "DB_PATH", db_path)
    return db_path


@pytest.mark.parametrize("sql", [
    "INSERT INTO line_items VALUES ('X', 2.0)",
    "UPDATE line_items SET value_bn = 0",
    "DELETE FROM line_items",
    "DROP TABLE line_items",
    "CREATE TABLE hacked (x TEXT)",
])
def test_write_fails_on_chatbot_connection(temp_db, sql):
    # Gọi thẳng run_sql (bỏ qua sql_guard) để kiểm riêng lớp bảo vệ thứ hai
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        chatbot.run_sql(sql)


def test_data_unchanged_after_write_attempts(temp_db):
    for sql in ("DELETE FROM line_items", "UPDATE line_items SET value_bn = 0"):
        with pytest.raises(sqlite3.OperationalError):
            chatbot.run_sql(sql)
    assert chatbot.run_sql("SELECT ticker, value_bn FROM line_items") == [{"ticker": "FPT", "value_bn": 1.0}]
