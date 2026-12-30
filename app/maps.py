"""Dated records for country status and the scope of maritime claims."""
import re

from .context_notes import Note, fold


def map_topic(text):
    # Do not generalize to a specific edition, a historical map or an island dispute.
    value = fold(text).strip(" .?!")
    if re.fullmatch(
        r"(?:(?:hien nay|bay gio),? )?"
        r"(?:(?:khong (?:con )?co (?:dat nuoc |nuoc )?viet nam|"
        r"viet nam (?:khong (?:con )?co(?: mat)?|khong con|bien mat)) "
        r"tren ban do(?: the gioi)?(?: (?:vi|do) (?:da )?bi trung quoc (?:dong chiem|xam chiem))?"
        r"|viet nam (?:hien nay )?(?:da |dang )?bi trung quoc dong chiem(?: toan bo)?)",
        value,
    ):
        return "country"
    if re.fullmatch(r"ban do(?: the gioi)? co (?:ve |hien thi )?duong (?:luoi bo|chin doan|9 doan)", value):
        return "line"
    return None


COUNTRY = (
    ("Cổng thông tin Chính phủ · Điều 1 Hiến pháp",
     "https://vanban.chinhphu.vn/hien-phap-nam-2013/chuong-i-che-do-chinh-tri-10052990",
     "Nước Cộng hòa xã hội chủ nghĩa Việt Nam là một nước độc lập, có chủ quyền, thống nhất và toàn vẹn lãnh thổ"),
    ("Liên Hợp Quốc tại Việt Nam · Tư cách thành viên",
     "https://vietnam.un.org/vi/about/about-the-un",
     "Việt Nam gia nhập Liên Hợp Quốc ngày 20/09/1977."),
)

REGION = Note(
    heading="Bản đồ Đông Nam Á",
    text="Xem bản đồ số 11, trang 116 của tệp PDF. Tên Việt Nam được ghi là “VIET NAM”.",
    publisher="Liên Hợp Quốc", date="03/2005",
    url="https://www.un.org/ohrlls/sites/www.un.org.ohrlls/files/lldcs_publications/05-33151_geography_sm.pdf#page=116",
)

ARBITRATION = Note(
    heading="Phạm vi phán quyết năm 2016",
    text="Xem phần Historic Rights and the ‘Nine-Dash Line’ trong thông cáo về vụ Philippines kiện Trung Quốc.",
    publisher="Tòa Trọng tài Thường trực (PCA)", date="12/07/2016",
    url="https://docs.pca-cpa.org/2016/07/PH-CN-20160712-Press-Release-No-11-English.pdf",
)
