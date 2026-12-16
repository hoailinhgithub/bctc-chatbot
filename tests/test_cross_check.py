from eval.cross_check import compare_rows, compare_status, pick_sample


def test_same_values_agree_even_in_percent_form():
    gold = [{"ticker": "PNJ", "value": 0.2306}]
    assert compare_rows(gold, [{"ticker": "PNJ", "roe_pct": 23.06}])[0]


def test_different_row_count_disagrees():
    # "cao nhất" mà model kiểm tra trả cả bảng: không được tính là đồng ý
    gold = [{"ticker": "PLX", "value": 3.7}]
    ok, reason = compare_rows(gold, [{"ticker": "PLX", "value": 3.7}, {"ticker": "MWG", "value": 2.1}])
    assert not ok and "số dòng" in reason


def test_different_value_or_ticker_disagrees():
    gold = [{"ticker": "PLX", "value": 3.7}]
    assert not compare_rows(gold, [{"ticker": "PLX", "value": 3.9}])[0]
    assert not compare_rows(gold, [{"ticker": "MWG", "value": 3.7}])[0]


def test_year_column_is_not_used_as_value():
    gold = [{"ticker": "X", "value_bn": 2025.0}]
    assert not compare_rows(gold, [{"ticker": "X", "fiscal_year": 2025, "value_bn": 10.0}])[0]


def test_status_and_sample():
    assert compare_status("refused", "refused")[0]
    assert not compare_status("ambiguous", "out_of_scope")[0]
    ids = [f"Q{i:02d}" for i in range(1, 21)]
    assert pick_sample(ids) == pick_sample(ids)  # lặp lại được
    assert len(pick_sample(ids)) == 5
