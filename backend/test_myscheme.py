import json

import httpx
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def feed(monkeypatch):
    from app import myscheme

    monkeypatch.setenv("MYSCHEME_API_KEY", "synthetic-key")
    monkeypatch.setenv("SCHEME_PROVIDER", "apisetu")
    monkeypatch.setenv("MYSCHEME_CLIENT_ID", "synthetic-client")
    monkeypatch.setattr(myscheme, "_cache", {})
    calls = []

    def get(url, *, params, headers, timeout, follow_redirects):
        assert url.startswith("https://apisetu.gov.in/dic/myscheme/srv/v6/")
        assert not follow_redirects
        assert headers["X-APISETU-APIKEY"] == "synthetic-key"
        assert headers["X-APISETU-CLIENTID"] == "synthetic-client"
        calls.append((url, params))
        lang = params["lang"]
        if url.endswith("/search/schemes"):
            data = {
                "hits": {
                    "items": [
                        {"fields": {"slug": "farm-test", "schemeName": "Farm Test"}}
                    ]
                }
            }
        elif url.endswith("/public/schemes"):
            assert params["slug"] == "farm-test"
            data = {
                "schemeId": "test123",
                "slug": "farm-test",
                lang: {
                    "schemeContent": {
                        "benefits": [{"children": [{"text": "Support ₹4000"}]}],
                        "eligibilityCriteria": {
                            "eligibilityDescription_md": "Eligible growers"
                        },
                        "applicationProcess": [
                            {"process": [{"children": [{"text": "Apply at office"}]}]}
                        ],
                    }
                },
            }
        else:
            assert url.endswith("/test123/documents")
            data = {
                lang: {
                    "documents_required": [
                        {"children": [{"children": [{"text": "Proof of cultivation"}]}]}
                    ]
                }
            }
        return httpx.Response(
            200, json={"data": data}, request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(myscheme.httpx, "get", get)
    return calls


def test_dynamic_scheme_and_telegram(feed):
    from app.auth import current
    from app.main import app
    from app.schemes import guide_page, scheme_menu
    from app.telegram_ui import action

    text, rows = scheme_menu("Telangana", "en")
    assert "fetched" in text and rows[0][0][0] == "Farm Test"
    data = rows[0][0][1]
    assert action(data) == data
    key = data.split(":")[1]
    assert "Support ₹4000" in guide_page("Telangana", "en", key, "benefits")[0]
    assert "Proof of cultivation" in guide_page("Telangana", "en", key, "docs")[0]
    assert json.loads(feed[0][1]["q"])[0] == {
        "identifier": "beneficiaryState",
        "value": "Telangana",
    }
    client = TestClient(app)
    url = "/api/schemes?state=Telangana"
    assert client.get(url).status_code in (401, 403)
    app.dependency_overrides[current] = lambda: object()
    try:
        assert client.get(url).json()["mode"] == "myscheme"
        r = client.get("/api/schemes/" + key + "?state=Telangana")
        assert r.json()["sections"]["apply"]["text"] == "Apply at office"
        assert r.json()["sections"]["who"]["text"] == "Eligible growers"
        assert "synthetic-key" not in r.text
        assert client.get("/api/schemes/unknown?state=Telangana").status_code == 404
    finally:
        app.dependency_overrides.pop(current)
    assert len(feed) == 3


def test_fallback_and_key_reload(feed, monkeypatch, tmp_path):
    from app.schemes import scheme_menu

    env = tmp_path / "local.env"
    env.write_text("")
    monkeypatch.setenv("KV_LOCAL_SCHEME_ENV", str(env))
    assert "saved guides" in scheme_menu("Telangana", "en")[0]
    assert not feed
    env.write_text(
        "MYSCHEME_API_KEY=synthetic-key\nMYSCHEME_CLIENT_ID=synthetic-client\n"
    )
    assert "fetched" in scheme_menu("Telangana", "en")[0]
    assert len(feed) == 1


def test_upstream_error_and_cache(feed, monkeypatch):
    from app import myscheme
    from app.schemes import scheme_menu

    def rejected(*args, **kwargs):
        feed.append("rejected")
        return httpx.Response(403, request=httpx.Request("GET", "https://example.org"))

    monkeypatch.setattr(myscheme.httpx, "get", rejected)
    for _ in range(2):
        text, _ = scheme_menu("Telangana", "en")
        assert "saved guides" in text and "fetched" not in text
    assert len(feed) == 1


def test_languages_and_pages(feed, monkeypatch):
    from app import myscheme
    from app.schemes import guide_page, scheme_menu
    from app.telegram_ui import action

    scheme_menu("Telangana", "hi")
    assert feed[-1][1]["lang"] == "hi"
    monkeypatch.setattr(
        myscheme, "translate", lambda lines: ["రైతు " + line for line in lines]
    )
    _, rows = scheme_menu("Telangana", "te")
    key = rows[0][0][1].split(":")[1]
    assert "రైతు" in guide_page("Telangana", "te", key, "who")[0]
    assert feed[-1][1]["lang"] == "en"
    monkeypatch.setattr(
        myscheme,
        "details",
        lambda *_: {
            "text": {"docs": "item " * 950},
            "checked_at": "2026-01-01T00:00:00+00:00",
        },
    )
    body, nav = guide_page("Telangana", "te", key, "docs")
    assert len(body) < 4096 and action(nav[0][0][1]) == f"guide:{key}:docs:1"
    assert "2/3" in guide_page("Telangana", "te", key, "docs", 1)[0]
