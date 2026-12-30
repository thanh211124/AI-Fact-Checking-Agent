from types import SimpleNamespace

import pytest

from app.agent import Plan, verify
from app.dates import departure_year, event_year
from app.evidence import Claim, EvidenceReview
from app.observability import Run, SavedCheck


@pytest.mark.parametrize("year,expected", [(1911,"true"), (1920,"false"), (1912,"false")])
def test_departure(year, expected):
    text = f"Bác Hồ ra đi tìm đường cứu nước năm {year}."
    run = Run(mode="live", record=SavedCheck(kind="text", original=text))
    report = verify(text, False, SimpleNamespace(run=run))
    finding, = report.findings
    assert finding.claim == text and not finding.motive
    assert finding.verdict == expected and "5 tháng 6 năm 1911" in finding.explanation
    assert len(finding.references) == 2 and all(r.counted for r in finding.references)
    assert ("Tours" in finding.explanation) == (year == 1920)
    assert run.record.findings[0].assessment == finding.assessment
    assert run.evals[0].citations == 2


@pytest.mark.parametrize("text", [
    "Bác Hồ không ra đi tìm đường cứu nước năm 1920.",
    "Bác Hồ ra đi tìm đường cứu nước trước năm 1920.",
    "Ông A nói Bác Hồ ra đi tìm đường cứu nước năm 1920.",
    "Bác Hồ ra đi tìm đường cứu nước năm 1920 và trở về năm 1941.",
])
def test_departure_context_not_overridden(text):
    assert departure_year(text) is None


def test_quantity_is_not_a_year():
    assert event_year("Cây cầu dài 1920 mét.") is None


def test_recover_dropped_year_and_correct_from_a_different_event():
    text = "Cầu Hoa được khánh thành năm 2005."
    quote = "Cầu Hoa được khánh thành vào tháng 7 năm 2001."
    searches = []
    def search(action, **kwargs):
        searches.append(kwargs["query"])
        return [dict(url="https://archive.example/bridge", title="Hồ sơ xây dựng", content=quote)]
    def generate(prompt, data, schema):
        if schema is Plan:
            return Plan(claims=[Claim(text="Cầu Hoa được khánh thành", kind="fact", sensitive=False)])
        assert schema is EvidenceReview
        return schema(assessments=[dict(id=1, quote=quote, stance="contradicts", basis="independent",
                      origin="Hồ sơ xây dựng", event_year=2001, time_fit="matches")],
                      unresolved_conflict=False, opinion=False, attribution_only=False)
    finding, = verify(text, False, SimpleNamespace(run=Run(mode="live"), generate=generate,
                                                  tavily=search)).findings
    assert finding.verdict == "false" and "2001" in finding.assessment
    assert "2005" in finding.claim and "2005" not in searches[1]
    assert finding.references[0].quote == quote
