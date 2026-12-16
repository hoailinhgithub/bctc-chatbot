"""Bước 3: chuẩn hóa số liệu đã OCR.

raw_rows.csv (số dạng chuỗi) -> line_items.csv (số thực, đơn vị tỷ đồng, tách theo năm).

Chạy: python -m src.normalize
"""
import re

import pandas as pd

from src import config

# Số kiểu Việt Nam: nhóm 3 chữ số cách nhau bằng dấu chấm, số âm trong ngoặc.
# Ví dụ hợp lệ: 952.737.932.722  (586.166.744.274)  8  -1.234
NUMBER_PATTERN = re.compile(r"^-?\d{1,3}(\.\d{3})*$")

UNIT_DIVISOR = {"VND": 1e9, "thousand_VND": 1e6, "million_VND": 1e3}  # chia cho số này để ra tỷ đồng


def parse_vn_number(raw: str | None) -> float | None:
    """Đọc một con số trong BCTC Việt Nam.

    Trả về None nếu ô trống hoặc là dấu gạch (không có số liệu).
    Báo lỗi ValueError nếu chuỗi không đúng mẫu: không đoán khi OCR đọc sai.
    """
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None
    text = str(raw).strip().replace(" ", "")
    if text in ("", "-", "–", "—"):
        return None
    # OCR hay đọc nhầm dấu chấm thành dấu phẩy. Số tiền VND không có phần thập phân,
    # nên coi dấu phẩy là dấu phân cách hàng nghìn; mẫu nhóm 3 chữ số bên dưới vẫn kiểm tra.
    text = text.replace(",", ".")

    negative = False
    if text.startswith("(") or text.endswith(")"):
        if not (text.startswith("(") and text.endswith(")")):
            raise ValueError(f"Ngoặc không đủ hai bên: {raw!r}")
        negative = True
        text = text[1:-1]

    if not NUMBER_PATTERN.match(text):
        raise ValueError(f"Không đúng mẫu số: {raw!r}")

    if text.startswith("-"):
        negative = True
        text = text[1:]
    value = float(text.replace(".", ""))
    return -value if negative else value


def to_billion(value: float | None, unit: str) -> float | None:
    """Quy đổi về tỷ đồng theo đơn vị gốc của báo cáo."""
    if value is None:
        return None
    if unit not in UNIT_DIVISOR:
        raise ValueError(f"Đơn vị chưa hỗ trợ: {unit!r}")
    return value / UNIT_DIVISOR[unit]


CORRECTION_COLUMNS = ["ticker", "statement", "page", "item_code", "fiscal_year",
                      "ocr_raw", "correct_raw", "note"]


PLAIN_INTEGER = re.compile(r"^-?\d+$")


def parse_entered_number(raw: str | None) -> float | None:
    """Đọc số do NGƯỜI ghi trong corrections.csv (không dùng cho số OCR).

    Ngoài mẫu BCTC ("1.234.567", "(1.234)") còn nhận số nguyên trơn "-1234567",
    vì Excel bỏ dấu chấm khi lưu. Số dạng khoa học "7,36E+14" vẫn báo lỗi: không đoán.
    """
    text = "" if raw is None or (isinstance(raw, float) and pd.isna(raw)) else str(raw).strip()
    if PLAIN_INTEGER.match(text):
        return float(text)
    return parse_vn_number(text)


def format_vn_number(value: float | None) -> str | None:
    """Viết số theo mẫu BCTC: 1234567 -> "1.234.567", -1234 -> "(1.234)"."""
    if value is None:
        return None
    text = f"{abs(int(value)):,}".replace(",", ".")
    return f"({text})" if value < 0 else text


def same_ocr_value(current: str, entered: str) -> bool:
    """So giá trị OCR hiện tại với ocr_raw người chép lại. Đọc được thành số thì so theo số,
    để vẫn khớp khi Excel đổi "736.174.402.829.663" thành "736174402829663"."""
    try:
        return parse_vn_number(current) == parse_entered_number(entered)
    except ValueError:
        pass
    if current.strip() == entered.strip():
        return True
    try:  # Excel đổi chuỗi OCR "7.0" thành số 7
        return float(current) == float(entered)
    except ValueError:
        return False


def code_key(code) -> str:
    """Mã số để so khớp: bỏ số 0 ở đầu, vì Excel đổi "01" thành "1"."""
    return str(code).strip().lstrip("0") or "0"


def apply_corrections(raw_rows: pd.DataFrame, corrections: pd.DataFrame,
                      current_year: int) -> tuple[pd.DataFrame, list[dict]]:
    """Áp dụng các ô do NGƯỜI duyệt tay sửa (data/corrections.csv) vào raw_rows.

    Chỉ sửa khi giá trị OCR hiện tại đúng bằng ocr_raw đã ghi lúc duyệt. Nếu OCR chạy lại
    ra giá trị khác thì bản sửa đã cũ: không áp dụng, báo "stale" để người xem lại.
    Trả về (raw_rows đã sửa, log từng bản sửa).
    """
    raw_rows = raw_rows.copy()
    log = []
    for c in corrections.itertuples(index=False):
        column = "value_cur_raw" if int(c.fiscal_year) == current_year else "value_prev_raw"
        match = ((raw_rows["ticker"] == c.ticker) & (raw_rows["statement"] == c.statement)
                 & (raw_rows["page"] == int(float(c.page)))  # chấp nhận cả "9" lẫn "9.0"
                 & (raw_rows["item_code"].map(code_key) == code_key(c.item_code)))
        hits = raw_rows.index[match]
        ocr_raw = "" if pd.isna(c.ocr_raw) else str(c.ocr_raw)
        if ocr_raw.strip().lower() in ("none", "nan"):  # người duyệt ghi "None" cho ô OCR trống
            ocr_raw = ""
        current = [("" if pd.isna(v) else str(v)) for v in raw_rows.loc[hits, column]]
        try:
            correct_value = parse_entered_number(c.correct_raw)
            correct_ok = True
        except ValueError:  # số người ghi không đúng mẫu (ví dụ Excel đổi thành 7,36E+14)
            correct_ok = False
        if not correct_ok:
            status = "invalid"
        elif len(hits) == 0 and ocr_raw == "":
            # OCR bỏ sót cả dòng: thêm dòng mới do người đọc từ PDF, lấy đơn vị và file nguồn
            # từ một dòng khác cùng trang. Trang không có dòng nào thì không thêm được.
            same_page = raw_rows[(raw_rows["ticker"] == c.ticker) & (raw_rows["statement"] == c.statement)
                                 & (raw_rows["page"] == int(float(c.page)))]
            if same_page.empty:
                status = "not_found"
            else:
                new_row = {col: None for col in raw_rows.columns}
                new_row.update({"ticker": c.ticker, "statement": c.statement, "page": int(float(c.page)),
                                "item_code": str(c.item_code).zfill(2), "item_name": "(bổ sung tay)",
                                "unit": same_page.iloc[0]["unit"],
                                "source_file": same_page.iloc[0]["source_file"],
                                column: format_vn_number(correct_value)})
                raw_rows = pd.concat([raw_rows, pd.DataFrame([new_row])], ignore_index=True)
                status = "added"
        elif len(hits) != 1 or not same_ocr_value(current[0], ocr_raw):
            status = "not_found" if len(hits) == 0 else ("ambiguous" if len(hits) > 1 else "stale")
        else:
            # Ghi lại theo mẫu BCTC để bước đọc số phía sau xử lý như số OCR bình thường
            raw_rows.loc[hits[0], column] = format_vn_number(correct_value)
            status = "applied"
        log.append({"ticker": c.ticker, "statement": c.statement, "item_code": c.item_code,
                    "fiscal_year": c.fiscal_year, "status": status})
    return raw_rows, log


def split_years(raw_rows: pd.DataFrame, current_year: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Tách mỗi dòng thành 2 bản ghi (năm hiện tại, năm trước) và đổi sang tỷ đồng.

    Trả về (line_items, errors). errors chứa các ô không đọc được để xem lại.
    """
    records, errors = [], []
    for i, row in enumerate(raw_rows.itertuples(index=False)):
        for column, year in (("value_cur_raw", current_year), ("value_prev_raw", current_year - 1)):
            raw = getattr(row, column)
            try:
                value = to_billion(parse_vn_number(raw), row.unit)
            except ValueError as exc:
                errors.append({"ticker": row.ticker, "statement": row.statement,
                               "item_code": row.item_code, "fiscal_year": year,
                               "page": row.page, "raw": raw, "error": str(exc)})
                continue
            if value is None:
                continue  # ô trống: không ghi bản ghi nào
            records.append({"ticker": row.ticker, "fiscal_year": year,
                            "statement": row.statement, "item_code": str(row.item_code),
                            "item_name": row.item_name, "value_bn": value,
                            "source_file": row.source_file, "page": row.page,
                            "row_order": i})  # thứ tự dòng trên trang, để nhận biết dòng liền kề
    return pd.DataFrame(records), pd.DataFrame(errors)


def merge_split_lines(line_items: pd.DataFrame) -> tuple[pd.DataFrame, list[dict]]:
    """Cộng các dòng cùng mã số, liền kề nhau trên cùng trang (BCTC in tách một chỉ tiêu
    thành nhiều dòng, ví dụ "Khấu hao" và "Phân bổ lợi thế thương mại" cùng mã 02).

    Dòng cùng mã mà KHÔNG liền kề thì giữ nguyên để validate/duyệt tay xử lý.
    Trả về (line_items đã gộp, log các lần gộp).
    """
    key = ["ticker", "fiscal_year", "statement", "item_code", "page"]
    merged, log = [], []
    for _, group in line_items.groupby(key, sort=False):
        orders = sorted(group["row_order"])
        if len(group) > 1 and orders == list(range(orders[0], orders[0] + len(orders))):
            first = group.iloc[0].to_dict()
            first["value_bn"] = group["value_bn"].sum()
            first["item_name"] = " + ".join(group["item_name"].astype(str))
            merged.append(first)
            log.append({k: first[k] for k in key} | {"n_lines": len(group)})
        else:
            merged += group.to_dict("records")
    return pd.DataFrame(merged, columns=line_items.columns), log


def main() -> None:
    raw_rows = pd.read_csv(config.RAW_ROWS_PATH, dtype={"item_code": str, "value_cur_raw": str,
                                                       "value_prev_raw": str})
    n_corrected = 0
    if config.CORRECTIONS_PATH.exists():
        try:
            corrections = pd.read_csv(config.CORRECTIONS_PATH, dtype=str, encoding="utf-8-sig",
                                      sep=None, engine="python")  # Excel tiếng Việt có thể dùng dấu ;
        except UnicodeDecodeError:  # Excel lưu "CSV (Comma delimited)" theo bảng mã Windows
            corrections = pd.read_csv(config.CORRECTIONS_PATH, dtype=str, encoding="cp1258",
                                      sep=None, engine="python")  # Excel tiếng Việt có thể dùng dấu ;
        raw_rows, correction_log = apply_corrections(raw_rows, corrections, config.CURRENT_YEAR)
        n_corrected = sum(r["status"] in ("applied", "added") for r in correction_log)
        for r in correction_log:
            if r["status"] not in ("applied", "added"):
                print(f"  CẢNH BÁO bản sửa tay không áp dụng ({r['status']}): {r}")
        # Ghi trạng thái từng bản sửa để tính chỉ số E4 (chỉ đếm bản sửa đã áp dụng)
        pd.DataFrame(correction_log).to_csv(config.PROCESSED_DIR / "corrections_log.csv", index=False)
    line_items, errors = split_years(raw_rows, config.CURRENT_YEAR)

    key = ["ticker", "fiscal_year", "statement", "item_code"]
    line_items, merge_log = merge_split_lines(line_items)
    # Dòng in lặp ở đầu trang sau (cùng mã, cùng giá trị) là vô hại: giữ một bản
    line_items = line_items.drop_duplicates(key + ["value_bn"], keep="first")
    line_items = line_items.drop(columns="row_order")
    # Cùng mã nhưng khác giá trị là lỗi cần xem lại: giữ cả hai để validate báo, không tự chọn
    duplicated = line_items[line_items.duplicated(key, keep=False)]
    duplicated.to_csv(config.PROCESSED_DIR / "duplicates.csv", index=False)

    line_items.to_csv(config.LINE_ITEMS_PATH, index=False)
    errors.to_csv(config.NORMALIZE_ERRORS_PATH, index=False)
    print(f"Dòng đầu vào: {len(raw_rows)} (ô sửa tay đã áp dụng: {n_corrected})")
    print(f"Bản ghi line_items: {len(line_items)}")
    print(f"Ô không đọc được: {len(errors)} -> {config.NORMALIZE_ERRORS_PATH}")
    print(f"Chỉ tiêu in tách nhiều dòng liền kề, đã cộng: {len(merge_log)}")
    print(f"Chỉ tiêu bị trùng: {len(duplicated)}")


if __name__ == "__main__":
    main()
