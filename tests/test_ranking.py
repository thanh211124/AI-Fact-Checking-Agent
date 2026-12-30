from types import SimpleNamespace

from app.agent import Decision, Plan, evaluate, prepare_answer, verify
from app.observability import Run
from app.evidence import Claim, EvidenceReview, SearchScope
from app.ranking import collect, rank_evidence, shortlist


def test_itinerary_does_not_establish_intent():
    scope = SearchScope(purpose="event", query="mục đích chuyến đi")
    pool = {}
    collect(pool, scope, [row(1, "Nhật ký cảng số 123. Tàu rời bến vào ngày được ghi trong sổ.")], scope.query)
    source = next(iter(pool.values()))
    review = EvidenceReview(assessments=[dict(
        id=1, stance="supports", basis="primary", origin="Sổ cảng",
        quote="Tàu rời bến vào ngày được ghi trong sổ.", provenance="Nhật ký cảng số 123"
    )], unresolved_conflict=False, opinion=False, attribution_only=False)
    assert not rank_evidence([source], review, None, motive=True)
    assert "ý định" in source.reason


def test_report_separates_journey_from_motive():
    def generate(prompt, data, schema):
        if schema is Plan:
            return Plan(claims=[Claim(text=t, kind="fact", sensitive=False) for t in
                                ["Người đó ra đi", "Mục đích chuyến đi là tìm đường cứu nước"]])
        if schema is EvidenceReview:
            return schema(assessments=[dict(id=1, stance="supports", basis="independent",
                          origin="Sổ cảng", quote="Hồ sơ ghi nhận chuyến đi")],
                          opinion=False, unresolved_conflict=False, attribution_only=False)
        return Decision(verdict="true", confidence="high", supporting=[1], explanation="Overreach")

    providers = SimpleNamespace(generate=generate, run=Run(mode="live"),
                                tavily=lambda *args, **kw: [row(1, "Hồ sơ ghi nhận chuyến đi")])
    fact, motive = verify("Một chuyến đi", False, providers).findings
    assert fact.verdict == "true" and "Overreach" not in fact.explanation
    assert motive.motive and motive.verdict == "insufficient_evidence"


def row(index, content, score=0.5):
    return {"url": f"https://archive{index}.org/page", "title": "Tư liệu lịch sử",
            "content": content, "score": score}


def test_answer_uses_original_ids_and_rejects_unapproved_citations():
    from app.agent import Finding
    from app.ranking import Source

    quote = "Tư liệu ghi nhận hành trình."
    sources = [Source(**row(i, quote, score=52), purpose="event", quote=quote,
                      perspective="supports", counted=i == 2) for i in (1, 2)]
    finding = Finding(claim="Hành trình", sources=sources, supporting=[2],
                      verdict="true", confidence="medium", citation_check="valid",
                      assessment="Theo bài khác [1]", explanation="Theo nguồn bịa [9]")
    prepare_answer(finding)
    assert "bài khác" not in finding.assessment
    assert "[2]" in finding.explanation and "[9]" not in finding.explanation
    assert [r.id for r in finding.references] == [2]
    assert finding.references[0].url == sources[1].url


def test_hundred_candidates_selection_and_duplicates():
    records = [row(n, "Một bản tin được đăng lại nhiều lần", 0.5) for n in range(99)]
    records.append(row(99, "Sổ hành trình và hồ sơ đăng kiểm ghi ngày rời cảng", 0.95))
    scope = SearchScope(purpose="event", query="hành trình")
    pool = {}
    collect(pool, scope, records, scope.query)
    selected, excluded = shortlist(pool, 6)
    assert len(pool) == 100 and len(excluded) == 98
    assert selected[0].url.host == "archive99.org"
    assert all("#2" in e.reason for e in excluded)


def test_raw_passage_and_tracking_parameters():
    first = row(1, "Giới thiệu", 0.95)
    first["raw_content"] = "mục lục " * 800 + "Nhật ký hành trình qua cảng Singapore."
    duplicate = dict(first, url=first["url"] + "?utm_source=ad#section")
    different = dict(first, url=first["url"] + "?id=2")
    scope = SearchScope(purpose="original", query="Nhật ký Singapore")
    pool = {}
    collect(pool, scope, [first, duplicate, different, {}, None], scope.query)
    assert (scope.returned, scope.duplicates, scope.added, scope.unusable) == (5, 1, 2, 2)
    source = next(iter(pool.values()))
    assert source.from_page and "Singapore" in source.content and len(source.content) <= 2000


def test_prefer_document_over_high_relevance_reprint():
    scope = SearchScope(purpose="event", query="tàu rời cảng")
    pool = {}
    collect(pool, scope, [row(1, "Bản tin thuật lại việc tàu rời cảng", 1),
                          row(2, "Sổ số 123 lưu ở kho tàu. Ngày tàu rời cảng được ghi rõ.", 0.6),
                          row(3, "Theo tư liệu, hành trình bắt đầu tại Sài Gòn.", 0.9)], scope.query)
    sources = list(pool.values())
    records = [dict(id=i, stance="supports", basis=basis, origin="Sổ số 123", quote=s.content,
                    expertise="specialist", time_fit="matches") for i, (s, basis) in
               enumerate(zip(sources, ["reprint", "primary", "independent"]), 1)]
    records[1]["provenance"] = "Sổ số 123 lưu ở kho tàu"
    review = EvidenceReview(assessments=records, opinion=False, attribution_only=False,
                            unresolved_conflict=False)
    assert [a.id for a in rank_evidence(sources, review, None)] == [2]
    assert sources[1].score > sources[0].score and "#2" in sources[2].reason
    assert all(s.score == sum(s.points.values()) <= 100 for s in sources)


def test_retry_when_primary_has_no_provenance():
    def search(action, purpose, **kwargs):
        assert kwargs["include_raw_content"] == "text"
        if purpose == "gap":
            return [row(2, "Tư liệu nghiên cứu độc lập xác nhận hành trình.")]
        return [row(1, "Tin tóm tắt về lịch sử hành trình.")]

    def generate(prompt, data, schema):
        if schema is EvidenceReview:
            records = [dict(id=s["id"], stance="supports", origin=s["title"],
                            basis="primary" if s["id"] == 1 else "independent",
                            quote=s["content"]) for s in data["sources"]]
            return schema(assessments=records, opinion=False, unresolved_conflict=False,
                          attribution_only=False)
        assert schema is Decision
        return schema(verdict="true", explanation="test", confidence="high",
                      supporting=[data["sources"][0]["id"]])

    finding = evaluate(Claim(text="hành trình", kind="fact", sensitive=False),
                       SimpleNamespace(tavily=search, generate=generate))
    assert [s.purpose for s in finding.searches] == ["event", "gap"]
    assert finding.supporting == [2] and finding.confidence == "medium"
    assert finding.sources[0].basis == "unclear"
