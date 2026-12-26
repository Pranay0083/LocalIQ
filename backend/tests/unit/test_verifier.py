"""Unit tests for the verifier, the trust gate between collectors and the scorer."""
from app.agents.verifier import verify


def fact(**overrides):
    base = {"key": "k", "module": "safety_day", "label": "Incidents", "value": 2,
            "source_type": "media", "source_name": "Example News",
            "source_url": "https://news.example.com/a"}
    return {**base, **overrides}


def test_media_fact_without_url_is_dropped():
    result = verify([fact(source_url=None)], set())
    assert result["stats"] == {"in": 1, "kept": 0, "dropped": 1, "disputed": 0}
    assert "not traceable" in result["dropped"][0]["drop_reason"]


def test_non_http_url_is_dropped():
    assert verify([fact(source_url="javascript:alert(1)")], set())["stats"]["dropped"] == 1


def test_computed_fact_needs_no_url():
    result = verify([fact(source_type="computed", source_url=None)], set())
    assert result["stats"]["kept"] == 1
    assert "k" in result["scored_facts"]


def test_url_not_among_opened_pages_is_downgraded():
    result = verify([fact()], {"https://other.example.org/page"})
    kept = result["facts"][0]
    assert kept["confidence"] == "low"
    assert "not among the pages it opened" in kept["note"]


def test_official_claim_off_a_government_domain_is_reclassified():
    result = verify([fact(source_type="official")], set())
    assert result["facts"][0]["source_type"] == "media"


def test_official_claim_on_a_government_domain_stays_official():
    result = verify([fact(source_type="official", source_url="https://bbmp.gov.in/notice")], set())
    assert result["facts"][0]["source_type"] == "official"


def test_unverified_community_claim_is_shown_but_not_scored():
    result = verify([fact(source_type="community_unverified", source_url=None)], set())
    assert "k" in result["all_facts"]
    assert "k" not in result["scored_facts"]


def test_community_vs_official_contradiction_becomes_a_dispute():
    community = fact(key="community_water_hours", module="water", source_type="computed",
                     value="Water cut for 3 days, tanker every week")
    official = fact(key="water_supply", module="water", source_type="official",
                    source_url="https://bwssb.gov.in/status", value="Normal supply, no disruption")
    disputes = verify([community, official], set())["disputes"]
    assert len(disputes) == 1
    assert disputes[0]["module"] == "water"
    assert disputes[0]["status"] == "disputed"
