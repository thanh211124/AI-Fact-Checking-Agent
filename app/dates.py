"""Check a year against the same event, not the publication date or a related event."""
import re

from .context_notes import fold


YEAR = re.compile(r"(?<!\d)[12]\d{3}(?!\d)")


def event_year(text):
    years = YEAR.findall(text)
    if len(years) != 1 or not re.search(
            r"\b(?:năm|nam|vào|in)\s+[12]\d{3}\b(?!\s*[%₫$])", text, re.I
    ) or re.search(
            r"\b(khong|chua|truoc|sau|tu nam|den nam|khoang|vao khoang|ke tu|"
            r"muc dich|dong co|y dinh|vi sao|neu|du kien|cho rang|tuyen bo rang)\b"
            r"|\d[./-]\d|(?:ngay|thang)\s+\d", fold(text)):
        return None
    return years[0]


def neutral_event(text):
    return re.sub(r"\s+", " ", re.sub(
        r"(?i)(?:\b(?:vào\s+)?(?:năm|nam)\s+)?(?<!\d)[12]\d{3}(?!\d)", " ", text
    )).strip(" ,.?!")


def departure_year(text):
    """Only the simple departure-year proposition, never other facts about the trip."""
    years = YEAR.findall(text)
    year = years[0] if len(years) == 1 else None
    if year and re.fullmatch(
        r"(?:(?:vao )?nam \d{4},? )?(?:bac ho|(?:chu tich )?ho chi minh|nguyen tat thanh|nguyen ai quoc) "
        r"(?:da )?(?:ra di|len duong|ra nuoc ngoai|di) tim duong cuu nuoc"
        r"(?: (?:la |vao )?(?:nam )?\d{4})?[.?!]*", fold(text)):
        return year
    return None


# Short excerpts checked against the museum pages. Kept separate from live search results.
DEPARTURE = (
    ("Bảo tàng Hồ Chí Minh · Bến cảng Sài Gòn",
     "https://baotanghochiminh.vn/bao-tang-ho-chi-minh-chi-nhanh-thanh-pho-ho-chi-minh.htm",
     "ngày 5/6/1911, Bác Hồ (lúc bấy giờ lấy tên là Văn Ba) đã xuống tàu Amiral Latouche Tréville"),
    ("Bảo tàng Lịch sử quốc gia · Hành trình theo chân Bác",
     "https://baotanglichsu.vn/vi/Articles/3097/14310/ky-niem-123-nam-ngay-sinh-chu-tich-ho-chi-minh-19-5-1890-19-5-2013-hanh-trinh-theo-chan-bac-1911-1941.html",
     "rời bến cảng Nhà Rồng (Sài Gòn) ra đi tìm đường cứu nước, ngày 5/6/1911."),
)
TOURS = ("Bảo tàng Hồ Chí Minh · Đại hội Tours",
         "https://baotanghochiminh.vn/nguyen-ai-quoc-tham-gia-dai-hoi-dai-bieu-toan-quoc-lan-thu-xviii-dang-xa-hoi-phap.htm",
         "Đại hội khai mạc lúc 10 giờ 35 phút ngày 25-12-1920")
