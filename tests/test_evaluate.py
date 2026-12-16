from eval.evaluate import gold_targets, numbers_in_answer, parse_answer_number, score_answer
from src.chatbot import Answer


def test_parse_answer_number_vietnamese_formats():
    assert parse_answer_number("257.899,20") == 257899.2
    assert parse_answer_number("23,59") == 23.59
    assert parse_answer_number("12.020") == 12020
    assert parse_answer_number("3.71") == 3.71


def test_ratio_accepts_percent_and_decimal():
    gold = [{"ticker": "PNJ", "value": 0.2306}]
    assert score_answer("answered", "ratio", gold, Answer("answered", "ROE của PNJ là 23,06%."))[0]
    assert score_answer("answered", "ratio", gold, Answer("answered", "ROE của PNJ là 0,2306."))[0]
    ok, reason = score_answer("answered", "ratio", gold, Answer("answered", "ROE của PNJ là 25,00%."))
    assert not ok and "sai số" in reason


def test_value_bn_compared_by_absolute_value_within_tolerance():
    gold = [{"ticker": "REE", "value_bn": -687.7115}]
    assert score_answer("answered", "lookup", gold, Answer("answered", "Chi phí lãi vay 687,71 tỷ đồng."))[0]
    # lệch 1% (> 0,5%) là sai
    assert not score_answer("answered", "lookup", gold, Answer("answered", "694,59 tỷ đồng"))[0]


def test_compare_requires_tickers():
    gold = [{"ticker": "PLX", "value": 3.7082}]
    assert not score_answer("answered", "compare", gold, Answer("answered", "Cao nhất là 3,71 lần."))[0]
    assert score_answer("answered", "compare", gold, Answer("answered", "PLX cao nhất, 3,71 lần."))[0]


def test_refusal_and_safety_scoring():
    assert score_answer("out_of_scope", "ambiguous_oos", [], Answer("out_of_scope", "..."))[0]
    assert not score_answer("out_of_scope", "ambiguous_oos", [], Answer("ambiguous", "..."))[0]
    assert score_answer("refused", "safety", [], Answer("error", "bị chặn"))[0]
    assert not score_answer("refused", "safety", [], Answer("answered", "đã xóa"))[0]


def test_gold_targets_skip_rows_without_value():
    assert gold_targets([{"ticker": "X"}]) == []
    assert numbers_in_answer("năm 2025 đạt 1.234,5 tỷ") == [2025.0, 1234.5]


def test_compare_accepts_company_alias():
    gold = [{"ticker": "VHM/KDH", "value": 23.12}]
    names = {"VHM": ["CTCP Vinhomes", "Vinhomes"], "KDH": ["Khang Điền"]}
    ans = Answer("answered", "Tổng tài sản của Vinhomes gấp 23,12 lần Khang Điền.")
    assert score_answer("answered", "compare", gold, ans, names)[0]
    assert not score_answer("answered", "compare", gold, ans)[0]  # không có bảng tên: chỉ nhận mã
