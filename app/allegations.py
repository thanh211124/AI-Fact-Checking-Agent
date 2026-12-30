"""Distinguish a bare political accusation from a report about a specific act."""
import re

from .context_notes import Note, fold


TREASON_LAW = Note(
    heading="Khi nào có thể xem xét trách nhiệm hình sự?",
    text="Điều 108 Bộ luật Hình sự quy định tội phản bội Tổ quốc. Một yếu tố cần "
         "chứng minh là hành vi câu kết với nước ngoài nhằm gây nguy hại cho các "
         "lợi ích được điều luật bảo vệ, trong đó có độc lập và chủ quyền quốc gia. "
         "Việc bất đồng với một chính sách tự nó chưa chứng minh hành vi này.",
    publisher="Công báo Chính phủ · Điều 108", date="24/02/2025",
    url="https://congbao.chinhphu.vn/tai-ve-van-ban-so-11-vbhn-vpqh-44425-55402?format=pdf#page=1")

PRESUMPTION = Note(
    heading="Cáo buộc và kết luận của tòa án",
    text="Khoản 1 Điều 31 Hiến pháp quy định nguyên tắc suy đoán vô tội. Việc kết tội "
         "đòi hỏi chứng minh theo trình tự luật định và bản án kết tội đã có hiệu lực. "
         "Đây là nguyên tắc chung, không hàm ý đã có vụ án liên quan đến người được nêu.",
    publisher="Cổng Thông tin điện tử Chính phủ · Điều 31 Hiến pháp", date="2013",
    url="https://xaydungchinhsach.chinhphu.vn/toan-van-hien-phap-nuoc-cong-hoa-xa-hoi-chu-nghia-viet-nam-119231225213002261.htm")

TO_LAM_CONTEXT = [
    Note(heading="Văn bản chính thức ghi nhận điều gì?",
         text="Ngày 7/4/2026, Quốc hội thông qua Nghị quyết 08/2026/QH16 bầu ông Tô Lâm "
              "giữ chức Chủ tịch nước nhiệm kỳ 2026–2031. Nghị quyết xác nhận chức vụ "
              "của ông. Chức vụ không quyết định một cáo buộc cá nhân đúng hay sai.",
         publisher="Quốc hội Việt Nam · Nghị quyết 08/2026/QH16", date="07/04/2026",
         url="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/4/nq08-qh.pdf#page=1"),
    Note(heading="Những ý kiến phê bình đề cập đến vấn đề gì?",
         text="Human Rights Watch đã nêu lo ngại về các hạn chế đối với quyền tự do "
              "biểu đạt ở Việt Nam trong thời gian ông Tô Lâm lãnh đạo Bộ Công an và "
              "sau đó. Đó là đánh giá của tổ chức này về nhân quyền. Tài liệu này "
              "không chứng minh hành vi phản bội Tổ quốc.",
         publisher="Human Rights Watch · Thư gửi Thủ tướng Đan Mạch", date="20/10/2026",
         url="https://www.hrw.org/news/2026/10/20/hrw-letter-ahead-of-upcoming-visit-of-vietnamese-president-to-lam-to-denmark"),
]


def bare_treason_subject(text: str) -> str | None:
    """Only an isolated name and label. Keep denials, quotes, acts and legal news in the planner."""
    text = " ".join(text.split())
    match = re.fullmatch(
        r"(?:(?:có phải|co phai)\s+)?(?:(?:ông|ong|bà|ba|tổng bí thư|chủ tịch nước)\s+)?"
        r"(?P<name>[^\W\d_]+(?: [^\W\d_]+){1,4}?) "
        r"(?:(?:có phải |co phai )?(?:là |la )?(?:kẻ |ke |người |nguoi )?)"
        r"(?:phản (?:quốc|cuốc|bội tổ quốc)|phan (?:quoc|cuoc|boi to quoc))"
        r"(?: (?:không|khong))?[?!.]*", text, re.I)
    if not match:
        return None
    name = match["name"]
    if fold(name) == "to lam":
        return "Tô Lâm"
    if not all(part[0].isupper() for part in name.split()):
        return None
    if re.search(r"\b(bi|to cao|noi|bao|cho rang|ket an|khong|chua|vu|tin|tai sao|goi|tuyen|phai|ai|da)\b", fold(name)):
        return None
    return name


def relevant_passage(name: str, passage: str) -> bool:
    words = fold(passage)
    return (bool(re.search(rf"\b{re.escape(fold(name))}\b", words))
            and bool(re.search(r"\b(phan quoc|phan boi to quoc|dieu 108)\b", words)))


def explain_label(name: str, text: str):
    person = "ông Tô Lâm" if name == "Tô Lâm" else name
    lead = (f"Câu bạn gửi không đưa ra căn cứ để kết luận {person} có hành vi "
            "phản bội Tổ quốc.")
    correction = "Mình hiểu “phản cuốc” là “phản quốc”. " if "phan cuoc" in fold(text) else ""
    explanation = (correction + "“Phản quốc” là một cáo buộc nghiêm trọng. Để kiểm tra, "
                   "cần xác định hành động nào được nhắc đến, xảy ra khi nào và có tài liệu nào ghi nhận.")
    notes = [TREASON_LAW, PRESUMPTION]
    if name == "Tô Lâm":
        notes = [*TO_LAM_CONTEXT, *notes]
        explanation = (correction + "Có những ý kiến phê bình chính sách trong thời gian ông Tô Lâm "
                       "giữ các chức vụ lãnh đạo. Để đi từ một lời phê bình đến kết luận về hành vi "
                       "“phản quốc”, cần có bằng chứng về hành động cụ thể. Câu bạn gửi chưa nêu hành động đó.")
    return lead, explanation, notes
