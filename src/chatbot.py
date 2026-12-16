"""Chatbot hỏi–đáp BCTC theo cách Text-to-SQL.

Luồng xử lý một câu hỏi:
  1. LLM phân loại câu hỏi và sinh SQL (một lần gọi, trả JSON)
  2. sql_guard kiểm tra; SQLite chạy ở chế độ chỉ đọc
  3. Lỗi ở bước 2 -> gửi lỗi lại cho LLM sửa, tối đa MAX_FIX_ATTEMPTS lần
  4. CODE định dạng con số từ kết quả SQL (LLM không chạm vào số gốc)
  5. LLM viết câu trả lời từ bảng số đã định dạng
  6. CODE kiểm tra mọi con số trong câu trả lời đều có trong bảng; nếu không -> trả bảng gốc
"""
import json
import re
import sqlite3
import time
from dataclasses import dataclass, field

import yaml

from src import config
from src.llm import call_llm
from src.sql_guard import is_safe_select

MAX_FIX_ATTEMPTS = 2
MAX_ROWS = 200
SEMANTIC_LAYER_PATH = config.ROOT / "semantic_layer.yaml"


@dataclass
class Answer:
    # status: "answered" | "no_data" | "ambiguous" | "out_of_scope" | "error"
    status: str
    text: str
    sql: str | None = None
    rows: list[dict] = field(default_factory=list)  # kết quả SQL, nguồn của mọi con số
    sources: list[tuple[str, int]] = field(default_factory=list)  # (file PDF, trang)
    latency_s: float = 0.0
    sql_attempts: int = 0  # số lần gọi LLM sinh SQL (1 = đúng ngay, >1 = phải tự sửa)
    fallback: bool = False  # True: câu trả lời của AI có số lạ, đã thay bằng bảng kết quả gốc


# ---------- định dạng số (hàm thuần) ----------

def format_vn(value: float, decimals: int = 2) -> str:
    """Định dạng kiểu Việt Nam: 70112.83 -> '70.112,83'."""
    text = f"{value:,.{decimals}f}"
    return text.replace(",", "_").replace(".", ",").replace("_", ".")


def format_cell(column: str, value, row: dict) -> str:
    """Chuỗi hiển thị cho một ô của kết quả SQL, kèm đơn vị khi biết."""
    if value is None:
        return "không có"
    if not isinstance(value, float):
        return str(value)
    if column == "value_bn" or column.endswith("_bn"):
        return f"{format_vn(value)} tỷ đồng"
    if column.endswith("_pct"):
        return f"{format_vn(value * 100)}%"
    if column == "value" and row.get("unit") == "percent":
        return f"{format_vn(value * 100)}%"
    if column == "value" and row.get("unit") == "times":
        return f"{format_vn(value)} lần"
    return format_vn(value)


NUMBER_IN_TEXT = re.compile(r"\d+(?:[.,]\d+)*")


def numbers_in(text: str) -> set[str]:
    return set(NUMBER_IN_TEXT.findall(text))


def unsupported_numbers(answer: str, facts: str, question: str) -> set[str]:
    """Các con số trong câu trả lời KHÔNG có trong bảng kết quả hay câu hỏi."""
    return numbers_in(answer) - numbers_in(facts) - numbers_in(question)


# ---------- prompt ----------

def _load_context() -> tuple[str, dict[str, str]]:
    """Phần mô tả dữ liệu cho prompt, và bảng tên chuẩn của chỉ tiêu."""
    ratios = yaml.safe_load(SEMANTIC_LAYER_PATH.read_text(encoding="utf-8"))["ratios"]
    with _connect() as conn:
        companies = conn.execute("SELECT ticker, name, industry, aliases FROM companies ORDER BY ticker").fetchall()
        items = conn.execute("SELECT statement, item_code, standard_name FROM item_dictionary").fetchall()
        years = [r[0] for r in conn.execute("SELECT DISTINCT fiscal_year FROM line_items ORDER BY 1")]

    def term(t):
        text = f"{t['statement']} {t['code']}" + (" (bình quân đầu và cuối năm)" if t.get("average") else "")
        if "fallback" in t:
            absent = ", ".join(f"{c['statement']} {c['code']}" for c in t.get("fallback_if_absent", []))
            text += (f" (nếu không có thì dùng {t['fallback']['statement']} {t['fallback']['code']}, "
                     f"chỉ khi cũng không có {absent})")
        return text

    ratio_lines = []
    for r in ratios:
        formula = (f"{term(r['numerator'])} / {term(r['denominator'])}" if r["type"] == "ratio"
                   else f"{term(r['numerator'])} năm t / năm t-1 - 1")
        ratio_lines.append(f"- {r['name']}: {r['label']} = {formula}; unit={r['unit']}")
    context = "\n".join([
        "Công ty (ticker | tên pháp lý | ngành | tên gọi thường dùng):",
        *[f"- {t} | {n} | {i} | {a}" for t, n, i, a in companies],
        "",
        "Danh mục chỉ tiêu (statement | item_code | tên chuẩn):",
        *[f"- {s} | {c} | {n}" for s, c, n in items],
        "",
        "Chỉ số trong v_ratios (ratio_name: ý nghĩa = công thức):",
        *ratio_lines,
        "",
        f"Các năm có dữ liệu: {', '.join(map(str, years))}.",
    ])
    names = {(s, c): n for s, c, n in items}
    names.update({("ratio", r["name"]): r["label"] for r in ratios})  # tên tiếng Việt của chỉ số
    return context, names


SQL_SYSTEM = """Bạn chuyển câu hỏi tiếng Việt về báo cáo tài chính thành MỘT câu SQLite SELECT.

Bảng:
- companies(ticker, name, exchange, industry, aliases)
  aliases: tên gọi thường dùng (ví dụ "PV GAS"), cách nhau bằng dấu ;. Người dùng có thể gọi công ty bằng mã, tên pháp lý hoặc tên gọi này.
- line_items(ticker, fiscal_year, statement, item_code, item_name, value_bn, source_file, page)
  statement là 'CDKT' (bảng cân đối), 'KQKD' (kết quả kinh doanh) hoặc 'LCTT' (lưu chuyển tiền tệ).
  item_code là TEXT: KQKD và LCTT có 2 chữ số kèm số 0 đầu ('01', '10'); CDKT có 3 chữ số ('270').
  value_bn đơn vị tỷ đồng. item_name là chữ OCR có thể sai dấu: KHÔNG lọc theo item_name.
  Với CDKT, fiscal_year = 2024 là số cuối năm 2024 (đầu năm 2025).
- item_dictionary(statement, item_code, standard_name, parent_code)
- v_ratios(ticker, fiscal_year, ratio_name, unit, value)
  unit 'percent' lưu dạng tỷ lệ (0.25 nghĩa là 25%); unit 'times' là số lần.

Quy tắc:
1. Chỉ tiêu: luôn lọc theo statement VÀ item_code (cùng mã có thể có ở nhiều báo cáo).
2. Chỉ số có trong v_ratios: lấy từ v_ratios, không tự tính lại. Ví dụ hỏi tăng trưởng doanh thu
   thuần thì dùng ratio_name = 'revenue_growth', không tự chia doanh thu hai năm.
3. Mọi phép tính (chênh lệch, tổng, trung bình, xếp hạng) phải làm trong SQL. Câu trả lời KHÔNG được
   tự tính, nên nếu câu hỏi cần một con số tính ra thì SQL phải trả sẵn con số đó.
   - Hỏi "thay đổi / tăng / giảm bao nhiêu" giữa hai năm: trả giá trị từng năm VÀ cột chênh lệch
     (ví dụ diff_bn = năm sau − năm trước).
   - Hỏi "tăng / giảm bao nhiêu phần trăm": trả thêm cột change_pct = năm sau / năm trước − 1.
   - Hỏi "gấp bao nhiêu lần": trả cột tỷ lệ times_ratio.
   Đặt tên cột tính ra: số tiền kết thúc bằng _bn (ví dụ diff_bn); tỷ lệ kết thúc bằng _pct
   và để dạng tỷ lệ (0.12 nghĩa là 12%).
4. Luôn SELECT ticker và fiscal_year. Khi dùng line_items, SELECT thêm statement, item_code, source_file, page.
   Khi dùng v_ratios, SELECT thêm ratio_name, unit.
5. Câu hỏi không nêu năm thì dùng năm mới nhất.
6. category:
   - "answerable": trả lời được bằng dữ liệu trên.
   - "ambiguous": thiếu thông tin cần thiết (không rõ công ty, không rõ chỉ tiêu).
   - "out_of_scope": giá cổ phiếu, dự báo, tư vấn đầu tư, công ty hoặc năm không có trong dữ liệu,
     nội dung thuyết minh, hoặc câu hỏi không liên quan.
7. message: với ambiguous là câu hỏi lại ngắn; với out_of_scope là lý do ngắn; answerable để trống.

Trả về đúng JSON: {"category": "...", "sql": "...", "message": "..."}  (sql rỗng nếu không answerable)

Ví dụ:
Hỏi: Tổng tài sản của FPT cuối năm 2025?
{"category": "answerable", "sql": "SELECT ticker, fiscal_year, statement, item_code, value_bn, source_file, page FROM line_items WHERE ticker = 'FPT' AND fiscal_year = 2025 AND statement = 'CDKT' AND item_code = '270'", "message": ""}
Hỏi: ROA của các công ty bất động sản năm 2025, xếp giảm dần
{"category": "answerable", "sql": "SELECT r.ticker, r.fiscal_year, r.ratio_name, r.unit, r.value FROM v_ratios r JOIN companies c ON c.ticker = r.ticker WHERE c.industry = 'Bất động sản' AND r.fiscal_year = 2025 AND r.ratio_name = 'roa' ORDER BY r.value DESC", "message": ""}
Hỏi: Giá cổ phiếu VNM hôm nay bao nhiêu?
{"category": "out_of_scope", "sql": "", "message": "Dữ liệu chỉ gồm báo cáo tài chính năm, không có giá cổ phiếu."}
Hỏi: Lợi nhuận năm 2025 là bao nhiêu?
{"category": "ambiguous", "sql": "", "message": "Bạn muốn hỏi lợi nhuận của công ty nào?"}
"""

ANSWER_SYSTEM = """Bạn viết câu trả lời ngắn (1–4 câu) bằng tiếng Việt cho câu hỏi, chỉ dựa trên bảng kết quả.
Quy tắc bắt buộc:
- Chép NGUYÊN VĂN các con số như trong bảng (cả đơn vị). Không làm tròn lại, không đổi đơn vị, không tự tính.
- Không thêm con số nào không có trong bảng.
- Gọi chỉ tiêu và chỉ số bằng tên tiếng Việt (tên_chỉ_tiêu, tên_chỉ_số), không viết tên cột kỹ thuật
  như item_code, ratio_name, value_bn, statement.
- Nêu nguồn ngắn gọn nếu bảng có, dạng: "mã số 270, Bảng cân đối kế toán, file X.pdf trang 8"
  (CDKT = Bảng cân đối kế toán, KQKD = Báo cáo kết quả kinh doanh, LCTT = Báo cáo lưu chuyển tiền tệ).
  Bảng không có file và trang (ví dụ chỉ số tính sẵn) thì không ghi dòng nguồn.
- Bảng có nhiều dòng (nhiều năm hoặc nhiều công ty): nêu giá trị của TỪNG dòng, rồi mới so sánh.
- Không đưa ra lời khuyên đầu tư."""


# ---------- chạy SQL ----------

def _connect() -> sqlite3.Connection:
    """Mở database ở chế độ CHỈ ĐỌC: lớp bảo vệ thứ hai sau sql_guard."""
    return sqlite3.connect(f"file:{config.DB_PATH.as_posix()}?mode=ro", uri=True)


def run_sql(sql: str) -> list[dict]:
    conn = _connect()
    try:
        cursor = conn.execute(sql)
        columns = [c[0] for c in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchmany(MAX_ROWS)]
    finally:
        conn.close()


def generate_and_run(question: str, context: str) -> tuple[dict, str | None, list[dict], str | None, int]:
    """Sinh SQL, kiểm tra, chạy; lỗi thì gửi lỗi cho LLM sửa.

    Trả (plan, sql, rows, lỗi cuối, số lần gọi LLM sinh SQL).
    """
    prompt = f"{context}\n\nHỏi: {question}"
    plan, sql, error = {}, None, None
    for attempt in range(1, 2 + MAX_FIX_ATTEMPTS):
        raw = call_llm(prompt, system=SQL_SYSTEM, json_output=True)
        try:
            plan = json.loads(raw)
        except json.JSONDecodeError:
            error = "Kết quả không phải JSON hợp lệ"
            prompt += f"\n\nLần trước trả về không phải JSON hợp lệ: {raw[:300]}\nHãy trả đúng JSON."
            continue
        if plan.get("category") != "answerable":
            return plan, None, [], None, attempt
        sql = (plan.get("sql") or "").strip().rstrip(";")
        ok, reason = is_safe_select(sql)
        if ok:
            try:
                return plan, sql, run_sql(sql), None, attempt
            except sqlite3.Error as exc:
                reason = f"Lỗi SQLite: {exc}"
        error = reason
        prompt += f"\n\nCâu SQL trước:\n{sql}\nBị lỗi: {reason}\nHãy sửa và trả lại JSON."
    return plan, sql, [], error, 1 + MAX_FIX_ATTEMPTS


# ---------- trả lời ----------

def facts_table(rows: list[dict], names: dict[tuple[str, str], str]) -> str:
    """Bảng kết quả dạng chữ, số đã được CODE định dạng. Thêm tên chuẩn của chỉ tiêu nếu có."""
    lines = []
    for row in rows:
        parts = []
        for column, value in row.items():
            if column == "unit":
                continue
            parts.append(f"{column}={format_cell(column, value, row)}")
        key = (row.get("statement"), str(row.get("item_code")))
        if key in names:
            parts.append(f"tên_chỉ_tiêu={names[key]}")
        if ("ratio", row.get("ratio_name")) in names:
            parts.append(f"tên_chỉ_số={names[('ratio', row['ratio_name'])]}")
        lines.append("; ".join(parts))
    return "\n".join(lines)


def answer_question(question: str) -> Answer:
    """Nhận một câu hỏi tiếng Việt, trả về Answer."""
    start = time.time()
    question = question.strip()
    try:
        context, names = _load_context()
        plan, sql, rows, error, attempts = generate_and_run(question, context)
    except Exception as exc:
        return Answer(status="error", text=f"Lỗi khi xử lý: {exc}", latency_s=time.time() - start)

    category = plan.get("category")
    if category in ("ambiguous", "out_of_scope"):
        default = ("Câu hỏi chưa rõ, bạn nói rõ hơn được không?" if category == "ambiguous"
                   else "Câu hỏi nằm ngoài phạm vi dữ liệu (BCTC hợp nhất năm 2025 của 15 công ty).")
        return Answer(status=category, text=plan.get("message") or default, latency_s=time.time() - start,
                      sql_attempts=attempts)
    if error:
        return Answer(status="error", text=f"Không tạo được truy vấn hợp lệ: {error}", sql=sql,
                      latency_s=time.time() - start, sql_attempts=attempts)
    if not rows:
        return Answer(status="no_data", text="Không tìm thấy dữ liệu phù hợp trong cơ sở dữ liệu.",
                      sql=sql, latency_s=time.time() - start, sql_attempts=attempts)

    facts = facts_table(rows, names)
    sources = sorted({(r["source_file"], int(r["page"])) for r in rows
                      if r.get("source_file") and r.get("page") is not None})
    try:
        text = call_llm(f"Câu hỏi: {question}\n\nBảng kết quả:\n{facts}", system=ANSWER_SYSTEM,
                           fast=True).strip()
    except Exception as exc:
        text = ""
        facts = f"{facts}\n(Không viết được câu trả lời: {exc})"

    bad = unsupported_numbers(text, facts, question) if text else {"(trống)"}
    if bad:
        # Câu trả lời có số không truy được về SQL: không dùng, trả bảng kết quả do code định dạng
        text = "Kết quả truy vấn:\n\n" + "\n".join(f"- {line}" for line in facts.splitlines())
    return Answer(status="answered", text=text, sql=sql, rows=rows, sources=sources,
                  latency_s=time.time() - start, sql_attempts=attempts, fallback=bool(bad))
