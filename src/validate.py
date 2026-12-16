"""Bước 4: kiểm tra số liệu bằng ràng buộc kế toán.

Mỗi ràng buộc có dạng  vế_trái = tổng (dấu × chỉ tiêu). Đạt khi lệch <= 0,1%.
Sai một chữ số khi OCR sẽ làm ít nhất một ràng buộc lệch, nên đây là phép đo độ chính xác
trích xuất mà không cần đối chiếu tay toàn bộ.

Chạy: python -m src.validate
"""
import pandas as pd

from src import config

# (báo cáo, tên, vế trái, [(dấu, mã), ...]) — mã số theo Thông tư 200, mẫu hợp nhất
RULES: list[tuple[str, str, str, list[tuple[int, str]]]] = [
    # 6 ràng buộc chính (PROJECT_CONTEXT mục 7.4)
    ("CDKT", "270=100+200", "270", [(1, "100"), (1, "200")]),
    ("CDKT", "440=300+400", "440", [(1, "300"), (1, "400")]),
    ("CDKT", "270=440", "270", [(1, "440")]),
    ("KQKD", "20=10-11", "20", [(1, "10"), (-1, "11")]),
    ("LCTT", "50=20+30+40", "50", [(1, "20"), (1, "30"), (1, "40")]),
    ("LCTT", "70=50+60+61", "70", [(1, "50"), (1, "60"), (1, "61")]),
    # ràng buộc cha = tổng con: kiểm thêm các dòng chi tiết
    ("CDKT", "100=110+120+130+140+150", "100", [(1, "110"), (1, "120"), (1, "130"), (1, "140"), (1, "150")]),
    ("CDKT", "200=210+220+230+240+250+260", "200",
     [(1, "210"), (1, "220"), (1, "230"), (1, "240"), (1, "250"), (1, "260")]),
    ("CDKT", "110=111+112", "110", [(1, "111"), (1, "112")]),
    ("CDKT", "140=141+149", "140", [(1, "141"), (1, "149")]),
    ("CDKT", "300=310+330", "300", [(1, "310"), (1, "330")]),
    ("CDKT", "400=410+430", "400", [(1, "410"), (1, "430")]),
    ("KQKD", "10=01-02", "10", [(1, "01"), (-1, "02")]),
    ("KQKD", "30=20+21-22+24-25-26", "30", [(1, "20"), (1, "21"), (-1, "22"), (1, "24"), (-1, "25"), (-1, "26")]),
    ("KQKD", "40=31-32", "40", [(1, "31"), (-1, "32")]),
    ("KQKD", "50=30+40", "50", [(1, "30"), (1, "40")]),
    ("KQKD", "60=50-51-52", "60", [(1, "50"), (-1, "51"), (-1, "52")]),
    ("KQKD", "60=61+62", "60", [(1, "61"), (1, "62")]),
]


# Ràng buộc chéo giữa các báo cáo: (tên, (báo cáo, mã) vế trái, (báo cáo, mã) vế phải, lệch năm vế phải)
# Bắt được lỗi ở ô mà ràng buộc trong một báo cáo không chạm tới (ví dụ ô bị con dấu đè).
CROSS_RULES: list[tuple[str, tuple[str, str], tuple[str, str], int]] = [
    ("LCTT70=CDKT110", ("LCTT", "70"), ("CDKT", "110"), 0),       # tiền cuối năm
    ("LCTT60=CDKT110(t-1)", ("LCTT", "60"), ("CDKT", "110"), -1),  # tiền đầu năm = cuối năm trước
]


def check_cross_rules(line_items: pd.DataFrame, tolerance: float) -> list[dict]:
    """Kiểm ràng buộc chéo cho mọi (công ty, năm) có đủ cả hai vế."""
    values = {(r.ticker, r.fiscal_year, r.statement, str(r.item_code)): r.value_bn
              for r in line_items.itertuples(index=False)}
    report = []
    for (ticker, year) in line_items[["ticker", "fiscal_year"]].drop_duplicates().itertuples(index=False):
        for name, (ls, lc), (rs, rc), offset in CROSS_RULES:
            lhs = values.get((ticker, year, ls, lc))
            rhs = values.get((ticker, year + offset, rs, rc))
            if lhs is None or rhs is None:
                continue
            diff_pct = abs(lhs - rhs) / abs(lhs) if lhs else (0.0 if rhs == 0 else 1.0)
            report.append({"ticker": ticker, "fiscal_year": year, "statement": "CHEO", "rule": name,
                           "lhs": lhs, "rhs": rhs, "diff_pct": diff_pct, "missing_terms": "",
                           "convention": None, "status": "pass" if diff_pct <= tolerance else "fail"})
    return report


# Ràng buộc mà vế phải được phép không có trong PDF: công ty không có cổ đông không kiểm soát
# thì không in dòng 61, 62. Các ràng buộc khác thiếu vế phải vẫn là lỗi cần xem.
OPTIONAL_RHS_RULES = {"60=61+62"}


def check_rule(values: dict[str, float], lhs_code: str, terms: list[tuple[int, str]],
               tolerance: float, rhs_optional: bool = False) -> dict:
    """Kiểm một ràng buộc trên các giá trị của một (công ty, năm, báo cáo).

    Thiếu chỉ tiêu ở vế phải thì coi là 0 (nhiều công ty không có dòng đó) nhưng ghi lại.
    Một số công ty in chi phí trong ngoặc (số âm): nếu công thức gốc không đạt, thử cộng
    tất cả các vế (tức chi phí đã mang dấu âm sẵn) và ghi rõ cách nào đạt.
    """
    if lhs_code not in values:
        return {"status": "missing_lhs", "lhs": None, "rhs": None, "diff_pct": None,
                "missing_terms": lhs_code, "convention": None}
    lhs = values[lhs_code]
    missing = [code for _, code in terms if code not in values]
    result = {"lhs": lhs, "missing_terms": ",".join(missing)}
    if rhs_optional and len(missing) == len(terms):
        # PDF không in dòng con nào (ví dụ công ty không có cổ đông không kiểm soát nên
        # không có 61, 62): không có gì để kiểm, không tính là đạt hay không đạt
        return {**result, "status": "missing_rhs", "rhs": None, "diff_pct": None, "convention": None}

    for convention, signs in (("as_written", [s for s, _ in terms]), ("costs_negative", [1] * len(terms))):
        rhs = sum(sign * values.get(code, 0.0) for sign, (_, code) in zip(signs, terms))
        diff_pct = abs(lhs - rhs) / abs(lhs) if lhs else (0.0 if rhs == 0 else 1.0)
        if diff_pct <= tolerance:
            return {**result, "status": "pass", "rhs": rhs, "diff_pct": diff_pct, "convention": convention}
        if convention == "as_written":
            first = {"rhs": rhs, "diff_pct": diff_pct}
        if all(s > 0 for s, _ in terms):
            break  # không có vế trừ thì không cần thử cách thứ hai
    return {**result, "status": "fail", **first, "convention": None}


def validate(line_items: pd.DataFrame, tolerance: float) -> pd.DataFrame:
    """Chạy mọi ràng buộc cho mọi (công ty, năm). Trả về bảng kết quả từng ràng buộc."""
    report = []
    for (ticker, year), group in line_items.groupby(["ticker", "fiscal_year"]):
        for statement, name, lhs_code, terms in RULES:
            subset = group[group["statement"] == statement]
            values = dict(zip(subset["item_code"].astype(str), subset["value_bn"]))
            if not values:
                continue
            report.append({"ticker": ticker, "fiscal_year": year, "statement": statement,
                           "rule": name, **check_rule(values, lhs_code, terms, tolerance,
                                                    rhs_optional=name in OPTIONAL_RHS_RULES)})
    report += check_cross_rules(line_items, tolerance)
    return pd.DataFrame(report)


def main() -> None:
    line_items = pd.read_csv(config.LINE_ITEMS_PATH, dtype={"item_code": str})
    report = validate(line_items, config.CONSTRAINT_TOLERANCE)
    config.VALIDATION_PATH.parent.mkdir(parents=True, exist_ok=True)
    report.to_csv(config.VALIDATION_PATH, index=False)

    checked = report[report["status"].isin(["pass", "fail"])]
    print(f"Ràng buộc đã kiểm: {len(checked)}, đạt: {(checked['status'] == 'pass').sum()}, "
          f"không đạt: {(checked['status'] == 'fail').sum()}, thiếu vế trái: {(report['status'] == 'missing_lhs').sum()}, "
          f"không áp dụng (PDF không in vế phải): {(report['status'] == 'missing_rhs').sum()}")
    summary = checked.assign(ok=checked["status"] == "pass").groupby("ticker")["ok"].agg(["sum", "count"])
    print(summary.rename(columns={"sum": "đạt", "count": "tổng"}).to_string())
    fails = report[report["status"] == "fail"]
    if len(fails):
        print("\nKhông đạt:")
        print(fails[["ticker", "fiscal_year", "rule", "lhs", "rhs", "diff_pct", "missing_terms"]].to_string(index=False))


if __name__ == "__main__":
    main()
