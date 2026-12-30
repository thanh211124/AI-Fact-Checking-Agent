from types import SimpleNamespace

import pytest

from app.agent import Decision, Plan, decide, prepare_answer, review_sources, verify
from app.background import Grounding
from app.evidence import Claim, EvidenceReview
from app.maps import map_topic
from app.observability import Run, SavedCheck
from app.providers import VerificationError
from app.ranking import Source


def test_two_distinct_map_questions_with_no_external_service():
    text = ("Bản đồ thế giới có đường lưỡi bò.\n"
            "Không có đất nước Việt Nam trên bản đồ vì bị Trung Quốc đóng chiếm.")
    run = Run(mode="live", record=SavedCheck(kind="text", original=text))
    line, country = verify(text, False, SimpleNamespace(run=run)).findings
    assert country.kind == "fact" and country.verdict == "false"
    assert "độc lập" in country.assessment and "1977" in country.explanation
    assert len(country.references) == 2 and country.context_notes[0].url.host == "www.un.org"
    assert line.verdict == "insufficient_evidence" and "pháp lý" in line.assessment
    assert "nhà xuất bản" in line.explanation and "2016" in line.explanation
    assert run.record.findings[1].assessment == country.assessment
    assert [e.citations for e in run.evals] == [0, 2]


@pytest.mark.parametrize("text", [
    "Không có Việt Nam trên bản đồ năm 1800.",
    "Không có Việt Nam trên bản đồ này.",
    "Người A nói Việt Nam bị Trung Quốc đóng chiếm.",
    "Bản đồ của nhà xuất bản A có đường lưỡi bò.",
    "Trung Quốc chiếm Hoàng Sa.",
])
def test_specific_maps_and_attributions_do_not_trigger_general_answer(text):
    assert map_topic(text) is None


def review(rows):
    return EvidenceReview(assessments=[
        dict(id=row["id"], quote=row["content"], stance="contradicts",
             basis="independent", origin="Hồ sơ khảo sát") for row in rows
    ], unresolved_conflict=False, opinion=False, attribution_only=False)


def test_recover_more_than_six_omissions():
    sizes = []
    def generate(prompt, data, schema):
        rows = data["sources"]
        sizes.append(len(rows))
        return review(rows[:1] if len(sizes) <= 3 else rows)
    rows = [dict(id=i, content=str(i)) for i in range(1, 16)]
    audit = review_sources(SimpleNamespace(generate=generate), {"sources": rows})
    assert sorted((a.id, a.quote) for a in audit.assessments) == [(i, str(i)) for i in range(1, 16)]
    assert sizes == [6, 6, 3, 4, 4, 4]


def test_counterexample_for_unrelated_negative_claim():
    text = "Trạm A chưa từng ghi nhận tuyết rơi."
    queries = []

    def search(action, **kwargs):
        queries.append(kwargs["query"])
        if "chưa từng" in queries[-1]:
            return []
        return [dict(url="https://archive.example/snow", title="Nhật ký",
                     content="Trạm A ghi nhận tuyết rơi ngày 12 tháng 1.")]

    def generate(prompt, data, schema):
        if schema is Plan:
            return Plan(claims=[Claim(text=text, kind="fact", sensitive=False)])
        if schema is EvidenceReview:
            return review(data["sources"])
        if schema is Grounding:
            assert data["quotes"][0]["quote"].startswith("Trạm A")
            return schema(supported=True, same_subject=True, scope_respected=True)
        return Decision(verdict="false", confidence="medium", contradicting=[1],
                        assessment="Sai. Trạm A từng ghi nhận tuyết rơi.",
                        explanation="Nhật ký ghi nhận tuyết rơi ngày 12 tháng 1 [1].")

    result, = verify(text, False, SimpleNamespace(run=Run(mode="live"), tavily=search,
                                                  generate=generate)).findings
    assert len(queries) == 3 and "chưa từng" not in queries[1]
    assert result.verdict == "false" and result.references[0].counted


@pytest.mark.parametrize("missing", [True, False])
def test_partial_evidence_survives_review_or_decision_failure(missing):
    def generate(prompt, data, schema):
        if schema is EvidenceReview:
            return review([r for r in data["sources"] if not missing or r["title"] == "A"])
        raise VerificationError("private error")
    sources = [Source(url=f"https://{name}.example/", title=name, purpose="event",
                      content=f"Trạm {name} đã ghi nhận tuyết rơi trong tháng này.") for name in "AB"]
    result = decide(Claim(text="Không có tuyết rơi trong tháng này.", kind="fact", sensitive=False),
                    SimpleNamespace(generate=generate), sources, None)
    prepare_answer(result)
    assert result.review_failed and result.verdict == "insufficient_evidence"
    assert "mâu thuẫn" in result.assessment and "gián đoạn" not in result.assessment
    assert result.references[0].quote == sources[0].content and not result.references[0].counted
