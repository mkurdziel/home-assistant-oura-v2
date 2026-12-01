from __future__ import annotations

DOMAIN = "oura"

OAUTH_AUTHORIZE_URL = "https://cloud.ouraring.com/oauth/authorize"
OAUTH_TOKEN_URL = "https://moi.ouraring.com/oauth/v2/ext/oauth-token"
LEGACY_OAUTH_TOKEN_URL = "https://api.ouraring.com/oauth/token"

API_BASE = "https://api.ouraring.com/v2"
SANDBOX_API_BASE = "https://api.ouraring.com/v2/sandbox"

DEFAULT_UPDATE_INTERVAL_MIN = 30

OAUTH_SCOPES_DEFAULT = [
    "email",
    "personal",
    "daily",
    "heartrate",
    "workout",
    "session",
    "tag",
    "spo2",
    "heart_health",
]

CONF_USE_SANDBOX = "use_sandbox"

CONF_USE_WEBHOOKS = "use_webhooks"
CONF_DEVICE_IDENTIFIER = "device_identifier"
