"""Match the authenticated Oura account to an existing config entry."""

from homeassistant.config_entries import ConfigEntry


def account_matches(
    expected: str, user_id: str, email: object, *, allow_legacy_email: bool
) -> bool:
    """Older releases could use the account email as the entry's unique ID."""
    expected = expected.lower()
    return expected == user_id or (
        allow_legacy_email
        and "@" in expected
        and isinstance(email, str)
        and expected == email.lower()
    )


def entry_matches_account(entry: ConfigEntry, user_id: str, email: object) -> bool:
    """Use the stored stable ID once an entry has been migrated."""
    stored_id = entry.data.get("user_id")
    expected = stored_id or entry.unique_id
    return bool(
        expected and account_matches(expected, user_id, email, allow_legacy_email=not stored_id)
    )
