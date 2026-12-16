"""Test các hàm thuần của bước trích xuất, dùng hộp chữ giả lập (không cần OCR)."""
from src.extract_pdf import build_rows, detect_form, detect_unit, split_glued_number, strip_accents
from src.validate import check_rule


def box(text, x0, y0, x1, y1, score=0.99):
    return {"text": text, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "score": score}


def test_strip_accents():
    assert strip_accents("Bảng cân đối kế toán") == "BANG CAN DOI KE TOAN"


def test_detect_form_and_unit():
    assert detect_form([box("Mẫu số B 01 – DN/HN", 0, 0, 1, 1)]) == "1"
    assert detect_form([box("Mu s B 02 - DN/HN", 0, 0, 1, 1)]) == "2"
    assert detect_form([box("Công ty Cổ phần", 0, 0, 1, 1)]) is None
    assert detect_unit([box("VND", 0, 0, 1, 1)]) == "VND"
    assert detect_unit([box("Triệu VND", 0, 0, 1, 1)]) == "million_VND"


def test_split_glued_number():
    assert split_glued_number("13.043.632.833.79711.069.666.417.819") == [
        "13.043.632.833.797", "11.069.666.417.819"]
    assert split_glued_number("952.737.932.722") == ["952.737.932.722"]


def make_page():
    """Trang giả: tiêu đề 'Mã', 3 dòng; dòng 10 có tên dài 2 dòng và số in ở dòng thứ hai."""
    boxes = [
        box("Mã", 200, 100, 250, 130),
        box("01", 200, 200, 240, 230), box("Doanh thu", 280, 200, 600, 230),
        box("1.000.000", 1300, 200, 1450, 230), box("900.000", 1550, 200, 1700, 230),
        box("10", 200, 260, 240, 290), box("Doanh thu thuần về bán hàng", 280, 260, 700, 290),
        box("(10=01-02)", 300, 292, 500, 322),
        box("950.000", 1300, 292, 1450, 322), box("880.000", 1550, 292, 1700, 322),
        box("11", 200, 340, 240, 370), box("Giá vốn", 280, 340, 600, 370),
        box("(600.000)", 1300, 340, 1450, 370), box("(500.000)", 1550, 340, 1700, 370),
    ]
    return {"width": 2000, "height": 3000, "boxes": boxes}


def test_build_rows_assigns_numbers_to_rows_and_columns():
    rows, log = build_rows(make_page(), 2025)
    by_code = {r["item_code"]: r for r in rows}
    assert set(by_code) == {"01", "10", "11"}
    assert by_code["01"]["value_cur_raw"] == "1.000.000"
    assert by_code["01"]["value_prev_raw"] == "900.000"
    assert by_code["10"]["value_cur_raw"] == "950.000"  # số ở dòng thứ hai vẫn thuộc mã 10
    assert by_code["11"]["value_prev_raw"] == "(500.000)"
    assert log == []


def test_check_rule_pass_fail_and_negative_costs():
    rule = [(1, "10"), (-1, "11")]
    assert check_rule({"20": 40.0, "10": 100.0, "11": 60.0}, "20", rule, 0.001)["status"] == "pass"
    assert check_rule({"20": 41.0, "10": 100.0, "11": 60.0}, "20", rule, 0.001)["status"] == "fail"
    # chi phí in trong ngoặc (số âm)
    result = check_rule({"20": 40.0, "10": 100.0, "11": -60.0}, "20", rule, 0.001)
    assert result["status"] == "pass" and result["convention"] == "costs_negative"
    assert check_rule({"10": 1.0}, "20", rule, 0.001)["status"] == "missing_lhs"


def test_repair_code_order():
    from src.extract_pdf import repair_code_order
    rows = [{"item_code": c} for c in ["134", "136", "136", "137"]]
    log = repair_code_order(rows)
    assert [r["item_code"] for r in rows] == ["134", "135", "136", "137"]
    assert len(log) == 1
    rows = [{"item_code": c} for c in ["01", "02", "02", "04"]]
    repair_code_order(rows)
    assert [r["item_code"] for r in rows] == ["01", "02", "03", "04"]
    # khoảng cách tự nhiên (05 -> 08) không bị sửa
    rows = [{"item_code": c} for c in ["05", "08", "09"]]
    assert repair_code_order(rows) == []


def test_split_number_tokens_cleans_ocr_noise():
    from src.extract_pdf import split_number_tokens
    b = box("(6.660.775.391.573)(11.743.285.670.418)", 900, 0, 1450, 30)
    assert [t["text"] for t in split_number_tokens(b)] == ["(6.660.775.391.573)", "(11.743.285.670.418)"]
    b = box("（104.772.187.500)", 900, 0, 1150, 30)
    assert [t["text"] for t in split_number_tokens(b)] == ["(104.772.187.500)"]
    b = box("(124.926.268.219.546) |(106.841.942.771.781)", 900, 0, 1450, 30)
    assert len(split_number_tokens(b)) == 2


def test_estimate_skew():
    from src.extract_pdf import estimate_skew
    # trang nghiêng: cột phải thấp hơn cột trái 6 px trên 300 px ngang
    numbers = []
    for i in range(5):
        y = 100 + i * 40
        numbers.append({"x0": 1000, "x1": 1200, "y0": y, "y1": y + 30})
        numbers.append({"x0": 1300, "x1": 1500, "y0": y + 6, "y1": y + 36})
    assert abs(estimate_skew(numbers, [1200, 1500], 2000) - 0.02) < 1e-9
    assert estimate_skew(numbers[:2], [1200, 1500], 2000) == 0.0  # quá ít cặp


def test_repair_code_order_fills_uncertain_run():
    from src.extract_pdf import repair_code_order
    rows = [{"item_code": "21"}, {"item_code": "2", "uncertain": True},
            {"item_code": "2", "uncertain": True}, {"item_code": "24"}]
    repair_code_order(rows)
    assert [r["item_code"] for r in rows] == ["21", "22", "23", "24"]
    # khoảng cách không khớp số dòng chưa chắc: không đoán
    rows = [{"item_code": "21"}, {"item_code": "2", "uncertain": True}, {"item_code": "25"}]
    repair_code_order(rows)
    assert rows[1]["item_code"] == "2"


def test_detect_unit_variants():
    from src.extract_pdf import detect_unit
    assert detect_unit([{"text": "Đơn vị tính: VND"}]) == "VND"
    assert detect_unit([{"text": "Don v tinh: tnieu VND"}]) == "million_VND"  # OCR đọc sai "triệu"
    assert detect_unit([{"text": "Nghìn VND"}]) == "thousand_VND"
