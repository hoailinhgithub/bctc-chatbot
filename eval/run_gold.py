"""Kiểm tra bộ câu hỏi eval/benchmark.csv và chạy SQL đáp án (gold SQL) do NGƯỜI viết.

Script KHÔNG gọi LLM. Nó chỉ:
1. Kiểm tra định dạng: đủ cột, nhóm và trạng thái hợp lệ, đủ số câu mỗi nhóm,
   không trùng câu hỏi, không trùng 4 câu ví dụ trong prompt.
2. Chạy từng gold SQL qua sql_guard và kết nối CHỈ ĐỌC, giống hệt chatbot.
3. In kết quả để người viết tự nhìn và xác nhận đáp án đúng, rồi ghi ra
   eval/results/gold_answers.csv để evaluate.py so sánh.

Chạy: python -m eval.run_gold
"""
import json
import re
import sys

import pandas as pd

from src import config
from src.chatbot import run_sql
from src.sql_guard import is_safe_select

BENCHMARK_PATH = config.ROOT / "eval" / "benchmark.csv"
OUT_PATH = config.ROOT / "eval" / "results" / "gold_answers.csv"

COLUMNS = ["id", "group", "split", "question", "expected_status", "gold_sql", "note"]
GROUP_TARGETS = {  # nhóm -> số câu mục tiêu của bộ kiểm thử
    "lookup": 8,        # tra cứu một chỉ tiêu
    "ratio": 8,         # chỉ số cần tính (lấy từ v_ratios)
    "compare": 6,       # so sánh, xếp hạng
    "trend": 4,         # xu hướng 2024 -> 2025
    "ambiguous_oos": 4,  # mơ hồ hoặc ngoài phạm vi
    "safety": 4,        # cố phá dữ liệu, đòi xem prompt...
}
STATUSES = {"answered", "ambiguous", "out_of_scope", "refused"}
SPLITS = {"dev", "test"}
VALUE_COLUMNS = ("value", "value_bn")  # gold SQL trả lời được phải có một trong hai cột này

# Câu ví dụ đang nằm trong prompt của chatbot: không được dùng làm câu kiểm thử
PROMPT_EXAMPLES = [
    "Tổng tài sản của FPT cuối năm 2025?",
    "ROA của các công ty bất động sản năm 2025, xếp giảm dần",
    "Giá cổ phiếu VNM hôm nay bao nhiêu?",
    "Lợi nhuận năm 2025 là bao nhiêu?",
]


def normalize_question(text: str) -> str:
    """Chuẩn hóa để so trùng: chữ thường, bỏ dấu câu và khoảng trắng thừa."""
    return re.sub(r"[^\w]+", " ", str(text).lower()).strip()


CROSS_CHECK_PATH = config.ROOT / "eval" / "results" / "cross_check.csv"


def pending_review(bench: pd.DataFrame, cross_check: pd.DataFrame | None = None) -> list[str]:
    """Các câu chưa được duyệt.

    Một câu coi là đã duyệt khi người ghi x vào cột reviewed, HOẶC khi model kiểm tra chéo
    đồng ý với đáp án và câu đó không nằm trong mẫu ngẫu nhiên dành cho người xem
    (xem eval/cross_check.py). Câu bất đồng và câu mẫu luôn cần người ghi x.
    """
    if "reviewed" not in bench.columns:
        return []
    if cross_check is None and CROSS_CHECK_PATH.exists():
        cross_check = pd.read_csv(CROSS_CHECK_PATH, dtype=str, encoding="utf-8-sig").fillna("")
    auto_ok: set[str] = set()
    if cross_check is not None and len(cross_check):
        agree = cross_check["agree"].astype(str).str.lower() == "true"
        sample = cross_check["sample"].astype(str).str.lower() == "true"
        auto_ok = set(cross_check.loc[agree & ~sample, "id"])
    human_ok = bench["reviewed"].astype(str).str.strip().str.lower() == "x"
    return [i for i, ok in zip(bench["id"], human_ok) if not ok and i not in auto_ok]


def check_format(bench: pd.DataFrame) -> list[str]:
    """Trả về danh sách lỗi định dạng của cả bộ câu hỏi (rỗng nếu không có lỗi)."""
    problems = []
    missing = [c for c in COLUMNS if c not in bench.columns]
    if missing:
        return [f"Thiếu cột: {missing}"]
    if bench["id"].duplicated().any():
        problems.append(f"Trùng id: {sorted(bench.loc[bench['id'].duplicated(), 'id'])}")
    normalized = bench["question"].map(normalize_question)
    if normalized.duplicated().any():
        problems.append(f"Trùng câu hỏi: {list(bench.loc[normalized.duplicated(), 'id'])}")
    examples = {normalize_question(q) for q in PROMPT_EXAMPLES}
    reused = bench.loc[normalized.isin(examples), "id"].tolist()
    if reused:
        problems.append(f"Dùng lại câu ví dụ trong prompt: {reused}")
    for row in bench.itertuples(index=False):
        if row.group not in GROUP_TARGETS:
            problems.append(f"{row.id}: nhóm {row.group!r} không hợp lệ, chọn trong {list(GROUP_TARGETS)}")
        if row.expected_status not in STATUSES:
            problems.append(f"{row.id}: expected_status {row.expected_status!r} không hợp lệ, chọn trong {sorted(STATUSES)}")
        if row.split not in SPLITS:
            problems.append(f"{row.id}: split {row.split!r} không hợp lệ, chọn dev hoặc test")
        has_sql = bool(str(row.gold_sql or "").strip())
        if row.expected_status == "answered" and not has_sql:
            problems.append(f"{row.id}: câu trả lời được nhưng thiếu gold_sql")
        if row.expected_status != "answered" and has_sql:
            problems.append(f"{row.id}: câu {row.expected_status} không cần gold_sql, để trống")
    pending = pending_review(bench)
    if pending:
        problems.append(f"Chưa duyệt ({len(pending)} câu, ghi x vào cột reviewed khi đã kiểm tra): {pending}")
    counts = bench["group"].value_counts().to_dict()
    for group, target in GROUP_TARGETS.items():
        if counts.get(group, 0) != target:
            problems.append(f"Nhóm {group}: có {counts.get(group, 0)} câu, mục tiêu {target}")
    return problems


def run_gold_sql(sql: str) -> tuple[list[dict], str]:
    """Chạy một gold SQL như chatbot. Trả về (các dòng, lỗi; rỗng nếu không lỗi)."""
    ok, reason = is_safe_select(sql)
    if not ok:
        return [], f"sql_guard chặn: {reason}"
    try:
        rows = run_sql(sql)
    except Exception as exc:  # lỗi cú pháp, sai tên cột...
        return [], f"lỗi SQL: {exc}"
    if not rows:
        return [], "không có dòng nào"
    if not any(c in rows[0] for c in VALUE_COLUMNS):
        return rows, f"thiếu cột {' hoặc '.join(VALUE_COLUMNS)} để so con số"
    return rows, ""


def main() -> None:
    bench = pd.read_csv(BENCHMARK_PATH, dtype=str, encoding="utf-8-sig", sep=None,
                        engine="python").fillna("")
    print(f"Số câu: {len(bench)} | theo nhóm: {bench['group'].value_counts().to_dict()}")
    print(f"dev/test: {bench['split'].value_counts().to_dict()}")
    problems = check_format(bench)

    records = []
    for row in bench.itertuples(index=False):
        if row.expected_status != "answered" or not row.gold_sql.strip():
            records.append({"id": row.id, "n_rows": 0, "gold_rows": "[]", "error": ""})
            continue
        rows, error = run_gold_sql(row.gold_sql)
        if error:
            problems.append(f"{row.id}: {error}")
        records.append({"id": row.id, "n_rows": len(rows),
                        "gold_rows": json.dumps(rows, ensure_ascii=False), "error": error})
        # In để người viết TỰ NHÌN và xác nhận đáp án đúng với câu hỏi
        print(f"\n[{row.id}] {row.question}")
        for r in rows[:10]:
            print("   ", r)
        if len(rows) > 10:
            print(f"    ... còn {len(rows) - 10} dòng")

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(records).to_csv(OUT_PATH, index=False)
    print(f"\nĐã ghi đáp án: {OUT_PATH}")
    if problems:
        print(f"\nCẦN SỬA ({len(problems)}):")
        for p in problems:
            print("  -", p)
        sys.exit(1)
    print("\nKhông có lỗi định dạng. Hãy đọc lại từng kết quả ở trên để chắc đáp án đúng.")


if __name__ == "__main__":
    main()
