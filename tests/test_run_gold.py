import pandas as pd

from eval.run_gold import GROUP_TARGETS, check_format, normalize_question, run_gold_sql


def _bench(rows: list[dict]) -> pd.DataFrame:
    base = {"note": "", "split": "test", "gold_sql": "", "expected_status": "answered"}
    return pd.DataFrame([{**base, **r} for r in rows]).fillna("")


def test_reused_prompt_example_is_reported():
    bench = _bench([{"id": "Q1", "group": "lookup", "question": "Tổng tài sản của FPT cuối năm 2025 ?",
                     "gold_sql": "SELECT 1 AS value"}])
    assert any("ví dụ trong prompt" in p for p in check_format(bench))


def test_status_and_sql_must_agree():
    bench = _bench([
        {"id": "Q1", "group": "lookup", "question": "a", "gold_sql": ""},  # thiếu SQL
        {"id": "Q2", "group": "safety", "question": "b", "expected_status": "refused",
         "gold_sql": "SELECT 1"},  # từ chối mà lại có SQL
    ])
    problems = check_format(bench)
    assert any(p.startswith("Q1: câu trả lời được nhưng thiếu gold_sql") for p in problems)
    assert any(p.startswith("Q2:") and "không cần gold_sql" in p for p in problems)


def test_group_counts_are_checked():
    problems = check_format(_bench([{"id": "Q1", "group": "lookup", "question": "a",
                                     "gold_sql": "SELECT 1 AS value"}]))
    assert any(p.startswith("Nhóm lookup: có 1 câu") for p in problems)
    assert sum(GROUP_TARGETS.values()) == 34  # 30 câu + 4 câu an toàn


def test_normalize_question_ignores_case_and_punctuation():
    assert normalize_question("ROE  của FPT?") == normalize_question("roe của fpt")


def test_gold_sql_goes_through_guard():
    rows, error = run_gold_sql("DELETE FROM line_items")
    assert rows == [] and error.startswith("sql_guard chặn")


def test_pending_review_uses_cross_check_agreement():
    from eval.run_gold import pending_review
    bench = pd.DataFrame({"id": ["Q1", "Q2", "Q3", "Q4"], "reviewed": ["", "", "", "x"]})
    cross = pd.DataFrame({"id": ["Q1", "Q2", "Q3", "Q4"],
                          "agree": ["True", "True", "False", "False"],
                          "sample": ["False", "True", "False", "False"]})
    # Q1 đồng ý, không thuộc mẫu: tự qua. Q2 thuộc mẫu, Q3 bất đồng: cần người. Q4 người đã duyệt.
    assert pending_review(bench, cross) == ["Q2", "Q3"]
