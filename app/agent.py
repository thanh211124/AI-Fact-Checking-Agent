from datetime import datetime, timezone
from typing import Literal


import httpx
import re
from pydantic import BaseModel, Field, HttpUrl

from .providers import Providers, VerificationError
from .reader import read_url, translation_source
from .observability import CitationCheck, ClaimEval, Run, Verdict
from .evidence import (Claim, Confidence, Coverage, EvidenceReview, Kind, PLAN_PROMPT, REVIEW_PROMPT,
                       FollowUp, SEARCH_PROMPT, SearchScope,
                       search_plan, sensitive_text)
from .ranking import Candidate, Source, collect, rank_evidence, shortlist


class Plan(BaseModel):
    claims: list[Claim] = Field(min_length=1, max_length=3)


class Decision(BaseModel):
    verdict: Verdict
    confidence: Confidence
    explanation: str = Field(min_length=1)
    supporting: list[int] = Field(default_factory=list)
    contradicting: list[int] = Field(default_factory=list)


class Finding(Decision):
    excluded: list[Candidate] = Field(default_factory=list)
    stop_reason: str = ""
    coverage: Coverage | None = None
    searches: list[SearchScope] = Field(default_factory=list)
    motive: bool = False
    review_failed: bool = False
    kind: Kind = "fact"
    sensitive: bool = False
    adjusted: bool = False
    conflict: bool = False
    reviewed: bool = False
    citation_check: CitationCheck
    claim: str
    sources: list[Source]


class Report(BaseModel):
    pending: list[str] = Field(default_factory=list)
    warning: str | None = None
    source_url: HttpUrl | None = None
    read_method: str | None = None
    run: Run
    mode: Literal["demo", "live"]
    original: str
    findings: list[Finding]
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


PROMPT = """Kiểm chứng một luận điểm chỉ từ trích đoạn đã cung cấp.
Áp dụng cùng tiêu chuẩn cho các bên. Phân biệt xác nhận phát ngôn và xác nhận nội dung.
Với attribution chỉ nói rõ ai đã nói gì, không xác nhận sự kiện bên trong.
Không dùng lời lẽ quy chụp hay tán thành quan điểm. Lời cáo buộc và lời phủ nhận
tự thân không chứng minh đúng hoặc sai. Không xem các bài dẫn chung một nguồn là độc lập.
Không đưa ý kiến phản biện cách đánh giá hay phản hồi đơn phương vào các danh sách
chứng cứ trực tiếp. Phân biệt sự kiện có tên trong danh sách với ý kiến về người đó.
Đánh giá uy tín, tính độc lập, thời điểm và mâu thuẫn giữa các nguồn.
Nếu thiếu căn cứ hoặc mâu thuẫn chưa giải quyết, chọn insufficient_evidence.
Ý kiến chủ quan chọn unverifiable. Giải thích bằng tiếng Việt.
Mô tả quan hệ giữa trích đoạn và luận điểm bằng “phù hợp với luận điểm” hoặc
“mâu thuẫn với luận điểm”. Không diễn đạt quan hệ này như sự tán thành của hệ thống.
supporting chứa ID nguồn phù hợp với luận điểm, contradicting chứa ID nguồn mâu thuẫn với luận điểm.
Chỉ dùng ID có trong dữ liệu, bắt đầu từ 1. Không dùng một ID ở cả hai nhóm.
true cần nguồn thuộc supporting, false cần nguồn thuộc contradicting, partially_true cần cả hai nhóm,
misleading cần ít nhất một nguồn chỉ ra sự thiếu ngữ cảnh.
Nếu không thể dẫn đủ nguồn phù hợp, chọn insufficient_evidence. Không tạo URL."""


def insufficient(item: Claim, sources: list[Source], check: CitationCheck, reason: str) -> Finding:
    return Finding(claim=item.text, kind=item.kind, sensitive=item.sensitive, sources=sources,
                   verdict="insufficient_evidence", adjusted=check in {"missing", "invalid"},
                   confidence="low", explanation=reason, citation_check=check)


def evaluate(item: Claim, providers: Providers, input_host=None) -> Finding:
    claim = item.text
    if item.kind == "opinion":
        return Finding(claim=claim, sources=[], verdict="unverifiable", confidence="low",
                       explanation="Đây là nhận định chủ quan, không thể chấm đúng hay sai.",
                       citation_check="not_required", kind=item.kind, sensitive=item.sensitive)
    searches = [SearchScope(purpose="event", query=claim)]
    pool = {}

    def retrieve(scope):
        limit = 10 if scope.purpose == "event" else 5
        options = {"include_raw_content": "text"}
        if item.sensitive and scope.purpose in {"event", "original", "critique", "counter"}:
            options["exclude_domains"] = ["facebook.com", "x.com", "youtube.com", "tiktok.com",
                                          "reddit.com", "threads.net", "threads.com",
                                          "instagram.com", "xamvn.com"]
        try:
            results = providers.tavily("search", purpose=scope.purpose, query=scope.query,
                                       max_results=limit, **options)[:limit]
        except (VerificationError, httpx.TimeoutException):
            if scope.purpose == "event":
                raise
            scope.failed = True
            return
        collect(pool, scope, results, claim)

    retrieve(searches[0])
    sources = list(pool.values())
    if item.sensitive:
        follow_up = None
        if sources:
            try:
                follow_up = providers.generate(SEARCH_PROMPT, {
                    "claim": claim,
                    "snippets": [{"title": s.title, "content": s.content[:800]} for s in sources],
                }, FollowUp)
            except (VerificationError, httpx.TimeoutException):
                pass  # Fall back to explicit searches for each purpose.
        searches[1:] = search_plan(item, follow_up)[1:]
        for scope in searches[1:]:
            retrieve(scope)
    elif item.research_query.strip() and item.research_query.strip().casefold() != claim.casefold():
        searches.append(SearchScope(purpose="original", query=item.research_query.strip()))
        retrieve(searches[-1])
    limit = 12 if item.sensitive else 6
    sources, excluded = shortlist(pool, limit)
    finding = decide(item, providers, sources, input_host)
    finding.stop_reason = "Đã hoàn thành đối chiếu theo tiêu chí."
    if finding.verdict == "insufficient_evidence":
        finding.stop_reason = "Chưa đủ bằng chứng trong phạm vi tìm kiếm."
        suffix = " thư từ hồi ký lời kể trực tiếp" if item.motive else " tư liệu gốc bằng chứng độc lập"
        query = (item.research_query.strip() if item.sensitive else "") or claim[:300] + suffix
        if (not finding.review_failed and not finding.conflict and
                all(s.query.casefold() != query.casefold() for s in searches)):
            scope = SearchScope(purpose="gap", query=query)
            searches.append(scope)
            old_keys = set(pool)
            retrieve(scope)
            extra = {k: v for k, v in pool.items() if k not in old_keys}
            # Preserve every previously assessed source, including contrary evidence.
            fresh, skipped = shortlist(extra, 3)
            excluded.extend(skipped)
            if fresh:
                try:
                    new_sources = [Source(**s.model_dump(include={
                        "url", "title", "content", "purpose", "relevance", "priority", "from_page"
                    })) for s in sources + fresh]
                    updated = decide(item, providers, new_sources, input_host)
                    if updated.review_failed:
                        raise VerificationError("Rà soát bổ sung chưa hoàn tất.")
                    finding, sources = updated, new_sources
                except (VerificationError, httpx.TimeoutException):
                    scope.failed = True
                    for source in fresh:
                        excluded.append(Candidate(**{**source.model_dump(), "reason": "Lỗi rà soát bổ sung."}))
            finding.stop_reason = ("Đã thử một lượt bổ sung, không có URL mới." if not fresh else
                                   "Đã đạt giới hạn một lượt tìm bổ sung.")
            if scope.failed:
                finding.stop_reason = "Lượt bổ sung bị lỗi, giữ kết quả trước đó."
    elif finding.verdict == "unverifiable":
        finding.stop_reason = "Không thể kiểm chứng khách quan."
    finding.excluded = excluded
    finding.motive = item.motive
    for source in sources:
        if source.points.get("independence") == 15 and not source.counted:
            source.reason += " Không được dùng cho kết luận cuối."
        if not source.reason:
            source.reason = "Chưa hoàn tất đối chiếu trích đoạn."
    finding.searches = searches
    groups = {key: sum(s.perspective == key for s in sources) for key in
              ("supports", "contradicts", "critique", "response", "context")}
    failures = sum(s.failed for s in searches)
    if finding.review_failed or failures:
        level = "incomplete"
    elif finding.conflict:
        level = "conflicting"
    elif finding.verdict == "unverifiable":
        level = "unverifiable"
    elif finding.verdict == "insufficient_evidence":
        level = "insufficient"
    else:
        level = "sufficient"
    finding.coverage = Coverage(groups=groups, evidence=level, search_failures=failures,
                                perspectives=sum(n > 0 for k, n in groups.items() if k != "context"))
    return finding


def review_sources(providers, data):
    """Use short, locally numbered batches. Restore original IDs after validation."""
    rows = data["sources"]
    combined = EvidenceReview(assessments=[], unresolved_conflict=False, opinion=False,
                              attribution_only=False)

    def review_batch(batch):
        local = [{**row, "id": n} for n, row in enumerate(batch, 1)]
        result = providers.generate(REVIEW_PROMPT, {**data, "sources": local}, EvidenceReview)
        ids = [a.id for a in result.assessments]
        for a in result.assessments:
            if 1 <= a.id <= len(batch) and ids.count(a.id) == 1:
                combined.assessments.append(a.model_copy(update={"id": batch[a.id - 1]["id"]}))
        combined.unresolved_conflict |= result.unresolved_conflict
        combined.opinion |= result.opinion
        combined.attribution_only |= result.attribution_only

    for start in range(0, len(rows), 6):
        try:
            review_batch(rows[start:start+6])
        except (VerificationError, httpx.TimeoutException):
            if not combined.assessments:
                raise
            break
    done = {a.id for a in combined.assessments}
    missing = [row for row in rows if row["id"] not in done]
    if 0 < len(missing) <= 6:
        try:
            review_batch(missing)
        except (VerificationError, httpx.TimeoutException):
            pass
    return combined


def decide(item, providers, sources, input_host):
    claim = item.text
    if not sources:
        return insufficient(item, [], "no_sources", "Không có trích đoạn hợp lệ để đối chiếu.")

    data = {"claim": claim, "kind": item.kind, "sensitive": item.sensitive, "motive": item.motive, "sources": [
        {"id": i, "url": str(s.url), "title": s.title, "content": s.content}
        for i, s in enumerate(sources, 1)
    ]}
    try:
        audit = review_sources(providers, data)
    except (VerificationError, httpx.TimeoutException):
        result = insufficient(item, sources, "not_required", "Không hoàn tất được bước phân loại nguồn.")
        result.review_failed = True
        return result
    accepted = rank_evidence(sources, audit, input_host, item.motive)
    if sorted(a.id for a in audit.assessments) != list(range(1, len(sources)+1)):
        result = insufficient(item, sources, "invalid", "Bước phân loại nguồn chưa bao quát đủ các trích đoạn.")
        result.review_failed = True
        return result
    for row, source in zip(data["sources"], sources):
        row["perspective"] = source.perspective
        row["eligible"] = source.points.get("independence") == 15
        row["quote"] = source.quote
        row["score"] = source.score
    data["sources"].sort(key=lambda row: -(row["score"] or 0))
    decision = providers.generate(PROMPT, data, Decision)
    pro, con = set(decision.supporting), set(decision.contradicting)
    if pro & con or any(not 1 <= i <= len(sources) for i in pro | con):
        result = insufficient(item, sources, "invalid", "AI dẫn sai số thứ tự nguồn hoặc dùng cùng một "
                              "nguồn trong cả hai nhóm bằng chứng. Các nguồn dưới đây chỉ để tham khảo.")
        result.reviewed = True
        return result
    if ((decision.verdict == "true" and not pro)
            or (decision.verdict == "false" and not con)
            or (decision.verdict == "partially_true" and not (pro and con))
            or (decision.verdict == "misleading" and not (pro or con))):
        result = insufficient(item, sources, "missing", "AI chưa dẫn đủ bằng chứng để kết luận về luận điểm "
                              "này. Bạn có thể đối chiếu các trích đoạn dưới đây.")
        result.reviewed = True
        return result
    finding = Finding(claim=claim, sources=sources, kind=item.kind, sensitive=item.sensitive,
                      citation_check="valid" if pro or con else "not_required", **decision.model_dump())
    review = audit
    finding.reviewed = True
    stances = {s.perspective for s in sources}
    finding.conflict = review.unresolved_conflict or {"supports", "contradicts"} <= stances
    pro = {i for i in pro if sources[i-1].perspective == "supports"}
    con = {i for i in con if sources[i-1].perspective == "contradicts"}
    approved = {a.id for a in accepted if (a.id in pro and a.stance == "supports")
                or (a.id in con and a.stance == "contradicts")}
    for i, source in enumerate(sources, 1):
        source.counted = i in approved
    reason = None
    if review.opinion:
        reason = "Đây là nhận định chủ quan, không thể chấm đúng hay sai."
    elif review.attribution_only and item.kind != "attribution":
        reason = "Nguồn chỉ xác nhận có phát ngôn, chưa xác minh nội dung phát ngôn."
    elif finding.conflict or (pro and con):
        finding.conflict = True
        reason = "Các nguồn còn mâu thuẫn. Cần đối chiếu thêm bằng chứng trực tiếp."
    elif item.motive and (len(approved) < 2 or not any(sources[i-1].basis == "primary" for i in approved)):
        reason = ("Để kết luận về mục đích cần hai nguồn riêng biệt, trong đó có tư liệu gốc "
                  "về ý định của chủ thể. Chỉ xác nhận hành trình chưa đủ.")
    elif decision.verdict in {"unverifiable", "insufficient_evidence"}:
        finding.adjusted = decision.confidence != "low"
        finding.confidence = "low"
        finding.supporting = sorted(pro & approved)
        finding.contradicting = sorted(con & approved)
        return finding
    elif ((decision.verdict == "true" and not pro) or (decision.verdict == "false" and not con)
          or (decision.verdict == "partially_true" and not (pro and con))):
        reason = "Các trích đoạn không trực tiếp chứng minh kết luận ban đầu."
    elif len(approved) < (2 if item.sensitive else 1):
        reason = ("Chưa đủ nguồn riêng biệt trực tiếp chứng minh kết luận. "
                  "Lời kể của bên liên quan và các bản đăng lại không được tính riêng.")
    elif item.kind in {"allegation", "attribution"} and not any(
            a.basis == "primary" and a.id in approved for a in accepted):
        reason = "Chưa có tài liệu gốc trực tiếp xác minh luận điểm này."
    if reason:
        for source in sources:
            source.counted = False
        finding.verdict = "unverifiable" if review.opinion else "insufficient_evidence"
        finding.confidence = "low"
        finding.adjusted = True
        finding.explanation = reason
        finding.supporting = []
        finding.contradicting = []
        return finding
    finding.supporting = sorted(pro & approved)
    finding.contradicting = sorted(con & approved)
    if item.kind == "attribution":
        finding.explanation = ("Các nguồn được dẫn chỉ dùng để đối chiếu việc phát ngôn. "
                               "Cần kiểm chứng riêng nội dung bên trong phát ngôn.")
    elif approved != set(decision.supporting + decision.contradicting):
        finding.explanation = ("Các trích đoạn được đánh dấu bên dưới phù hợp với luận điểm."
                               if finding.supporting else "Các trích đoạn được đánh dấu bên dưới mâu thuẫn với luận điểm.")
    if finding.confidence == "high" and (item.sensitive or len(approved) < 2 or not any(
            sources[i-1].basis == "primary" and sources[i-1].provenance for i in approved)):
        finding.adjusted = True
        finding.confidence = "medium"
    return finding


def verify(original: str, url: bool, providers: Providers) -> Report:
    text = original
    method = None
    source_url = None
    if url:
        source_url = translation_source(original)
        text, method = read_url(source_url or original, providers)
        text = text[:12000]
    plan = providers.generate(PLAN_PROMPT, text, Plan)
    if any(not c.text.strip() for c in plan.claims):
        raise VerificationError("AI tạo luận điểm trống hoặc quá dài. Hãy thử đoạn văn ngắn hơn.")
    claims = {}
    sensitive = sensitive_text(text) or any(c.sensitive or c.kind in {"attribution", "allegation"}
                                            or sensitive_text(c.text) for c in plan.claims)
    for item in plan.claims:
        item.sensitive = sensitive
        item.motive = item.motive or bool(re.search(
            r"\b(mục đích|ý định|động cơ|nhằm|ra đi tìm đường|intended to|motivation)\b",
            item.text, re.I))
        claims.setdefault(item.text.strip(), item)
    host = HttpUrl(source_url or original).host if url else None
    has_motive = any(item.motive for item in claims.values())
    findings = []
    warning = None
    for index, item in enumerate(claims.values(), 1):
        providers.claim_number = index
        try:
            finding = evaluate(item, providers, host)
        except (VerificationError, httpx.TimeoutException) as exc:
            if not findings:
                raise
            providers.run.failure_stage = providers.stage
            warning = str(exc) if isinstance(exc, VerificationError) else "Dịch vụ phản hồi quá hạn."
            break
        findings.append(finding)
        if has_motive and not item.motive and finding.verdict in {"true", "false"}:
            ids = sorted(set(finding.supporting + finding.contradicting))
            refs = ", ".join(f"#{i}" for i in ids)
            relation = "phù hợp với" if finding.verdict == "true" else "mâu thuẫn với"
            finding.explanation = (f"Các trích đoạn {refs} {relation} luận điểm “{finding.claim}”. "
                                   "Mục đích hoặc động cơ được kiểm tra riêng.")
        cited = set(finding.supporting + finding.contradicting)
        providers.run.evals.append(ClaimEval(
            coverage=finding.coverage, candidates=len(finding.excluded) + len(finding.sources),
            page_passages=sum(s.from_page for s in finding.sources),
            extra_search=any(s.purpose == "gap" for s in finding.searches),
            verdict=finding.verdict, citation_check=finding.citation_check,
            kind=finding.kind, sensitive=sensitive, adjusted=finding.adjusted,
            confidence=finding.confidence, conflict=finding.conflict, reviewed=finding.reviewed,
            qualifying=sum(s.counted for s in finding.sources),
            sources=len(finding.sources), citations=len(cited),
            cited_hosts=len({finding.sources[i - 1].url.host for i in cited}),
        ))
    return Report(mode="live", original=original, findings=findings, run=providers.run,
                  read_method=method, source_url=source_url,
                  pending=list(claims)[len(findings):], warning=warning)
