from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, ValidationError

from .providers import Providers, VerificationError
from .observability import CitationCheck, ClaimEval, Run, Verdict


class Plan(BaseModel):
    claims: list[str] = Field(min_length=1, max_length=3)


class Source(BaseModel):
    title: str
    url: HttpUrl
    content: str = Field(min_length=1)


class Decision(BaseModel):
    verdict: Verdict
    confidence: Literal["low", "medium", "high"]
    explanation: str = Field(min_length=1)
    supporting: list[int] = Field(default_factory=list)
    contradicting: list[int] = Field(default_factory=list)


class Finding(Decision):
    citation_check: CitationCheck
    claim: str
    sources: list[Source]


class Report(BaseModel):
    run: Run
    mode: Literal["demo", "live"]
    original: str
    findings: list[Finding]
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


PROMPT = """Kiểm chứng một luận điểm chỉ từ trích đoạn đã cung cấp.
Đánh giá uy tín, tính độc lập, thời điểm và mâu thuẫn giữa các nguồn.
Nếu thiếu căn cứ hoặc mâu thuẫn chưa giải quyết, chọn insufficient_evidence.
Ý kiến chủ quan chọn unverifiable. Giải thích bằng tiếng Việt.
supporting chứa ID nguồn ủng hộ, contradicting chứa ID nguồn phản bác.
Chỉ dùng ID có trong dữ liệu, bắt đầu từ 1. Không dùng một ID ở cả hai nhóm.
true cần nguồn ủng hộ, false cần nguồn phản bác, partially_true cần cả hai nhóm,
misleading cần ít nhất một nguồn chỉ ra sự thiếu ngữ cảnh.
Nếu không thể dẫn đủ nguồn phù hợp, chọn insufficient_evidence. Không tạo URL."""


def insufficient(claim: str, sources: list[Source], check: CitationCheck, reason: str) -> Finding:
    return Finding(claim=claim, sources=sources, verdict="insufficient_evidence",
                   confidence="low", explanation=reason, citation_check=check)


def evaluate(claim: str, providers: Providers) -> Finding:
    results = providers.tavily("search", query=claim, max_results=5)
    sources = []
    for item in results[:5]:
        try:
            source = Source.model_validate(item)
        except ValidationError:
            continue
        if source.content.strip():
            source.content = source.content[:2000]
            if all(s.url != source.url for s in sources):
                sources.append(source)
    if not sources:
        return insufficient(claim, [], "no_sources", "Không có trích đoạn hợp lệ để đối chiếu.")

    data = {"claim": claim, "sources": [
        {"id": i, **s.model_dump(mode="json")} for i, s in enumerate(sources, 1)
    ]}
    decision = providers.generate(PROMPT, data, Decision)
    pro, con = set(decision.supporting), set(decision.contradicting)
    if pro & con or any(not 1 <= i <= len(sources) for i in pro | con):
        return insufficient(claim, sources, "invalid", "AI dẫn sai số thứ tự nguồn hoặc dùng cùng một "
                            "nguồn để vừa ủng hộ vừa phản bác. Các nguồn dưới đây chỉ để tham khảo.")
    if ((decision.verdict == "true" and not pro)
            or (decision.verdict == "false" and not con)
            or (decision.verdict == "partially_true" and not (pro and con))
            or (decision.verdict == "misleading" and not (pro or con))):
        return insufficient(claim, sources, "missing", "AI chưa dẫn đủ bằng chứng để kết luận về luận điểm "
                            "này. Bạn có thể đối chiếu các trích đoạn dưới đây.")
    return Finding(claim=claim, sources=sources, citation_check="valid" if pro or con else "not_required",
                   **decision.model_dump())


def verify(original: str, url: bool, providers: Providers) -> Report:
    text = original
    if url:
        pages = providers.tavily("extract", urls=[original])
        content = pages[0].get("raw_content") if pages and isinstance(pages[0], dict) else None
        if not isinstance(content, str) or not content.strip():
            raise VerificationError("Tavily không đọc được URL này. Hãy dán nội dung vào ô Văn bản.")
        text = content[:12000]
    plan = providers.generate(
        "Tách tối đa 3 luận điểm chính độc lập, giữ nguyên nghĩa và mốc thời gian. "
        "Mỗi luận điểm dưới 400 ký tự. Nếu là ý kiến, giữ nguyên ý kiến.",
        text, Plan,
    )
    if any(not c.strip() or len(c) > 400 for c in plan.claims):
        raise VerificationError("AI tạo luận điểm trống hoặc quá dài. Hãy thử đoạn văn ngắn hơn.")
    findings = []
    for index, claim in enumerate(dict.fromkeys(plan.claims), 1):
        providers.claim_number = index
        finding = evaluate(claim, providers)
        findings.append(finding)
        cited = set(finding.supporting + finding.contradicting)
        providers.run.evals.append(ClaimEval(
            verdict=finding.verdict, citation_check=finding.citation_check,
            sources=len(finding.sources), citations=len(cited),
            cited_hosts=len({finding.sources[i - 1].url.host for i in cited}),
        ))
    return Report(mode="live", original=original, findings=findings, run=providers.run)
