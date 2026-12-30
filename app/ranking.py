"""Bounded candidate retrieval and evidence selection. Scores are not probabilities."""
import math
import re
from urllib.parse import parse_qsl, urlencode, urlsplit

from pydantic import BaseModel, Field, HttpUrl, ValidationError

from .evidence import OFFICIAL_DOMAINS, Perspective, SearchPurpose, normalized, publisher, similar


class Candidate(BaseModel):
    title: str
    url: HttpUrl
    purpose: SearchPurpose
    relevance: float | None = None
    priority: float = 0
    reason: str = ""


class Source(Candidate):
    content: str
    from_page: bool = False
    basis: str | None = None
    quote: str | None = None
    counted: bool = False
    perspective: Perspective = "context"
    score: int | None = None
    points: dict[str, int] = Field(default_factory=dict)
    rationale: str = ""
    origin: str = ""
    provenance: str = ""


def url_key(url):
    parts = urlsplit(str(url))
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in {"fbclid", "gclid"}]
    return parts._replace(query=urlencode(query), fragment="").geturl()


def terms(text):
    return set(re.findall(r"\w{2,}", normalized(text))) - {"của", "là", "và", "the", "có", "đã"}


def best_passage(raw, snippet, keywords):
    """Rank overlapping passages, never concatenate non-contiguous quotes."""
    def overlap(text):
        return len(keywords & terms(text))

    passage = snippet[:2000]
    if not isinstance(raw, str) or not raw.strip():
        return passage, False
    raw = raw[:100_000]
    windows = (raw[i:i+2000] for i in range(0, len(raw), 1500))
    best = max(windows, key=overlap)
    if not passage or (overlap(best) > 0 and overlap(best) >= overlap(passage)):
        return best.strip(), True
    return passage, False


def collect(pool, scope, results, claim, *, blocked=(), accept_passage=None):
    scope.returned = len(results)
    keywords = terms(claim)
    for row in results:
        if not isinstance(row, dict):
            scope.unusable += 1
            continue
        try:
            url = HttpUrl(row.get("url"))
        except ValidationError:
            scope.unusable += 1
            continue
        host = (url.host or "").rstrip(".").lower()
        if (url.username or url.password or not isinstance(row.get("title"), str)
                or any(host == domain or host.endswith("." + domain) for domain in blocked)):
            scope.unusable += 1
            continue
        snippet = row.get("content")
        content, from_page = best_passage(row.get("raw_content"),
                                          snippet.strip() if isinstance(snippet, str) else "", keywords)
        if not content or (accept_passage and not accept_passage(content)):
            scope.unusable += 1
            continue
        score = row.get("score")
        if type(score) not in (int, float) or not 0 <= score <= 1 or not math.isfinite(score):
            score = None
        overlap = len(keywords & terms(row["title"] + " " + content)) / max(1, len(keywords))
        priority = round(100 * (0.6 * score + 0.4 * overlap if score is not None else overlap), 1)
        source = Source(url=url, title=row["title"], content=content, purpose=scope.purpose,
                        from_page=from_page, relevance=score, priority=priority)
        key = url_key(url)
        if key in pool:
            scope.duplicates += 1
            if pool[key].priority >= priority:
                continue
        else:
            scope.added += 1
        pool[key] = source


def shortlist(pool, limit, *, prefer_government=False):
    """Reserve one spot per query type, then prefer distinct publishers."""
    ordered = sorted(pool.values(), key=lambda s: -s.priority)
    if prefer_government:
        # Reserve the first places in the per-query pass, keeping the actual relevance scores.
        def official(source):
            host = source.url.host.lower().rstrip(".")
            return any(host == domain or host.endswith("." + domain) for domain in OFFICIAL_DOMAINS)
        ordered.sort(key=lambda s: not official(s))
    selected, rejected = [], []
    purposes, hosts = set(), set()
    for stage in ("purpose", "publisher", "remaining"):
        for source in ordered:
            if len(selected) >= limit or source in selected:
                continue
            host = publisher(source.url.host)
            if stage == "purpose" and source.purpose in purposes:
                continue
            if stage == "publisher" and host in hosts:
                continue
            if any(normalized(source.content) == normalized(s.content) for s in selected):
                continue
            selected.append(source)
            hosts.add(host)
            purposes.add(source.purpose)
    for source in ordered:
        if source in selected:
            continue
        duplicate = next((i for i, s in enumerate(selected, 1)
                          if normalized(s.content) == normalized(source.content)), None)
        reason = (f"Trùng nội dung với nguồn #{duplicate}." if duplicate else
                  f"Ngoài giới hạn {limit} nguồn sau khi ưu tiên các hướng tìm và nhà xuất bản khác nhau.")
        rejected.append(Candidate(**{**source.model_dump(), "reason": reason}))
    return selected, rejected


def rank_evidence(sources, review, input_host, motive=False):
    """Sort before deduplication so that the best supported version wins."""
    ids = [a.id for a in review.assessments]
    eligible = []
    for a in review.assessments:
        if not 1 <= a.id <= len(sources) or ids.count(a.id) != 1:
            continue
        s = sources[a.id - 1]
        s.basis, s.origin, s.rationale = a.basis, a.origin, a.rationale
        quote = normalized(a.quote)
        known = normalized(a.origin) not in {"", "unknown", "unclear", "không rõ"}
        if len(quote) >= 12 and quote in normalized(s.content):
            s.quote = a.quote
        provenance = normalized(a.provenance)
        if len(provenance) >= 12 and provenance != quote and provenance in normalized(s.content):
            s.provenance = a.provenance
        if a.basis == "primary" and not s.provenance:
            s.basis = "unclear"
        direct = a.stance in {"supports", "contradicts"} and a.basis in {"primary", "independent"}
        s.points = {
            "authority": {"specialist": 25, "general": 12, "unknown": 0}[a.expertise] if s.provenance else 0,
            "evidence": (25 if s.basis == "primary" else 20 if s.provenance else 10) if direct and s.quote else 0,
            "relevance": round(s.priority / 5),
            "independence": 0,
            "time": {"matches": 10, "unclear": 0, "mismatch": 0}[a.time_fit],
            "transparency": 5 if known and s.provenance else 0,
        }
        s.score = sum(s.points.values())
        if not s.quote:
            s.reason = "Không có câu trích đủ dài khớp với nội dung đã đọc."
        elif a.time_fit == "mismatch":
            s.reason = "Không đúng thời kỳ của sự kiện."
        elif a.basis == "primary" and not s.provenance and direct:
            s.reason = "Không tìm thấy trích dẫn riêng về xuất xứ để coi đây là tài liệu gốc."
        elif a.stance in {"critique", "response"} or (a.basis == "party" and a.stance == "contradicts"):
            s.perspective = "critique" if a.stance == "critique" else "response"
            s.reason = "Cung cấp góc nhìn, không trực tiếp xác nhận hay bác bỏ sự kiện."
        elif not direct:
            s.reason = {"reprint": "Đăng lại thông tin từ nguồn khác.",
                        "party": "Phát biểu đơn phương của bên liên quan."}.get(
                            a.basis, "Thiếu căn cứ trực tiếp cho luận điểm này.")
        elif motive and not (a.intent_evidence and s.provenance):
            s.reason = "Chưa truy được tư liệu trực tiếp về ý định của chủ thể."
        else:
            s.perspective = a.stance
            if not known:
                s.reason = "Không rõ xuất xứ của thông tin."
            elif input_host and publisher(s.url.host) == publisher(input_host):
                s.reason = "Cùng nhà xuất bản với URL đang kiểm chứng."
            else:
                eligible.append(a)

    accepted = []
    for a in sorted(eligible, key=lambda x: (-sources[x.id-1].score, x.id)):
        s = sources[a.id-1]
        for prior in accepted:
            other = sources[prior.id-1]
            if publisher(s.url.host) == publisher(other.url.host):
                s.reason = f"Cùng nhóm tên miền với nguồn #{prior.id}."
            elif normalized(s.origin) == normalized(other.origin):
                s.reason = f"Cùng xuất xứ với nguồn #{prior.id}."
            elif similar(s.content, other.content) or similar(s.quote, other.quote):
                s.reason = f"Trích đoạn gần trùng với nguồn #{prior.id}."
            else:
                continue
            break
        else:
            accepted.append(a)
            s.points["independence"] = 15
            s.score += 15
            s.reason = "Trích dẫn khớp và chưa phát hiện trùng nguồn trong tập đã xét."
    return accepted
