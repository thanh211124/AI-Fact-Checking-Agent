"""Scope short Vietnamese death reports to one person and one event."""
import re


def death_subject(text: str) -> str | None:
    # Leave attribution, denials, dates, family relationships and causes to the planner.
    text = " ".join(text.split())
    match = re.fullmatch(
        r"(?:(?:nhiều người nói|nghe nói|nghe đồn|tin đồn|có tin đồn|có tin|"
        r"có phải|người ta nói|mọi người nói)(?: rằng| là)?[,:]? )?"
        r"(?P<name>[^\W\d_]+(?: [^\W\d_]+){1,4}?) (?:đã |vừa )?"
        r"(?:qua đời|từ trần|mất|chết)(?: rồi)?(?: có (?:đúng )?không| không)?[.!?]*",
        text, re.I)
    if not match:
        return None
    name = match["name"]
    if re.search(r"\b(không|chưa|bị|đồn|nói|tin|nhầm|của|bố|mẹ|cha|con|anh|chị|"
                 r"vợ|chồng|khi|sau|trước|nếu|ai|đã|vừa|bác bỏ|phủ nhận)\b", name, re.I):
        return None
    return name


NOTICE_PROMPT = """
Đây là kiểm chứng tin một người qua đời. Xác minh đúng danh tính và thời điểm,
không nhầm người trùng tên, nhân vật hư cấu hay người thân. Tin yêu cầu ngừng
lan truyền khi chưa xác nhận không tự nó là bằng chứng người đó còn sống.
Phân biệt ngày mất với ngày thông báo và ngày tang lễ. Nếu chỉ khác cách tính
tuổi thì không coi đó là mâu thuẫn về việc qua đời.
Gán notice_role=family khi bài xác định rõ đúng người và trực tiếp dẫn thông báo
của gia đình hoặc cáo phó. Các báo dẫn cùng thông báo có chung xuất xứ. Gán
notice_role=eyewitness chỉ khi phóng viên tường thuật lễ tang đã diễn ra, có
ghi nhận riêng tại hiện trường, không phải lịch dự kiến hay đăng lại. Hai dạng
này đặt stance=supports khi thật sự xác nhận sự kiện. Chọn quote nguyên văn chứa
tên và thông báo hoặc ghi nhận tại lễ tang. Các mục khác để notice_role=none.
Nếu không khớp người, thời kỳ, hoặc là tin đồn chưa kiểm chứng, dùng context.
"""


def verified_role(name, source, assessment):
    """Require explicit, verifiable language in the actual page, not just a headline."""
    if (not source.from_page or not source.quote or assessment.stance != "supports"
            or assessment.time_fit != "matches"):
        return None
    quote = " ".join(source.quote.casefold().split())
    if not re.search(rf"\b{re.escape(name.casefold())}\b", quote):
        return None
    if re.search(r"\b(tin đồn|đính chính|phủ nhận|thất thiệt|tin giả|chưa|không|"
                 r"bác bỏ|nhân vật|dự kiến|sẽ|giả mạo)\b", quote):
        return None
    if assessment.notice_role == "family":
        if (re.search(r"\b(gia đình|thân nhân|chị gái|anh trai|người thân)\b", quote)
                and re.search(r"\b(cáo phó|tin từ|thông báo|xác nhận|báo tin)\b", quote)
                and re.search(r"\b(qua đời|từ trần|đã mất|cáo phó)\b", quote)):
            return "family"
    if assessment.notice_role == "eyewitness" and assessment.basis == "independent":
        if (re.search(r"\b(nhà tang lễ|tang lễ|lễ tang|lễ viếng|linh cữu)\b", quote)
                and re.search(r"\b(có mặt|tiễn đưa|tiễn biệt|đến viếng|đã diễn ra)\b", quote)):
            return "eyewitness"
    return None
