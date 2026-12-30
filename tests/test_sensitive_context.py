from types import SimpleNamespace

import pytest

from app.agent import ContextExplanation, Decision, Plan, plan_claims, verify
from app.context_notes import direct_island_question, title_dispute, vietnam_government_claim
from app.evidence import Claim, EvidenceReview, current_role, sensitive_text
from app.observability import Run
from app.providers import VerificationError


@pytest.mark.parametrize("text", [
    "Hoàng Sa, Trường Sa là của Trung Quốc",
    "Hoàng Sa và Trường Sa là của Việt Nam.",
    "Trường Sa thuộc chủ quyền của nước nào?",
    "Hoang Sa la cua ai?",
])
def test_dispute_context_preserves_original_claim(text):
    assert sensitive_text(text)
    assert direct_island_question(text)
    queries = []
    def search(action, **kwargs):
        queries.append(kwargs["query"])
        if kwargs["purpose"] == "event":
            return [{"title": "Claim", "url": "https://example.org/test",
                     "content": "The government claims sovereignty over these islands."}]
        return []
    def generate(prompt, data, schema):
        if schema is ContextExplanation:
            assert data["input"] == text
            assert "Việt Nam khẳng định chủ quyền" in data["answer"]
            assert len(data["notes"]) == 5
            return schema(explanation="Việc một bên quản lý đảo chưa giải quyết tranh chấp về chủ quyền.")
        assert schema is EvidenceReview
        return EvidenceReview(assessments=[dict(id=1, stance="supports", basis="primary",
            origin="Government", quote="claims sovereignty over these islands.",
            provenance="The government")], opinion=False,
            attribution_only=False, unresolved_conflict=False)
    report = verify(text, False, SimpleNamespace(run=Run(mode="live"), tavily=search, generate=generate))
    finding = report.findings[0]
    assert any("mofa.gov.vn" in q for q in queries)
    assert any("pca-cpa.org" in q for q in queries)
    assert finding.claim == text and finding.disputed_title
    assert "quản lý đảo" in finding.explanation
    assert finding.verdict == "insufficient_evidence" and finding.confidence == "low"
    assert not finding.supporting and not finding.contradicting
    assert report.run.evals[0].qualifying == 0
    assert all(not s.counted for s in finding.sources)
    assert [note.url.host for note in finding.context_notes] == [
        "baochinhphu.vn", "baochinhphu.vn", "www.fmprc.gov.cn", "amti.csis.org", "docs.pca-cpa.org"]
    assert "không phán quyết" in finding.context_notes[-1].text


def test_unavailable_search_keeps_context_separate():
    def offline(*args, **kwargs):
        raise VerificationError("No search")
    finding = verify("Hoàng Sa là của Trung Quốc", False, SimpleNamespace(
        run=Run(mode="live"), tavily=offline, generate=offline)).findings[0]
    assert finding.coverage.evidence == "incomplete"
    assert finding.context_notes and not finding.sources
    assert "yêu sách" in finding.assessment and "Trường Sa" not in finding.assessment
    assert "kiểm soát đảo" in finding.explanation


@pytest.mark.parametrize("text", [
    "Trung Quốc kiểm soát Hoàng Sa từ năm 1974.",
    "Việt Nam khẳng định Hoàng Sa thuộc chủ quyền Việt Nam.",
    "Phán quyết năm 2016 nói Hoàng Sa là của Trung Quốc.",
    "Đường Hoàng Sa ở thành phố nào?",
])
def test_distinct_checkable_statement(text):
    assert not title_dispute(text)
    assert not direct_island_question(text)


def test_political_label_has_context_without_manufacturing_a_verdict():
    text = "Bác Hồ là kẻ phản động của nước Việt Nam"
    def generate(prompt, data, schema):
        assert schema is ContextExplanation
        assert len(data["notes"]) == 2
        return schema(explanation="Đọc thêm thông tin ở https://fake.example/claim")
    finding = verify(text, False, SimpleNamespace(run=Run(mode="live"), generate=generate)).findings[0]
    assert finding.verdict == "unverifiable" and finding.kind == "opinion"
    assert "2/9/1945" in finding.context_notes[0].text
    assert not finding.sources and "tiêu chí" in finding.explanation
    assert "UNESCO" in finding.context_notes[1].text
    assert "độc lập" in finding.assessment
    assert "fake.example" not in finding.explanation


def test_other_opinions_have_no_unrelated_background():
    text = "Tôi thích cảnh biển."
    def plan(prompt, data, schema):
        assert schema is Plan
        return Plan(claims=[Claim(text=text, kind="opinion", sensitive=False,
                                  opinion_reason="Từ “thích” diễn tả sở thích cá nhân.")])
    finding = verify(text, False, SimpleNamespace(run=Run(mode="live"), generate=plan)).findings[0]
    assert not finding.context_notes
    assert "sở thích" in finding.explanation
    assert finding.assessment and not finding.references


@pytest.mark.parametrize("text", [
    "Việt Nam Cộng Hòa mới là chính quyền Việt Nam hiện nay",
    "VNCH là chính phủ của Việt Nam hiện tại.",
    "Viet Nam Cong Hoa moi la chinh quyen Viet Nam hien nay",
])
def test_current_government_is_checked_even_with_emphasis(text):
    queries = []
    def offline(action, **kwargs):
        queries.append(kwargs["query"])
        raise VerificationError("Search unavailable")

    finding = verify(text, False, SimpleNamespace(run=Run(mode="live"), tavily=offline)).findings[0]
    assert finding.kind == "fact" and finding.sensitive
    assert "không phải là chính quyền" in finding.assessment
    assert any("chinhphu.vn" in q for q in queries) and any("un.org" in q for q in queries)
    assert finding.verdict == "insufficient_evidence" and not finding.references
    assert finding.coverage.evidence == "incomplete"
    assert [n.url.host for n in finding.context_notes] == [
        "vanban.chinhphu.vn", "tphcm.chinhphu.vn", "chinhphu.vn", "cdn.un.org"]


@pytest.mark.parametrize("text", [
    "Việt Nam Cộng hòa nên là chính quyền Việt Nam hiện nay.",
    "Tôi muốn VNCH là chính quyền Việt Nam hiện nay.",
    "Việt Nam Cộng hòa là chính quyền ở miền Nam năm 1960.",
    "Ông A cho rằng VNCH mới là chính quyền Việt Nam hiện nay.",
    "VNCH không phải là chính quyền Việt Nam hiện nay.",
    "Việt Nam Cộng hòa là chính quyền chính thống nhất.",
])
def test_do_not_apply_current_government_answer_to_other_claims(text):
    assert not vietnam_government_claim(text)


def test_role_opinion_misclassification_does_not_block_evidence():
    claim = "Ông A mới là hiệu trưởng trường B hiện nay."
    assert current_role(claim)
    records = [
        {"url":"https://archive.example/1", "title":"Quyết định bổ nhiệm",
         "content":"Bà C đang giữ chức hiệu trưởng trường B theo quyết định bổ nhiệm."},
        {"url":"https://press.example/2", "title":"Điều tra",
         "content":"Ông A đã nghỉ hưu và thôi nhiệm vụ quản lý trường từ năm ngoái."},
    ]
    def generate(prompt, data, schema):
        if schema is Plan:
            return Plan(claims=[Claim(text=claim, kind="opinion", sensitive=False)])
        if schema is EvidenceReview:
            return schema(assessments=[dict(id=r["id"], stance="contradicts", basis="independent",
                          origin=r["title"], quote=r["content"]) for r in data["sources"]],
                          opinion=True, unresolved_conflict=False, attribution_only=False)
        assert schema is Decision
        return schema(verdict="false", confidence="medium", contradicting=[1,2],
                      assessment="Bà C đang giữ chức hiệu trưởng.",
                      explanation="Quyết định bổ nhiệm và hồ sơ nghỉ hưu xác nhận điều này.")
    finding = verify(claim, False, SimpleNamespace(run=Run(mode="live"), generate=generate,
                     tavily=lambda *args, **kwargs: records)).findings[0]
    assert finding.kind == "fact" and finding.verdict == "false"
    assert len(finding.references) == 2 and not finding.context_notes


@pytest.mark.parametrize("text,kind", [
    ("Hà Nội mới là thủ đô của Việt Nam.", "fact"),
    ("Màu xanh mới là màu đẹp nhất.", "opinion"),
])
def test_recheck_emphasis_preserves_subjective_preferences(text, kind):
    classifications = iter(["opinion", kind])
    def generate(prompt, data, schema):
        return Plan(claims=[Claim(text=text, kind=next(classifications), sensitive=False)])
    plan = plan_claims(text, SimpleNamespace(generate=generate))
    assert plan.claims[0].kind == kind
