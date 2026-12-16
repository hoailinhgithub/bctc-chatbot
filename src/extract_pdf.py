"""Bước 1–2: định vị trang 3 báo cáo và dựng lại các dòng chỉ tiêu từ kết quả OCR.

Chạy: python -m src.extract_pdf            (tất cả công ty trong tickers.csv)
      python -m src.extract_pdf FPT HPG    (chỉ một số công ty)

Đầu ra: data/processed/pages.csv, raw_rows.csv, extract_log.csv
"""
import re
import statistics
import sys
import unicodedata

import pandas as pd

from src import config

LOCATE_DPI = 150
LOCATE_TOP_FRACTION = 0.22   # tiêu đề "Mẫu số B 0x" nằm ở ~1/5 đầu trang
LOCATE_MAX_PAGES = 40        # 3 báo cáo luôn nằm ở đầu file, sau báo cáo kiểm toán
TABLE_DPI = 200

# Mẫu biểu theo Thông tư 200: B 01 = CDKT, B 02 = KQKD, B 03 = LCTT, B 09 = thuyết minh
# OCR có thể đọc số 1 thành chữ I, và gạch nối có nhiều dạng (- – —)
# chữ B có thể bị đọc thành R/8, "DN" thành "I)N"
FORM_PATTERN = re.compile(r"[BR8]\s*[0O]\s*([1239I])\s*[-–—]?\s*(?:D|I\)|1\))\s*N")
# Dự phòng khi dòng "Mẫu số" đọc hỏng: tiêu đề báo cáo ở ĐẦU một hộp chữ
TITLE_FORMS = [("BANG CAN DOI KE TOAN", "1"), ("BAO CAO TINH HINH TAI CHINH", "1"),
               ("BAO CAO KET QUA HOAT DONG", "2"), ("BAO CAO LUU CHUYEN TIEN TE", "3"),
               ("THUYET MINH BAO CAO TAI CHINH", "9")]
FORM_TO_STATEMENT = {"1": "CDKT", "2": "KQKD", "3": "LCTT"}

CODE_PATTERN = re.compile(r"^(\d{2,3}[a-z]?)(?:\s+(.*))?$")
NUMBER_TOKEN = re.compile(r"^\(?-?[\d.,]*\d[\d.,]*\)?$")


# ---------- hàm thuần: xử lý chữ ----------

def strip_accents(text: str) -> str:
    """Bỏ dấu tiếng Việt và viết hoa, để so khớp khi OCR đọc sai dấu."""
    text = text.replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFD", text)
    return "".join(c for c in text if unicodedata.category(c) != "Mn").upper()


def detect_form(boxes: list[dict]) -> str | None:
    """Tìm mã mẫu biểu (1, 2, 3, 9) trong phần đầu trang; None nếu không có."""
    text = strip_accents(" ".join(b["text"] for b in boxes))
    match = FORM_PATTERN.search(text)
    if match:
        return "1" if match.group(1) == "I" else match.group(1)
    for b in boxes:
        title = re.sub(r"\s+", " ", strip_accents(b["text"]).upper()).strip()
        for prefix, form in TITLE_FORMS:
            if title.startswith(prefix):
                return form
    return None


def statement_from_codes(codes: list[str], top_text: str, labeled: str) -> str:
    """Kiểm tra chéo loại báo cáo: CDKT dùng mã 3 chữ số, KQKD và LCTT dùng mã 2 chữ số.

    Dòng "Mẫu số" có thể bị OCR đọc sai số (B 01 thành B 02...). Nếu phần lớn mã trên trang
    không khớp loại đã gán thì sửa lại; KQKD và LCTT phân biệt bằng tiêu đề trang.
    """
    if len(codes) < 3:
        return labeled
    three_digit = sum(len(re.sub(r"[a-z]", "", c)) == 3 for c in codes) / len(codes)
    if three_digit > 0.7:
        return "CDKT"
    if three_digit < 0.3:
        # KQKD và LCTT cùng dùng mã 2 chữ số: phân biệt bằng tiêu đề trang nếu đọc được
        title = strip_accents(top_text)
        if "LUU CHUYEN" in title:
            return "LCTT"
        if "KET QUA" in title:
            return "KQKD"
        if labeled == "CDKT":
            return "KQKD"
    return labeled


def detect_unit(boxes: list[dict]) -> str | None:
    """Đọc đơn vị tính ở tiêu đề cột: 'VND' hoặc 'million_VND'."""
    text = strip_accents(" ".join(b["text"] for b in boxes))
    # OCR có thể đọc sai 1–2 ký tự của "TRIEU" (ví dụ "TNIEU"): cho phép T?IEU / TRI?U
    if re.search(r"\bT[A-Z]?IEU\s*(VND|DONG)|\bTRI[A-Z]U\s*(VND|DONG)", text):
        return "million_VND"
    if re.search(r"\b(NGHIN|NGAN)\s*(VND|DONG)", text):
        return "thousand_VND"
    if re.search(r"\bVND\b|\bDONG\b", text):
        return "VND"
    return None


def is_number_token(token: str) -> bool:
    """Token trông như số liệu (có dấu chấm/phẩy, hoặc nằm trong ngoặc)."""
    return bool(NUMBER_TOKEN.match(token)) and ("." in token or "," in token or token.startswith("("))


def split_glued_number(token: str) -> list[str]:
    """Tách 2 số bị OCR dính liền không có khoảng trắng.

    Ví dụ '13.043.632.833.79711.069.666.417.819' -> ['13.043.632.833.797', '11.069.666.417.819']:
    nhóm sau dấu chấm phải đúng 3 chữ số, nhóm dài hơn là chỗ hai số dính nhau.
    """
    groups = token.split(".")
    for i in range(1, len(groups)):
        if len(groups[i]) > 3 and groups[i].isdigit():
            left = ".".join(groups[:i] + [groups[i][:3]])
            right = ".".join([groups[i][3:]] + groups[i + 1:])
            return [left] + split_glued_number(right)
    return [token]


def clean_number_text(text: str) -> str:
    """Sửa các lỗi OCR thường gặp quanh con số trước khi tách:
    - ngoặc toàn chiều rộng '（ ）' (ký tự châu Á) -> '( )'
    - vạch kẻ cột bị đọc thành '|' -> khoảng trắng
    - hai số dính nhau qua ngoặc '(6.660...)(11.743...)' hoặc '1.234(5.678)' -> chèn khoảng trắng
    """
    text = text.replace("（", "(").replace("）", ")").replace("|", " ")
    return re.sub(r"(?<=[\d)])(?=\()", " ", text)


# ---------- hàm thuần: hình học trên trang ----------

def split_number_tokens(box: dict) -> list[dict]:
    """Tách một hộp OCR thành các số riêng và ước lượng vị trí ngang của từng số."""
    tokens = [p for t in re.split(r"[\s|]+", clean_number_text(box["text"])) if t
              for p in split_glued_number(t)]
    if not tokens or not all(is_number_token(t) for t in tokens):
        return []
    total = sum(len(t) for t in tokens) + len(tokens) - 1
    width = box["x1"] - box["x0"]
    result, offset = [], 0
    for token in tokens:
        x0 = box["x0"] + width * offset / total
        offset += len(token)
        x1 = box["x0"] + width * offset / total
        offset += 1
        result.append({"text": token, "x0": x0, "x1": x1, "y0": box["y0"], "y1": box["y1"],
                       "score": box["score"]})
    return result


def find_value_columns(numbers: list[dict], page_width: int) -> list[float]:
    """Tìm vị trí mép phải của các cột số: gom mép phải gần nhau, lấy 2 nhóm đông nhất."""
    edges = sorted(n["x1"] for n in numbers if n["x0"] > page_width * 0.4)
    if not edges:
        return []
    groups, current = [], [edges[0]]
    for x in edges[1:]:
        if x - current[-1] > page_width * 0.04:
            groups.append(current)
            current = [x]
        else:
            current.append(x)
    groups.append(current)
    biggest = sorted(groups, key=len, reverse=True)[:2]
    return sorted(sum(g) / len(g) for g in biggest)


def year_order_is_reversed(boxes: list[dict], current_year: int) -> bool:
    """True nếu cột năm trước nằm bên trái cột năm hiện tại (ít gặp)."""
    x_of = {}
    for b in boxes:
        m = re.fullmatch(r"(?:NAM\s*)?(\d{4})", strip_accents(b["text"]).strip())
        if m and int(m.group(1)) in (current_year, current_year - 1):
            x_of.setdefault(int(m.group(1)), (b["x0"] + b["x1"]) / 2)
    if current_year in x_of and current_year - 1 in x_of:
        return x_of[current_year - 1] < x_of[current_year]
    return False


HEADER_PATTERN = re.compile(r"MA(SO)?(MINH|THUYET(MINH)?)?")
CODE_ONLY = re.compile(r"\d{2,3}[a-z]?")


def find_code_header(boxes: list[dict], width: int) -> dict | None:
    """Hộp chữ tiêu đề cột mã số: 'Mã', 'Mã số', hoặc bị OCR gộp với cột bên cạnh
    ('Ma Thuyết', 'Mã số minh').

    Có hai bố cục: cột mã số ở mép trái (như FPT) hoặc ở giữa trang, sau cột tên chỉ tiêu
    (như HPG, VNM), nên tìm trong cả 70% bên trái trang.
    """
    for b in boxes:
        text = strip_accents(b["text"]).replace(" ", "")
        if b["x0"] < width * 0.7 and HEADER_PATTERN.fullmatch(text):
            return b
    return None


def locate_code_column(page: dict, fallback: dict | None = None) -> dict | None:
    """Vị trí cột mã số trên trang: {'left', 'right', 'top'} (pixel).

    Lấy từ chính các hộp chỉ chứa mã số nằm quanh tiêu đề, chọn cụm lệch trái nhất
    (cột thuyết minh cũng có số 2 chữ số nhưng nằm bên phải). Trang tiếp nối không có
    tiêu đề thì dùng vị trí của trang trước (fallback) và lấy đỉnh bảng là con số đầu tiên.
    """
    width, boxes = page["width"], page["boxes"]
    pad = width * 0.01
    header = find_code_header(boxes, width)
    if header is None:
        inferred = infer_column_from_codes(boxes, width)
        if inferred is not None:
            return inferred
        if fallback is None:
            return None
        numbers = [t for b in boxes for t in split_number_tokens(b) if t["x0"] > width * 0.4]
        if not numbers:
            return None
        top = min(n["y0"] for n in numbers) - (numbers[0]["y1"] - numbers[0]["y0"])
        return {**fallback, "top": top}

    near = sorted((b for b in boxes
                   if CODE_ONLY.fullmatch(b["text"].strip()) and b["y0"] > header["y1"]
                   and header["x0"] - width * 0.03 <= b["x0"] <= header["x1"] + pad),
                  key=lambda b: b["x0"])
    if len(near) >= 3:
        cluster = [near[0]]
        for b in near[1:]:
            if b["x0"] - cluster[-1]["x0"] > width * 0.02:
                break  # sang cụm khác (cột thuyết minh)
            cluster.append(b)
        left = min(b["x0"] for b in cluster) - pad
        right = statistics.median(b["x1"] for b in cluster) + pad * 1.5
    else:
        left, right = header["x0"] - pad, header["x0"] + width * 0.04
    # Trang có thể có hai bảng (ví dụ dòng 61, 62 nối tiếp ở đầu trang, rồi bảng lãi trên cổ
    # phiếu có tiêu đề riêng): mã số nằm trong cột nhưng phía trên tiêu đề vẫn thuộc bảng.
    above = [b["y0"] for b in boxes if CODE_ONLY.fullmatch(b["text"].strip())
             and left <= b["x0"] <= right and page["height"] * 0.1 < b["y0"] < header["y0"]]
    top = min(above) - 1 if above else header["y1"]
    return {"left": left, "right": right, "top": top}


def infer_column_from_codes(boxes: list[dict], width: float, min_codes: int = 5) -> dict | None:
    """Khi không đọc được tiêu đề "Mã số": tìm cột mã số từ chính các hộp chỉ chứa mã.

    Gom các hộp mã số (2–3 chữ số) ở nửa trái trang thành cụm theo hoành độ; lấy cụm
    lệch trái nhất có ít nhất min_codes hộp (cột thuyết minh, nếu có, nằm bên phải cột mã).
    """
    pad = width * 0.01
    codes = sorted((b for b in boxes if CODE_ONLY.fullmatch(b["text"].strip()) and b["x0"] < width * 0.6),
                   key=lambda b: b["x0"])
    clusters: list[list[dict]] = []
    for b in codes:
        if clusters and b["x0"] - clusters[-1][-1]["x0"] <= width * 0.02:
            clusters[-1].append(b)
        else:
            clusters.append([b])
    for cluster in clusters:  # đã sắp từ trái sang phải
        if len(cluster) >= min_codes:
            line_height = statistics.median(b["y1"] - b["y0"] for b in cluster)
            # mép phải lấy theo hộp rộng nhất + lề, để ô cắt không mất nửa chữ số cuối
            return {"left": min(b["x0"] for b in cluster) - pad,
                    "right": max(b["x1"] for b in cluster) + pad * 1.5,
                    "top": min(b["y0"] for b in cluster) - line_height}
    return None


def _column(page: dict) -> dict | None:
    """Cột mã số đã xác định ở extract_company, hoặc tự xác định (khi test)."""
    return page.get("code_col") or locate_code_column(page)


def is_name_box(b: dict, col: dict, width: int) -> bool:
    """Hộp chữ thuộc cột tên chỉ tiêu (không phải số, nằm dưới tiêu đề)."""
    if b["y0"] <= col["top"] or split_number_tokens(b):
        return False
    if (col["left"] + col["right"]) / 2 < width * 0.3:   # mã số ở mép trái: tên nằm bên phải
        return col["right"] - width * 0.02 <= b["x0"] < width * 0.5
    return b["x1"] <= col["left"] + width * 0.01           # mã số ở giữa: tên nằm bên trái


def name_lines(page: dict, col: dict) -> list[tuple[int, int, str]]:
    """Gom các hộp tên chỉ tiêu cùng độ cao thành dòng: (y0, y1, chữ)."""
    boxes = sorted((b for b in page["boxes"] if is_name_box(b, col, page["width"])),
                   key=lambda b: b["y0"])
    lines: list[list] = []
    for b in boxes:
        if lines and b["y0"] < (lines[-1][0] + lines[-1][1]) / 2:  # chồng lên dòng trước
            lines[-1][1] = max(lines[-1][1], b["y1"])
            lines[-1][2] += " " + b["text"]
        else:
            lines.append([b["y0"], b["y1"], b["text"]])
    return [tuple(line) for line in lines]


def code_cells(page: dict) -> list[tuple[int, int, int, int]]:
    """Các ô cột mã số cần nhận dạng lại: một ô cho mỗi dòng tên chỉ tiêu."""
    col = _column(page)
    if col is None:
        return []
    return [(int(max(0, col["left"])), y0, int(col["right"]), y1) for y0, y1, _ in name_lines(page, col)]


def collect_code_rows(page: dict) -> list[dict]:
    """Gộp mã số từ hai nguồn: ô nhận dạng lại (page['code_reads']) và hộp OCR một dòng."""
    boxes = page["boxes"]
    col = _column(page)
    if col is None:
        return []
    col_left, col_right = col["left"], col["right"]
    heights = [b["y1"] - b["y0"] for b in boxes] or [1]
    line_height = statistics.median(heights)
    names = name_lines(page, col)

    def name_at(y0: float, y1: float) -> str:
        mid = (y0 + y1) / 2
        return " ".join(text for ny0, ny1, text in names if ny0 - 2 <= mid <= ny1 + 2)

    def overlaps_existing(y0: float, y1: float) -> bool:
        # trùng dòng khi tâm hai hộp gần nhau
        mid = (y0 + y1) / 2
        return any(abs((r["y0"] + r["y1"]) / 2 - mid) < line_height * 0.5 for r in rows)

    def touches_existing(y0: float, y1: float) -> bool:
        # khoảng dọc chồng lên một mã đã có đáng kể: ô cắt có thể chỉ chứa nửa mã đó
        return any(min(r["y1"], y1) - max(r["y0"], y0) > line_height * 0.3 for r in rows)

    rows: list[dict] = []
    # 1) Hộp OCR một dòng nằm trong cột mã số: đáng tin nhất vì OCR thấy trọn mã số
    for b in boxes:
        match = CODE_PATTERN.match(b["text"].strip())
        single_line = (b["y1"] - b["y0"]) <= line_height * 1.6
        # hộp mã số phải BẮT ĐẦU trong cột mã số (hộp "100 TÀI SẢN NGẮN HẠN" vẫn hợp lệ)
        in_column = col_left <= b["x0"] <= col_right
        if not match or not in_column or not single_line or b["y0"] <= col["top"]:
            continue  # hộp cao = nhiều mã bị gộp: để bước 2 nhận dạng lại
        if overlaps_existing(b["y0"], b["y1"]):
            continue
        rows.append({"item_code": match.group(1),
                     "item_name": match.group(2) or name_at(b["y0"], b["y1"]),
                     "y0": b["y0"], "y1": b["y1"], "min_score": b["score"]})

    # 2) Ô cắt theo từng dòng tên rồi nhận dạng lại: lấp các dòng bước 1 chưa có.
    # Ô cắt có thể chỉ chứa nửa mã số (mã nằm lệch giữa hai dòng tên) nên xếp sau bước 1.
    for read in page.get("code_reads", []):
        # ô cắt có thể dính đuôi công thức bên trái, ví dụ "0) 200": lấy mã ở cuối
        text = read["text"].strip()
        match = re.search(r"(?:^|[^\d.,])(\d{2,3}[a-z]?)$", text)
        x0, y0, x1, y1 = read["cell"]
        if overlaps_existing(y0, y1):
            continue
        if match:
            rows.append({"item_code": match.group(1), "item_name": name_at(y0, y1),
                         "y0": y0, "y1": y1, "min_score": read["score"],
                         "weak": touches_existing(y0, y1)})
        elif re.fullmatch(r"\d[^\d.,]?", text):
            # ô cắt lệch chỉ đọc được 1 chữ số (ví dụ "3" của "33", "2d" của "22"): giữ tạm làm
            # "mã chưa chắc"; repair_code_order điền nếu suy được từ dòng kề, nếu không sẽ bị bỏ
            rows.append({"item_code": text[0], "item_name": name_at(y0, y1), "y0": y0, "y1": y1,
                         "min_score": read["score"], "uncertain": True})

    # Mã số bị OCR dính vào cuối dòng tên: "(200=210+...+260) 200", đuôi nằm trong cột mã số
    for b in boxes:
        tail = re.search(r"\s(\d{3}[a-z]?)$", b["text"].strip())
        if (tail and b["x0"] < col_left and col_left <= b["x1"] <= col_right + width_pad(page)
                and b["y0"] > col["top"] and not overlaps_existing(b["y0"], b["y1"])):
            rows.append({"item_code": tail.group(1), "item_name": b["text"][:tail.start()].strip(),
                         "y0": b["y0"], "y1": b["y1"], "min_score": b["score"]})
    return sorted(rows, key=lambda r: r["y0"])


def width_pad(page: dict) -> float:
    return page["width"] * 0.01


def estimate_skew(numbers: list[dict], columns: list[float], width: float) -> float:
    """Ước lượng độ nghiêng trang (dy/dx) từ các cặp số cùng dòng ở hai cột giá trị.

    Hai số cùng một dòng (năm nay, năm trước) lẽ ra ngang nhau; chênh lệch độ cao chia cho
    khoảng cách ngang là độ nghiêng. Lấy trung vị để không bị vài cặp ghép sai ảnh hưởng.
    """
    def column_of(n):
        d = [abs(n["x1"] - c) for c in columns]
        return d.index(min(d)) if min(d) <= width * 0.05 else None

    left = [n for n in numbers if column_of(n) == 0]
    right = [n for n in numbers if column_of(n) == 1]
    slopes = []
    for a in left:
        a_mid, h = (a["y0"] + a["y1"]) / 2, a["y1"] - a["y0"]
        near = [b for b in right if abs((b["y0"] + b["y1"]) / 2 - a_mid) < h * 0.8]
        if len(near) == 1:  # chỉ lấy cặp rõ ràng
            b = near[0]
            dx = (b["x0"] + b["x1"]) / 2 - (a["x0"] + a["x1"]) / 2
            if dx:
                slopes.append(((b["y0"] + b["y1"]) / 2 - a_mid) / dx)
    return statistics.median(slopes) if len(slopes) >= 3 else 0.0


def drop_weak_out_of_order(rows: list[dict]) -> list[dict]:
    """Bỏ mã "yếu" (ô cắt chồng lên một mã chắc chắn) nếu nó phá thứ tự tăng dần.

    Ví dụ SAB: ..., 32, [10], 40 — ô cắt chỉ thấy nửa dưới của "40" và đọc thành "10".
    Mã yếu mà vẫn đúng thứ tự thì giữ. rows đã sắp theo độ cao; sửa tại chỗ, trả log.
    """
    log = []
    for i in range(len(rows) - 1, -1, -1):
        r = rows[i]
        if not r.pop("weak", False) or not r["item_code"].isdigit():
            continue
        prev = rows[i - 1]["item_code"] if i > 0 else None
        nxt = rows[i + 1]["item_code"] if i + 1 < len(rows) else None
        code = int(r["item_code"])
        out_of_order = ((prev and prev.isdigit() and code <= int(prev))
                        or (nxt and nxt.isdigit() and code >= int(nxt)))
        if out_of_order:
            log.append({"issue": "code_dropped", "detail": f"{r['item_code']} y={r['y0']} (sai thứ tự, chồng mã khác)"})
            rows.pop(i)
    for r in rows:
        r.pop("weak", None)
    return log


def repair_code_order(rows: list[dict]) -> list[dict]:
    """Sửa mã số đọc nhầm dựa vào quy luật: mã số trên trang tăng dần từ trên xuống.

    Một mã bị trùng hoặc sai thứ tự so với hai dòng kề, mà hai dòng kề cách nhau đúng 2
    (ví dụ 134, [136], 136), thì mã đúng chỉ có thể là số ở giữa (135). Chỉ sửa trường hợp
    chắc chắn đó; mọi lần sửa được trả về để ghi log. rows đã sắp theo độ cao.
    """
    repairs = []
    # Dãy k mã "chưa chắc" liên tiếp kẹp giữa hai mã chắc chắn cách nhau đúng k+1
    # (ví dụ 21, [2d], [2], 24): mã đúng chỉ có thể là 22, 23
    i = 1
    while i < len(rows) - 1:
        if not rows[i].get("uncertain"):
            i += 1
            continue
        j = i
        while j + 1 < len(rows) and rows[j + 1].get("uncertain"):
            j += 1
        prev = rows[i - 1]["item_code"]
        nxt = rows[j + 1]["item_code"] if j + 1 < len(rows) else ""
        k = j - i + 1
        if (prev.isdigit() and nxt.isdigit() and len(prev) == len(nxt)
                and int(nxt) - int(prev) == k + 1):
            for offset, r in enumerate(rows[i:j + 1], start=1):
                fixed = str(int(prev) + offset).zfill(len(prev))
                repairs.append({"issue": "code_repaired",
                                "detail": f"{r['item_code']}? -> {fixed} (giữa {prev} và {nxt})"})
                r["item_code"] = fixed
                r["uncertain"] = False
        i = j + 1

    for i in range(1, len(rows) - 1):
        prev, cur, nxt = rows[i - 1]["item_code"], rows[i]["item_code"], rows[i + 1]["item_code"]
        if not (prev.isdigit() and cur.isdigit() and nxt.isdigit()) or len(prev) != len(nxt):
            continue
        p, c, n = int(prev), int(cur), int(nxt)
        # mã sai khi: trùng/sai thứ tự, hoặc mất chữ số (151, [15], 153)
        wrong = c <= p or c >= n or len(cur) != len(prev)
        if wrong and n - p == 2:
            fixed = str(p + 1).zfill(len(prev))
            repairs.append({"issue": "code_repaired", "detail": f"{cur} -> {fixed} (giữa {prev} và {nxt})"})
            rows[i]["item_code"] = fixed
    return repairs


def build_rows(page: dict, current_year: int) -> tuple[list[dict], list[dict]]:
    """Dựng các dòng chỉ tiêu trên một trang báo cáo.

    Mỗi dòng bắt đầu ở mã số và kéo dài tới mã số kế tiếp ("dải dòng"), vì khi tên chỉ tiêu
    dài hai dòng, số liệu thường in ở dòng thứ hai. Số được gán vào cột theo mép phải.
    Trả về (rows, log) — log ghi mọi thứ bị bỏ qua.
    """
    width, boxes = page["width"], page["boxes"]
    numbers = [t for b in boxes for t in split_number_tokens(b) if t["x0"] > width * 0.4]
    columns = find_value_columns(numbers, width)
    if len(columns) != 2:
        return [], [{"issue": "value_columns_not_found", "detail": f"columns={columns}"}]
    if year_order_is_reversed(boxes, current_year):
        columns = columns[::-1]  # columns[0] luôn là năm hiện tại

    rows = collect_code_rows(page)
    if not rows:
        return [], [{"issue": "no_codes_found", "detail": ""}]
    log = drop_weak_out_of_order(rows)
    log += repair_code_order(rows)
    # mã chưa chắc mà không sửa được thì bỏ (số của dòng đó sẽ được báo two_numbers_same_cell)
    for r in [r for r in rows if r.pop("uncertain", False) and len(r["item_code"]) < 2]:
        log.append({"issue": "code_unreadable", "detail": f"y={r['y0']}"})
        rows.remove(r)
    for r in rows:
        r["value_cur_raw"] = r["value_prev_raw"] = None

    # Bù độ nghiêng của bản scan: đưa tâm con số về cùng hoành độ với cột mã số
    slope = estimate_skew(numbers, columns, width)
    code_col = _column(page)
    code_x = (code_col["left"] + code_col["right"]) / 2

    for n in numbers:
        distances = [abs(n["x1"] - c) for c in columns]
        col = distances.index(min(distances))
        if distances[col] > width * 0.05:
            if sum(c.isdigit() for c in n["text"]) >= 5:  # bỏ qua số thuyết minh ngắn như "26.1"
                log.append({"issue": "number_outside_columns", "detail": n["text"]})
            continue
        n_mid = (n["y0"] + n["y1"]) / 2 - slope * ((n["x0"] + n["x1"]) / 2 - code_x)
        # dòng cuối cùng có mã số nằm phía trên (hoặc ngang) con số này;
        # mốc là tâm dòng trừ 35% chiều cao, vì các dòng in rất sát nhau
        above = [r for r in rows if (r["y0"] + r["y1"]) / 2 - (r["y1"] - r["y0"]) * 0.35 <= n_mid]
        if not above or n_mid - above[-1]["y1"] > (above[-1]["y1"] - above[-1]["y0"]) * 3:
            log.append({"issue": "number_without_code", "detail": n["text"]})
            continue
        row = above[-1]
        field = "value_cur_raw" if col == 0 else "value_prev_raw"
        if row[field] is not None:
            log.append({"issue": "two_numbers_same_cell",
                        "detail": f"{row['item_code']}: {row[field]} | {n['text']}"})
            continue
        row[field] = n["text"]
        row["min_score"] = min(row["min_score"], n["score"])

    for r in rows:  # giữ toạ độ dòng (pixel ở TABLE_DPI) để cắt ảnh khi duyệt tay
        r["y0"], r["y1"] = round(r["y0"]), round(r["y1"])
    return rows, log


# ---------- phần đọc/ghi file ----------

def locate_statement_pages(pdf_path, n_pages: int) -> list[dict]:
    """Quét phần đầu các trang, tìm trang mang mẫu B 01/B 02/B 03."""
    from src.ocr_engine import ocr_page

    found = []
    for page_no in range(1, min(n_pages, LOCATE_MAX_PAGES) + 1):
        top = ocr_page(pdf_path, page_no, LOCATE_DPI, LOCATE_TOP_FRACTION)
        form = detect_form(top["boxes"])
        if form == "9" and found:
            break  # đã sang phần thuyết minh
        if form not in FORM_TO_STATEMENT and found and found[-1]["statement"] == "LCTT":
            break  # đã qua hết báo cáo lưu chuyển tiền tệ: không cần quét tiếp
        if form in FORM_TO_STATEMENT:
            found.append({"page": page_no, "statement": FORM_TO_STATEMENT[form]})
            print(f"   trang {page_no}: {FORM_TO_STATEMENT[form]}")
    return fill_page_gaps(found)


def fill_page_gaps(found: list[dict]) -> list[dict]:
    """Trang kẹp giữa hai trang báo cáo mà không đọc được dòng "Mẫu số" (OCR sót)
    thì coi là trang tiếp nối của báo cáo đứng trước."""
    filled = []
    for current, following in zip(found, found[1:] + [None]):
        filled.append(current)
        if following and following["page"] - current["page"] == 2:
            filled.append({"page": current["page"] + 1, "statement": current["statement"]})
            print(f"   trang {current['page'] + 1}: {current['statement']} (bổ sung, nằm giữa hai trang báo cáo)")
    return filled


def extract_company(ticker: str) -> tuple[list[dict], list[dict], list[dict]]:
    import pdfplumber
    from src.ocr_engine import ocr_page, recognize_code_cells

    pdf_path = config.PDF_DIR / f"{ticker}_{config.CURRENT_YEAR}.pdf"
    with pdfplumber.open(pdf_path) as pdf:
        n_pages = len(pdf.pages)
    pages = locate_statement_pages(pdf_path, n_pages)

    rows, logs, unit, last_col = [], [], None, None
    for p in pages:
        page = ocr_page(pdf_path, p["page"], TABLE_DPI)
        page["code_col"] = locate_code_column(page, fallback=last_col)
        if page["code_col"] is not None:
            last_col = page["code_col"]  # các trang cùng công ty dùng chung bố cục
        page["code_reads"] = recognize_code_cells(pdf_path, p["page"], TABLE_DPI, code_cells(page))
        unit = unit or detect_unit(page["boxes"])
        page_rows, page_log = build_rows(page, config.CURRENT_YEAR)
        top_text = " ".join(b["text"] for b in page["boxes"][:12])
        statement = statement_from_codes([r["item_code"] for r in page_rows], top_text, p["statement"])
        if statement != p["statement"]:
            page_log.append({"issue": "statement_relabeled", "detail": f"{p['statement']} -> {statement}"})
            p["statement"] = statement
        for r in page_rows:
            rows.append({"ticker": ticker, "statement": statement, "page": p["page"], **r,
                         "source_file": pdf_path.name})
        for entry in page_log:
            logs.append({"ticker": ticker, "statement": p["statement"], "page": p["page"], **entry})

    if unit is None:
        logs.append({"ticker": ticker, "issue": "unit_not_found", "detail": "mặc định VND"})
        unit = "VND"
    for r in rows:
        r["unit"] = unit
    page_records = [{"ticker": ticker, **p} for p in pages]
    return page_records, rows, logs


def main(tickers: list[str]) -> None:
    if not tickers:
        tickers = pd.read_csv(config.TICKERS_PATH)["ticker"].tolist()
    all_pages, all_rows, all_logs = [], [], []
    for ticker in tickers:
        print(f"== {ticker}")
        pages, rows, logs = extract_company(ticker)
        missing = {"CDKT", "KQKD", "LCTT"} - {p["statement"] for p in pages}
        if missing:
            logs.append({"ticker": ticker, "issue": "statement_not_found", "detail": ",".join(sorted(missing))})
        print(f"   {len(pages)} trang, {len(rows)} dòng, {len(logs)} cảnh báo"
              + (f", THIẾU {sorted(missing)}" if missing else ""))
        all_pages += pages
        all_rows += rows
        all_logs += logs

    config.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(all_pages).to_csv(config.PAGES_PATH, index=False)
    columns = ["ticker", "statement", "page", "item_code", "item_name", "value_cur_raw",
               "value_prev_raw", "unit", "min_score", "source_file", "y0", "y1"]
    pd.DataFrame(all_rows, columns=columns).to_csv(config.RAW_ROWS_PATH, index=False)
    pd.DataFrame(all_logs).to_csv(config.EXTRACT_LOG_PATH, index=False)
    print(f"Tổng: {len(all_rows)} dòng, {len(all_logs)} cảnh báo -> {config.EXTRACT_LOG_PATH}")


if __name__ == "__main__":
    main(sys.argv[1:])
