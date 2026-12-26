"""Unit tests for runs without API keys: no doomed network calls, honest labels, no leaked secrets."""
import asyncio
import httpx
import pytest

from app.agents import collectors, graph
from app.config import settings
from app.services.llm import describe_model, groq_provider, llm_configured
from app.services.redact import describe_error, redact

LOC = {"slug": "indiranagar", "name": "Indiranagar", "lat": 12.9784, "lon": 77.6408}
SECRET = "abc123SECRETkey"


def _forbid_network(*_args, **_kwargs):
    raise AssertionError("a network call was made")


class TestRunCostModelLabel:
    def test_names_the_models_that_were_billed(self):
        assert describe_model(["openai/gpt-oss-20b", "openai/gpt-oss-120b"], True) == \
            "openai/gpt-oss-20b, openai/gpt-oss-120b"

    def test_no_key_says_so(self):
        assert describe_model([], False) == "none (no LLM key configured)"

    def test_configured_but_no_metered_call_means_the_calls_failed(self):
        assert describe_model([], True) == "none (every LLM call failed this run)"

    def test_a_run_is_never_labelled_as_a_cache_hit(self):
        for configured in (True, False):
            assert "cache" not in describe_model([], configured)

    def test_llm_configured_follows_the_active_route(self, monkeypatch):
        monkeypatch.setattr(settings, "llm_provider", "groq")
        monkeypatch.setattr(settings, "groq_api_key", "")
        monkeypatch.setattr(settings, "openai_api_key", "")
        from app.services.llm import compat_provider
        monkeypatch.setattr(compat_provider, "IS_LOCAL", False)
        assert llm_configured() is False
        monkeypatch.setattr(settings, "groq_api_key", "gsk_test")
        assert llm_configured() is True
        monkeypatch.setattr(settings, "llm_provider", "openai")
        assert llm_configured() is False
        monkeypatch.setattr(settings, "openai_api_key", "sk-test")
        assert llm_configured() is True


class TestAirCollector:
    def test_no_key_skips_without_a_network_call(self, monkeypatch):
        monkeypatch.setattr(settings, "openweather_key", "")
        monkeypatch.setattr(collectors.air_svc, "fetch_air", _forbid_network)
        result = asyncio.run(collectors.collect_air(LOC))
        assert result["ok"] is False
        assert result["skipped"] is True
        assert result["error"] == collectors.AIR_SKIPPED

    def test_http_error_never_exposes_the_key_or_url(self, monkeypatch):
        url = f"http://api.openweathermap.org/data/2.5/air_pollution?lat=1&lon=2&appid={SECRET}"

        async def unauthorized(*_args):
            request = httpx.Request("GET", url)
            raise httpx.HTTPStatusError(f"Client error '401 Unauthorized' for url '{url}'",
                                        request=request, response=httpx.Response(401, request=request))

        monkeypatch.setattr(settings, "openweather_key", SECRET)
        monkeypatch.setattr(collectors.air_svc, "fetch_air", unauthorized)
        result = asyncio.run(collectors.collect_air(LOC))
        assert result["error"] == "OpenWeather returned HTTP 401"
        assert SECRET not in result["error"] and "http" not in result["error"]

    def test_trace_records_skipped_not_a_raw_error(self, monkeypatch):
        events = []

        async def capture(job_id, agent, message, status="running", meta=None):
            events.append((agent, status, message))

        monkeypatch.setattr(settings, "openweather_key", "")
        monkeypatch.setattr(graph, "emit", capture)
        out = asyncio.run(graph.node_air({"job_id": "j", "locality": LOC, "stale": ["air"]}))
        assert out == {}  # no air layer, so the report shows it as missing
        assert len(events) == 1  # no "Querying OpenWeather" line for a call that never happens
        agent, status, message = events[0]
        assert agent == "collector:air" and status == "skipped"
        assert "OPENWEATHER_API_KEY" in message and "http" not in message


class TestGroqWithoutKey:
    def test_chat_and_search_skip_the_network(self, monkeypatch):
        monkeypatch.setattr(settings, "groq_api_key", "")
        monkeypatch.setattr(groq_provider._client.chat.completions, "create", _forbid_network)
        content, error = asyncio.run(groq_provider.chat("sys", "prompt", 100))
        assert content is None and "GROQ_API_KEY" in str(error)
        result = asyncio.run(groq_provider.web_search("instruction", "sys"))
        assert result["ok"] is False and result["error"] == groq_provider.NOT_CONFIGURED

    def test_stream_refuses_without_key(self, monkeypatch):
        monkeypatch.setattr(settings, "groq_api_key", "")

        async def drain():
            return [d async for d in groq_provider.stream("sys", "prompt", 100)]

        with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
            asyncio.run(drain())


class TestRedact:
    def test_secret_query_params_are_masked(self):
        text = f"GET https://x.test/a?lat=1&appid={SECRET}&api_key={SECRET}&token={SECRET}"
        cleaned = redact(text)
        assert SECRET not in cleaned
        assert "lat=1" in cleaned and cleaned.count("[redacted]") == 3

    def test_bearer_tokens_and_provider_prefixes_are_masked(self):
        cleaned = redact("Authorization: Bearer eyJhbGciOi.payload and key gsk_ABCDEF123456 sk-XYZ7890abc")
        assert "eyJhbGciOi" not in cleaned and "ABCDEF123456" not in cleaned and "XYZ7890abc" not in cleaned

    def test_plain_text_is_untouched(self):
        assert redact("All Overpass mirrors failed (HTTP 504)") == "All Overpass mirrors failed (HTTP 504)"

    def test_describe_error_types(self):
        request = httpx.Request("GET", f"https://x.test/?appid={SECRET}")
        assert describe_error(httpx.ReadTimeout("slow", request=request), "Svc") == "Svc timed out"
        assert describe_error(httpx.ConnectError("down", request=request), "Svc") == \
            "Svc unreachable (ConnectError)"
        assert describe_error(ValueError(SECRET), "Svc") == "Svc failed (ValueError)"
