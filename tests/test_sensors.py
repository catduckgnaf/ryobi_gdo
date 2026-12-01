"""Test Ryobi sensors."""

from homeassistant.components.binary_sensor import DOMAIN as BINARY_SENSOR_DOMAIN
from homeassistant.components.cover import DOMAIN as COVER_DOMAIN
from homeassistant.components.sensor import DOMAIN as SENSOR_DOMAIN
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import EntityCategory
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ryobi_gdo.const import DOMAIN

CONFIG_DATA = {
    "name": "Test GDO",
    "username": "TestUser",
    "password": "FakePassword",
    "device_id": "fakedeviceID02",
}


async def test_sensors(hass, mock_device, mock_api_key, mock_ws):
    """Test setup_entry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=CONFIG_DATA["name"],
        data=CONFIG_DATA,
    )

    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert len(hass.states.async_entity_ids(BINARY_SENSOR_DOMAIN)) == 8
    assert len(hass.states.async_entity_ids(SENSOR_DOMAIN)) == 5
    assert len(hass.states.async_entity_ids(COVER_DOMAIN)) == 1
    assert len(hass.states.async_entity_ids(SWITCH_DOMAIN)) == 5
    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 1

    assert DOMAIN in hass.config.components
    state = hass.states.get("sensor.door2_battery_level")
    assert state
    assert state.state == "0"
    battery_entity = er.async_get(hass).async_get("sensor.door2_battery_level")
    assert battery_entity
    assert battery_entity.entity_category == EntityCategory.DIAGNOSTIC
    state = hass.states.get("sensor.door2_wifi_signal")
    assert state
    assert state.state == "-50"

    fault_entity = "binary_sensor.door2_door_fault"
    safety_entity = "binary_sensor.door2_safety_sensor"
    assert hass.states.get(fault_entity).state == "off"
    safety_state = hass.states.get(safety_entity).state

    client = entry.runtime_data.client
    door_key = client.modules["garageDoor"]
    for value, expected in (
        (4, "on"),
        (3, "on"),
        ("1", "on"),
        (255, "on"),
        (2, "on"),
        (0, "off"),
    ):
        await client.parse_message(
            {
                "varName": CONFIG_DATA["device_id"],
                f"{door_key}.doorState": {"value": value},
            }
        )
        assert hass.states.get(fault_entity).state == expected
        assert hass.states.get(safety_entity).state == safety_state

    current = "sensor.door2_current_position"
    percentage = "sensor.door2_percent_open"
    maximum = "sensor.door2_max_door_position"
    assert hass.states.get(current).state == "0"
    assert hass.states.get(percentage).state == "0"
    assert hass.states.get(maximum) is None
    max_entity = er.async_get(hass).async_get(maximum)
    assert max_entity is not None
    assert max_entity.disabled_by == er.RegistryEntryDisabler.INTEGRATION

    for reading, expected in (
        (
            {"doorState": 3, "doorPosition": 41, "maxDoorPosition": "81"},
            ("41", "51"),
        ),
        ({"doorPosition": 82}, ("82", "100")),
        ({"maxDoorPosition": 0}, ("82", "unknown")),
        ({"doorPosition": 254, "maxDoorPosition": 81}, ("unknown", "unknown")),
        # A confirmed closed door reads 0% even if the raw position is 1.
        ({"doorState": 0, "doorPosition": 1}, ("1", "0")),
    ):
        await client.parse_message(
            {
                "varName": CONFIG_DATA["device_id"],
                **{
                    f"{door_key}.{key}": {"value": value}
                    for key, value in reading.items()
                },
            }
        )
        assert (
            hass.states.get(current).state,
            hass.states.get(percentage).state,
        ) == expected
        # The cover reports the same position as Percent Open.
        cover_entity = hass.states.async_entity_ids(COVER_DOMAIN)[0]
        cover_position = hass.states.get(cover_entity).attributes.get(
            "current_position"
        )
        assert cover_position == (
            None if expected[1] == "unknown" else int(expected[1])
        )

    # Position updates during travel do not replace the cover's doorState
    # attributes.
    await client.parse_message(
        {
            "varName": CONFIG_DATA["device_id"],
            f"{door_key}.doorState": {"value": 3, "lastSet": 1},
        }
    )
    await client.parse_message(
        {
            "varName": CONFIG_DATA["device_id"],
            f"{door_key}.doorPosition": {"value": 20, "lastSet": 2},
        }
    )
    attributes = hass.states.get(cover_entity).attributes
    assert attributes["value"] == 3
    assert attributes["lastSet"] == 1
    assert attributes["current_position"] == 25
