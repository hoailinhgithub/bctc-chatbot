"""Giao diện hỏi–đáp: người dùng gõ câu hỏi, nhận câu trả lời kèm nguồn.

Chạy: streamlit run app.py
"""
import pandas as pd
import streamlit as st

from src.chatbot import Answer, answer_question
from src.config import MAX_QUESTIONS_PER_SESSION

st.set_page_config(page_title="Hỏi đáp BCTC", page_icon="📊")
st.title("Hỏi đáp báo cáo tài chính")
st.caption(
    "Dữ liệu: BCTC hợp nhất năm 2025 đã kiểm toán. "
    "Mọi con số lấy từ cơ sở dữ liệu, không do AI tự tạo. Không phải tư vấn đầu tư."
)

EXAMPLES = [
    "ROE của FPT năm 2025 là bao nhiêu?",
    "So sánh biên lợi nhuận gộp của HPG và HSG",
    "Công ty nào có doanh thu thuần cao nhất năm 2025?",
]


def show_answer(ans: Answer) -> None:
    """Hiển thị một câu trả lời: văn bản, rồi phần chi tiết thu gọn."""
    st.markdown(ans.text)
    if ans.rows:
        with st.expander("Số liệu gốc"):
            st.dataframe(pd.DataFrame(ans.rows), hide_index=True)
    if ans.sources:
        with st.expander("Nguồn"):
            for file_name, page in ans.sources:
                st.write(f"- {file_name}, trang {page}")
    if ans.sql:
        with st.expander("Câu SQL đã chạy"):
            st.code(ans.sql, language="sql")
    if ans.latency_s:
        st.caption(f"Thời gian trả lời: {ans.latency_s:.1f} giây")


# Lịch sử hội thoại lưu trong phiên trình duyệt
if "history" not in st.session_state:
    st.session_state.history = []  # list[tuple[str, Answer]]

for question, ans in st.session_state.history:
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        show_answer(ans)

# Nút câu hỏi mẫu chỉ hiện khi chưa hỏi gì
clicked = None
if not st.session_state.history:
    cols = st.columns(len(EXAMPLES))
    for col, example in zip(cols, EXAMPLES):
        if col.button(example, use_container_width=True):
            clicked = example

question = st.chat_input("Nhập câu hỏi, ví dụ: ROE của FPT năm 2025?") or clicked
# Giới hạn số câu mỗi phiên: bảo vệ hạn mức gói miễn phí khi đưa lên mạng
if question and len(st.session_state.history) >= MAX_QUESTIONS_PER_SESSION:
    st.warning(f"Mỗi phiên được hỏi tối đa {MAX_QUESTIONS_PER_SESSION} câu. Tải lại trang để bắt đầu phiên mới.")
    question = None
if question:
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        with st.spinner("Đang tra cứu..."):
            try:
                ans = answer_question(question)
            except Exception as exc:  # không để giao diện sập; hiện lỗi cho người dùng
                ans = Answer(status="error", text=f"Có lỗi khi xử lý: {exc}")
        show_answer(ans)
    st.session_state.history.append((question, ans))
