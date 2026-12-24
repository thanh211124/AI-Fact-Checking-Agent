import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import Settings

client = TestClient(main.app)
path = "/api/v1/check"
payload = {"text": "Hà Nội là thủ đô Việt Nam."}


@pytest.fixture(autouse=True)
def config(monkeypatch, tmp_path):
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
            results = [{"title": "Test", "url": "https://example.org/", "content": payload["text"]}]
            return httpx.Response(200, json={"results": results if ids is not None else []})
        result = {"claims": [payload["text"]]} if len(calls) == 2 else {
            "verdict": "true", "confidence": "high", "explanation": "Test",
            "supporting": ids, "contradicting": [],
        }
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
            return schema(claims=["A", "B", "C"])
        if data["claim"] == "B":
            return schema(verdict=verdict, confidence="high", explanation="Unsupported",
                          supporting=pro, contradicting=con)
        return schema(verdict="false", confidence="high", explanation="Test", contradicting=[1])

    monkeypatch.setattr(main.Providers, "generate", generate)
    monkeypatch.setattr(main.Providers, "tavily", lambda *args, **kwargs: [
        {"title": "Test", "url": "https://example.org/", "content": "Excerpt"}
    ])
    response = client.post(path, json=payload)
    assert response.status_code == 200
    findings = response.json()["findings"]
    assert [f["verdict"] for f in findings] == ["false", "insufficient_evidence", "false"]
    assert findings[1]["sources"][0]["content"] == "Excerpt"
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
            "choices": [{"message": {"content": json.dumps({"claims": ["private-1", "private-2"]})}}],
        })

    monkeypatch.setattr(httpx.Client, "post", respond)
    run = client.request("POST", path, json=payload).json()["run"]
    assert [s["claim_number"] for s in run["spans"]] == [None, 1, 2]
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
