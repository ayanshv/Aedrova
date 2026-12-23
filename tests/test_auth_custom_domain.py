"""Production sign-in, including sign-in started from connecting a tool to a Bud, must use the
custom domain. Staging keeps its own project address on purpose: the custom domain belongs to
the production project only."""

import json
from pathlib import Path

from aedrova.identity.service import Connection

CUSTOM_DOMAIN = "https://auth.aedrova.com"
BUNDLE = Path(__file__).parents[1] / "src/aedrova/desktop/assets/public-config.json"


def test_bundled_production_config_uses_the_custom_domain():
    config = json.loads(BUNDLE.read_text(encoding="utf-8"))
    assert config["supabase_url"] == CUSTOM_DOMAIN
    assert Connection.from_bundle().url == CUSTOM_DOMAIN


def test_production_sign_in_links_start_at_the_custom_domain(monkeypatch):
    monkeypatch.delenv("AEDROVA_SUPABASE_URL", raising=False)
    monkeypatch.delenv("AEDROVA_SUPABASE_PUBLISHABLE_KEY", raising=False)
    connection = Connection.for_application()
    assert connection.url == CUSTOM_DOMAIN
    from aedrova.identity.service import IdentityService

    service = IdentityService(connection)
    for provider in ("google", "apple"):
        link = service.provider_authorization_url(provider, "http://127.0.0.1:5000/callback")
        assert link.startswith(CUSTOM_DOMAIN + "/auth/v1/authorize?")
        assert "supabase.co" not in link


def test_source_never_hardcodes_the_raw_production_address():
    source = Path(__file__).parents[1] / "src/aedrova"
    raw = "cpelagtufyocepnqcqqd.supabase.co"
    offenders = [
        path.relative_to(source).as_posix()
        for path in source.rglob("*")
        if path.suffix in {".py", ".json", ".html", ".js"} and raw in path.read_text("utf-8")
    ]
    # The identity allowlist names it only to recognise production, never to link to it.
    assert offenders == ["identity/service.py"]
