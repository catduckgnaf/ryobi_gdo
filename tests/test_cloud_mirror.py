"""Cloud Mirror sensor: present only when ryobi-local-server reports its beta mirror."""

# pylint: disable=protected-access

import json

from homeassistant.components.binary_sensor import DOMAIN as BINARY_SENSOR_DOMAIN
from homeassistant.components.sensor import DOMAIN as SENSOR_DOMAIN
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import EntityCategory
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ryobi_gdo.api import RyobiApiClient
from custom_components.ryobi_gdo.const import DOMAIN

from .conftest import TEST_URL_API, TEST_URL_DEVICE, load_fixture

CONFIG_DATA = {
    "name": "Test GDO",
    "username": "TestUser",
    "password": "FakePassword",
    "device_id": "fakedeviceID02",
}
MIRROR_ENTITY = "binary_sensor.door2_cloud_mirror"


def device_body(mirror=None):
    """Device fixture, optionally with the server's cloud_mirror block."""
    body = json.loads(load_fixture("device_id_GDO200.json"))
    if mirror is not None:
        body["cloud_mirror"] = mirror
    return json.dumps(body)


async def setup(hass, mock_aioclient, body):
    """Set up the integration against a mocked device response."""
    mock_aioclient.post(
        TEST_URL_API, status=200, body=load_fixture("api.json"), repeat=True
    )
    mock_aioclient.get(TEST_URL_DEVICE, status=200, body=body, repeat=True)
    entry = MockConfigEntry(domain=DOMAIN, title=CONFIG_DATA["name"], data=CONFIG_DATA)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_no_mirror_entity_without_server_block(hass, mock_aioclient, mock_ws):
    """Ryobi cloud and servers with the option off: nothing new appears."""
    entry = await setup(hass, mock_aioclient, device_body())
    assert hass.states.get(MIRROR_ENTITY) is None
    assert len(hass.states.async_entity_ids(BINARY_SENSOR_DOMAIN)) == 8
    assert len(hass.states.async_entity_ids(SENSOR_DOMAIN)) == 5
    assert "cloud_mirror" not in entry.runtime_data.data


async def test_mirror_entity_reports_connection(hass, mock_aioclient, mock_ws):
    """Connected mirror shows on with its attributes."""
    await setup(
        hass,
        mock_aioclient,
        device_body(
            {
                "enabled": True,
                "status_only": True,
                "connected": True,
                "last_error": None,
                "since": "2026-12-05T03:00:00+00:00",
            }
        ),
    )
    state = hass.states.get(MIRROR_ENTITY)
    assert state is not None
    assert state.state == "on"
    assert state.attributes["status_only"] is True
    assert state.attributes["last_error"] is None
    entity = er.async_get(hass).async_get(MIRROR_ENTITY)
    assert entity.entity_category == EntityCategory.DIAGNOSTIC
    assert len(hass.states.async_entity_ids(BINARY_SENSOR_DOMAIN)) == 9


async def test_mirror_entity_reports_cloud_down(hass, mock_aioclient, mock_ws):
    """A down mirror shows off with the last error."""
    await setup(
        hass,
        mock_aioclient,
        device_body(
            {
                "enabled": True,
                "status_only": False,
                "connected": False,
                "last_error": "cloud authorization rejected",
                "since": None,
            }
        ),
    )
    state = hass.states.get(MIRROR_ENTITY)
    assert state.state == "off"
    assert state.attributes["last_error"] == "cloud authorization rejected"


def test_parse_ignores_malformed_blocks():
    """Only a well-formed enabled block creates data."""
    client = RyobiApiClient(username="u", password="p", device_id="d")
    for block in (
        None,
        "yes",
        [],
        {"enabled": False, "connected": True},
        {"connected": True},
    ):
        client._parse_cloud_mirror(block)
        assert "cloud_mirror" not in client.data
    client._parse_cloud_mirror({"enabled": True, "connected": "true"})
    assert client.data["cloud_mirror"] is False
    client._parse_cloud_mirror(None)
    assert "cloud_mirror" not in client.data
    assert "cloud_mirror_attrs" not in client.data
