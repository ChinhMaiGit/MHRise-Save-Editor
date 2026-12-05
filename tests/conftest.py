"""Tests never read the user's real names cache: an empty cache folder is used unless a test installs its own."""

import pytest

from mhrise_save_bridge.gamedata import cache


@pytest.fixture(autouse = True)
def isolated_names_cache(tmp_path_factory, monkeypatch):
    monkeypatch.setenv("MHRISE_CACHE_DIR", str(tmp_path_factory.mktemp("empty-cache")))
    cache.use(None)
    yield
    cache.use(None)
