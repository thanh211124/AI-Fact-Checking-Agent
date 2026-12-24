"""Evidence rules shared by all speakers and political viewpoints."""
import re
from typing import Literal

from pydantic import BaseModel, Field


Kind = Literal["fact", "attribution", "allegation", "opinion"]
Confidence = Literal["low", "medium", "high"]
Perspective = Literal["supports", "contradicts", "critique", "response", "context"]
SearchPurpose = Literal["event", "original", "counter", "critique", "response"]


class SearchScope(BaseModel):
    purpose: SearchPurpose
    query: str
    returned: int = 0
    added: int = 0
    failed: bool = False


class Coverage(BaseModel):
    groups: dict[Perspective, int]
    perspectives: int
    search_failures: int
    evidence: Literal["sufficient", "insufficient", "conflicting", "unverifiable", "incomplete"]


class Claim(BaseModel):
    text: str = Field(min_length=1, max_length=400)
    kind: Kind
    sensitive: bool


class FollowUp(BaseModel):
    original: str = Field(max_length=300)
    counter: str = Field(max_length=300)
    critique: str = Field(max_length=300)
    response: str = Field(max_length=300)


SEARCH_PROMPT = """Dựa vào luận điểm và kết quả tìm kiếm sơ bộ, soạn bốn truy vấn web.
Mỗi truy vấn dùng 5-12 từ khóa khác nhau, bắt buộc có tên riêng của tổ chức,
nhân vật hoặc chỉ số được nêu. Không dùng câu chung chung, không lặp nguyên tiêu đề.
original: tên tổ chức và tài liệu gốc bằng ngôn ngữ của tổ chức (ví dụ tiếng Anh).
counter: đính chính, bác bỏ hoặc kiểm chứng sự kiện cụ thể.
critique: tìm phản biện một tiêu chí hoặc căn cứ cụ thể nêu trong trích đoạn,
ví dụ cách xếp hạng, chỉ số, phương pháp khảo sát, quyền được đánh giá.
Có thể bỏ tên cá nhân và tiêu đề sự kiện để tìm phản biện căn cứ ở phạm vi rộng hơn.
response: tìm phản hồi trực tiếp của cá nhân, cơ quan hoặc bên liên quan bằng ngôn ngữ địa phương.
Không tự thêm sự kiện, tên riêng, cáo buộc hay giả định có phản hồi. Truy vấn không phải bằng chứng."""


def search_plan(item: Claim, follow_up: FollowUp | None) -> list[SearchScope]:
    scopes = [SearchScope(purpose="event", query=item.text)]
    if item.sensitive:
        for purpose, suffix in [
            ("original", "nguồn gốc tài liệu công bố"),
            ("counter", "đính chính bằng chứng phủ nhận sự kiện"),
            ("critique", "phản biện tiêu chí phương pháp đánh giá"),
            ("response", "phản hồi chính thức của bên liên quan"),
        ]:
            query = getattr(follow_up, purpose, "").strip()
            if not query or any(normalized(query) == normalized(s.query) for s in scopes):
                query = item.text[:300] + " " + suffix
            scopes.append(SearchScope(purpose=purpose, query=query))
    return scopes


class Assessment(BaseModel):
    id: int
    stance: Perspective
    basis: Literal["primary", "independent", "party", "reprint", "unclear"]
    origin: str
    quote: str


class EvidenceReview(BaseModel):
    assessments: list[Assessment]
    unresolved_conflict: bool
    opinion: bool
    attribution_only: bool


PLAN_PROMPT = """Tách tối đa 3 luận điểm nguyên tử, giữ chủ thể, thời gian, mức độ chắc chắn.
Nếu đầu vào chỉ nêu một sự kiện, chỉ trả về một luận điểm. Không lặp lại cùng sự kiện
dưới dạng thông báo. Phân loại fact (sự kiện), attribution (ai đã nói/đăng gì), allegation (cáo buộc hoặc
quy trách nhiệm chưa được kiểm chứng), opinion (ý kiến, khẩu hiệu, đánh giá chủ quan).
Không biến lời kể thành sự thật. Tách việc phát ngôn khỏi nội dung cáo buộc. Ưu tiên
kiểm chứng cáo buộc chính, không chỉ kiểm tra việc đăng bài. Giữ cách diễn đạt trung lập.
Đặt sensitive=true cho chính trị, xung đột, nhân quyền, cáo buộc sai phạm, an ninh.
Với một cuộc bình chọn, tách việc có tên trong danh sách khỏi đánh giá về người được nêu.
Không suy diễn độ đúng từ lập trường của người nói. Không bịa thêm tên hoặc phản ứng."""


REVIEW_PROMPT = """Rà soát độc lập bằng chứng của đúng luận điểm, không suy đoán theo
phe phái. Áp dụng cùng tiêu chí khi đảo vai các bên. Chỉ dựa vào các trích đoạn.
Ghi opinion nếu là ý kiến, attribution_only nếu chỉ xác minh việc đã phát ngôn.
Chỉ đánh dấu unresolved_conflict khi bằng chứng trực tiếp về cùng sự kiện mâu thuẫn.
Phân loại TẤT CẢ ID đúng một lần theo nội dung thực tế, kể cả nguồn không liên quan
(stance=context, basis=unclear, origin và quote để trống). Dùng đúng ID đã cấp.
Chọn stance như sau:
supports = trực tiếp xác nhận sự kiện, contradicts = bằng chứng trực tiếp phủ nhận sự kiện,
critique = phản biện phương pháp, tiêu chí hoặc cách diễn giải liên quan, kể cả phản biện
một căn cứ cụ thể của sự kiện nếu trích đoạn khác cho thấy căn cứ đó được dùng,
response = phản hồi có thể quy cho chính bên liên quan, ưu tiên nhãn này cho phát ngôn của họ,
context = bổ sung hoặc không đủ liên quan. Phản đối tiêu chí bình chọn không phủ nhận
việc có tên trong danh sách. Không ép phải có hai phía. Lời phủ nhận đơn thuần thuộc
response, không phải contradicts. Nếu chính luận điểm là về việc phát ngôn thì ưu tiên
đối chiếu việc phát ngôn. Phân loại basis:
primary = tài liệu gốc trực tiếp chứng minh do chính bên tạo tài liệu công bố,
independent = điều tra riêng có căn cứ. Bài tường thuật lại việc một tổ chức
công bố danh sách không phải danh sách gốc. Nếu chỉ đăng lại tin, chọn reprint,
party = lời của bên liên quan, reprint = đăng lại/dẫn chung một thông cáo,
unclear = không rõ, thiếu ngữ cảnh, thời điểm hoặc độ tin cậy. Không coi một tuyên bố
hay phủ nhận là bằng chứng trực tiếp cho sự kiện được nói tới. Chỉ với attribution,
văn bản gốc có thể chứng minh chính việc phát ngôn. origin là tên nguồn thông tin
ban đầu (cùng tên cho mọi bản sao), không rõ để trống. quote là một đoạn NGUYÊN VĂN
liên tục ngắn, giữ nguyên ngôn ngữ và dấu câu, không dùng dấu ba chấm thay phần bỏ qua.
Nếu chưa rõ vai trò của trích đoạn, chọn context."""


def sensitive_text(text: str) -> bool:
    return bool(re.search(
        r"\b(chính trị|chính quyền|chính phủ|quốc hội|bầu cử|nhân quyền|bắt cóc|đàn áp|"
        r"cáo buộc|phản động|bạo chúa|khủng bố|tham nhũng|chiến tranh|political|government|"
        r"election|abducted|kidnapped|human rights|terrorism|allegations?)\b", text, re.I))


def normalized(text):
    return " ".join(text.casefold().split())


def publisher(host):
    labels = host.lower().rstrip(".").split(".")
    second_level = {"com", "co", "gov", "org", "net", "edu"}
    depth = 3 if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in second_level else 2
    return ".".join(labels[-depth:])


def similar(left, right):
    def shingles(text):
        words = normalized(text).split()
        return {tuple(words[i:i+5]) for i in range(len(words)-4)}
    a, b = shingles(left), shingles(right)
    if not a or not b:
        return normalized(left) == normalized(right)
    return len(a & b) / min(len(a), len(b)) >= 0.65


def qualifying_sources(sources, review, input_host):
    """Conservative estimate, not proof of editorial independence."""
    ids = [a.id for a in review.assessments]
    accepted = []
    for a in review.assessments:
        if not 1 <= a.id <= len(sources) or ids.count(a.id) != 1:
            continue
        source = sources[a.id-1]
        source.basis = a.basis
        quote = normalized(a.quote)
        if len(quote) < 12 or quote not in normalized(source.content):
            continue
        source.quote = a.quote
        if a.stance in {"critique", "response"}:
            source.perspective = a.stance
            continue
        if a.basis == "party" and a.stance == "contradicts":
            source.perspective = "response"
            continue
        if a.stance in {"supports", "contradicts"} and a.basis in {"primary", "independent"}:
            source.perspective = a.stance
        host = publisher(source.url.host)
        origin = normalized(a.origin)
        if (source.perspective not in {"supports", "contradicts"}
                or origin in {"", "unknown", "unclear", "không rõ"}
                or (input_host and host == publisher(input_host))):
            continue
        if any(host == publisher(sources[b.id-1].url.host)
               or origin == normalized(b.origin)
               or similar(source.content, sources[b.id-1].content)
               or similar(quote, b.quote) for b in accepted):
            continue
        accepted.append(a)
        source.counted = True
    return accepted
