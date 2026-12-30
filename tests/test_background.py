from types import SimpleNamespace

import pytest

from app.agent import Decision, Plan, verify
from app.background import Background, Grounding
from app.evidence import Claim, EvidenceReview
from app.observability import Run, SavedCheck
from app.providers import VerificationError


def simulate(case):
    text = "Thành phố A chưa bao giờ có tuyết."
    quote = "Nhiệt độ trung bình tháng một tại thành phố A là 12 độ C."
    calls = []
    run = Run(mode="live", record=SavedCheck(kind="text", original=text))

    def search(action, **params):
        calls.append(params["purpose"])
        if params["purpose"] != "background":
            return []
        return [dict(title="Khí hậu", url="https://weather.example/a", content=quote)]

    def generate(prompt, data, schema):
        if schema is Plan:
            return Plan(claims=[Claim(text=text, kind="fact", sensitive=False,
                                      research_query="hồ sơ tuyết tại A", counter_query="ngày tuyết rơi A",
                                      background_query="khí hậu thành phố A")])
        if schema is EvidenceReview:
            return schema(assessments=[dict(id=1, quote=quote, stance="context", origin="Đài A",
                                             basis="independent")], opinion=False,
                          unresolved_conflict=False, attribution_only=False)
        if schema is Decision:
            return schema(verdict="insufficient_evidence", confidence="low", explanation="Thiếu hồ sơ.")
        if schema is Background:
            return schema(points=[dict(id=9 if case == "id" else 1,
                                       sentence=2 if case == "invented" else 1,
                                       explanation="Nhiệt độ trung bình tháng một là "
                                       + ("20" if case == "number" else "12") + " độ C.")],
                          limitation="Cần nhật ký quan trắc để kiểm tra từng đợt lạnh.")
        assert schema is Grounding
        if case == "failure":
            raise VerificationError("unavailable")
        return schema(supported=case != "overreach", same_subject=case != "wrong place", scope_respected=True,
                      relevant_quote_ids=[1] if case == "overreach" else [])

    finding, = verify(text, False, SimpleNamespace(run=run, generate=generate, tavily=search)).findings
    assert calls == ["event", "original", "counter", "background", "gap"]
    assert finding.verdict == "insufficient_evidence" and run.evals[0].citations == 0
    assert run.record.findings[0].references == finding.references
    return finding


def test_background_has_own_citation_and_no_vote():
    f = simulate("valid")
    assert "12 độ C" in f.explanation and "[1]" in f.explanation and "nhật ký" in f.explanation
    ref, = f.references
    assert ref.perspective == "context" and not ref.counted


@pytest.mark.parametrize("case", ["id", "invented", "number", "failure", "wrong place"])
def test_invalid_background_never_displayed(case):
    f = simulate(case)
    assert not f.references and "độ C" not in f.assessment


def test_keep_checked_quote_when_paraphrase_overreaches():
    f = simulate("overreach")
    assert "Theo weather.example" in f.explanation and f.references[0].quote in f.explanation


@pytest.mark.parametrize("location,phenomenon", [("Ba Vì", "tuyết"), ("Ninh Bình", "mưa đá")])
def test_weather_must_match_both_location_and_event(location, phenomenon):
    text = "Ninh Bình chưa bao giờ có tuyết."
    quote = f"Trạm tại {location} đã ghi nhận {phenomenon} trong tháng một."
    climate = "Khí hậu Ninh Bình mang tính chất nhiệt đới gió mùa."
    def search(action, **params):
        if params["purpose"] == "background":
            return [dict(url="https://example.gov.vn/weather", title="Địa lý", content=climate)]
        return [dict(url="https://station.example/a", title="Quan trắc", content=quote)]

    def generate(prompt, data, schema):
        if schema is Plan:
            return schema(claims=[dict(text=text, kind="fact", sensitive=False)])
        if schema is EvidenceReview:
            return schema(assessments=[dict(id=s["id"], stance="contradicts", origin="A",
                          basis="independent", quote=s["content"]) for s in data["sources"]],
                          unresolved_conflict=False, opinion=False, attribution_only=False)
        assert schema is Decision and not any(s["eligible"] for s in data["sources"])
        return schema(verdict="false", confidence="high", contradicting=[1], explanation="Sai")

    f, = verify(text, False, SimpleNamespace(run=Run(mode="live"), generate=generate, tavily=search)).findings
    assert f.verdict == "insufficient_evidence" and "Ninh Bình" in f.assessment
    assert f.references[0].quote == climate and not f.references[0].counted


def test_explanation_checked_against_direct_evidence_outside_weather():
    text = "Thành phố A có 8 tuyến tàu."
    quote = "Thành phố A có tám tuyến tàu hoạt động."
    def generate(prompt, data, schema):
        if schema is Plan:
            return schema(claims=[dict(text=text, kind="fact", sensitive=False,
                                       background_query="sơ đồ tuyến tàu thành phố A")])
        if schema is EvidenceReview:
            return schema(assessments=[dict(id=1, stance="supports", origin="Tổng cục",
                          basis="independent", quote=quote)], unresolved_conflict=False,
                          opinion=False, attribution_only=False)
        if schema is Grounding:
            assert data["quotes"][0]["quote"] == quote
            return schema(supported=False, same_subject=True, scope_respected=True)
        return schema(verdict="true", confidence="high", supporting=[1], explanation="Có thêm 5 tuyến mới.")

    def search(*args, **kwargs):
        return [dict(url="https://rail.example/a", title="Đường sắt", content=quote)]
    f, = verify(text, False, SimpleNamespace(run=Run(mode="live"), generate=generate, tavily=search)).findings
    assert f.verdict == "insufficient_evidence" and "5 tuyến" not in f.explanation
