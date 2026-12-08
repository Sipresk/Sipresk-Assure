"""The remote (OpenAI-compatible) path of the LLM gateway, against a fake server."""
import json

import httpx
import pytest

from app.config import Settings
from app.llm import LLMGateway, LLMUnavailable
from app.privacy import PrivacyGuard


def fake_server(answer):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append(body)
        content = answer(body["messages"][1]["content"], len(calls))
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})
    return httpx.Client(transport=httpx.MockTransport(handler)), calls


def gw(client, **kw):
    s = Settings(llm_mode="remote", llm_base_url="http://vllm.test/v1", llm_samples=3, llm_retries=1, **kw)
    return LLMGateway(PrivacyGuard("k" * 32, "t"), s, client=client)


def test_remote_answers_are_normalized_and_voted():
    answers = ['```json\n{"verdict": "Met", "reason": "ok", "missing": []}\n```',
               '<think>hmm</think>{"verdict": "partially met", "reason": "x", "missing": ["a"]}',
               '{"verdict": "met", "reason": "ok", "missing": []}']
    client, calls = fake_server(lambda text, n: answers[n - 1])
    a = gw(client).judge_evidence("The evidence must mention notice.", "Notice: an automated system is used.")
    assert a.value["verdict"] == "met" and a.confidence == 0.67
    assert [c["temperature"] for c in calls] == [0.0, 0.7, 0.7]
    assert calls[0]["response_format"] == {"type": "json_object"}


def test_remote_sees_tokens_not_personal_data():
    client, calls = fake_server(lambda text, n: '{"verdict": "unable", "reason": "r", "missing": []}')
    gw(client).judge_evidence("Rubric.", "Contact Mr. Jean Roy at jean.roy@example.gc.ca about the training.")
    sent = calls[0]["messages"][1]["content"]
    assert "jean.roy@example.gc.ca" not in sent and "[EMAIL_" in sent


def test_remote_extraction_fields():
    client, _ = fake_server(lambda text, n: '{"obligation": "o", "min_level": "II", "languages": ["English", "fr"], '
                                            '"threshold": "0.85", "genai_only": "false"}')
    v = gw(client).extract_requirement("6.3.7. Peer review. ...").value
    assert (v["min_level"], v["languages"], v["threshold"], v["genai_only"]) == (2, ["en", "fr"], 0.85, False)


def test_bad_answers_raise_unavailable():
    client, calls = fake_server(lambda text, n: "I cannot answer that.")
    with pytest.raises(LLMUnavailable):
        gw(client).judge_evidence("Rubric.", "Some evidence text that is long enough.")
    assert len(calls) == 6  # 3 samples x (1 try + 1 retry)


def test_model_choice(client):
    from conftest import H
    r = client.get("/llm", headers=H("auditor")).json()
    assert r["selected"] == "8b" and {"8b", "qwen14b", "qwen32b"} <= {m["key"] for m in r["models"]}
    assert client.post("/llm", json={"model": "qwen14b"}, headers=H("admin")).status_code == 403
    assert client.post("/llm", json={"model": "nope"}, headers=H("platform")).status_code == 422
    r = client.post("/llm", json={"model": "qwen14b"}, headers=H("platform")).json()
    assert r["model"] == "Qwen/Qwen2.5-14B-Instruct"
    assert client.get("/llm", headers=H("auditor")).json()["selected"] == "qwen14b"
    from app.llm import models
    assert models.active(Settings(llm_mode="remote"))[1].endswith(":8003/v1")
    assert any(e["action"] == "AI model changed" for e in client.get("/audit", headers=H("auditor")).json())
    client.post("/llm", json={"model": "8b"}, headers=H("platform"))


def test_hosted_presets_resolve(monkeypatch):
    from app.llm import models
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k-test")
    monkeypatch.setenv("AIGOV_OPENAI_MODEL", "gpt-x")
    c = models.resolve("claude")
    assert c["hosted"] and c["base_url"].startswith("https://api.anthropic.com") and models.api_key(c) == "k-test"
    assert models.reachable(c) is True
    o = models.resolve("openai")
    assert o["model"] == "gpt-x" and o["max_classification"] == "UNCLASSIFIED"
