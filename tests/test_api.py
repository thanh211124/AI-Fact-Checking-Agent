import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import Settings
from app.reader import translation_source
from app.evidence import EvidenceReview


def audit(quote, stance="supports"):
    return dict(assessments=[dict(id=1, stance=stance, basis="independent", origin="archive",
                                  quote=quote, expertise="specialist", time_fit="matches")],
                unresolved_conflict=False, attribution_only=False, opinion=False)

def facts(*texts):
    return [{"text": t, "kind": "fact", "sensitive": False} for t in texts]


client = TestClient(main.app)
path = "/api/v1/check"
payload = {"text": "Hà Nội là thủ đô Việt Nam."}


@pytest.fixture(autouse=True)
def config(monkeypatch, tmp_path):
    monkeypatch.setattr("app.observability.DSN", None)
    monkeypatch.setattr("app.observability.DB", tmp_path / "runs.sqlite3")
    settings = Settings(_env_file=None, factcheck_mode="demo", tavily_api_key="",
                        llm_api_key="", llm_base_url="https://example.org/v1")
    monkeypatch.setattr(main, "settings", settings)
    return settings


def test_demo():
    assert client.get("/health").json() == {"status": "ok", "mode": "demo"}
    assert client.post(path, json=payload).json()["findings"] == []


@pytest.mark.parametrize("data", [{}, {"text": " "}, {"text": "x" * 12001},
                                  {"url": "file:///tmp"}, {**payload, "url": "https://example.org"}])
def test_invalid(data):
    assert client.post(path, json=data).status_code == 422


def test_missing_keys(config):
    config.factcheck_mode = "live"
    assert client.post(path, json=payload).status_code == 503


def test_local_checks_without_cloud_keys(config):
    config.factcheck_mode = "live"
    response = client.post(path, json={"text":"1+1=2\n1 + 1 = 3\nCơn Mưa Ngang Qua của SOOBIN"})
    assert response.status_code == 200
    assert [r["verdict"] for r in response.json()["findings"]] == ["true","false","false"]


def test_translated_mal_url(monkeypatch, live):
    translated = ("https://myanimelist-net.translate.goog/character/67065/Hachiman_Hikigaya"
                  "?_x_tr_sl=en&_x_tr_tl=vi&_x_tr_hl=vi&_x_tr_pto=tc")
    original = "https://myanimelist.net/character/67065/Hachiman_Hikigaya"

    def tavily(self, action, **kwargs):
        if action == "extract":
            assert kwargs["urls"] == [original]
            return [{"raw_content": "Hachiman Hikigaya"}]
        return []

    monkeypatch.setattr(main.Providers, "tavily", tavily)
    monkeypatch.setattr(main.Providers, "generate",
                        lambda self, prompt, data, schema: schema(claims=facts(data)))
    response = client.post(path, json={"url": translated})
    assert response.status_code == 200
    assert response.json()["source_url"] == original
    assert response.json()["original"] == translated
    assert response.json()["findings"][0]["claim"] == "Hachiman Hikigaya"


def test_translation_keeps_article_parameters():
    assert translation_source("https://a--b-example-org.translate.goog/page?id=a%2Fb&_x_tr_tl=vi#bio") == (
        "https://a-b.example.org/page?id=a%2Fb")
    assert translation_source("https://example-org.translate.goog.other.org/page") is None
    assert translation_source("https://example.org/?_x_tr_tl=vi") is None


@pytest.fixture
def live(monkeypatch):
    settings = Settings(_env_file=None, factcheck_mode="live", tavily_api_key="test",
                        llm_api_key="test", llm_base_url="https://example.org/v1")
    monkeypatch.setattr(main, "settings", settings)


@pytest.mark.parametrize("ids", [[1], [2], [], [0], None])
def test_sources(monkeypatch, live, ids):
    calls = []

    def respond(request):
        calls.append(request.url.path)
        if request.url.path == "/extract":
            return httpx.Response(200, json={"results": [{"raw_content": payload["text"]}]})
        if request.url.path == "/search":
            results = [{"title": "Test", "url": "https://example.net/", "content": payload["text"]}]
            return httpx.Response(200, json={"results": results if ids is not None else []})
        result = {"claims": facts(payload["text"])} if len(calls) == 2 else {
            "verdict": "true", "confidence": "high", "explanation": "Test",
            "supporting": ids, "contradicting": [],
        }
        if len(calls) == 4:
            result = audit(payload["text"])
        return httpx.Response(200, json={"choices": [
            {"message": {"content": json.dumps(result)}}
        ]})

    factory = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: factory(transport=httpx.MockTransport(respond)))
    response = client.post(path, json={"url": "https://example.org/article"})
    assert response.status_code == 200
    assert calls[:3] == ["/extract", "/v1/chat/completions", "/search"]
    finding = response.json()["findings"][0]
    assert finding["verdict"] == ("true" if ids == [1] else "insufficient_evidence")
    assert len(finding["sources"]) == (0 if ids is None else 1)
    if ids != [1]:
        assert finding["confidence"] == "low"
        assert finding["supporting"] == finding["contradicting"] == []
        assert finding["explanation"] != "Test"


@pytest.mark.parametrize("verdict,pro,con", [
    ("true", [], []), ("false", [1], []), ("partially_true", [], [1]),
    ("misleading", [], []), ("true", [1], [1]),
])
def test_preserves_other_claims(monkeypatch, live, verdict, pro, con):
    def generate(self, prompt, data, schema):
        if isinstance(data, str):
            return schema(claims=facts("A", "B", "C"))
        if schema is EvidenceReview:
            return schema(**audit("Excerpt for claim", "contradicts"))
        if data["claim"] == "B":
            return schema(verdict=verdict, confidence="high", explanation="Unsupported",
                          supporting=pro, contradicting=con)
        return schema(verdict="false", confidence="high", explanation="Test", contradicting=[1])

    monkeypatch.setattr(main.Providers, "generate", generate)
    monkeypatch.setattr(main.Providers, "tavily", lambda *args, **kwargs: [
        {"title": "Test", "url": "https://example.org/", "content": "Excerpt for claim"}
    ])
    response = client.post(path, json=payload)
    assert response.status_code == 200
    findings = response.json()["findings"]
    assert [f["verdict"] for f in findings] == ["false", "insufficient_evidence", "false"]
    assert findings[1]["sources"][0]["content"] == "Excerpt for claim"
    assert "Unsupported" not in response.text
    checks = response.json()["run"]["evals"]
    assert checks[1]["citation_check"] == ("invalid" if pro and con else "missing")
    assert checks[0]["cited_hosts"] == 1


@pytest.mark.parametrize("data,status,body,expected", [
    (payload, 401, {"error": "private"}, "khóa API"),
    (payload, 429, {"error": {"code": "insufficient_quota"}}, "Hạn mức API"),
    (payload, 200, {"choices": []}, "tách luận điểm"),
    ({"url": "https://example.org"}, 200, {"results": []}, "không đọc được URL"),
])
def test_provider_errors(monkeypatch, live, data, status, body, expected, caplog):
    def respond(self, *args, **kwargs):
        return httpx.Response(status, json=body)

    monkeypatch.setattr(httpx.Client, "post", respond)
    response = client.request("POST", path, json=data)
    assert response.status_code == 502
    assert expected in response.json()["detail"]
    assert "private" not in response.text
    assert "check_failed" in caplog.text
    assert expected in caplog.text
    assert response.json()["detail"].split()[-1].rstrip(")") in caplog.text
    assert "private" not in caplog.text
    assert next(iter(data.values())) not in caplog.text


@pytest.mark.parametrize("error,status", [(httpx.ReadTimeout, 504), (ValueError, 502)])
def test_safe_diagnostics(monkeypatch, live, caplog, error, status):
    def fail(*args, **kwargs):
        raise error("secret-token")

    monkeypatch.setattr(httpx.Client, "post", fail)
    response = client.request("POST", path, json=payload)
    assert response.status_code == status
    assert "AI tách luận điểm" in caplog.text
    assert "secret-token" not in caplog.text + response.text
    run = response.json()["run"]
    assert run["spans"][0]["status"] == "error"
    assert run["status"] == status
    assert client.get("/api/v1/runs").json()["runs"] == [run]


def test_run_review_and_privacy(monkeypatch, live):
    def respond(self, url, **kwargs):
        if url.endswith("/search"):
            return httpx.Response(200, json={"results": []})
        return httpx.Response(200, json={
            "usage": {"total_tokens": 42},
            "choices": [{"message": {"content": json.dumps({"claims": facts("private-1", "private-2")})}}],
        })

    monkeypatch.setattr(httpx.Client, "post", respond)
    run = client.request("POST", path, json=payload).json()["run"]
    assert [s["claim_number"] for s in run["spans"]] == [None, 1, 1, 2, 2]
    assert run["spans"][0]["tokens"] == 42
    assert run["spans"][0]["http_status"] == 200
    assert run["duration_ms"] >= 0
    history = client.get("/api/v1/runs")
    assert "private" not in history.text and payload["text"] not in history.text
    assert history.json()["summary"]["accuracy"] is None
    endpoint = f"/api/v1/runs/{run['id']}/evals"
    assert client.put(endpoint, json=["false"]).status_code == 422
    assert client.put(endpoint, json=["false", "insufficient_evidence"]).status_code == 200
    assert client.get("/api/v1/runs").json()["summary"]["accuracy"] == 0.5
    assert client.put(endpoint, json=[None, "insufficient_evidence"]).status_code == 200
    assert client.get("/api/v1/runs").json()["summary"]["accuracy"] == 1


def test_history_limit_and_demo_exclusion():
    runs = [main.Run(mode="demo") for _ in range(101)]
    for run in runs:
        run.finish()
    history = client.get("/api/v1/runs").json()
    assert [r["id"] for r in history["runs"]] == [r.id for r in runs[:0:-1]]
    assert history["summary"]["runs"] == 0
    assert history["summary"]["accuracy"] is None


def test_fandom_article(monkeypatch, live):
    def fetch(self, url, **kw):
        assert url == "https://oregairu.fandom.com/api.php"
        assert kw["params"]["page"] == "Hachiman_Hikigaya"
        return httpx.Response(200, request=httpx.Request("GET", url), json={
            "parse": {"title": "Hachiman Hikigaya", "text": {"*":
                "<script>ignored</script><aside>menu</aside><p>Article <b>text</b></p>"}}})

    def generate(self, prompt, data, schema):
        assert data == "Article text"
        return schema(claims=facts(data))

    monkeypatch.setattr(httpx.Client, "get", fetch)
    monkeypatch.setattr(main.Providers, "generate", generate)
    monkeypatch.setattr(main.Providers, "tavily", lambda *args, **kwargs: [])
    response = client.post(path, json={"url":"https://oregairu.fandom.com/wiki/Hachiman_Hikigaya"})
    assert response.json()["read_method"] == "fandom"
    assert response.json()["run"]["spans"][0]["http_status"] == 200


def test_facebook_reader_route(monkeypatch, live):
    def read(target, providers):
        assert target[1] == "122155370876304169"
        return "Only this post"

    def search(self, action, **kwargs):
        assert action == "search"
        assert kwargs["query"].startswith("Only this post")
        return []

    monkeypatch.setattr("app.reader.read_post", read)
    monkeypatch.setattr(main.Providers, "generate",
                        lambda self, prompt, data, schema: schema(claims=facts(data)))
    monkeypatch.setattr(main.Providers, "tavily", search)
    result = client.post(path, json={"url": "https://www.facebook.com/oregairuvietnam/posts/"
                                            "hikigaya-hachiman/122155370876304169/"})
    assert result.status_code == 200
    assert result.json()["read_method"] == "facebook"
    assert result.json()["findings"][0]["claim"] == "Only this post"


@pytest.mark.parametrize("recover", [True, False])
def test_ai_disconnect(monkeypatch, live, recover):
    calls = 0

    def respond(self, url, **kwargs):
        nonlocal calls
        if url.endswith("/search"):
            return httpx.Response(200, json={"results": [
                {"title": "Test", "url": "https://example.org/", "content": "Evidence for claim"}]})
        if "EvidenceReview" in kwargs["json"]["messages"][0]["content"]:
            return httpx.Response(200, json={"choices": [{"message": {
                "content": json.dumps(audit("Evidence for claim"))}}]})
        calls += 1
        if calls == 3 or (calls == 4 and not recover):
            raise httpx.ReadError("private-message")
        result = {"claims": facts("A", "B")} if calls == 1 else {
            "verdict": "true", "supporting": [1], "confidence": "high", "explanation": "OK"}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(result)}}]})

    monkeypatch.setattr(httpx.Client, "post", respond)
    monkeypatch.setattr("app.providers.sleep", lambda _: None)
    response = client.request("POST", path, json=payload)
    assert response.status_code == 200
    assert "private-message" not in response.text
    data = response.json()
    assert calls == 4
    assert data["pending"] == []
    assert bool(data["warning"]) != recover
    assert len(data["findings"]) == 2
    second = data["findings"][1]
    assert second["claim"] == "B" and second["assessment"]
    assert second["verdict"] == ("true" if recover else "insufficient_evidence")
    assert second["review_failed"] != recover
    assert data["run"]["spans"][-2]["status"] == "error"
    assert client.get("/api/v1/runs").json()["summary"]["completed"] == int(recover)


@pytest.mark.parametrize("raw,method", [("Full article", "indexed"), (None, "excerpt")])
def test_extract_error_fallback(monkeypatch, live, raw, method):
    target = "https://example.org/page"

    def respond(self, url, **kwargs):
        if url.endswith("/extract"):
            return httpx.Response(400)
        if "include_domains" in kwargs["json"]:
            return httpx.Response(200, json={"results": [
                {"url": target+"/other", "content": "Wrong"},
                {"url": target, "content": "Excerpt", "raw_content": raw},
            ]})
        return httpx.Response(200, json={"results": []})

    def generate(self, prompt, data, schema):
        assert data == (raw or "Excerpt")
        return schema(claims=facts(data))

    monkeypatch.setattr(httpx.Client, "post", respond)
    monkeypatch.setattr(main.Providers, "generate", generate)
    response = client.request("POST", path, json={"url":target})
    assert response.status_code == 200
    assert response.json()["read_method"] == method
    assert response.json()["run"]["spans"][0]["status"] == "error"
