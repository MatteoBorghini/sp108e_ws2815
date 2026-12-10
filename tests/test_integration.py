"""Compatibility and regression tests for the SP108E integration."""

import asyncio
import importlib.util
from pathlib import Path
import socket
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import probatio
import pytest

from homeassistant.components.light import ColorMode
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "sp108e_ws2815", ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
)
integration = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = integration
spec.loader.exec_module(integration)

from sp108e_ws2815.config_flow import ConfigFlow, USER_SCHEMA
from sp108e_ws2815.const import DEFAULT_EFFECT_NAME
from sp108e_ws2815.light import SP108ELight
from sp108e_ws2815.options_flow import OPTIONS_SCHEMA
from sp108e_ws2815.pyledshop import WifiLedShopLight
from sp108e_ws2815.pyledshop.constants import Command
from sp108e_ws2815.pyledshop.WifiLedShopLightState import WifiLedShopLightState


async def execute_job(func, *args):
    """Run an executor job synchronously for isolated tests."""
    return func(*args)


def test_current_flow_schemas_and_options() -> None:
    """Current HA accepts the flow schema and options preserve existing data."""
    assert isinstance(USER_SCHEMA, probatio.Schema)
    assert USER_SCHEMA({"host": "192.0.2.1"})["effect"] == DEFAULT_EFFECT_NAME
    with pytest.raises(probatio.Invalid):
        OPTIONS_SCHEMA({"segments": 0})

    entry = SimpleNamespace(
        data={"segments": 4, "leds_per_segment": 25, "effect": DEFAULT_EFFECT_NAME, "speed": 42},
        options={"speed": 99},
    )
    hass = MagicMock()
    hass.config_entries.async_get_known_entry.return_value = entry
    flow = ConfigFlow.async_get_options_flow(entry)
    assert flow.automatic_reload
    flow.hass = hass
    flow.handler = "entry-id"
    result = asyncio.run(flow.async_step_init())
    assert result["type"] is FlowResultType.FORM
    schema = result["data_schema"]
    values = {key.schema: key.description["suggested_value"] for key in schema.schema}
    assert values == {"segments": 4, "leds_per_segment": 25, "effect": DEFAULT_EFFECT_NAME, "speed": 99}
    result = asyncio.run(flow.async_step_init(values))
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == values


def test_reconfigure_rejects_another_controllers_host() -> None:
    entry = SimpleNamespace(entry_id="one", data={"host": "192.0.2.1", "name": "One"})
    other = SimpleNamespace(entry_id="two", data={"host": "192.0.2.2"})
    hass = MagicMock()
    hass.config_entries.async_get_known_entry.return_value = entry
    hass.config_entries.async_entries.return_value = [entry, other]
    flow = ConfigFlow()
    flow.hass = hass
    flow.context = {"source": "reconfigure", "entry_id": "one"}
    result = asyncio.run(flow.async_step_reconfigure({"host": "192.0.2.2", "name": "One"}))
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


def test_reconfigure_updates_existing_entry_and_reloads() -> None:
    entry = SimpleNamespace(
        entry_id="one",
        data={"host": "192.0.2.1", "name": "One", "segments": 3},
        update_listeners=[],
    )
    hass = MagicMock()
    hass.config_entries.async_get_known_entry.return_value = entry
    hass.config_entries.async_entries.return_value = [entry]
    hass.config_entries.async_update_entry.return_value = True
    hass.async_add_executor_job = AsyncMock()
    flow = ConfigFlow()
    flow.hass = hass
    flow.context = {"source": "reconfigure", "entry_id": "one"}
    result = asyncio.run(flow.async_step_reconfigure({"host": "192.0.2.3", "name": "New"}))
    assert result["reason"] == "reconfigure_successful"
    assert hass.config_entries.async_update_entry.call_args.kwargs["data"] == {
        "host": "192.0.2.3", "name": "New", "segments": 3
    }
    hass.config_entries.async_schedule_reload.assert_called_once_with("one")


def test_setup_retries_when_controller_is_offline() -> None:
    hass = MagicMock()
    hass.async_add_executor_job = AsyncMock(side_effect=OSError("offline"))
    entry = SimpleNamespace(data={"host": "192.0.2.1", "name": "One"}, options={})
    with pytest.raises(ConfigEntryNotReady):
        asyncio.run(integration.async_setup_entry(hass, entry))
    hass.config_entries.async_forward_entry_setups.assert_not_called()


def test_setup_uses_saved_options_and_forwards_platform() -> None:
    hass = MagicMock()
    hass.async_add_executor_job = AsyncMock(return_value=MagicMock())
    hass.config_entries.async_forward_entry_setups = AsyncMock()
    entry = SimpleNamespace(
        data={"host": "192.0.2.1", "name": "One", "speed": 10},
        options={"speed": 20},
    )
    assert asyncio.run(integration.async_setup_entry(hass, entry))
    assert hass.async_add_executor_job.call_args.args[3]["speed"] == 20
    assert entry.runtime_data is hass.async_add_executor_job.return_value
    hass.config_entries.async_forward_entry_setups.assert_awaited_once()


def test_socket_failures_and_partial_sync_are_not_silenced() -> None:
    driver = WifiLedShopLight.__new__(WifiLedShopLight)
    driver._ip, driver._port, driver._timeout, driver._retries = "192.0.2.1", 8189, 1, 0
    sock = MagicMock()
    sock.__enter__.return_value = sock
    sock.recv.side_effect = [b"\x00" * 8, b""]
    with patch.object(socket, "socket", return_value=sock):
        with pytest.raises(ConnectionError, match="Incomplete"):
            driver.send_command(Command.SYNC)

    sock.recv.side_effect = [b"\x00" * 8, b"\x01" * 8]
    with patch.object(socket, "socket", return_value=sock):
        assert driver.send_command(Command.SYNC) == b"\x00" * 8 + b"\x01" * 8

    sock.connect.side_effect = OSError("offline")
    with patch.object(socket, "socket", return_value=sock):
        with pytest.raises(OSError, match="offline"):
            driver.send_command(Command.TOGGLE)


def test_turn_on_with_multiple_attributes_only_toggles_once() -> None:
    driver = WifiLedShopLight.__new__(WifiLedShopLight)
    driver._state = WifiLedShopLightState()
    driver._ip = "192.0.2.1"
    driver.send_command = MagicMock()
    entry = SimpleNamespace(entry_id="one", data={"host": driver._ip, "name": "One"})
    light = SP108ELight(driver, entry)
    light.hass = SimpleNamespace(async_add_executor_job=execute_job)
    light.async_write_ha_state = MagicMock()
    asyncio.run(light.async_turn_on(brightness=100, rgb_color=(10, 20, 30)))
    assert [call.args[0] for call in driver.send_command.call_args_list] == [
        Command.TOGGLE, Command.SET_BRIGHTNESS, Command.SET_COLOR
    ]
    assert driver.is_on


def test_unavailable_and_recovery() -> None:
    driver = MagicMock()
    driver.sync_state.side_effect = [OSError("offline"), True]
    entry = SimpleNamespace(entry_id="one", data={"host": "192.0.2.1", "name": "One"})
    light = SP108ELight(driver, entry)
    light.hass = SimpleNamespace(async_add_executor_job=execute_job)
    asyncio.run(light.async_update())
    assert not light.available
    asyncio.run(light.async_update())
    assert light.available

    driver.turn_off.side_effect = OSError("offline")
    light.async_write_ha_state = MagicMock()
    with pytest.raises(HomeAssistantError):
        asyncio.run(light.async_turn_off())
    assert not light.available


@pytest.fixture
def light_with_driver():
    """Create a light using the real state-tracking driver and mocked network."""
    driver = WifiLedShopLight.__new__(WifiLedShopLight)
    driver._state = WifiLedShopLightState()
    driver._ip = "192.0.2.1"
    driver._ignore_sync_until = 0
    driver.send_command = MagicMock()
    entry = SimpleNamespace(entry_id="one", data={"host": driver._ip, "name": "One"})
    light = SP108ELight(driver, entry)
    light.hass = SimpleNamespace(async_add_executor_job=execute_job)
    light.async_write_ha_state = MagicMock()
    return light, driver


@pytest.mark.parametrize(
    ("temperature", "expected_rgb"),
    [(2000, (255, 137, 14)), (4000, (255, 206, 166)), (6535, (255, 255, 251))],
)
def test_color_temperature_is_exposed_and_sent_as_rgb(
    light_with_driver, temperature, expected_rgb
) -> None:
    light, driver = light_with_driver
    capabilities = light.capability_attributes
    assert set(capabilities["supported_color_modes"]) == {ColorMode.RGB, ColorMode.COLOR_TEMP}
    assert (capabilities["min_color_temp_kelvin"], capabilities["max_color_temp_kelvin"]) == (2000, 6535)
    asyncio.run(light.async_turn_on(color_temp_kelvin=temperature))
    driver.send_command.assert_any_call(Command.SET_COLOR, list(expected_rgb))
    assert light.color_mode == ColorMode.COLOR_TEMP
    assert light.color_temp_kelvin == temperature
    assert light.state_attributes["color_temp_kelvin"] == temperature


@pytest.mark.parametrize("change", ["rgb", "effect"])
def test_color_or_effect_selection_exits_temperature_mode(light_with_driver, change) -> None:
    light, driver = light_with_driver
    asyncio.run(light.async_turn_on(color_temp_kelvin=2700))
    if change == "rgb":
        asyncio.run(light.async_turn_on(rgb_color=(1, 2, 3)))
        assert driver.rgb_color == (1, 2, 3)
    else:
        asyncio.run(light.async_turn_on(effect="Solid (custom color)"))
    assert light.color_mode == ColorMode.RGB
    assert light.color_temp_kelvin is None


@pytest.mark.parametrize("external_change", ["none", "rgb", "effect"])
def test_temperature_state_tracks_controller_poll(light_with_driver, external_change) -> None:
    light, driver = light_with_driver
    asyncio.run(light.async_turn_on(color_temp_kelvin=2700))

    def sync():
        if external_change == "rgb":
            driver._state.color = (10, 20, 30)
        if external_change == "effect":
            driver._state.mode = 1
        return True

    driver.sync_state = sync
    asyncio.run(light.async_update())
    if external_change == "none":
        assert light.color_mode == ColorMode.COLOR_TEMP
        assert light.color_temp_kelvin == 2700
    else:
        assert light.color_mode == ColorMode.RGB
        assert light.color_temp_kelvin is None


def test_failed_temperature_command_does_not_change_reported_temperature(light_with_driver) -> None:
    light, driver = light_with_driver
    asyncio.run(light.async_turn_on(color_temp_kelvin=2700))
    driver.send_command.side_effect = OSError("offline")
    with pytest.raises(HomeAssistantError):
        asyncio.run(light.async_turn_on(color_temp_kelvin=4000))
    assert light.color_temp_kelvin == 2700
    assert not light.available


def test_brightness_change_and_skipped_poll_keep_temperature(light_with_driver) -> None:
    light, driver = light_with_driver
    asyncio.run(light.async_turn_on(color_temp_kelvin=2700))
    asyncio.run(light.async_turn_on(brightness=120))
    driver.sync_state = lambda: False
    asyncio.run(light.async_update())
    assert light.color_mode == ColorMode.COLOR_TEMP
    assert light.color_temp_kelvin == 2700
