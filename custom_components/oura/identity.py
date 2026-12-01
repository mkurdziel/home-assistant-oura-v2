"""Match the authenticated Oura account to an existing config entry."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry, entity_registry

from .const import DOMAIN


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


@callback
def entity_device(hass: HomeAssistant, entry: ConfigEntry) -> device_registry.DeviceEntry | None:
    """Find the one device that owns this config entry's existing Oura entities."""
    registry = entity_registry.async_get(hass)
    device_ids = {
        entity.device_id
        for entity in entity_registry.async_entries_for_config_entry(registry, entry.entry_id)
        if entity.platform == DOMAIN and entity.device_id is not None
    }
    if len(device_ids) != 1:
        return None
    devices = device_registry.async_get(hass)
    return next(
        (
            device
            for device in device_registry.async_entries_for_config_entry(devices, entry.entry_id)
            if device.id in device_ids
        ),
        None,
    )


def device_matches_account(device: device_registry.DeviceEntry, account_id: str) -> bool:
    """Recognize an Oura account from this device's recorded identifiers."""
    return any(
        domain == DOMAIN and value.lower() == account_id for domain, value in device.identifiers
    )
