"""Unit tests for the scoring rubric: pure arithmetic, no database, no network, no LLM."""
import pytest

from app.rubric import (ALWAYS_INCLUDE, BASELINE_WEIGHTS, MODULES, PERSONAS, aqi_to_score,
                        composite, cpcb_band, distance_score, saturating, select_modules)


class TestSaturating:
    def test_zero_and_negative_counts_score_zero(self):
        assert saturating(0, 10) == 0.0
        assert saturating(-3, 10) == 0.0

    def test_count_equal_to_k_lands_near_63(self):
        assert saturating(10, 10) == 63.2

    def test_diminishing_returns_but_never_exceeds_100(self):
        assert saturating(5, 10) < saturating(10, 10) < saturating(50, 10) <= 100.0


class TestDistanceScore:
    def test_missing_distance_stays_missing(self):
        assert distance_score(None, 800, 4000) is None

    def test_bands_and_linear_middle(self):
        assert distance_score(500, 800, 4000) == 100.0
        assert distance_score(4000, 800, 4000) == 0.0
        assert distance_score(2400, 800, 4000) == 50.0


class TestAir:
    @pytest.mark.parametrize("aqi, band", [(0, "Good"), (50, "Good"), (51, "Satisfactory"),
                                           (150, "Moderate"), (250, "Poor"), (350, "Very Poor"),
                                           (450, "Severe")])
    def test_cpcb_band_boundaries(self, aqi, band):
        assert cpcb_band(aqi)["band"] == band

    def test_aqi_score_is_anchored_to_band_edges(self):
        assert aqi_to_score(None) is None
        assert aqi_to_score(0) == 100.0
        assert aqi_to_score(50) == 85.0
        assert aqi_to_score(500) == 0.0

    def test_aqi_score_falls_as_pollution_rises(self):
        scores = [aqi_to_score(a) for a in (20, 80, 150, 250, 350, 450)]
        assert scores == sorted(scores, reverse=True)


class TestComposite:
    def test_missing_modules_are_skipped_not_averaged_in(self):
        scores = {"food": {"score": 80}, "parks": {"score": None}}
        result = composite(scores, {"food": 1, "parks": 1})
        assert result["score"] == 80
        assert result["modules_scored"] == 1
        assert result["coverage"] == 50

    def test_zero_weight_modules_do_not_count(self):
        scores = {"food": {"score": 80}, "schools": {"score": 10}}
        assert composite(scores, {"food": 2, "schools": 0})["score"] == 80

    def test_no_data_gives_no_score(self):
        result = composite({"food": {"score": None}}, {"food": 3})
        assert result["score"] is None
        assert result["confidence"] == "none"

    def test_weighted_mean_and_confidence(self):
        scores = {"food": {"score": 90}, "parks": {"score": 30}}
        result = composite(scores, {"food": 2, "parks": 1})
        assert result["score"] == 70
        assert result["confidence"] == "high"


class TestPersonaShaping:
    def test_every_persona_weights_every_module(self):
        for key, persona in PERSONAS.items():
            assert set(persona["weights"]) == set(MODULES), key

    def test_always_included_modules_survive_zero_weight(self):
        selected = select_modules("investor")
        for module in ALWAYS_INCLUDE:
            assert module in selected

    def test_family_gets_schools_and_bachelor_does_not(self):
        assert "schools" in select_modules("family_kids")
        assert "schools" not in select_modules("bachelor")

    def test_unknown_persona_falls_back_to_bachelor(self):
        assert select_modules("no_such_persona") == select_modules("bachelor")

    def test_overrides_drop_add_and_reweight(self):
        selected = select_modules("bachelor", {"dropped": ["nightlife"], "added": ["worship"],
                                               "weights": {"schools": 3}})
        assert "nightlife" not in selected
        assert "worship" in selected
        assert "schools" in selected

    def test_selection_is_ordered_by_weight(self):
        weights = PERSONAS["family_kids"]["weights"]
        selected = select_modules("family_kids")
        ordered = [weights[m] for m in selected]
        assert ordered == sorted(ordered, reverse=True)

    def test_same_scores_move_with_persona(self):
        scores = {"nightlife": {"score": 95}, "schools": {"score": 20}, "food": {"score": 90},
                  "healthcare": {"score": 30}}
        bachelor = composite(scores, PERSONAS["bachelor"]["weights"])["score"]
        family = composite(scores, PERSONAS["family_kids"]["weights"])["score"]
        baseline = composite(scores, BASELINE_WEIGHTS)["score"]
        assert bachelor > baseline > family
