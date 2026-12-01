from functools import partial
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from aiohttp import ClientResponseError
from homeassistant.components.application_credentials import ClientCredential
from homeassistant.helpers import config_entry_oauth2_flow
from yarl import URL

from custom_components.oura.application_credentials import (
    async_get_auth_implementation,
    async_get_authorization_server,
    async_get_description_placeholders,
)
from custom_components.oura.config_flow import OAuth2FlowHandler


@pytest.fixture
def oauth_http(aioclient_mock):
    token_helper = getattr(config_entry_oauth2_flow, "oauth2", config_entry_oauth2_flow)
    session = SimpleNamespace(post=partial(aioclient_mock.match_request, "POST"))
    with patch.object(token_helper, "async_get_clientsession", return_value=session):
        yield aioclient_mock


async def test_authorization_has_scopes_and_preserves_pkce_when_available(hass):
    hass.config.components.add("my")
    implementation = await async_get_auth_implementation(
        hass, "test-app", ClientCredential("synthetic-client", "synthetic-secret")
    )
    flow = OAuth2FlowHandler()
    flow.hass = hass
    flow.flow_id = "test-flow"
    flow.flow_impl = implementation
    query = URL(await flow.async_generate_authorize_url()).query
    assert query["client_id"] == "synthetic-client"
    assert query["redirect_uri"] == "https://my.home-assistant.io/redirect/oauth"
    assert set(query["scope"].split()) >= {"personal", "daily", "heart_health"}
    assert query["state"]
    if hasattr(implementation, "code_verifier"):
        assert query["code_challenge_method"] == "S256"
        assert query["code_challenge"]
    assert implementation.client_secret == "synthetic-secret"
    server = await async_get_authorization_server(hass)
    assert server.token_url == "https://moi.ouraring.com/oauth/v2/ext/oauth-token"
    assert (await async_get_description_placeholders(hass))["oauth_redirect_url"].startswith(
        "https://"
    )


async def test_oauth_code_and_refresh_use_the_issuing_endpoint(hass, oauth_http):
    current = "https://moi.ouraring.com/oauth/v2/ext/oauth-token"
    legacy = "https://api.ouraring.com/oauth/token"
    oauth_http.post(
        current,
        json={
            "access_token": "current-access",
            "refresh_token": "current-refresh",
            "expires_in": 60,
        },
    )
    oauth_http.post(legacy, json={"access_token": "legacy-access", "expires_in": 60})
    implementation = await async_get_auth_implementation(
        hass, "test-app", ClientCredential("synthetic-client", "synthetic-secret")
    )
    redirect_uri = "https://my.home-assistant.io/redirect/oauth"
    token = await implementation.async_resolve_external_data(
        {"code": "synthetic-code", "state": {"redirect_uri": redirect_uri}}
    )
    refreshed = await implementation.async_refresh_token(token)
    assert refreshed["access_token"] == "current-access"
    legacy_token = await implementation.async_refresh_token({"refresh_token": "legacy-refresh"})
    assert legacy_token["access_token"] == "legacy-access"

    calls = oauth_http.mock_calls
    assert [(str(url), data["grant_type"]) for _, url, data, _ in calls] == [
        (current, "authorization_code"),
        (current, "refresh_token"),
        (legacy, "refresh_token"),
    ]
    assert calls[0][2]["redirect_uri"] == redirect_uri
    assert calls[0][2]["client_secret"] == "synthetic-secret"
    if hasattr(implementation, "code_verifier"):
        assert calls[0][2]["code_verifier"] == implementation.code_verifier
    assert calls[1][2]["refresh_token"] == "current-refresh"
    assert calls[2][2]["refresh_token"] == "legacy-refresh"


async def test_rejected_oauth_code_is_exchanged_only_once(hass, oauth_http):
    current = "https://moi.ouraring.com/oauth/v2/ext/oauth-token"
    oauth_http.post(current, status=400, json={"error": "invalid_grant"})
    implementation = await async_get_auth_implementation(
        hass, "test-app", ClientCredential("synthetic-client", "synthetic-secret")
    )
    with pytest.raises(ClientResponseError):
        await implementation.async_resolve_external_data(
            {"code": "synthetic-code", "state": {"redirect_uri": "https://example.invalid"}}
        )
    assert oauth_http.call_count == 1
