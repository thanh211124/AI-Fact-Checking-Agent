from types import SimpleNamespace

import pytest

from app.agent import Plan, verify
from app.evidence import Claim, EvidenceReview
from app.notices import death_subject
from app.observability import Run, SavedCheck


def check(text, articles):
    run = Run(mode="live", record=SavedCheck(kind="text", original=text))

    def search(action, **kwargs):
        return [dict(title=role, url=f"https://news{i}.example/article", content=body,
                     raw_content=body) for i, (role, body) in enumerate(articles)]

    def generate(prompt, data, schema):
        if schema is Plan:
            return Plan(claims=[Claim(text=text, sensitive=False, kind="fact")])
        assert schema is EvidenceReview
        rows = [dict(id=r["id"], quote=r["content"], notice_role=r["title"],
                     stance="contradicts" if r["title"]=="none" else "supports",
                     origin=r["title"], basis="reprint" if r["title"]=="family" else "independent",
                     time_fit="matches") for r in data["sources"]]
        return schema(assessments=rows, opinion=False, attribution_only=False, unresolved_conflict=False)

    finding = verify(text, False, SimpleNamespace(run=run, generate=generate, tavily=search)).findings[0]
    assert run.record.findings[0].assessment == finding.assessment
    assert finding.explanation and finding.assessment
    return finding


family = ("family", "Gia đình An Bình thông báo nghệ sĩ An Bình đã qua đời.")
funeral = ("eyewitness", "Sáng nay bạn bè có mặt tại nhà tang lễ để tiễn đưa An Bình.")


def test_notice_is_a_fact_with_two_kinds_of_reporting():
    finding = check("Nhiều người nói An Bình qua đời", [family, funeral])
    assert finding.kind == "fact" and finding.verdict == "true"
    assert "An Bình" in finding.assessment
    assert len(finding.references) == 2
    assert {r.id for r in finding.references} == set(finding.supporting)


@pytest.mark.parametrize("other", [
    ("family", "Theo tin từ gia đình, ca sĩ An Bình qua đời hôm qua."),
    ("eyewitness", "Gia đình dự kiến sẽ tổ chức lễ viếng An Bình vào ngày mai."),
    ("eyewitness", "Nhiều nghệ sĩ đến viếng tại lễ tang của một người khác."),
    ("none", "Người đại diện phủ nhận thông tin An Bình qua đời."),
])
def test_no_false_confirmation(other):
    finding = check("An Bình qua đời", [family, other])
    assert finding.verdict == "insufficient_evidence"
    assert not finding.supporting


def test_scope():
    assert death_subject("Nhiều người nói Hậu Hoàng qua đời") == "Hậu Hoàng"
    assert death_subject("Mẹ của An Bình qua đời") is None
    assert death_subject("An Bình chưa qua đời") is None
    assert death_subject("An Bình qua đời năm 2020") is None


def test_ordinary_claim_keeps_a_specific_assessment_without_sources():
    finding = check("Thư viện mở cửa vào Chủ nhật", [])
    assert finding.claim in finding.assessment and "tài liệu" in finding.explanation
