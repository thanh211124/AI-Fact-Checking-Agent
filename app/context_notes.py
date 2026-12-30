"""Editorial background with dated references. Never counted as retrieved evidence."""
import re
import unicodedata

from pydantic import BaseModel, HttpUrl


class Note(BaseModel):
    heading: str
    text: str
    publisher: str
    date: str
    url: HttpUrl


ISLANDS = [
    Note(heading="Việt Nam khẳng định điều gì?",
         text="Trong phát biểu được Báo Điện tử Chính phủ đăng ngày 21/6/2024, "
              "Bộ Ngoại giao Việt Nam khẳng định chủ quyền của Việt Nam đối với "
              "cả Hoàng Sa và Trường Sa và nêu rõ lập trường này phù hợp với luật pháp quốc tế.",
         publisher="Báo Điện tử Chính phủ", date="21/06/2024",
         url="https://baochinhphu.vn/chu-quyen-cua-viet-nam-voi-hoang-sa-truong-sa-phu-hop-luat-phap-quoc-te-102240621080702014.htm"),
    Note(heading="Việt Nam viện dẫn những tư liệu lịch sử nào?",
         text="Báo Điện tử Chính phủ giới thiệu các ghi chép về hoạt động của đội Hoàng Sa "
              "và đội Bắc Hải dưới thời chúa Nguyễn. Một ví dụ là mộc bản ghi việc vua Gia Long "
              "cử thủy quân và đội Hoàng Sa đi đo đạc đường biển tại Hoàng Sa năm 1816.",
         publisher="Báo Điện tử Chính phủ", date="10/06/2014",
         url="https://baochinhphu.vn/viet-nam-thuc-thi-chu-quyen-tren-bien-dong-tu-nhieu-the-ky-truoc-102165344.htm"),
    Note(heading="Trung Quốc tuyên bố điều gì?",
         text="Trong tuyên bố ngày 12/7/2016, Chính phủ Trung Quốc nêu yêu sách chủ quyền "
              "đối với cả hai quần đảo, dùng tên Tây Sa và Nam Sa. Văn bản này cho biết "
              "quan điểm của Trung Quốc trong tranh chấp.",
         publisher="Bộ Ngoại giao Trung Quốc", date="12/07/2016",
         url="https://www.fmprc.gov.cn/nanhai/eng/snhwtlcwj_1/201607/t20160712_8527297.htm"),
    Note(heading="Ai đang kiểm soát trên thực địa?",
         text="Theo nghiên cứu của AMTI, Trung Quốc kiểm soát Hoàng Sa từ năm 1974. "
              "Ở Trường Sa, Việt Nam, Trung Quốc và một số bên khác có yêu sách chồng lấn. "
              "Chỉ biết ai đang kiểm soát một nơi thì chưa đủ để kết luận về chủ quyền.",
         publisher="Asia Maritime Transparency Initiative (CSIS)", date="10/01/2024",
         url="https://amti.csis.org/assessing-vietnams-maritime-governance-capacity-priorities-and-challenges/"),
    Note(heading="Phán quyết năm 2016 giải quyết vấn đề gì?",
         text="Trong vụ Philippines kiện Trung Quốc, Hội đồng trọng tài bác cơ sở pháp lý "
              "của yêu sách về quyền lịch sử đối với tài nguyên trong đường chín đoạn "
              "ở phần vượt quá giới hạn của Công ước Liên Hợp Quốc về Luật Biển. "
              "Hội đồng không phán quyết nước nào có chủ quyền đối với các đảo.",
         publisher="Thông cáo vụ trọng tài Biển Đông, trang 1", date="12/07/2016",
         url="https://docs.pca-cpa.org/2016/07/PH-CN-20160712-Press-Release-No-11-English.pdf#page=1"),
]
INDEPENDENCE = Note(
    heading="Vai trò trong việc tuyên bố độc lập năm 1945",
    text="Ngày 2/9/1945, Chủ tịch Hồ Chí Minh đọc Tuyên ngôn Độc lập tại Quảng trường "
         "Ba Đình, tuyên bố thành lập nước Việt Nam Dân chủ Cộng hòa.",
    publisher="Báo Điện tử Chính phủ", date="02/09/2021",
    url="https://baochinhphu.vn/tuyen-ngon-doc-lap-va-nha-nuoc-phap-quyen-102299509.htm")
UNESCO = Note(
    heading="Sự ghi nhận của UNESCO",
    text="Năm 1987, Đại hội đồng UNESCO thông qua Nghị quyết 24C/18.65 về kỷ niệm "
         "100 năm ngày sinh của Chủ tịch Hồ Chí Minh, ghi nhận đóng góp của ông "
         "đối với sự nghiệp giải phóng dân tộc và văn hóa.",
    publisher="Báo Điện tử Chính phủ", date="06/09/2022",
    url="https://baochinhphu.vn/ky-niem-35-nam-unesco-ra-nghi-quyet-ton-vinh-chu-tich-ho-chi-minh-102220906194457566.htm")


VIETNAM_GOVERNMENT = [
    Note(heading="Chính phủ đương nhiệm",
         text="Ngày 7/4/2026, Quốc hội ban hành Nghị quyết 10/2026/QH16 bầu Thủ tướng "
              "Chính phủ nước Cộng hòa xã hội chủ nghĩa Việt Nam nhiệm kỳ 2026–2031. "
              "Đây là văn bản trực tiếp xác định chính phủ của nhiệm kỳ hiện tại.",
         publisher="Quốc hội Việt Nam", date="07/04/2026",
         url="https://vanban.chinhphu.vn/?classid=1&docid=217710&pageid=27160"),
    Note(heading="Điều gì đã xảy ra với chính quyền Việt Nam Cộng hòa?",
         text="Ngày 30/4/1975, Tổng thống Dương Văn Minh tuyên bố đầu hàng vô điều kiện. "
              "Chính quyền Việt Nam Cộng hòa tại Sài Gòn chấm dứt hoạt động.",
         publisher="Cổng Thông tin điện tử Chính phủ", date="30/04/2023",
         url="https://tphcm.chinhphu.vn/sai-gon-tphcm-tu-than-toc-tao-bao-den-but-pha-phat-trien-101230429074007574.htm"),
    Note(heading="Việc thống nhất về mặt nhà nước",
         text="Ngày 25/4/1976, cử tri cả nước bầu Quốc hội chung. Tại kỳ họp đầu tiên, "
              "Quốc hội khóa VI quyết định lấy tên nước là Cộng hòa xã hội chủ nghĩa Việt Nam.",
         publisher="Cổng Thông tin điện tử Chính phủ", date="28/08/2010",
         url="https://chinhphu.vn/giai-doan-1976-1985-dat-nuoc-thong-nhat-xay-dung-va-bao-ve-to-quoc-xhcn/i-chinh-phu-nhiem-ky-quoc-hoi-khoa-vi-1976-1981-2892"),
    Note(heading="Hồ sơ của Liên Hợp Quốc",
         text="Ngày 20/9/1977, Đại hội đồng Liên Hợp Quốc thông qua Nghị quyết 32/2 "
              "kết nạp nước Cộng hòa xã hội chủ nghĩa Việt Nam. Hồ sơ này xác nhận tư cách "
              "thành viên của quốc gia vào thời điểm đó.",
         publisher="Niên giám Liên Hợp Quốc", date="1977",
         url="https://cdn.un.org/unyearbook/yun/pdf/1977/1977_381.pdf#page=1"),
]


def fold(value):
    value = unicodedata.normalize("NFD", value.casefold().replace("đ", "d"))
    return " ".join("".join(c for c in value if not unicodedata.combining(c)).split())


def vietnam_government_claim(text):
    """Match the present-tense proposition only, never a quotation, preference or historical claim."""
    return bool(re.fullmatch(
        r"(?:(?:theo toi|toi nghi(?: rang)?|hien nay|bay gio),? )?"
        r"(?:viet nam cong hoa|vnch) (?:moi |chinh |van |thuc su )?(?:la|dang la) "
        r"(?:chinh quyen|chinh phu) (?:cua )?(?:nuoc )?viet nam"
        r"(?: (?:hien nay|hien tai|bay gio|duong nhiem))?[.!?]*", fold(text)))


def mentions_islands(text):
    return bool(re.search(r"\b(hoang sa|truong sa|paracels?|spratlys?)\b", fold(text)))


def island_answer(text):
    words = fold(text)
    names = [name for pattern, name in [(r"\b(hoang sa|paracels?)\b", "Hoàng Sa"),
                                        (r"\b(truong sa|spratlys?)\b", "Trường Sa")]
             if re.search(pattern, words)]
    subject = " và ".join(names)
    if (re.search(r"\b(trung quoc|china)\b", words)
            and not re.search(r"\b(viet nam|vietnam|khong|co phai|not)\b|\?", words)):
        return (f"Nhận định {subject} thuộc Trung Quốc trình bày yêu sách của một bên như thể "
                f"chủ quyền đã được phân xử. Việt Nam khẳng định chủ quyền đối với {subject} "
                "và vấn đề này vẫn đang có tranh chấp.")
    return (f"Việt Nam khẳng định chủ quyền đối với {subject}. Trung Quốc cũng đưa ra "
            "yêu sách chủ quyền và tranh chấp vẫn chưa được giải quyết.")


def island_topic(text):
    return mentions_islands(text) and bool(re.search(
        r"\b(chu quyen|quan dao|tranh chap|yeu sach|bien dong|kiem soat|lanh tho|"
        r"thuoc|la cua|cua nuoc|cua ai|cua viet nam|cua trung quoc|phan quyet|"
        r"sovereignty|territor\w*|ownership|claims?|belongs? to|owns?)\b", fold(text)))


def title_dispute(text):
    """An assertion of ownership is distinct from an event or attributed statement."""
    if not mentions_islands(text):
        return False
    words = fold(text)
    if re.search(r"\b(tuyen bo|khang dinh|cho rang|phat ngon|phan quyet|tuyen an|"
                 r"yeu sach|quan diem|tranh chap|claims?|declared|ruling)\b", words):
        return False
    return bool(re.search(
        r"\b(thuoc chu quyen|thuoc ve|thuoc lanh tho|co chu quyen|chu quyen thuoc|"
        r"la (?:mot phan |lanh tho |quan dao |hai quan dao )?(?:lanh tho )?cua|"
        r"(?:hoang sa|truong sa) (?:thuoc|cua|la lanh tho)|cua nuoc nao|cua ai|"
        r"belongs? to|sovereignty over|sovereign territory|owns?|are part of)\b", words))


def direct_island_question(text):
    # Keep direct ownership questions intact. Reported speech and multi-clause
    # inputs still require planning to avoid attributing a quote to the reader.
    islands = r"(?:(?:hai )?quan dao )?(?:hoang sa|truong sa)"
    return bool(re.fullmatch(
        islands + r"(?:(?:, | va | & | - | )" + islands + r")? "
        r"(?:co phai )?(?:la |thuoc |thuoc ve |thuoc chu quyen |la lanh tho )?"
        r"(?:cua )?(?:nuoc )?(?:trung quoc|viet nam|nuoc nao|quoc gia nao|ai|philippines)"
        r"(?: khong)?[.!?]*", fold(text).strip('“”" '))) and title_dispute(text)


def identity_label(text):
    """Only a bare political label, not specific acts, quotations or legal charges."""
    return bool(re.fullmatch(
        r"(?:chu tich |ong )?(?:bac ho|ho chi minh|nguyen ai quoc) "
        r"(?:co phai )?la (?:mot )?(?:ke |ten |nguoi )?phan dong"
        r"(?: cua (?:nuoc )?viet nam)?(?: khong)?[.?!]*", fold(text).strip('“”" ')))
