"""Evidence rules shared by all speakers and political viewpoints."""
import re
from typing import Literal

from pydantic import BaseModel, Field
from .context_notes import fold, island_topic, title_dispute, vietnam_government_claim
from .allegations import bare_treason_subject
from .notices import death_subject


Kind = Literal["fact", "attribution", "allegation", "opinion"]
Confidence = Literal["low", "medium", "high"]
Perspective = Literal["supports", "contradicts", "critique", "response", "context"]
SearchPurpose = Literal["event", "original", "counter", "critique", "response", "gap", "funeral", "background"]


class SearchScope(BaseModel):
    purpose: SearchPurpose
    query: str
    returned: int = 0
    added: int = 0
    failed: bool = False
    duplicates: int = 0
    unusable: int = 0


class Coverage(BaseModel):
    groups: dict[Perspective, int]
    perspectives: int
    search_failures: int
    evidence: Literal["sufficient", "insufficient", "conflicting", "unverifiable", "incomplete"]


class Claim(BaseModel):
    text: str = Field(min_length=1, max_length=400)
    kind: Kind
    sensitive: bool
    research_query: str = Field(default="", max_length=300)
    vietnam_public_affairs: bool = False
    song_title: str = Field(default="", max_length=200)
    background_query: str = Field(default="", max_length=300)
    counter_query: str = Field(default="", max_length=300)
    motive: bool = False
    opinion_reason: str = ""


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
Với phủ định tuyệt đối, tìm một ví dụ thực tế trái với phủ định, giữ đúng
đối tượng, địa điểm và khoảng thời gian. Không lặp lại phủ định trong truy vấn.
critique: tìm phản biện một tiêu chí hoặc căn cứ cụ thể nêu trong trích đoạn,
ví dụ cách xếp hạng, chỉ số, phương pháp khảo sát, quyền được đánh giá.
Có thể bỏ tên cá nhân và tiêu đề sự kiện để tìm phản biện căn cứ ở phạm vi rộng hơn.
response: tìm phản hồi trực tiếp của cá nhân, cơ quan hoặc bên liên quan bằng ngôn ngữ địa phương.
Không tự thêm sự kiện, tên riêng, cáo buộc hay giả định có phản hồi. Truy vấn không phải bằng chứng."""


def literary_credit(text):
    match = re.fullmatch(r"(?:tác phẩm|bài thơ|tiểu thuyết|truyện ngắn|vở kịch) "
                         r"([\w “”.'-]{1,80}?) (không phải |không |)(?:là )?của "
                         r"(?:(?:nhà thơ|nhà văn|tác giả) )?([\w '-]{2,60})[.!]?",
                         " ".join(text.split()), re.I)
    if match and not re.search(r"\b(và|nhưng|hay|hoặc|nói|cho rằng|bản quyền|sở hữu)\b", text, re.I):
        title, negative, author = match.groups()
        return title.strip(' “”.'), author.strip(), bool(negative)


def public_action(text):
    """Search a recorded action in both directions without changing the user's claim."""
    words = " ".join(text.split()).rstrip(".?!")
    if credit := literary_credit(words):
        title, author, _ = credit
        return f"{author} viết {title}", f"Ai viết {title}?"
    if re.search(r"[;.!?]|\b(?:tố|cáo buộc|bị|nói|cho rằng|tuyên bố rằng|và|nhưng|hay|hoặc|"
                 r"trái phép|giả mạo|gian lận|vi phạm|đạo văn|trộm|lậu|phản quốc|tham nhũng)\b", words, re.I):
        return None
    match = re.fullmatch(
        r"([\w -]{2,65}?) (?:không phải (?:là )?(?:người )?|(?:chính )?là người |"
        r"không (?:hề )?|chưa (?:từng )?)?(?:đã )?"
        r"((?:đọc|soạn thảo|phát minh|khám phá|sáng lập|thành lập|giành|"
        r"đoạt|chỉ huy|ký kết|công bố|viết) .{2,155})", words, re.I)
    if not match or re.search(r"\b(khong|chua|ai|vi sao|tai sao|co phai|phai chang)\b", fold(match[1])):
        return None
    person = re.sub(r"^Bác Hồ$", "Chủ tịch Hồ Chí Minh", match[1], flags=re.I)
    if re.search(r"\b(khong|chua|ngoai tru|thay vi|duy nhat|chi la)\b", fold(match[2])):
        return None
    action = re.sub(r"\btuyên ngôn độc lập\b", "Tuyên ngôn Độc lập", match[2], flags=re.I)
    return f"{person} {action}", f"Ai {action}?"


def denied_action(text):
    action = public_action(text)
    if action and re.search(r"\b(không|chưa)\b", text, re.I):
        return action[0]


def dated_action_excerpt(affirmative, content):
    """Locate an exact dated sentence for the actor, action and object in a reviewed page."""
    parts = re.fullmatch(r"(.+?) (đọc|ký kết|công bố|giành|đoạt) (?:bản )?(.+)", affirmative, re.I)
    if not parts:
        return None
    actor, verb, obj = map(re.escape, parts.groups())
    match = re.search(
        r"\b(?:ngày )?\d{1,2}[/-]\d{1,2}[/-]\d{4}\b[^.!?;\n]{0,110}?\b"
        + actor + r" (?:đã )?(?:trịnh trọng |long trọng |trực tiếp |ra )?" + verb
        + r' (?:bản )?["“]?' + obj + r'\b["”]?', content, re.I)
    if match and not re.search(r"\b(không|chưa|tin đồn|phủ nhận|bác bỏ|kỷ niệm|giả sử)\b", match[0], re.I):
        return match[0]


def shared_event_details(quotes):
    """Only add a calendar date or named venue repeated in separate accepted excerpts."""
    dates, places = {}, {}
    for quote in quotes:
        date = re.search(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4})\b", quote)
        place = re.search(r"\btại ((?:[Qq]uảng trường|[Ss]ân vận động|[Nn]hà hát|[Hh]ội trường)"
                          r"(?: [A-ZĐ][^\W\d_]*){1,5})", quote)
        if date:
            day, month, year = map(int, date.groups())
            key = f"{day}/{month}/{year}"
            dates[key] = dates.get(key, 0) + 1
        if place:
            key = place[1][0].upper() + place[1][1:]
            places[key] = places.get(key, 0) + 1
    when = f" vào ngày {next(iter(dates))}" if len(dates) == 1 and sum(dates.values()) >= 2 else ""
    where = f" tại {next(iter(places))}" if len(places) == 1 and sum(places.values()) >= 2 else ""
    return when + where


def search_plan(item: Claim, follow_up: FollowUp | None) -> list[SearchScope]:
    scopes = [SearchScope(purpose="event", query=item.text)]
    if item.sensitive:
        person = death_subject(item.text) if item.kind == "fact" else None
        if person:
            return [
                SearchScope(purpose="event", query=f'"{person}" qua đời thông tin mới nhất'),
                SearchScope(purpose="original", query=f'"{person}" gia đình xác nhận thông báo cáo phó'),
                SearchScope(purpose="counter", query=f'"{person}" đính chính tin đồn qua đời phủ nhận'),
                SearchScope(purpose="funeral", query=f'"{person}" ghi nhận tại lễ tang đến viếng tiễn đưa'),
            ]
        subject = bare_treason_subject(item.text) if item.kind == "allegation" else None
        if subject:
            return [
                SearchScope(purpose="event", query=f'"{subject}" "phản bội Tổ quốc" tài liệu xác minh'),
                SearchScope(purpose="original", query=f'site:toaan.gov.vn "{subject}" "phản bội Tổ quốc" bản án'),
                SearchScope(purpose="counter", query=f'"{subject}" "phản quốc" kiểm chứng đính chính'),
            ]
        if vietnam_government_claim(item.text):
            scopes.extend([
                SearchScope(purpose="original", query="site:chinhphu.vn Nghị quyết bầu Thủ tướng Chính phủ nước Việt Nam nhiệm kỳ hiện nay"),
                SearchScope(purpose="counter", query="Việt Nam Cộng hòa chấm dứt hoạt động 30 tháng 4 năm 1975 Dương Văn Minh"),
                SearchScope(purpose="critique", query="site:history.state.gov Vietnam South Vietnam surrender 1975 diplomatic relations Socialist Republic"),
                SearchScope(purpose="response", query="site:un.org present Permanent Mission Socialist Republic of Viet Nam United Nations"),
            ])
            return scopes
        if title_dispute(item.text):
            scopes.extend([
                SearchScope(purpose="original", query="site:mofa.gov.vn Hoàng Sa Trường Sa chủ quyền Việt Nam"),
                SearchScope(purpose="counter", query="Paracel Spratly islands competing claims Vietnam China control news"),
                SearchScope(purpose="critique", query="site:docs.pca-cpa.org 2016 South China Sea award sovereignty over land territory"),
                SearchScope(purpose="response", query="Hoàng Sa Trường Sa lập trường các bên Bộ Ngoại giao phản hồi"),
            ])
            return scopes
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
    expertise: Literal["specialist", "general", "unknown"] = "unknown"
    time_fit: Literal["matches", "unclear", "mismatch"] = "unclear"
    rationale: str = Field(default="", max_length=500)
    provenance: str = ""
    intent_evidence: bool = False
    notice_role: Literal["none", "family", "eyewitness"] = "none"
    event_year: str | int | None = None


class EvidenceReview(BaseModel):
    assessments: list[Assessment]
    unresolved_conflict: bool
    opinion: bool
    attribution_only: bool


PLAN_PROMPT = """Tách tối đa 3 luận điểm nguyên tử, giữ chủ thể, thời gian, mức độ chắc chắn.
Đặt vietnam_public_affairs=true với chính trị, chức vụ công, biên giới, chủ quyền,
văn bản nhà nước và chính sách của Việt Nam. Không gán chỉ vì có địa danh Việt Nam.
Nếu kiểm tra nghệ sĩ thể hiện bản phát hành hoặc người sáng tác, ghi song_title chỉ gồm tên bài hát.
Hiểu “bài X của ca sĩ Y” theo nghĩa nghệ sĩ đứng tên bản phát hành. Giữ nguyên
tên ca sĩ người dùng nêu. Tìm nghệ sĩ theo tựa bài, không mặc định ca sĩ đó là đúng.
Phân biệt người sáng tác, quyền sở hữu, biểu diễn, cover và bản phối. Với các
vai trò khác hoặc nội dung không phải âm nhạc, để song_title rỗng.
Với mỗi fact, luôn tạo ba truy vấn ngắn khác nhau. research_query tìm bằng chứng
trực tiếp. counter_query tìm trường hợp ngược lại hoặc tài liệu đính chính.
background_query tìm kiến thức chuyên ngành giải thích sự việc, ưu tiên tài liệu
cơ quan chuyên môn, cùng địa danh và thời kỳ. Ví dụ với tuyết, tìm số liệu khí hậu,
nhiệt độ mùa đông và địa hình của địa phương, với số liệu kinh tế tìm định nghĩa
chỉ số và phương pháp thống kê. Không thêm tên miền, số liệu hay mốc chưa biết.
Thời tiết thông thường không phải chủ đề nhạy cảm. Giữ "chưa bao giờ", "mọi",
"duy nhất" nguyên văn, không đổi thành "chưa tìm thấy".
Khi người dùng nói X vì Y, kiểm tra X trước, tránh mặc nhiên coi X là thật.
Sự tồn tại của quốc gia, địa danh, sự kiện và nội dung bản đồ là fact, kể cả khi
câu nêu nguyên nhân chính trị. Giữ tên bản đồ, ngày, phạm vi và người phát biểu.
Với lời phủ định, tìm phản ví dụ bằng research_query trung tính về chủ thể và
thuộc tính cần kiểm tra. Không chỉ tìm bài lặp lại lời đồn.
Ưu tiên kiểm tra mốc thời gian người dùng nêu. Giữ nguyên năm, số liệu, địa điểm
và phủ định trong luận điểm. Với một sự kiện có năm, không tách tên sự kiện
thành động cơ riêng làm mất năm. Tìm sự kiện bằng research_query bỏ năm giả định.
Nếu câu vừa nói đến hành động vừa nêu động cơ, tách hai khía cạnh để kiểm chứng riêng.
Đặt motive=true cho luận điểm về mục đích, ý định hoặc động cơ. Giữ cụm từ chỉ
hành trình cụ thể, ví dụ "ra nước ngoài" thay vì chỉ "ra đi" khi đầu vào nói về chuyến đi.
Không biến ngày tháng hoặc địa điểm không có trong đầu vào thành luận điểm mới.
Tạo research_query để tìm nguồn gốc phù hợp riêng cho từng luận điểm. Với hành trình
tìm nhật ký, hồ sơ lưu trữ, với mục đích tìm thư từ, hồi ký, lời kể và nghiên cứu.
Ví dụ “X ra đi tìm đường cứu nước” gồm hai luận điểm: X ra đi, và mục đích
chuyến đi của X là tìm đường cứu nước. Giữ ngữ cảnh nhận diện chuyến đi ở cả hai.
Nếu đầu vào chỉ nêu một sự kiện, chỉ trả về một luận điểm. Không lặp lại cùng sự kiện
dưới dạng thông báo. Phân loại fact (sự kiện), attribution (ai đã nói/đăng gì), allegation (cáo buộc hoặc
quy trách nhiệm chưa được kiểm chứng), opinion (ý kiến, khẩu hiệu, đánh giá chủ quan).
Phân loại theo nội dung có thể xác minh, không theo giọng điệu. Bỏ các từ nhấn mạnh
như “mới là”, “chính là”, “tôi nghĩ” rồi thử hỏi phần còn lại có thể đối chiếu với
hồ sơ, tài liệu, thời gian hoặc số liệu hay không. Nếu có, lấy phần đó làm fact.
Ai đang nắm quyền, giữ chức, quản lý hay đại diện cho một quốc gia là sự kiện.
Giữ nguyên phủ định và mốc thời gian như “hiện nay”. Phân biệt với “xứng đáng”,
“nên” hoặc “tốt nhất”. Nếu câu trộn hai loại, tách sự kiện khỏi lời đánh giá.
Với tin một người qua đời, tách sự kiện cần xác minh (fact, sensitive=true)
khỏi lời dẫn “nhiều người nói”. Không xếp tin qua đời vào nhóm cáo buộc sai phạm.
Giữ phủ định và tách ngày, tuổi, nguyên nhân thành ý riêng nếu người dùng có nêu.
Không biến lời kể thành sự thật. Tách việc phát ngôn khỏi nội dung cáo buộc. Ưu tiên
kiểm chứng cáo buộc chính, không chỉ kiểm tra việc đăng bài. Giữ cách diễn đạt trung lập.
Chỉ đặt allegation khi quy kết sai phạm, tội danh hoặc hành vi gây hại.
Ai đọc, viết, ký, phát minh, thực hiện một sự kiện lịch sử, văn hóa, khoa học
hoặc thể thao là fact, kể cả câu phủ định. Giữ nguyên “không phải là người”.
Tra cứu hành động ở dạng khẳng định và hỏi ai thực hiện, không mặc định đáp án.
Không thêm “bị cáo buộc”, “bị tố”, “bị điều tra” hoặc người phát ngôn khi đầu vào
không nói có sự kiện đó. Nếu có hành vi, thời điểm hoặc tài liệu cụ thể, phải giữ lại.
Đặt sensitive=true cho chính trị, xung đột, nhân quyền, cáo buộc sai phạm, an ninh,
chủ quyền, biên giới, lãnh thổ. Giữ nguyên chủ thể khi kiểm tra yêu sách chủ quyền.
Tách quyền kiểm soát thực địa, tuyên bố của từng bên và chủ quyền pháp lý.
Không đổi câu khẳng định chủ quyền trực tiếp thành câu về việc một nước tuyên bố chủ quyền.
Nhãn chính trị gán cho cá nhân khi thiếu tiêu chí khách quan là opinion. Nếu có
hành vi cụ thể, kiểm chứng hành vi riêng. Không tự thêm hành vi.
Với opinion, viết opinion_reason bằng tiếng Việt, giải thích từ ngữ nào thể hiện
đánh giá chủ quan và cần tiêu chí nào để kiểm tra. Chỉ phân tích câu chữ, không
đưa thêm sự kiện, dẫn nguồn hoặc nhận xét về con người. Loại khác để trống.
Với một cuộc bình chọn, tách việc có tên trong danh sách khỏi đánh giá về người được nêu.
Không suy diễn độ đúng từ lập trường của người nói. Không bịa thêm tên hoặc phản ứng."""


REVIEW_PROMPT = """Rà soát độc lập bằng chứng của đúng luận điểm, không suy đoán theo
phe phái. Áp dụng cùng tiêu chí khi đảo vai các bên. Chỉ dựa vào các trích đoạn.
Đặc điểm chung, điều kiện thuận lợi hoặc bất lợi chỉ là context. Không dùng
khí hậu trung bình để xác nhận hay bác bỏ một hiện tượng lịch sử. Phân biệt
tuyết rơi với mưa đá, sương muối, băng giá, tuyết nhân tạo và dự báo.
Phản ví dụ cụ thể đúng đối tượng, thời điểm và phạm vi có thể bác bỏ nhận định
phủ định tuyệt đối. Không cần nguồn nhắc lại nguyên văn nhận định. Không coi
việc một nguồn không đề cập sự kiện là bằng chứng sự kiện không xảy ra.
Với “X không phải là người làm Y”, tư liệu xác nhận X làm Y là contradicts.
Trích nguyên câu gồm tên, hành động, đối tượng và thời gian, địa điểm nếu có.
Phân biệt người đọc, người viết và người ký. Chỉ nêu người khác chưa loại trừ X.
Với luận điểm về năm, điền event_year là chuỗi 4 chữ số chỉ khi quote ghi rõ
năm diễn ra ĐÚNG sự kiện duy nhất đang xét. Nếu năm khác năm trong câu hỏi,
đặt stance=contradicts và time_fit=matches. Không lấy năm xuất bản, kỷ niệm,
sự kiện khác hoặc một lần tổ chức khác của sự kiện định kỳ. Nếu còn chi tiết
khác trong luận điểm chưa được xác nhận hoặc chưa rõ năm thì để null.
Không coi từ nhấn mạnh “mới là” hoặc “chính là” là lý do để đặt opinion=true.
Với chức vụ hoặc chính quyền hiện tại, đối chiếu văn bản bổ nhiệm, nhiệm kỳ,
hoạt động thực tế và ngày chấm dứt. Phân biệt văn bản có hiệu lực với lời tự nhận.
Với cáo buộc về cá nhân, chỉ xét nội dung về cùng người VÀ cùng hành vi.
Chỉ trùng tên, phê bình chính sách hoặc nói về cuộc bình chọn khác thì đặt
stance=context, basis=unclear, quote để trống. Việc lặp lại cáo buộc không
chứng minh hành vi đã xảy ra. Không suy ra trách nhiệm hình sự từ bình luận.
Luôn ghi expertise (specialist nếu thấy chuyên môn phù hợp hoặc cơ quan lưu giữ tư liệu,
general nếu nguồn tổng hợp, unknown khi chưa rõ), time_fit (matches nếu đúng giai đoạn
của sự kiện, mismatch khi sai giai đoạn, unclear nếu chưa rõ) và rationale (một câu
ngắn bằng tiếng Việt nêu cụ thể tư liệu nào chứng minh điều gì và giới hạn). Không
suy đoán uy tín từ đuôi tên miền. Hồ sơ hành trình không tự chứng minh động cơ.
Nếu bài báo trích dẫn một tài liệu thì origin là tài liệu đó. Chỉ ghi primary khi
có chính tư liệu gốc, không chỉ vì bài được đăng trên trang cơ quan chính thức.
intent_evidence=true chỉ khi có lời trực tiếp, thư từ, hồi ký hoặc nghiên cứu chỉ rõ
tư liệu về ý định của chủ thể. Tiêu đề, diễn giải của tác giả và hành trình không đủ.
Với primary, provenance phải là trích dẫn nguyên văn khác quote, cho thấy ai trực tiếp
tạo ra tài liệu, chữ ký, số hiệu hoặc nơi lưu bản gốc. Nếu chỉ là bài giáo dục, tin
kỷ niệm hay thuật lại lịch sử thì không chọn primary. Nếu bài nghiên cứu đối chiếu
tài liệu có xuất xứ cụ thể thì chọn independent. Với independent, provenance trích
nguyên văn dấu hiệu điều tra hoặc tư liệu được sử dụng. Nếu không thấy thì để trống.
Trích quote ngắn 8-20 từ liên tiếp, không diễn đạt lại, không thêm dấu câu.
Ghi opinion nếu là ý kiến, attribution_only nếu chỉ xác minh việc đã phát ngôn.
Chỉ đánh dấu unresolved_conflict khi bằng chứng trực tiếp về cùng sự kiện mâu thuẫn.
Khi xét chủ quyền, phân biệt tình trạng quản lý và chủ quyền pháp lý, đối chiếu
phạm vi xét xử của cơ quan tài phán. Tuyên bố chủ quyền chỉ chứng minh lập trường.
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


def current_role(text: str) -> bool:
    """Factual incumbency, not a preference, prediction or attributed statement."""
    words = fold(text)
    if re.search(r"\b(nen|dang le|xung dang|tot nhat|chinh dang|chinh thong|"
                 r"hop phap|neu|uoc gi|se la|can la|muon|cho rang|noi rang|tuyen bo)\b", words):
        return False
    return bool(re.fullmatch(
        r"(?:theo toi,? |toi nghi(?: rang)? )?(?:hien nay,? )?[\w -]{1,100} "
        r"(?:la|dang giu chuc|dang lam) (?:chinh quyen|chinh phu|thu tuong|tong thong|"
        r"chu tich|bo truong|tong bi thu|giam doc|thi truong|hieu truong)"
        r"(?: [\w -]{1,90})? (?:hien nay|hien tai|duong nhiem|bay gio)[.!?]*", words))


OFFICIAL_DOMAINS = ("gov.vn", "chinhphu.vn", "quochoi.vn", "mofa.gov.vn",
                    "baochinhphu.vn", "vanban.chinhphu.vn", "vpcp.chinhphu.vn")


def vietnam_politics(text):
    words = fold(text)
    return (island_topic(text) or vietnam_government_claim(text) or
            ("tuyen ngon doc lap" in words and bool(re.search(r"\b(bac ho|ho chi minh|viet nam|ba dinh)\b", words))) or
            bool(re.search(r"\b(dang cong san viet nam|quoc hoi viet nam|chu tich nuoc viet nam|"
                           r"tong bi thu to lam|thu tuong pham minh chinh|bo ngoai giao viet nam)\b", words))
            or (bool(re.search(r"\b(viet nam|vietnam|vn|vnch)\b", words)) and
                bool(re.search(r"\b(chinh tri|chinh phu|quoc hoi|chu quyen|lanh tho|bien gioi|"
                               r"chinh sach|thu tuong|chu tich nuoc|tong bi thu|bau cu|hien phap|"
                               r"bo truong|ngoai giao|chinh quyen|bien dong|quan dao)\b", words))))


def sensitive_text(text: str) -> bool:
    if vietnam_politics(text):
        return True
    if island_topic(text) or re.search(
        r"\b(chu quyen|lanh tho|bien gioi|bien dong|phan dong|sovereignty|territorial|"
        r"chinh quyen|chinh phu|thu tuong|tong thong|vnch|viet nam cong hoa|"
        r"south china sea|unclos|bien dao|duong luoi bo)\b", fold(text)
    ):
        return True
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
