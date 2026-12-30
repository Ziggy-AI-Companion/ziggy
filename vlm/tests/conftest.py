"""Unit tests use isolated profiles and must never call the user's paid API key."""
import pytest


@pytest.fixture(autouse=True)
def isolate_optional_services(monkeypatch, tmp_path):
    import app
    from care_profile import CareStore
    from gemini_fallback import GeminiFallback
    def no_network(*args, **kwargs):
        raise AssertionError('Unit tests must explicitly mock cloud transport')
    cloud = GeminiFallback(tmp_path / 'cloud', transport=no_network)
    monkeypatch.setattr(app, 'cloud', cloud)
    monkeypatch.setattr(app, 'care', CareStore(tmp_path / 'care.json'))
    yield
    cloud.pool.shutdown(wait=True)
