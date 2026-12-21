# pylint: disable=protected-access,redefined-outer-name
"""Global fixtures for integration."""
import os
from unittest.mock import Mock, patch

from aiohttp import ClientResponse
from aioresponses import aioresponses
import pytest

from custom_components.ryobi_gdo.api import RyobiApiClient

pytest_plugins = "pytest_homeassistant_custom_component"  # pylint: disable=invalid-name

# aioresponses 0.7.x builds aiohttp responses without stream_writer.
# aiohttp 3.13+ requires that argument, so the mock login never returns
# and every setup test sees an empty device.
_orig_client_response_init = ClientResponse.__init__


def _client_response_init(self, method, url, *args, **kwargs):
    """Supply the stream writer aioresponses does not know about."""
    kwargs.setdefault("stream_writer", Mock(output_size=0))
    return _orig_client_response_init(self, method, url, *args, **kwargs)


ClientResponse.__init__ = _client_response_init  # type: ignore[method-assign]

TEST_URL_API = "https://tti.tiwiconnect.com/api/login"
TEST_URL_DEVICES = "https://tti.tiwiconnect.com/api/devices"
TEST_URL_DEVICE = "https://tti.tiwiconnect.com/api/devices/fakedeviceID02"
TEST_WS_SERVER = "wss://tti.tiwiconnect.com/api/wsrpc"


# This fixture enables loading custom integrations in all tests.
# Remove to enable selective use of this fixture
@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Automatically enable loading custom integrations in all tests."""
    yield


@pytest.fixture(scope="session", autouse=True)
def mock_bluetooth_adapters():
    """Skip Bluetooth adapter setup for the Ryobi network tests."""


# This fixture is used to prevent HomeAssistant from attempting to create and dismiss persistent
# notifications. These calls would fail without this fixture since the persistent_notification
# integration is never loaded during a test.
@pytest.fixture(name="skip_notifications", autouse=True)
def skip_notifications_fixture():
    """Skip notification calls."""
    with patch("homeassistant.components.persistent_notification.async_create"), patch(
        "homeassistant.components.persistent_notification.async_dismiss"
    ):
        yield


@pytest.fixture(name="mock_api_key")
def mock_api_key(mock_aioclient):
    """Mock API call for API key endpoint."""
    mock_aioclient.post(
        TEST_URL_API,
        status=200,
        body=load_fixture("api.json"),
        repeat=True,
    )
    return RyobiApiClient(username="TestUser", password="FakePassword")


@pytest.fixture(name="mock_devices")
def mock_devices(mock_aioclient):
    """Mock API call for API key endpoint."""
    mock_aioclient.get(
        TEST_URL_DEVICES,
        status=200,
        body=load_fixture("devices.json"),
        repeat=True,
    )
    return RyobiApiClient(username="TestUser", password="FakePassword")


@pytest.fixture(name="mock_device")
def mock_device(mock_aioclient):
    """Mock API call for API key endpoint."""
    mock_aioclient.get(
        TEST_URL_DEVICE,
        status=200,
        body=load_fixture("device_id_GDO200.json"),
        repeat=True,
    )
    return RyobiApiClient(
        username="TestUser", password="FakePassword", device_id="fakedeviceID02"
    )


@pytest.fixture(name="mock_ws")
async def mock_ws(mock_aioclient):
    """Mock API call for API key endpoint."""
    with patch(
        "custom_components.ryobi_gdo.api.RyobiApiClient.ws_connect"
    ) as mock_value:
        mock_value.return_value = True
        yield


@pytest.fixture()
def mock_ws_start():
    """Mock charger fw data."""
    with patch(
        "custom_components.ryobi_gdo.api.RyobiApiClient.ws_connect"
    ) as mock_value:
        mock_value.return_value = True
        yield mock_value


@pytest.fixture
def mock_aioclient():
    """Fixture to mock aioclient calls."""
    with aioresponses() as m:
        yield m


def load_fixture(filename):
    """Load a fixture."""
    path = os.path.join(os.path.dirname(__file__), "fixtures", filename)
    with open(path, encoding="utf-8") as fptr:
        return fptr.read()
