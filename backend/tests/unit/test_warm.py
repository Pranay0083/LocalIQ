"""Unit tests for "warm": a locality counts as cached only while every slow layer is fresh."""
from datetime import timedelta

from app.db import utcnow
from app.services.cache import is_warm


class TestWarm:
    @staticmethod
    def _dossier(age_days: float, domains=("geo", "safety", "civic", "infra", "chatter")):
        stamp = (utcnow() - timedelta(days=age_days)).isoformat()
        return {"domains": {d: {"collected_at": stamp} for d in domains}}

    def test_all_slow_layers_fresh_is_warm(self):
        assert is_warm(self._dossier(1)) is True

    def test_geo_only_is_not_warm(self):
        assert is_warm(self._dossier(1, domains=("geo",))) is False

    def test_stale_layers_are_not_warm(self):
        assert is_warm(self._dossier(40)) is False

    def test_missing_dossier_is_not_warm(self):
        assert is_warm({}) is False
