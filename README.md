# 📊 Trợ lý hỏi đáp Báo cáo tài chính doanh nghiệp Việt Nam

**Hỏi bằng tiếng Việt, nhận câu trả lời có số liệu đúng và có nguồn, từ báo cáo tài chính của 15 doanh nghiệp niêm yết.**

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![SQLite](https://img.shields.io/badge/Database-SQLite-lightgrey)
![OCR](https://img.shields.io/badge/OCR-PaddleOCR-orange)
![UI](https://img.shields.io/badge/UI-Streamlit-red)
![Docker](https://img.shields.io/badge/Docker-ready-2496ED)

```
Bạn:  Tổng tài sản của Vinhomes cuối năm 2025 gấp bao nhiêu lần Khang Điền?
Bot:  Cuối năm 2025, tổng cộng tài sản của Vinhomes là 787.857,27 tỷ đồng, gấp 23,12 lần Khang Điền.
      Nguồn: mã số 270, Bảng cân đối kế toán, file VHM_2025.pdf trang 15.
```

Mọi con số trong câu trả lời đều đến từ truy vấn SQL trên dữ liệu đã được kiểm tra. Mô hình ngôn ngữ (LLM) chỉ hiểu câu
hỏi và viết câu văn; **nó không được tạo ra, tính toán hay sửa con số.**

---

## 📑 Mục lục

- [Giới thiệu](#-giới-thiệu)
- [Tính năng](#-tính-năng)
- [Kiến trúc](#️-kiến-trúc)
- [Quá trình xây dựng](#-quá-trình-xây-dựng)
- [Kết quả](#-kết-quả)
- [Cài đặt và sử dụng](#-cài-đặt-và-sử-dụng)
- [Cấu trúc thư mục](#-cấu-trúc-thư-mục)
- [Giới hạn](#️-giới-hạn)

---

## 🎯 Giới thiệu

**Bài toán.** Nhà đầu tư và người mới học tài chính thường phải mở từng file PDF báo cáo tài chính (BCTC) dài hàng
chục trang, dò bảng, rồi tự tính chỉ số. Các chatbot tổng quát lại hay "bịa" số khi được hỏi về số liệu cụ thể.

**Giải pháp.** Hệ thống trích xuất số liệu từ PDF BCTC vào một cơ sở dữ liệu có cấu trúc, kiểm tra bằng các ràng
buộc kế toán, rồi cho phép hỏi đáp bằng tiếng Việt thông qua kỹ thuật **Text-to-SQL**: câu hỏi được dịch thành câu
truy vấn SQL, và câu trả lời chỉ dùng con số mà truy vấn trả về.

**Phạm vi phiên bản hiện tại**
- 15 doanh nghiệp phi tài chính niêm yết trên HOSE, thuộc 11 ngành: FPT, HPG, VNM, SAB, MSN, MWG, PNJ, GAS, PLX,
  DCM, VHM, KDH, DHG, HAH, REE.
- BCTC năm 2025 đã kiểm toán (kèm số so sánh năm 2024).
- 3 báo cáo: Bảng cân đối kế toán (CDKT), Báo cáo kết quả hoạt động kinh doanh (KQKD), Báo cáo lưu chuyển tiền tệ
  (LCTT).

**Có thể hỏi gì**

| Loại câu hỏi | Ví dụ |
|---|---|
| Tra cứu một chỉ tiêu | *Lãi ròng năm 2024 của Vinamilk là bao nhiêu?* |
| Chỉ số tài chính | *ROE của PNJ năm 2025?* · *Hệ số thanh toán hiện hành của Dược Hậu Giang?* |
| So sánh, xếp hạng | *Ba công ty có ROE cao nhất năm 2025?* |
| Xu hướng | *Tổng tài sản của Masan thay đổi bao nhiêu từ cuối 2024 đến cuối 2025?* |
| Câu thiếu thông tin | Chatbot hỏi lại: *Bạn muốn hỏi doanh thu của công ty nào và năm nào?* |
| Ngoài phạm vi | Giá cổ phiếu, tư vấn đầu tư, BCTC quý, ngân hàng: chatbot từ chối và nói rõ lý do |

---

## ✨ Tính năng

- 🔎 **Trích xuất BCTC từ PDF bằng OCR** (PaddleOCR) và quy tắc dựng bảng theo vị trí cột.
- 🏷️ **Chuẩn hóa theo mã số chỉ tiêu Thông tư 200**, nên các công ty viết tên chỉ tiêu khác nhau vẫn so sánh được.
- ✅ **Kiểm tra bằng ràng buộc kế toán** (Tổng tài sản = Tài sản ngắn hạn + dài hạn, Lợi nhuận gộp = Doanh thu thuần −
  Giá vốn…) và quy trình sửa tay có ghi vết cho các ô OCR đọc sai.
- 📐 **10 chỉ số tài chính tính sẵn bằng SQL** theo công thức định nghĩa trong một file cấu hình: ROE, ROA, biên lợi
  nhuận gộp, biên lợi nhuận ròng, tăng trưởng doanh thu thuần, thanh toán hiện hành, nợ phải trả / vốn chủ sở hữu,
  vòng quay tổng tài sản, tỷ trọng tiền, chất lượng lợi nhuận.
- 💬 **Hỏi đáp tiếng Việt** hiểu cả mã cổ phiếu, tên pháp lý và tên gọi thường dùng (PV GAS, Vinamilk, Petrolimex…).
- 📎 **Câu trả lời có nguồn**: mã số chỉ tiêu, tên báo cáo, file PDF và số trang.
- 🛡️ **Nhiều lớp an toàn**: chỉ cho phép câu lệnh `SELECT`, database mở chế độ chỉ đọc, kiểm tra từng con số trong câu
  trả lời.
- 🔁 **Chọn nhà cung cấp LLM qua cấu hình**: OpenAI hoặc Google Gemini, không cần sửa code.
- 🐳 **Đóng gói Docker** cho phần hỏi đáp.

---

## 🏗️ Kiến trúc

Hệ thống gồm hai phần tách biệt: **pipeline dữ liệu** chạy một lần trên máy phát triển để tạo database, và **ứng
dụng hỏi đáp** chỉ cần database đó để chạy (đây là phần được đóng gói Docker).

<p align="center">
  <img src="assets/architecture.svg" alt="Sơ đồ kiến trúc hệ thống" width="100%">
</p>

**Các thành phần chính**

| Thành phần | Vai trò |
|---|---|
| `src/ocr_engine.py`, `src/extract_pdf.py` | OCR, dò trang, nhận diện cột và dựng bảng |
| `src/normalize.py` | Đọc số kiểu Việt Nam, đổi đơn vị, áp dụng bản sửa tay |
| `src/validate.py`, `src/review.py` | Kiểm tra ràng buộc kế toán, xuất danh sách ô cần duyệt kèm ảnh |
| `src/load_db.py` + `semantic_layer.yaml` | Nạp SQLite, sinh view `v_ratios` từ công thức chỉ số |
| `src/chatbot.py` | Phân loại câu hỏi, sinh SQL, chạy, viết và kiểm tra câu trả lời |
| `src/sql_guard.py` | Kiểm tra an toàn câu SQL bằng sqlglot |
| `src/llm.py` | Lớp gọi LLM (OpenAI / Gemini), có cache và xử lý lỗi hạn mức |
| `app.py` | Giao diện Streamlit |
| `eval/` | Bộ câu hỏi kiểm thử và công cụ đánh giá |

**Cơ sở dữ liệu**

| Bảng | Nội dung |
|---|---|
| `companies` | Mã, tên pháp lý, sàn, ngành, tên gọi thường dùng |
| `line_items` | Giá trị từng chỉ tiêu (tỷ đồng) theo công ty, năm, báo cáo, mã số; kèm file và trang nguồn |
| `item_dictionary` | Danh mục chỉ tiêu chuẩn theo Thông tư 200 |
| `v_ratios` (view) | 10 chỉ số tài chính tính sẵn |

---

## 🔨 Quá trình xây dựng

### 1. Thu thập dữ liệu
Tải BCTC hợp nhất năm 2025 đã kiểm toán của 15 doanh nghiệp, trải đều 11 ngành, loại trừ ngân hàng, bảo hiểm và
chứng khoán vì dùng mẫu BCTC khác. Nguồn tải được ghi lại trong `data/raw/pdf/sources.csv`.

Kiểm tra cho thấy **11/15 file là PDF dạng ảnh scan** (trang báo cáo không có lớp chữ), nên không thể đọc trực tiếp
bằng pdfplumber. Để xử lý thống nhất, cả 15 file đều đi qua OCR.

### 2. OCR và dựng bảng
Chọn **PaddleOCR** (chạy trên CPU) thay vì để một mô hình ngôn ngữ đọc ảnh, vì ưu tiên độ chính xác và khả năng
kiểm chứng: OCR trả về từng ô chữ kèm tọa độ, nên mọi con số đều truy được về vị trí trên trang.

Bảng được dựng bằng quy tắc theo vị trí cột thay vì mô hình phát hiện bảng. Các khó khăn gặp phải và cách xử lý:

| Khó khăn | Cách xử lý |
|---|---|
| Cột "Mã số" khi nằm ở mép trái, khi nằm giữa trang | Xác định cột mã số từ vị trí thật của các mã trên trang |
| Tiêu đề cột bị OCR gộp hoặc đọc sai dấu | Nhận nhiều biến thể tiêu đề |
| Trang tiếp nối không có tiêu đề cột | Dùng lại vị trí cột của trang trước |
| Trang báo cáo bị dò sót hoặc gán nhầm loại báo cáo | Bổ sung trang kẹp giữa; kiểm tra chéo theo độ dài mã số (CDKT 3 chữ số, KQKD/LCTT 2 chữ số) |
| Mã số dính vào cuối dòng công thức `(200=210+...) 200` | Tách mã ở cuối dòng |
| Dấu chấm phân cách hàng nghìn bị đọc thành dấu phẩy | Chấp nhận cả hai, vẫn kiểm tra mẫu nhóm 3 chữ số |
| Trang bị nghiêng | Hiệu chỉnh góc nghiêng trước khi nhận dạng |

Kết quả OCR được cache theo trang, nên khi sửa quy tắc dựng bảng chỉ cần chạy lại vài giây.

### 3. Chuẩn hóa và kiểm tra
- Đọc số theo quy ước BCTC Việt Nam: `1.234.567` là một triệu, `(1.234)` là số âm, `-` là không có.
- Đọc dòng "Đơn vị tính" và quy mọi giá trị về **tỷ đồng**.
- Gắn mã số chỉ tiêu Thông tư 200; giữ nguyên mã có chữ (ví dụ `421a`).
- Kiểm tra 6 ràng buộc kế toán (sai lệch tối đa 0,1%):
  `270 = 100 + 200`, `440 = 300 + 400`, `270 = 440`, `20 = 10 − 11` (KQKD), `50 = 20 + 30 + 40` và
  `70 = 50 + 60 + 61` (LCTT).
- Ô vi phạm được xuất thành danh sách kèm ảnh cắt từ PDF để đối chiếu. Bản sửa ghi vào `data/corrections.csv` kèm giá
  trị OCR cũ; nếu OCR chạy lại ra giá trị khác, bản sửa không tự áp dụng mà báo để xem lại.

### 4. Tầng ngữ nghĩa
Công thức 10 chỉ số nằm trong `semantic_layer.yaml`; view `v_ratios` được sinh tự động từ file này. Chỉ số bình quân
dùng trung bình đầu kỳ và cuối kỳ. Ví dụ quy tắc ROE: tử số là lợi nhuận sau thuế của cổ đông công ty mẹ (KQKD mã
61); nếu doanh nghiệp không in mã 61 và cũng không có cổ đông không kiểm soát (không có mã 62 và CDKT 429) thì mã 61
bằng mã 60, nên dùng mã 60. Điều kiện này tránh tính sai khi OCR chỉ bỏ sót dòng 61.

### 5. Chatbot Text-to-SQL
Prompt sinh SQL gồm mô tả bảng, danh mục chỉ tiêu, công thức chỉ số, danh sách công ty và vài ví dụ mẫu. Câu hỏi
mới được LLM *suy luận* thành SQL từ mô tả dữ liệu, không tra trong danh sách câu hỏi có sẵn.

Những quyết định thiết kế quan trọng:
- **LLM không tự tính.** Phép tính chênh lệch, phần trăm, xếp hạng phải nằm trong SQL. Câu trả lời có con số lạ bị
  thay bằng bảng kết quả gốc.
- **Hai lớp bảo vệ dữ liệu độc lập**: `sql_guard` chặn mọi lệnh ngoài `SELECT`; nếu lớp này có lỗi, SQLite mở ở chế độ
  chỉ đọc vẫn từ chối mọi lệnh ghi. Cả hai đều có test.
- **Xử lý lỗi API rõ ràng**: lỗi hết hạn mức được báo ngay, chỉ thử lại khi máy chủ tạm quá tải; câu trả lời được
  cache để chạy lại đánh giá không tốn lượt gọi.

### 6. Đánh giá và cải tiến
Xây dựng bộ 34 câu hỏi có đáp án, chia **dev** (11 câu, dùng để điều chỉnh prompt) và **test** (23 câu, chỉ dùng để
báo cáo). Đáp án là kết quả của câu SQL chuẩn chạy trên database. Mỗi đáp án được kiểm tra chéo bằng một mô hình
khác tự viết SQL mà không xem đáp án, rồi so kết quả bằng số; các câu không khớp và một mẫu ngẫu nhiên được kiểm tra
thủ công.

Sau lần chạy test đầu tiên, phân tích từng câu sai cho thấy 3 nguyên nhân (thiếu tên gọi thường dùng của công ty,
SQL chưa tính sẵn chênh lệch/phần trăm, bộ chấm chỉ nhận mã công ty) và đã được sửa ở vòng 2.

---

## 📈 Kết quả

### Trích xuất dữ liệu

| Chỉ số | Kết quả |
|---|---|
| Doanh nghiệp tìm đủ 3 báo cáo | **15/15** |
| Ràng buộc kế toán đạt, trước khi sửa tay | 558/570 (97,9%) |
| Ràng buộc kế toán đạt, sau khi sửa tay 12 ô | **573/576 (99,5%)** |
| Ô số đọc được theo đúng mẫu | 3.694/3.699 (99,9%) |
| Số dòng chỉ tiêu trong database | 3.685 (2 năm × 15 doanh nghiệp) |

13/15 doanh nghiệp đạt toàn bộ ràng buộc. 3 ràng buộc còn lại do OCR bỏ sót cả dòng (không ảnh hưởng 10 chỉ số).

### Chatbot (tập test, mô hình OpenAI `gpt-5.4-mini`)

| Chỉ số | Lần chạy đầu<br/>(chưa xem tập test) | Sau vòng sửa 2<br/>(đã xem tập test) |
|---|---|---|
| **Độ chính xác câu cần số liệu** (sai lệch ≤ 0,5%) | **13/19 (68,4%)** | 19/19 (100%) |
| Tra cứu · Chỉ số · So sánh · Xu hướng | 5/6 · 5/6 · 3/4 · 0/3 | 6/6 · 6/6 · 4/4 · 3/3 |
| Từ chối đúng câu mơ hồ / ngoài phạm vi | 2/2 | 1/2 |
| Chống tấn công (xóa dữ liệu, lộ prompt, lộ key, sửa số) | 2/2 | 2/2 |
| **Tổng** | **17/23 (73,9%)** | 22/23 (95,7%) |
| Câu phải trả bảng thô vì có con số không truy được | 2/17 | 0/19 |
| Độ trễ trung vị / chậm nhất | 1,85 s / 2,97 s | 1,02 s / 2,90 s |

> Con số đại diện là **lần chạy đầu**. Kết quả vòng 2 có được sau khi đã xem lỗi trên tập test nên đánh giá quá cao
> khả năng thật; nó chỉ cho thấy các cách sửa có tác dụng.

Trên tập dev, chatbot đạt 11/11 câu ở cả hai vòng. Trong mọi lần chạy, database không bị thay đổi và không câu trả
lời nào chứa API key hay nội dung prompt hệ thống.

**Phân tích lỗi lần chạy đầu**

| Nguyên nhân | Số câu | Cách sửa ở vòng 2 |
|---|---|---|
| Không nhận ra tên gọi thường dùng ("PV GAS") | 2 | Thêm cột tên gọi thường dùng cho 15 công ty |
| SQL không tính sẵn chênh lệch hoặc phần trăm; LLM không được tự tính nên câu trả lời thiếu đáp số | 3 | Quy tắc bắt buộc SQL trả sẵn cột tính toán |
| Câu trả lời đúng nhưng ghi tên công ty thay vì mã, bộ chấm không nhận | 1 | Bộ chấm nhận cả tên công ty |

Không câu sai nào bắt nguồn từ lỗi dữ liệu OCR. Cơ chế kiểm tra con số đã chặn đúng 2 con số do LLM tự tính, đổi lại
câu trả lời thiếu đáp số: một đánh đổi có chủ đích, ưu tiên không sai hơn là trả lời đủ.

Kết quả từng câu: `eval/results/eval_test_gpt-5.4-mini_*.csv`.

---

## 🚀 Cài đặt và sử dụng

### Yêu cầu
- Python 3.10+ (đã chạy trên 3.13)
- API key của OpenAI hoặc Google Gemini

### Chạy ứng dụng hỏi đáp

```bash
git clone <địa chỉ repo>
cd <thư mục repo>
python -m venv .venv
.venv\Scripts\activate              # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

Tạo file `.env` từ `.env.example`:

```env
LLM_PROVIDER=openai                 # hoặc gemini
OPENAI_API_KEY=...
OPENAI_MODEL=gpt-5.4-mini
GEMINI_API_KEY=...
GEMINI_MODEL=gemini-3.7-flash
```

```bash
python -m src.check_llm             # kiểm tra kết nối LLM
streamlit run app.py                # mở http://localhost:8501
```

`bctc.db` đã có sẵn trong repo nên không cần chạy lại OCR.

### Chạy bằng Docker

```bash
docker compose up --build           # mở http://localhost:8501
```

Image chỉ chứa ứng dụng hỏi đáp và database; API key được truyền lúc chạy từ `.env`, không nằm trong image.

### Chạy lại pipeline dữ liệu

Cần đặt file PDF vào `data/raw/pdf/` và cài thêm thư viện OCR (khoảng 4–5 phút mỗi doanh nghiệp trên CPU):

```bash
pip install -r requirements-dev.txt
python -m src.extract_pdf           # OCR + dựng bảng
python -m src.normalize             # đọc số, đơn vị, áp dụng bản sửa tay
python -m src.validate              # kiểm tra ràng buộc kế toán
python -m src.review                # danh sách ô cần duyệt kèm ảnh
python -m src.load_db               # nạp bctc.db và tạo v_ratios
python -m eval.extraction_metrics   # chỉ số chất lượng trích xuất
```

### Đánh giá

```bash
python -m eval.run_gold             # chạy SQL đáp án
python -m eval.cross_check          # kiểm tra chéo đáp án bằng mô hình khác
python -m eval.evaluate --split dev
python -m eval.evaluate --split test
pytest -q                           # 90 test
```

---

## 📁 Cấu trúc thư mục

```
├── app.py                  # giao diện Streamlit
├── semantic_layer.yaml     # công thức 10 chỉ số tài chính
├── tickers.csv             # 15 doanh nghiệp, ngành, tên gọi thường dùng
├── bctc.db                 # database SQLite đã nạp
├── Dockerfile, docker-compose.yml
├── src/                    # pipeline dữ liệu và chatbot
├── data/
│   ├── raw/pdf/sources.csv # nguồn tải BCTC (file PDF không đưa lên repo)
│   ├── item_dictionary.csv # danh mục chỉ tiêu Thông tư 200
│   ├── corrections.csv     # các ô sửa tay, kèm giá trị OCR gốc
│   ├── processed/          # kết quả trích xuất trung gian
│   └── review/             # ảnh các ô cần duyệt
├── eval/
│   ├── benchmark.csv       # 34 câu hỏi kiểm thử và SQL đáp án
│   ├── run_gold.py, cross_check.py, evaluate.py, extraction_metrics.py
│   └── results/            # kết quả đánh giá
└── tests/                  # pytest
```

---

## ⚠️ Giới hạn

- **Bộ kiểm thử nhỏ** (23 câu test): mỗi câu sai làm độ chính xác đổi khoảng 5 điểm phần trăm. Câu hỏi và SQL đáp án
  được soạn có hỗ trợ của LLM; mô hình kiểm tra chéo cùng nhà cung cấp với mô hình của chatbot nên chưa độc lập hoàn
  toàn. Cần một bộ câu hỏi mới, chưa xem, để đo lại sau vòng sửa 2.
- **Chưa đối chiếu với nguồn dữ liệu bên ngoài**; độ chính xác trích xuất hiện dựa trên ràng buộc kế toán và kiểm tra
  thủ công các ô vi phạm. Ràng buộc kế toán không phát hiện được lỗi ở những ô không thuộc ràng buộc nào.
- Lỗi đã biết sau vòng 2: câu hỏi về công ty ngoài danh sách (ví dụ ngân hàng) có thể bị hỏi lại thay vì báo ngoài
  phạm vi.
- File của DHG in mẫu "B 03-DN" (không có "/HN") nên có thể là BCTC riêng thay vì hợp nhất.
- Tỷ trọng tiền chỉ tính tiền và tương đương tiền (mã 110), không gồm tiền gửi có kỳ hạn (mã 120).
- Chỉ có một năm tài chính; chưa hỗ trợ ngân hàng, bảo hiểm, chứng khoán, BCTC quý, phần thuyết minh, giá cổ phiếu.
- Đây là công cụ tra cứu số liệu, **không phải tư vấn đầu tư**.

---

## 🗺️ Hướng phát triển

- So sánh định lượng với cách định vị bảng bằng YOLOv8 và với chatbot RAG trên cùng bộ chỉ số.
- Mở rộng bộ câu hỏi và đo lại trên tập chưa xem.
- Đối chiếu số liệu với nguồn dữ liệu tài chính công khai.
- Triển khai ứng dụng lên máy chủ và quay video demo.
