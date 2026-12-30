from types import SimpleNamespace

import pytest

from app.agent import verify
from app.allegations import bare_treason_subject
from app.evidence import EvidenceReview
from app.observability import Run, SavedCheck
from app.providers import VerificationError


@pytest.mark.parametrize("text", [
    "Tô Lâm Phản Quốc", "Tô Lâm phản cuốc", "to lam phan quoc",
    "Ông Tô Lâm có phải là kẻ phản quốc không?",
])
def test_bare_label_does_not_create_an_accusation_or_use_poll(text):
    searches = []
    def tavily(action, **kwargs):
        assert "facebook.com" in kwargs["exclude_domains"]
        searches.append(kwargs["purpose"])
        return [
            {"url":"https://www.facebook.com/post", "title":"Bình chọn",
             "content":"Tô Lâm và danh sách ứng viên bạo chúa của năm"},
            {"url":"https://m.facebook.com/story", "title":text,
             "content":"Tô Lâm và lời bình về tội phản bội Tổ quốc"},
            {"url":"https://example.com/other", "title":"Nhân vật",
             "content":"Tô Lâm và danh sách ứng viên bạo chúa của năm"},
            {"url":"https://example.org/different", "title":"Bản án",
             "content":"Người khác và Điều 108 về tội phản bội Tổ quốc"},
        ]
    run = Run(mode="live", record=SavedCheck(kind="text", original=text))
    finding = verify(text, False, SimpleNamespace(run=run, tavily=tavily)).findings[0]
    assert searches == ["event", "original", "counter"]
    assert finding.kind == "allegation" and finding.claim == text
    assert "bị cáo buộc" not in finding.assessment and "không đưa ra căn cứ" in finding.assessment
    assert ("phản cuốc" in finding.explanation) == ("phản cuốc" in text)
    assert finding.verdict == "insufficient_evidence"
    assert all(scope.unusable == 4 for scope in finding.searches)
    assert not finding.sources and not finding.references and not finding.supporting
    assert [n.url.host for n in finding.context_notes] == [
        "datafiles.chinhphu.vn", "www.hrw.org", "congbao.chinhphu.vn", "xaydungchinhsach.chinhphu.vn"]
    assert run.record.findings[0].context_notes == finding.context_notes
    assert run.evals[0].citations == 0
    assert "facebook" not in run.model_dump_json()


def test_a_quote_repeating_a_label_is_not_evidence():
    claim = "Nguyễn Văn A phản quốc"
    content = "Bình luận viên viết Nguyễn Văn A phản quốc mà không nêu hành vi."
    def generate(prompt, data, schema):
        assert schema is EvidenceReview
        return schema(assessments=[dict(id=1, stance="context", basis="unclear",
                                        quote=content, origin="forum")],
                      unresolved_conflict=False, opinion=False, attribution_only=False)
    providers = SimpleNamespace(run=Run(mode="live"), generate=generate,
                                tavily=lambda *a, **kw: [dict(url="https://example.org",
                                                              title="Ý kiến", content=content)])
    finding = verify(claim, False, providers).findings[0]
    assert finding.reviewed and len(finding.sources) == 1 and not finding.references
    assert "Tô Lâm" not in finding.model_dump_json()
    assert finding.verdict == "insufficient_evidence" and len(finding.context_notes) == 2


def test_failed_search_does_not_claim_exhaustive_checks():
    def offline(*args, **kwargs):
        raise VerificationError("offline")
    finding = verify("Tô Lâm phản quốc", False, SimpleNamespace(
        run=Run(mode="live"), tavily=offline)).findings[0]
    assert "chưa hoàn tất" in finding.explanation
    assert finding.coverage.search_failures == 3


@pytest.mark.parametrize("text", [
    "Tô Lâm không phản quốc", "Tô Lâm bị cáo buộc là phản quốc",
    "Tô Lâm đã bị kết án về tội phản bội Tổ quốc",
    "Ai nói Tô Lâm phản quốc?", "Ông B nói rằng Tô Lâm phản quốc",
    "Tô Lâm phản quốc vì ký văn bản này năm 2020",
    "Tội phản bội Tổ quốc là gì?", "Tô Lâm có phát biểu về tội phản quốc?",
])
def test_keep_specific_events_and_reported_speech_for_planner(text):
    assert bare_treason_subject(text) is None
