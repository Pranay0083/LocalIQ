"""Unit tests for small pure helpers: citations, JSON extraction, PII scrubbing, locality lookup."""
from app.agents.presenter import _citations
from app.agents.scorer import blend, clamp
from app.localities import BANGALORE, BY_SLUG, find_locality, search_localities
from app.routers.community import scrub_pii
from app.services.llm import extract_json


class TestCitations:
    def test_only_the_modules_own_facts_are_cited(self):
        facts = [
            {"module": "parks", "label": "Parks within 1 km", "value": 7, "unit": "count",
             "source_type": "computed", "source_name": "OpenStreetMap"},
            {"module": "food", "label": "Restaurants", "value": 40, "source_type": "computed",
             "source_name": "OpenStreetMap"},
        ]
        cited = _citations("parks", facts)
        assert len(cited) == 1
        assert cited[0]["label"] == "Parks within 1 km"
        assert cited[0]["source_name"] == "OpenStreetMap"
        assert cited[0]["source_url"] is None

    def test_citation_keeps_the_source_url(self):
        facts = [{"module": "safety_day", "label": "Incidents", "source_type": "media",
                  "source_name": "Example News", "source_url": "https://news.example.com/a"}]
        assert _citations("safety_day", facts)[0]["source_url"] == "https://news.example.com/a"


class TestExtractJson:
    def test_plain_and_fenced(self):
        assert extract_json('{"a": 1}') == {"a": 1}
        assert extract_json('Here you go:\n```json\n{"a": [1, 2]}\n```') == {"a": [1, 2]}

    def test_trailing_prose_is_ignored(self):
        assert extract_json('{"ok": true} hope that helps!') == {"ok": True}

    def test_no_json_gives_none(self):
        assert extract_json("") is None
        assert extract_json("no structured data here") is None


class TestScorerHelpers:
    def test_blend_skips_missing_parts_and_reports_coverage(self):
        assert blend([(80, 1), (None, 1)]) == (80.0, 0.5)
        assert blend([(None, 1)]) == (None, 0.0)

    def test_clamp(self):
        assert clamp(None) is None
        assert clamp(-5) == 0.0
        assert clamp(140) == 100.0


def test_scrub_pii_removes_phone_and_email():
    cleaned, hits = scrub_pii("Call 9876543210 or mail me at a.b@example.com")
    assert hits == 2
    assert "9876543210" not in cleaned
    assert "example.com" not in cleaned


class TestLocalities:
    def test_registry_has_34_unique_localities(self):
        assert len(BANGALORE) == 34
        assert len(BY_SLUG) == 34

    def test_lookup_by_slug_pincode_and_name(self):
        assert find_locality("indiranagar")["slug"] == "indiranagar"
        assert find_locality("560034")["slug"] == "koramangala-4th-block"
        assert find_locality("HSR Layout")["slug"] == "hsr-layout"
        assert find_locality("") is None

    def test_search_puts_prefix_matches_first(self):
        results = search_localities("kora")
        assert results and all("koramangala" in r["slug"] for r in results[:2])
