"""Test module indexing and fan state handling."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, Mock

import aiohttp
import pytest

from custom_components.ryobi_gdo.api import RyobiApiClient
from custom_components.ryobi_gdo.coordinator import RyobiDataUpdateCoordinator
from custom_components.ryobi_gdo.websocket import STATE_DISCONNECTED, STATE_STOPPED


@pytest.fixture
def client() -> RyobiApiClient:
    """Return a client for module parsing tests."""
    return RyobiApiClient(
        username="TestUser",
        password="FakePassword",
        device_id="fakedeviceID02",
    )


@pytest.mark.asyncio
async def test_polled_door_state_keeps_fault_until_closed(client):
    """Start clear while open and keep the fault through subsequent open polls."""
    door = "garageDoor_7"
    await client._index_modules({door: {}})
    for value, expected in ((1, False), (4, True), (1, True), (0, False)):
        client._parse_garage_door({door: {"at": {"doorState": {"value": value}}}})
        assert client.data["door_fault"] is expected


@pytest.mark.asyncio
@pytest.mark.parametrize("value", (255, "9", None))
async def test_unrecognized_door_state_turns_on_door_fault(client, value):
    """An unknown doorState reports a fault on both the cover and Door Fault."""
    door = "garageDoor_7"
    await client._index_modules({door: {}})
    client._parse_garage_door({door: {"at": {"doorState": {"value": 1}}}})
    assert client.data["door_fault"] is False

    client._parse_garage_door({door: {"at": {"doorState": {"value": value}}}})
    assert client.data["door_state"] == "fault"
    assert client.data["door_fault"] is True

    client._parse_garage_door({door: {"at": {"doorState": {"value": 0}}}})
    assert client.data["door_fault"] is False


@pytest.mark.asyncio
async def test_new_client_starts_with_door_fault_clear(client):
    """A reload or restart creates a new client, which starts with no fault."""
    door = "garageDoor_7"
    await client._index_modules({door: {}})
    client._parse_garage_door({door: {"at": {"doorState": {"value": 4}}}})
    assert client.data["door_fault"] is True

    reloaded = RyobiApiClient(
        username="TestUser",
        password="FakePassword",
        device_id="fakedeviceID02",
    )
    assert reloaded.data["door_fault"] is False


@pytest.mark.asyncio
async def test_polled_door_positions_accept_valid_and_reject_invalid(client):
    """Polling stores valid raw positions and marks invalid readings unknown."""
    door = "garageDoor_7"
    await client._index_modules({door: {}})
    for position, maximum, expected in (
        (41, 81, (41, 81)),
        ("0", "81", (0, 81)),
        (254, 0, (None, None)),
        ("bad", 255, (None, None)),
        (True, None, (None, None)),
    ):
        client._parse_garage_door(
            {
                door: {
                    "at": {
                        "doorPosition": {"value": position},
                        "maxDoorPosition": {"value": maximum},
                    }
                }
            }
        )
        assert (
            client.data["door_position"],
            client.data["max_door_position"],
        ) == expected


@pytest.mark.asyncio
async def test_index_modules_tracks_fans_and_skips_empty_ports(client):
    """Index all active fan instances while ignoring empty module ports."""
    dtm = {
        "fan_1": {},
        "fan_0": {},
        "fan_2": {"at": {"moduleId": {"value": 255}}},
        "modulePort_4": {"at": {"moduleId": {"value": 255}}},
    }

    assert await client._index_modules(dtm)

    assert client.modules == {"fan": "fan_0"}
    assert client.module_instances("fan") == ["fan_0", "fan_1"]
    assert client.get_module("fan") == 0
    assert client.get_module("fan", 1) == 1
    assert client.get_module("fan", 2) == 0


@pytest.mark.asyncio
async def test_parse_accessories_keeps_each_fan_state_separate(client):
    """Parse speed and state values independently for multiple fans."""
    await client._index_modules(
        {
            "fan_0": {},
            "fan_1": {},
        }
    )
    dtm = {
        "fan_0": {
            "at": {
                "speed": {"value": 1},
                "moduleState": {"value": 1},
            }
        },
        "fan_1": {
            "at": {
                "speed": {"value": 3},
                "moduleState": {"value": 1},
            }
        },
    }

    client._parse_accessories(dtm)

    assert client.data["fan_speed_0"] == 1
    assert client.data["fan_0"] == 1
    assert client.data["fan_speed_1"] == 3
    assert client.data["fan_1"] == 1
    assert client.data["fan_speed"] == 1
    assert client.data["fan"] == 1


@pytest.mark.asyncio
async def test_parse_message_routes_fan_updates_by_instance(client):
    """Route WebSocket updates to the fan that generated them."""
    await client._index_modules(
        {
            "fan_0": {},
            "fan_1": {},
        }
    )
    client._parse_accessories(
        {
            "fan_0": {"at": {"speed": {"value": 1}}},
            "fan_1": {"at": {"speed": {"value": 3}}},
        }
    )

    await client.parse_message(
        {
            "varName": "fakedeviceID02",
            "fan_1.speed": {"value": 0},
        }
    )

    assert client.data["fan_speed_0"] == 1
    assert client.data["fan_0"] == 1
    assert client.data["fan_speed_1"] == 0
    assert client.data["fan_1"] == 0


@pytest.mark.asyncio
async def test_send_command_forwards_module_instance_index():
    """Send fan commands to the selected module port."""
    coordinator = object.__new__(RyobiDataUpdateCoordinator)
    coordinator.client = MagicMock()
    coordinator.device_id = "fakedeviceID02"
    coordinator.client.get_module.return_value = 1
    coordinator.client.get_module_type.return_value = 3
    coordinator.client.ws.state = "connected"
    coordinator.client.ws.send_message = AsyncMock()

    await coordinator.send_command("fan", "speed", 2, index=1)

    coordinator.client.get_module.assert_called_once_with("fan", 1)
    coordinator.client.ws.send_message.assert_awaited_once_with(1, 3, "speed", 2)


@pytest.mark.asyncio
async def test_websocket_unload_cancels_the_single_retrying_listener(client):
    """Backoff keeps one listener and can be cancelled before the next attempt."""
    client.session = Mock()
    client.session.ws_connect.side_effect = aiohttp.ClientConnectionError("offline")
    client.api_key = "test-key"
    disconnected = asyncio.Event()

    async def connection_changed():
        if client.ws.state == STATE_DISCONNECTED:
            disconnected.set()

    client.callback = connection_changed
    await client.ws_connect()
    try:
        async with asyncio.timeout(1):
            await disconnected.wait()
        assert not client.ws_connected
        await client.ws_connect()
    finally:
        await client.ws_disconnect()

    client.session.ws_connect.assert_called_once()
    assert client.ws.state == STATE_STOPPED


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("raw", "level", "present"),
    [
        (100, 100, True),
        (50, 50, True),
        (0, 0, True),
        (-1, None, False),
        ("75", 75, True),
        (101, None, None),
        ("bad", None, None),
    ],
)
async def test_polled_battery_reads_no_battery(client, raw, level, present):
    """A chargeLevel of -1 means no battery; it is unknown, not 0 %."""
    await client._index_modules({"backupCharger_8": {}})
    client._parse_accessories(
        {"backupCharger_8": {"at": {"chargeLevel": {"value": raw}}}}
    )
    assert client.data["battery_level"] == level
    assert client.data["battery_present"] is present


@pytest.mark.asyncio
async def test_pushed_battery_and_wifi_details(client):
    """WebSocket updates carry no-battery and the opener's Wi-Fi details."""
    await client._index_modules({"backupCharger_8": {}, "wifiModule_9": {}})
    await client.parse_message(
        {
            "varName": "fakedeviceID02",
            "backupCharger_8.chargeLevel": {"value": -1},
            "wifiModule_9.rssi": {"value": -61},
            "wifiModule_9.ssid": {"value": "fixture-network"},
            "wifiModule_9.ipAddr": {"value": "192.0.2.10"},
        }
    )
    assert client.data["battery_level"] is None
    assert client.data["battery_present"] is False
    assert client.data["wifi_rssi"] == -61
    assert client.data["wifi_ssid"] == "fixture-network"
    assert client.data["wifi_ip"] == "192.0.2.10"


@pytest.mark.asyncio
async def test_polled_wifi_template_defaults_are_ignored(client):
    """The cloud template's "?" SSID and 0.0.0.0 address are not real."""
    await client._index_modules({"wifiModule_9": {}})
    client._parse_accessories(
        {
            "wifiModule_9": {
                "at": {
                    "rssi": {"value": -50},
                    "ssid": {"value": "?"},
                    "ipAddr": {"value": "0.0.0.0"},
                }
            }
        }
    )
    assert client.data["wifi_ssid"] is None
    assert client.data["wifi_ip"] is None
