from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import SOURCE_REAUTH, SOURCE_RECONFIGURE, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.oura.const import CONF_DEVICE_IDENTIFIER, DOMAIN
from custom_components.oura.diagnostics import async_get_config_entry_diagnostics


@pytest.fixture
def setup_entry(hass, mock_config_entry):
    async def fetch(collection, **params):
        if collection == "personal_info":
            return {"id": "account-1", "email": "private@example.invalid"}
        if collection == "ring_configuration":
            return {
                "data": [
                    {
                        "id": "ring-1",
                        "hardware_type": "gen4",
                        "firmware_version": "1.2.3",
                        "set_up_at": "2026-01-01T00:00:00Z",
                    }
                ]
            }
        if collection == "ring_battery_level":
            return {
                "data": [
                    {
                        "timestamp": "2026-10-21T12:00:00Z",
                        "level": 0,
                        "charging": False,
                        "in_charger": True,
                    }
                ]
            }
        return {"data": []}

    client = MagicMock(
        async_ensure_token_valid=AsyncMock(), async_get_collection=AsyncMock(side_effect=fetch)
    )
    entry = mock_config_entry(
        domain=DOMAIN,
        unique_id=None,
        data={
            "auth_implementation": "test-app",
            "token": {
                "access_token": "synthetic-token",
                "refresh_token": "synthetic-refresh",
                "expires_at": 9999999999,
            },
        },
    )
    entry.add_to_hass(hass)
    implementation = MagicMock(client_id="synthetic-client", client_secret="synthetic-secret")
    with (
        patch(
            "custom_components.oura.config_entry_oauth2_flow.async_get_config_entry_implementation",
            AsyncMock(return_value=implementation),
        ),
        patch("custom_components.oura.OuraApiClient", return_value=client),
    ):
        yield entry, client


@pytest.mark.parametrize(
    "scope",
    [
        None,
        "personal daily heartrate workout session tag spo2",
        "extapi:personal extapi:daily extapi:heartrate extapi:workout "
        "extapi:session extapi:tag extapi:spo2",
        [
            "extapi:personal",
            "extapi:daily",
            "extapi:heartrate",
            "extapi:workout",
            "extapi:session",
            "extapi:tag",
            "extapi:spo2",
        ],
    ],
)
async def test_setup_creates_entities_without_outbound_webhooks(hass, setup_entry, scope):
    entry, client = setup_entry
    if scope is not None:
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, "token": {**entry.data["token"], "scope": scope}}
        )
    with patch(
        "custom_components.oura.webhooks.OuraWebhooks._request", AsyncMock()
    ) as webhook_request:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    webhook_request.assert_not_called()
    requested = {call.args[0] for call in client.async_get_collection.call_args_list}
    assert {
        "daily_sleep",
        "daily_readiness",
        "heartrate",
        "workout",
        "session",
        "tag",
        "daily_spo2",
    } <= requested
    assert entry.unique_id == "account-1"
    assert entry.data["user_id"] == "account-1"
    assert hass.states.get("sensor.oura_v2_ring_battery").state == "0"
    assert hass.states.get("binary_sensor.oura_v2_charging").state == "off"
    assert hass.states.get("binary_sensor.oura_v2_in_charger").state == "on"
    assert hass.states.get("binary_sensor.oura_v2_rest_mode").state == "off"
    assert hass.states.get("sensor.oura_v2_sleep_total_duration").state == "unknown"
    assert hass.states.get("sensor.oura_v2_workouts_today").state == "0"
    from homeassistant.helpers import device_registry as dr

    device = next(iter(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)))
    assert device.model == "gen4" and device.sw_version == "1.2.3"


async def test_refresh_service_and_unload(hass, setup_entry):
    entry, _ = setup_entry
    assert await hass.config_entries.async_setup(entry.entry_id)
    runtime = hass.data[DOMAIN][entry.entry_id]
    with patch.object(runtime["coordinator"], "async_request_refresh", AsyncMock()) as refresh:
        await hass.services.async_call(
            DOMAIN, "request_refresh", {"entry_id": entry.entry_id}, blocking=True
        )
        refresh.assert_awaited_once()
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "request_refresh", {"entry_id": "unknown"}, blocking=True
        )
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.entry_id not in hass.data[DOMAIN]


async def test_setup_migrates_matching_legacy_email(hass, setup_entry):
    entry, _ = setup_entry
    hass.config_entries.async_update_entry(entry, unique_id="Private@Example.invalid")
    original_entry_id = entry.entry_id
    registry = er.async_get(hass)
    battery = registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{original_entry_id}_ring_battery",
        config_entry=entry,
        suggested_object_id="my_oura_battery",
    )

    assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.unique_id == "account-1"
    assert entry.data["user_id"] == "account-1"
    assert entry.entry_id == original_entry_id
    assert hass.states.get(battery.entity_id).state == "0"


@pytest.mark.parametrize(
    ("unique_id", "stored_id"),
    [("other@example.invalid", None), ("Private@Example.invalid", "other-account")],
)
async def test_account_mismatch_requests_reauth_without_changing_binding(
    hass, setup_entry, unique_id, stored_id
):
    entry, _ = setup_entry
    data = {**entry.data, **({"user_id": stored_id} if stored_id else {})}
    hass.config_entries.async_update_entry(entry, unique_id=unique_id, data=data)

    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    [flow] = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert flow["context"]["entry_id"] == entry.entry_id
    assert flow["context"]["source"] == SOURCE_REAUTH
    assert entry.unique_id == unique_id
    assert entry.data == data


@pytest.mark.parametrize("action", ["confirm", "cancel", "unverified", "duplicate"])
async def test_restore_registered_account_preserves_entry_and_device(
    hass, setup_entry, mock_config_entry, action
):
    entry, client = setup_entry
    previous_data = {**entry.data, "user_id": "old-account"}
    hass.config_entries.async_update_entry(entry, unique_id="old-account", data=previous_data)
    devices = dr.async_get(hass)
    active_device = devices.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "old-account")},
        name="Existing Oura device",
    )
    if action != "unverified":
        devices.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(DOMAIN, "account-1")},
            name="Previous Oura device",
        )
    if action == "duplicate":
        other = mock_config_entry(domain=DOMAIN, unique_id="account-1", data=entry.data)
        other.add_to_hass(hass)
    registry = er.async_get(hass)
    battery = registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{entry.entry_id}_ring_battery",
        config_entry=entry,
        suggested_object_id="my_oura_battery",
        device_id=active_device.id,
    )

    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    with patch("custom_components.oura.config_flow.OuraApiClient", return_value=client):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
        )
        if action in ("confirm", "cancel"):
            assert result["type"] == FlowResultType.FORM
            result = await hass.config_entries.flow.async_configure(
                result["flow_id"], {"confirm_restore": action == "confirm"}
            )
            await hass.async_block_till_done()

    assert result["type"] == FlowResultType.ABORT
    assert (
        result["reason"]
        == {
            "confirm": "account_restored",
            "cancel": "account_restore_cancelled",
            "unverified": "account_restore_unavailable",
            "duplicate": "already_configured",
        }[action]
    )
    assert registry.async_get(battery.entity_id).id == battery.id
    assert registry.async_get(battery.entity_id).device_id == active_device.id
    if action == "confirm":
        assert entry.state == ConfigEntryState.LOADED
        assert entry.unique_id == entry.data["user_id"] == "account-1"
        assert entry.data[CONF_DEVICE_IDENTIFIER] == f"entry:{entry.entry_id}"
        assert entry.data["token"] == previous_data["token"]
        assert devices.async_get(active_device.id).identifiers == {
            (DOMAIN, f"entry:{entry.entry_id}")
        }
        assert hass.states.get(battery.entity_id).state == "0"
    else:
        assert entry.unique_id == "old-account"
        assert entry.data == previous_data
        assert devices.async_get(active_device.id).identifiers == {(DOMAIN, "old-account")}


async def test_diagnostics_exclude_account_and_biometric_data(hass, setup_entry):
    entry, _ = setup_entry
    assert await hass.config_entries.async_setup(entry.entry_id)
    result = await async_get_config_entry_diagnostics(hass, entry)
    import json

    text = json.dumps(result)
    for secret in (
        "synthetic-token",
        "synthetic-refresh",
        "private@example.invalid",
        "account-1",
        "ring-1",
    ):
        assert secret not in text
    assert result["loaded"]
    assert result["collections"]["ring_configuration"]["records"] == 1


async def test_options_reload_and_validation(hass, setup_entry):
    entry, _ = setup_entry
    assert await hass.config_entries.async_setup(entry.entry_id)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "form"
    with patch.object(hass.config_entries, "async_reload", AsyncMock(return_value=True)) as reload:
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], user_input={"scan_interval": 3600, "use_webhooks": False}
        )
        await hass.async_block_till_done()
        assert result["type"] == "create_entry"
        reload.assert_awaited_once_with(entry.entry_id)
    assert entry.options["scan_interval"] == 3600


async def test_namespaced_grants_preserve_declined_permissions(hass, setup_entry):
    entry, client = setup_entry
    hass.config_entries.async_update_entry(
        entry,
        data={
            **entry.data,
            "token": {**entry.data["token"], "scope": "extapi:personal extapi:daily"},
        },
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    requested = {call.args[0] for call in client.async_get_collection.call_args_list}
    assert "daily_sleep" in requested
    assert "heartrate" not in requested
    assert "workout" not in requested
    assert "daily_spo2" not in requested
    assert hass.states.get("sensor.oura_v2_heart_rate_latest").state == "unavailable"
    assert hass.states.get("sensor.oura_v2_sleep_score").state == "unknown"
