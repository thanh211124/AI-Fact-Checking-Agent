from types import SimpleNamespace

import pytest

from app.agent import Decision, Plan, verify, review_sources
from app.evidence import EvidenceReview, FollowUp
from app.observability import Run, summarize
from app.providers import VerificationError


def simulate(*, speaker="A", kind="allegation", change=None, verdict="true", sensitive=False,
             failed_search=None):
    claim = f"{speaker} đưa ra một thông báo về sự việc."
    run = Run(mode="live")
    searches = []
    records = [
        {"url": "https://a.news.example.com/1", "title": "Record",
         "content": "The original document records the event and the exact time."},
        {"url": "https://press.example.org/2", "title": "Investigation",
         "content": "Separate field observations confirmed the location and date."},
    ]
    assessments = [
        {"id": i, "basis": "primary" if i == 1 else "independent",
         "origin": str(i), "quote": row["content"], "provenance": row["content"][:22],
         "stance": "supports" if verdict == "true" else "contradicts"}
        for i, row in enumerate(records, 1)
    ]
    audit = dict(assessments=assessments, unresolved_conflict=False, opinion=False,
                 attribution_only=kind == "attribution")
    if change:
        change(records, audit)
    assessments[:] = [a for a in assessments if a["id"] <= len(records)]

    def search(action, query, **kwargs):
        searches.append(query)
        if kwargs.get("purpose") == failed_search:
            raise VerificationError("Search failed")
        return records

    def generate(prompt, data, schema):
        if schema is Plan:
            return Plan(claims=[dict(text=claim, kind=kind, sensitive=sensitive)])
        if schema is FollowUp:
            return FollowUp(original="source", counter="correction", critique="critique", response="reply")
        if schema is EvidenceReview:
            assert "verdict" not in data
            return EvidenceReview(**audit)
        assert schema is Decision
        ids = list(range(1, len(records)+1))
        return Decision(verdict=verdict, confidence="high", explanation="Unsupported certainty",
                        supporting=ids if verdict == "true" else [],
                        contradicting=ids if verdict == "false" else [])

    providers = SimpleNamespace(run=run, tavily=search, generate=generate)
    report = verify(claim, False, providers)
    return report.findings[0], report.run, searches


@pytest.mark.parametrize("change", [
    lambda rows, audit: rows.pop(),
    lambda rows, audit: rows[1].update(url="https://b.example.com/2"),
    lambda rows, audit: audit["assessments"][1].update(origin="1"),
    lambda rows, audit: audit["assessments"][1].update(basis="reprint"),
    lambda rows, audit: audit["assessments"][0].update(basis="party"),
    lambda rows, audit: audit["assessments"][0].update(basis="independent"),
    lambda rows, audit: audit["assessments"][1].update(quote="Invented sentence outside the source"),
    lambda rows, audit: audit["assessments"][1].update(stance="contradicts"),
    lambda rows, audit: audit.update(unresolved_conflict=True),
    lambda rows, audit: audit.update(attribution_only=True),
    lambda rows, audit: audit["assessments"].pop(),
    lambda rows, audit: (rows[1].update(content=rows[0]["content"]),
                         audit["assessments"][1].update(quote=rows[0]["content"])),
])
def test_insufficient_evidence_overrides_model(change):
    result, run, searches = simulate(change=change)
    assert len(set(searches)) in {5, 6}
    assert result.verdict == "insufficient_evidence" and result.confidence == "low"
    assert not result.supporting and not result.contradicting
    assert "Unsupported certainty" not in result.explanation
    assert run.evals[0].adjusted


@pytest.mark.parametrize("verdict", ["true", "false"])
@pytest.mark.parametrize("kind", ["attribution", "allegation"])
def test_symmetric_rules_for_opposing_speakers(kind, verdict):
    for speaker in ["Cơ quan nhà nước", "Tổ chức đối lập"]:
        result, run, _ = simulate(speaker=speaker, kind=kind, verdict=verdict)
        assert result.kind == kind
        assert result.verdict == verdict and result.confidence == "medium"
        assert run.evals[0].qualifying == 2
        weak, _, _ = simulate(speaker=speaker, kind=kind, verdict=verdict,
                              change=lambda rows, audit: rows.pop())
        assert weak.verdict == "insufficient_evidence"


def test_opinion_does_not_trigger_search():
    result, _, queries = simulate(kind="opinion")
    assert not queries and result.verdict == "unverifiable"


def test_single_source_cannot_be_high_even_for_ordinary_fact():
    result, _, searches = simulate(kind="fact", change=lambda rows, audit: rows.pop())
    assert len(searches) == 1 and result.verdict == "true"
    assert result.confidence == "medium"


def test_sensitive_keywords_and_summary():
    result, run, _ = simulate(kind="fact", speaker="Chính phủ")
    assert result.sensitive and result.confidence == "medium"
    run.evals[0].expected = "false"
    _, uncertain, _ = simulate(change=lambda rows, audit: audit.update(unresolved_conflict=True))
    uncertain.evals[0].expected = "insufficient_evidence"
    summary = summarize([run, uncertain])
    assert summary["false_positives"] == summary["negative_labels"] == 1
    assert summary["confidence_groups"]["medium"] == {"total": 1, "correct": 0}
    assert summary["abstained"] == summary["correct_abstentions"] == 1
    assert summary["sensitive"] == summary["reviewed"] == 2
    assert summary["conflicts"] == 1


def add_views(records, audit):
    for role, content in [
        ("critique", "The poll design is not representative of public opinion."),
        ("response", "The spokesperson objected to the criteria for nomination."),
    ]:
        records.append({"url": f"https://{role}.org/", "title": role, "content": content})
        audit["assessments"].append(dict(id=len(records), basis="party", origin=role,
                                         stance=role, quote=content))


def test_critique_and_reply_do_not_decide_event():
    result, run, searches = simulate(change=add_views)
    assert searches[1:] == ["source", "correction", "critique", "reply"]
    assert result.verdict == "true" and not result.conflict
    assert result.supporting == [1, 2] and not result.contradicting
    assert result.coverage.groups == {"supports": 2, "contradicts": 0, "critique": 1,
                                      "response": 1, "context": 0}
    assert result.coverage.perspectives == 3
    assert result.coverage.evidence == "sufficient"
    assert run.evals[0].coverage == result.coverage
    assert "correction" not in run.model_dump_json()


def test_conflicting_evidence_visible_when_abstaining():
    def conflict(records, audit):
        add_views(records, audit)
        audit["assessments"][1]["stance"] = "contradicts"

    result, _, _ = simulate(change=conflict)
    assert result.verdict == "insufficient_evidence"
    assert result.coverage.perspectives == 4
    assert result.coverage.evidence == "conflicting"
    assert result.coverage.groups["contradicts"] == 1


def test_unmatched_quotes_and_empty_groups():
    def missing(records, audit):
        add_views(records, audit)
        audit["assessments"][2]["quote"] = "Invented quotation"
        audit["assessments"][3]["stance"] = "context"

    result, _, _ = simulate(change=missing)
    assert result.coverage.perspectives == 1
    assert result.coverage.groups["critique"] == result.coverage.groups["response"] == 0
    assert result.coverage.groups["context"] == 2


def test_search_failure_is_reported_separately():
    result, _, _ = simulate(failed_search="critique")
    assert result.searches[3].failed and result.coverage.search_failures == 1
    assert result.coverage.evidence == "incomplete"
    assert result.searches[-1].returned == 2 and result.searches[-1].added == 0


def test_insufficient_verdict_keeps_criticism():
    result, _, _ = simulate(change=add_views, verdict="insufficient_evidence")
    assert result.coverage.groups["critique"] == 1
    assert result.coverage.evidence == "insufficient"


@pytest.mark.parametrize("fail", [False, True])
def test_review_retries_only_unclassified_ids(fail):
    requests = []

    def generate(prompt, data, schema):
        requests.append([item["id"] for item in data["sources"]])
        if fail and len(requests) == 2:
            raise VerificationError("unavailable")
        return schema(assessments=[dict(id=1, basis="party", origin="A",
                                       stance="response", quote="An official response")],
                      unresolved_conflict=False, attribution_only=False, opinion=False)

    result = review_sources(SimpleNamespace(generate=generate), {"sources": [{"id":1}, {"id":2}]})
    assert requests == [[1, 2], [1]]
    assert [a.id for a in result.assessments] == ([1] if fail else [1, 2])


def test_large_review_restores_global_ids():
    def generate(prompt, data, schema):
        assert len(data["sources"]) <= 6
        return schema(assessments=[
            dict(id=row["id"], basis="independent", origin="News", stance="supports", quote=row["content"])
            for row in data["sources"]], unresolved_conflict=False, attribution_only=False, opinion=False)

    rows = [{"id": n, "content": f"Original source {n}"} for n in range(1, 18)]
    result = review_sources(SimpleNamespace(generate=generate), {"sources": rows})
    assert [(a.id, a.quote) for a in result.assessments] == [(r["id"], r["content"]) for r in rows]
