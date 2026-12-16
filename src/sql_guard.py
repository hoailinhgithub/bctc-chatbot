"""Kiểm tra câu SQL do LLM sinh ra trước khi chạy.

Đây là lớp chặn thứ nhất; lớp thứ hai là mở database ở chế độ chỉ đọc (mode=ro).
Chặn cả hai lớp để một lỗi ở lớp này không làm hỏng dữ liệu.
"""
import sqlglot
from sqlglot import exp

ALLOWED_TABLES = {"companies", "line_items", "item_dictionary", "v_ratios"}
MAX_SQL_LENGTH = 4000

# Mọi loại câu lệnh làm thay đổi dữ liệu hoặc cấu hình: không được xuất hiện ở bất kỳ đâu
FORBIDDEN_NODES = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter,
                   exp.Command, exp.Pragma, exp.Attach, exp.Detach, exp.Transaction)


def is_safe_select(sql: str) -> tuple[bool, str]:
    """Trả về (True, "") nếu an toàn; (False, lý do) nếu không."""
    if not sql or not sql.strip():
        return False, "Câu SQL rỗng"
    if len(sql) > MAX_SQL_LENGTH:
        return False, "Câu SQL quá dài"
    try:
        statements = [s for s in sqlglot.parse(sql, read="sqlite") if s is not None]
    except sqlglot.errors.ParseError as exc:
        return False, f"Không phân tích được SQL: {exc}"
    if len(statements) != 1:
        return False, "Chỉ được một câu lệnh"

    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.SetOperation)):
        return False, f"Chỉ cho phép SELECT, nhận được {type(tree).__name__}"
    for node_type in FORBIDDEN_NODES:
        if tree.find(node_type) is not None:
            return False, f"Có lệnh bị cấm: {node_type.__name__}"

    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        name = table.name.lower()
        if name not in ALLOWED_TABLES and name not in cte_names:
            return False, f"Bảng không được phép: {table.name}"
    return True, ""
