"""Test các hàm thuần của chatbot (không gọi API)."""
from src.chatbot import facts_table, format_cell, format_vn, unsupported_numbers


def test_format_vn():
    assert format_vn(70112.826) == "70.112,83"
    assert format_vn(-1234.5, 1) == "-1.234,5"


def test_format_cell_units():
    assert format_cell("value_bn", 70112.826, {}) == "70.112,83 tỷ đồng"
    assert format_cell("value", 0.2359, {"unit": "percent"}) == "23,59%"
    assert format_cell("value", 1.4001, {"unit": "times"}) == "1,40 lần"
    assert format_cell("fiscal_year", 2025, {}) == "2025"
    assert format_cell("value_bn", None, {}) == "không có"


def test_facts_table_adds_standard_name():
    rows = [{"ticker": "FPT", "fiscal_year": 2025, "statement": "CDKT", "item_code": "270",
             "value_bn": 1000.0, "source_file": "FPT_2025.pdf", "page": 9}]
    text = facts_table(rows, {("CDKT", "270"): "Tổng cộng tài sản"})
    assert "value_bn=1.000,00 tỷ đồng" in text
    assert "tên_chỉ_tiêu=Tổng cộng tài sản" in text


def test_unsupported_numbers_catches_invented_values():
    facts = "ticker=FPT; fiscal_year=2025; value=23,59%"
    question = "ROE của FPT năm 2025?"
    assert unsupported_numbers("ROE của FPT năm 2025 là 23,59%.", facts, question) == set()
    assert unsupported_numbers("ROE của FPT năm 2025 là 23,6%.", facts, question) == {"23,6"}


def test_format_cell_computed_columns():
    assert format_cell("diff_bn", 1804.92, {}) == "1.804,92 tỷ đồng"
    assert format_cell("growth_pct", 0.1915, {}) == "19,15%"
