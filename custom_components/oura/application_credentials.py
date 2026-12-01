from __future__ import annotations

from homeassistant.components.application_credentials import (
    AuthorizationServer,
    ClientCredential,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.config_entry_oauth2_flow import (
    AbstractOAuth2Implementation,
    LocalOAuth2Implementation,
)

try:
    from homeassistant.helpers.config_entry_oauth2_flow import (
        LocalOAuth2ImplementationWithPkce as _LocalImpl,
    )
except ImportError:  # older cores
    _LocalImpl = LocalOAuth2Implementation

from .const import LEGACY_OAUTH_TOKEN_URL, OAUTH_AUTHORIZE_URL, OAUTH_TOKEN_URL

TOKEN_ENDPOINT = "oura_token_endpoint"


class OuraOAuth2Implementation(_LocalImpl):
    """Exchange new authorization codes on the server that issued them."""

    async def async_resolve_external_data(self, external_data: dict) -> dict:
        token = await super().async_resolve_external_data(external_data)
        token[TOKEN_ENDPOINT] = OAUTH_TOKEN_URL
        return token

    async def async_refresh_token(self, token: dict) -> dict:
        if token.get(TOKEN_ENDPOINT) == OAUTH_TOKEN_URL:
            return await super().async_refresh_token(token)

        # Tokens saved before the endpoint changed still refresh where they were issued.
        legacy = LocalOAuth2Implementation(
            self.hass,
            self.domain,
            self.client_id,
            client_secret=self.client_secret,
            authorize_url=self.authorize_url,
            token_url=LEGACY_OAUTH_TOKEN_URL,
        )
        return await legacy.async_refresh_token(token)


async def async_get_authorization_server(hass: HomeAssistant) -> AuthorizationServer:
    return AuthorizationServer(
        authorize_url=OAUTH_AUTHORIZE_URL,
        token_url=OAUTH_TOKEN_URL,
    )


async def async_get_auth_implementation(
    hass: HomeAssistant, auth_domain: str, credential: ClientCredential
) -> AbstractOAuth2Implementation:
    return OuraOAuth2Implementation(
        hass,
        auth_domain,
        credential.client_id,
        authorize_url=OAUTH_AUTHORIZE_URL,
        token_url=OAUTH_TOKEN_URL,
        client_secret=credential.client_secret or "",
    )


async def async_get_description_placeholders(hass: HomeAssistant):
    return {
        "console_url": "https://developer.ouraring.com",
        "oauth_redirect_url": "https://my.home-assistant.io/redirect/oauth",
    }
