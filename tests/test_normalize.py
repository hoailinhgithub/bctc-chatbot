import pandas as pd
import pytest

from src.normalize import parse_vn_number, split_years, to_billion


@pytest.mark.parametrize("raw, expected", [
    ("58.137.438.254.908", 58137438254908.0),
    ("952.737.932.722", 952737932722.0),
    ("(586.166.744.274)", -586166744274.0),
    ("8", 8.0),
    ("-1.234", -1234.0),
    (" 1.234 ", 1234.0),
    ("1.803.999,103.453", 1803999103453.0),  # OCR đọc nhầm dấu chấm thành dấu phẩy
])
def test_parse_valid(raw, expected):
    assert parse_vn_number(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "-", "–"])
def test_parse_empty(raw):
    assert parse_vn_number(raw) is None


@pytest.mark.parametrize("raw", [
    "1234.567",          # nhóm đầu quá 3 chữ số: OCR mất dấu chấm
    "1.23.456",          # nhóm giữa thiếu chữ số
    "(586.166.744.274",  # thiếu ngoặc đóng
    "5(a)",              # số thuyết minh, không phải số liệu
    "12,5",
])
def test_parse_invalid_raises(raw):
    with pytest.raises(ValueError):
        parse_vn_number(raw)


def test_to_billion():
    assert to_billion(58137438254908.0, "VND") == pytest.approx(58137.438254908)
    assert to_billion(1500.0, "million_VND") == pytest.approx(1.5)
    assert to_billion(None, "VND") is None
    with pytest.raises(ValueError):
        to_billion(1.0, "USD")


def test_split_years():
    raw = pd.DataFrame([
        {"ticker": "FPT", "statement": "CDKT", "page": 8, "item_code": "100", "item_name": "TSNH",
         "value_cur_raw": "2.000.000.000", "value_prev_raw": "1.000.000.000", "unit": "VND",
         "source_file": "FPT_2025.pdf"},
        {"ticker": "FPT", "statement": "CDKT", "page": 8, "item_code": "135", "item_name": "x",
         "value_cur_raw": "-", "value_prev_raw": "12.34", "unit": "VND",
         "source_file": "FPT_2025.pdf"},
    ])
    items, errors = split_years(raw, 2025)
    assert len(items) == 2  # dòng 135: năm nay trống, năm trước lỗi
    assert set(items["fiscal_year"]) == {2025, 2024}
    assert items.loc[items["fiscal_year"] == 2025, "value_bn"].iloc[0] == pytest.approx(2.0)
    assert len(errors) == 1 and errors.iloc[0]["item_code"] == "135"


def test_apply_corrections_only_when_ocr_value_matches():
    import pandas as pd
    from src.normalize import apply_corrections
    raw = pd.DataFrame([{"ticker": "VNM", "statement": "CDKT", "page": 9, "item_code": "400",
                         "value_cur_raw": "34.483.015.286.107", "value_prev_raw": "736.174.402.830"}])
    fix = pd.DataFrame([{"ticker": "VNM", "statement": "CDKT", "page": "9", "item_code": "400",
                         "fiscal_year": "2024", "ocr_raw": "736.174.402.830",
                         "correct_raw": "36.174.402.830", "note": "thừa số 7"}])
    out, log = apply_corrections(raw, fix, 2025)
    assert out.loc[0, "value_prev_raw"] == "36.174.402.830"
    assert out.loc[0, "value_cur_raw"] == "34.483.015.286.107"  # năm kia không đụng tới
    assert log[0]["status"] == "applied"
    # OCR chạy lại ra giá trị khác: bản sửa cũ không được áp dụng
    fix.loc[0, "ocr_raw"] = "999"
    out, log = apply_corrections(raw, fix, 2025)
    assert out.loc[0, "value_prev_raw"] == "736.174.402.830" and log[0]["status"] == "stale"


def test_apply_corrections_accepts_excel_formats():
    import pandas as pd
    from src.normalize import apply_corrections, parse_vn_number
    raw = pd.DataFrame([{"ticker": "SAB", "statement": "KQKD", "page": 12, "item_code": "01",
                         "value_cur_raw": "3226.249.000", "value_prev_raw": "1.000"}])
    # Excel đổi mã "01" thành "1"; người dùng ghi số âm bằng dấu trừ, không dấu chấm
    fix = pd.DataFrame([{"ticker": "SAB", "statement": "KQKD", "page": "12", "item_code": "1",
                         "fiscal_year": "2025", "ocr_raw": "3226.249.000",
                         "correct_raw": "-3226249000", "note": ""}])
    out, log = apply_corrections(raw, fix, 2025)
    assert log[0]["status"] == "applied"
    assert parse_vn_number(out.loc[0, "value_cur_raw"]) == -3226249000
    # Excel đổi số dài sang dạng khoa học: không đoán, báo "invalid"
    fix.loc[0, "correct_raw"] = "3,22625E+12"
    _, log = apply_corrections(raw, fix, 2025)
    assert log[0]["status"] == "invalid"


def test_ocr_value_match_ignores_thousand_dots():
    from src.normalize import same_ocr_value
    assert same_ocr_value("736.174.402.829.663", "736174402829663")
    assert same_ocr_value("(1.234)", "-1234")
    assert not same_ocr_value("736.174", "36.174")


def test_apply_corrections_adds_row_missed_by_ocr():
    import pandas as pd
    from src.normalize import apply_corrections, same_ocr_value
    raw = pd.DataFrame([{"ticker": "HAH", "statement": "KQKD", "page": 13, "item_code": "50",
                         "item_name": "LNTT", "value_cur_raw": "1.000", "value_prev_raw": "900",
                         "unit": "VND", "source_file": "HAH_2025.pdf"}])
    fix = pd.DataFrame([
        {"ticker": "HAH", "statement": "KQKD", "page": "13", "item_code": "51", "fiscal_year": "2025",
         "ocr_raw": None, "correct_raw": "200", "note": ""},
        {"ticker": "HAH", "statement": "KQKD", "page": "13", "item_code": "51", "fiscal_year": "2024",
         "ocr_raw": None, "correct_raw": "150", "note": ""},
        # trang không có dòng nào: không thêm
        {"ticker": "HAH", "statement": "KQKD", "page": "99", "item_code": "52", "fiscal_year": "2025",
         "ocr_raw": None, "correct_raw": "1", "note": ""}])
    out, log = apply_corrections(raw, fix, 2025)
    assert [r["status"] for r in log] == ["added", "applied", "not_found"]
    row = out[out.item_code == "51"].iloc[0]
    assert (row.value_cur_raw, row.value_prev_raw, row.unit) == ("200", "150", "VND")
    assert same_ocr_value("7.0", "7")  # Excel đổi "7.0" thành 7


def test_format_vn_number():
    from src.normalize import format_vn_number
    assert format_vn_number(36174402829663) == "36.174.402.829.663"
    assert format_vn_number(-1234) == "(1.234)"
    assert format_vn_number(None) is None


def test_codes_in_rule():
    from src.review import codes_in_rule
    assert codes_in_rule("20=10-11") == [("", "20"), ("", "10"), ("", "11")]
    assert codes_in_rule("LCTT70=CDKT110") == [("LCTT", "70"), ("CDKT", "110")]


def test_merge_split_lines_sums_adjacent_same_code_only():
    import pandas as pd
    from src.normalize import merge_split_lines
    base = {"ticker": "VNM", "fiscal_year": 2025, "statement": "LCTT", "page": 12, "source_file": "x"}
    li = pd.DataFrame([
        {**base, "item_code": "02", "item_name": "Khấu hao", "value_bn": 2116.2, "row_order": 1},
        {**base, "item_code": "02", "item_name": "Phân bổ LTTM", "value_bn": 246.7, "row_order": 2},
        {**base, "item_code": "03", "item_name": "Dự phòng", "value_bn": 63.7, "row_order": 3},
        {**base, "item_code": "03", "item_name": "Dự phòng?", "value_bn": 9.9, "row_order": 7},
    ])
    out, log = merge_split_lines(li)
    code02 = out[out.item_code == "02"]
    assert len(code02) == 1 and abs(code02.value_bn.iloc[0] - 2362.9) < 1e-9
    assert len(out[out.item_code == "03"]) == 2  # không liền kề: không cộng
    assert len(log) == 1
