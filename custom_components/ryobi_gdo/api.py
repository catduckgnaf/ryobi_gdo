"""API interface for Ryobi GDO."""

from __future__ import annotations

import asyncio
import json
import logging
from collections import abc
from contextlib import suppress
from typing import Any

import aiohttp

from .const import (
    DEFAULT_HOST,
    DEVICE_GET_ENDPOINT,
    GARAGE_UPDATE_MSG,
    LOGIN_ENDPOINT,
    REQUEST_TIMEOUT,
    WS_AUTH_OK,
    WS_OK,
)
from .websocket import (
    SIGNAL_CONNECTION_STATE,
    STATE_CONNECTED,
    STATE_STOPPED,
    RyobiWebSocket,
)

STATE_CLOSED = "closed"
STATE_CLOSING = "closing"
STATE_OPEN = "open"
STATE_OPENING = "opening"

POSITION_FIELDS = {
    "doorPosition": ("door_position", 0),
    "maxDoorPosition": ("max_door_position", 1),
}


# Ryobi's backupCharger chargeLevel value for "no battery" (enum minimum -1).
NO_BATTERY = -1
# wifiModule text attributes and the data keys they are stored under.
WIFI_TEXT_FIELDS = {"ssid": "wifi_ssid", "ipAddr": "wifi_ip"}

LOGGER = logging.getLogger(__name__)


def door_percent_open(data: dict[str, Any]) -> int | None:
    """Return how far open the door is, 0-100, or None when unknown.

    A door the opener reports closed is 0%, even when the raw counter settles
    at 1. The counter can also overshoot the stored upper limit (82 of 81),
    so the result is clamped.
    """
    if data.get("door_state") == STATE_CLOSED:
        return 0
    position = data.get("door_position")
    maximum = data.get("max_door_position")
    if position is None or not maximum:
        return None
    return max(0, min(100, round(100 * position / maximum)))


METHOD = "method"
PARAMS = "params"
RESULT = "result"


class RyobiApiError(Exception):
    """Base exception for Ryobi API errors."""


class RyobiAuthError(RyobiApiError):
    """Exception for authentication errors."""


class RyobiConnectionError(RyobiApiError):
    """Exception for connection errors."""


class APIKeyError(RyobiAuthError):
    """Exception for missing API key."""


class RyobiApiClient:
    """Class for interacting with the Ryobi Garage Door Opener API."""

    DOOR_STATE = {
        "0": STATE_CLOSED,
        "1": STATE_OPEN,
        "2": STATE_CLOSING,
        "3": STATE_OPENING,
        "4": "fault",
    }

    def __init__(  # pylint: disable=too-many-positional-arguments
        self,
        username: str,
        password: str,
        session: aiohttp.ClientSession | None = None,
        device_id: str | None = None,
        host: str = DEFAULT_HOST,
    ) -> None:
        """Initialize the API object."""
        self.username = username
        self.password = password
        self.device_id = device_id
        self.host = host or DEFAULT_HOST
        self.is_local = self.clean_host != DEFAULT_HOST
        self.door_state: str | None = None
        self.light_state: bool | None = None
        self.battery_level: int | None = None
        self.api_key: str | None = None
        self._data: dict[str, Any] = {
            "door_fault": False,
            "server_type": "Local Server" if self.is_local else "Ryobi Cloud",
            "is_local": self.is_local,
            "server_host": self.host,
        }
        self.ws: RyobiWebSocket | None = None
        self.callback: abc.Callable | None = None
        self.socket_state: str | None = None
        self.ws_connected = False
        self._ws_listen_task: asyncio.Task | None = None
        self._modules: dict[str, str] = {}
        self._module_instances: dict[str, list[str]] = {}
        self.session = session

    @property
    def data(self) -> dict[str, Any]:
        """Return the latest device data."""
        return self._data

    @property
    def modules(self) -> dict[str, str]:
        """Return the active device modules."""
        return self._modules

    def module_instances(self, module: str) -> list[str]:
        """Return every dtm key for a module type, in stable order."""
        if self._module_instances.get(module):
            return self._module_instances[module]
        if module in self._modules:
            return [self._modules[module]]
        return []

    @property
    def http_scheme(self) -> str:
        """Return http or https based on host."""
        if self.host.startswith("http://"):
            return "http"
        if self.host.startswith("https://"):
            return "https"
        clean = self.clean_host
        if (
            ":" in clean
            or clean.startswith("127.")
            or clean.startswith("192.168.")
            or clean.startswith("10.")
            or clean.startswith("172.")
            or "localhost" in clean
        ):
            return "http"
        return "https"

    @property
    def clean_host(self) -> str:
        """Return host without protocol prefix."""
        h = self.host.strip()
        if h.startswith("http://"):
            return h[7:]
        if h.startswith("https://"):
            return h[8:]
        if h.startswith("ws://"):
            return h[5:]
        if h.startswith("wss://"):
            return h[6:]
        return h

    def get_url(self, endpoint: str) -> str:
        """Construct full HTTP URL."""
        return f"{self.http_scheme}://{self.clean_host}/{endpoint}"

    async def _process_request(
        self, url: str, method: str, data: dict[str, str]
    ) -> dict | None:
        """Process HTTP requests."""
        if self.session is None:
            LOGGER.error("No aiohttp session available to process request")
            return None

        http_method = getattr(self.session, method.lower())
        LOGGER.debug("Connecting to %s using %s", url, method)
        reply = None
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                async with http_method(url, data=data) as response:
                    server_hdr = response.headers.get("X-Server", "")
                    if (
                        "Ryobi-Local-Server" in server_hdr
                        or self.clean_host != DEFAULT_HOST
                    ):
                        self.is_local = True

                    raw_reply = await response.text()
                    try:
                        reply = json.loads(raw_reply)
                        if not isinstance(reply, dict):
                            reply = None
                        elif (
                            reply.get("server_type") == "local"
                            or reply.get("local_server") is True
                        ):
                            self.is_local = True
                    except ValueError:
                        LOGGER.warning("Reply was not in JSON format: %s", raw_reply)

                    if response.status in [401, 403]:
                        LOGGER.warning(
                            "Authentication failed on %s: %s", url, raw_reply
                        )
                        return None
                    if response.status in [404, 405, 500]:
                        LOGGER.warning("HTTP Error %s: %s", response.status, raw_reply)
        except TimeoutError:
            LOGGER.error("Timeout connecting to %s", url)
        except aiohttp.ClientError as err:
            LOGGER.error("Client error connecting to %s: %s", url, err)
        except Exception as err:  # pylint: disable=broad-except
            LOGGER.exception("Unexpected error during HTTP request to %s: %s", url, err)
        return reply

    async def get_api_key(self) -> bool:
        """Get API key from Ryobi."""
        url = self.get_url(LOGIN_ENDPOINT)
        data = {"username": self.username, "password": self.password}
        request = await self._process_request(url, "post", data)
        if request is None:
            return False
        try:
            resp_meta = request["result"]["metaData"]
            self.api_key = resp_meta["wskAuthAttempts"][0]["apiKey"]
            return True
        except (KeyError, IndexError, TypeError) as err:
            LOGGER.error("Failed to parse API key from response: %s", err)
            return False

    async def check_device_id(self) -> bool:
        """Check if configured device_id exists on Ryobi account."""
        url = self.get_url(DEVICE_GET_ENDPOINT)
        data = {"username": self.username, "password": self.password}
        request = await self._process_request(url, "get", data)
        if request is None:
            return False
        try:
            result = request.get("result", [])
            for device in result:
                if device.get("varName") == self.device_id:
                    return True
        except (KeyError, TypeError):
            return False
        return False

    async def get_devices(self) -> dict[str, str]:
        """Return dict of devices found: {varName: friendly_name}."""
        devices: dict[str, str] = {}
        url = self.get_url(DEVICE_GET_ENDPOINT)
        data = {"username": self.username, "password": self.password}
        request = await self._process_request(url, "get", data)
        if request is None:
            return devices
        try:
            result = request.get("result", [])
            for device in result:
                var_name = device.get("varName")
                meta_data = device.get("metaData", {})
                name = meta_data.get("name", var_name)
                if var_name:
                    devices[var_name] = name
        except (KeyError, TypeError) as err:
            LOGGER.error("Error parsing device list: %s", err)
        return devices

    def _update_door_state(self, value: Any) -> None:
        """Update the cover state and keep a reported fault until closed."""
        state = self.DOOR_STATE.get(str(value))
        if state is None:
            # An unrecognized value is reported as a fault, so the Door Fault
            # sensor must agree with the cover.
            LOGGER.debug("Unrecognized doorState value: %s", value)
            state = "fault"
        self._data["door_state"] = state
        if state == "fault":
            self._data["door_fault"] = True
        elif state == STATE_CLOSED:
            self._data["door_fault"] = False

    def _update_door_position(self, attribute: str, value: Any) -> None:
        """Store a valid raw position or mark the reading unknown."""
        key, minimum = POSITION_FIELDS[attribute]
        position: int | None = None
        # bool is an int subclass, but True is not a position.
        if isinstance(value, int) and not isinstance(value, bool):
            position = value
        elif isinstance(value, str):
            try:
                position = int(value)
            except ValueError:
                position = None
        self._data[key] = (
            position if position is not None and minimum <= position < 0xFE else None
        )

    def _update_battery(self, value: Any) -> None:
        """Store the backup battery charge.

        Ryobi's chargeLevel runs from -1 to 100: -1 means no battery is
        fitted, otherwise the charge in percent (0, 25, 50, 75 or 100).
        """
        try:
            level = int(value)
        except (ValueError, TypeError):
            level = None
        if level is not None and 0 <= level <= 100:
            self._data["battery_level"] = level
            self._data["battery_present"] = True
        else:
            self._data["battery_level"] = None
            self._data["battery_present"] = False if level == NO_BATTERY else None

    def _parse_wifi_update(self, module_name: str, value_dict: dict) -> None:
        """Apply one pushed wifiModule attribute."""
        if "value" not in value_dict:
            return
        if module_name == "rssi":
            self._data["wifi_rssi"] = value_dict["value"]
        elif module_name in WIFI_TEXT_FIELDS:
            self._update_wifi_text(WIFI_TEXT_FIELDS[module_name], value_dict["value"])

    def _update_wifi_text(self, key: str, value: Any) -> None:
        """Store a Wi-Fi text attribute (SSID, IP address) if it is real."""
        # The cloud template defaults are "?" and "0.0.0.0", not real values.
        real = isinstance(value, str) and value not in ("", "?", "0.0.0.0")
        self._data[key] = value if real else None

    def _parse_garage_door(self, dtm: dict[str, Any]) -> None:
        """Parse core garage door state values."""
        if "garageDoor" not in self._modules:
            return
        gdo_key = self._modules["garageDoor"]
        gdo_at = dtm.get(gdo_key, {}).get("at", {})
        if "doorState" in gdo_at:
            self._update_door_state(gdo_at["doorState"].get("value"))
        if "sensorFlag" in gdo_at:
            self._data["safety"] = gdo_at["sensorFlag"].get("value")
        if "vacationMode" in gdo_at:
            self._data["vacationMode"] = gdo_at["vacationMode"].get("value")
        if "motionSensor" in gdo_at:
            self._data["motion"] = gdo_at["motionSensor"].get("value")
        for attribute in POSITION_FIELDS:
            if attribute in gdo_at:
                self._update_door_position(attribute, gdo_at[attribute].get("value"))

    def _parse_accessories(self, dtm: dict[str, Any]) -> None:
        """Parse accessory plug-in module values."""
        if "garageLight" in self._modules:
            light_at = dtm.get(self._modules["garageLight"], {}).get("at", {})
            if "lightState" in light_at:
                self._data["light_state"] = light_at["lightState"].get("value")

        if "backupCharger" in self._modules:
            charger_at = dtm.get(self._modules["backupCharger"], {}).get("at", {})
            if "chargeLevel" in charger_at:
                self._update_battery(charger_at["chargeLevel"].get("value"))

        if "wifiModule" in self._modules:
            wifi_at = dtm.get(self._modules["wifiModule"], {}).get("at", {})
            if "rssi" in wifi_at:
                raw_rssi = wifi_at["rssi"].get("value")
                try:
                    self._data["wifi_rssi"] = int(raw_rssi)
                except (ValueError, TypeError):
                    self._data["wifi_rssi"] = None
            for attribute, data_key in WIFI_TEXT_FIELDS.items():
                if attribute in wifi_at:
                    self._update_wifi_text(data_key, wifi_at[attribute].get("value"))

        if "parkAssistLaser" in self._modules:
            laser_at = dtm.get(self._modules["parkAssistLaser"], {}).get("at", {})
            if "moduleState" in laser_at:
                self._data["park_assist"] = laser_at["moduleState"].get("value")

        if "inflator" in self._modules:
            inflator_at = dtm.get(self._modules["inflator"], {}).get("at", {})
            if "moduleState" in inflator_at:
                self._data["inflator"] = inflator_at["moduleState"].get("value")

        if "btSpeaker" in self._modules:
            speaker_at = dtm.get(self._modules["btSpeaker"], {}).get("at", {})
            if "moduleState" in speaker_at:
                self._data["bt_speaker"] = speaker_at["moduleState"].get("value")
            if "micEnable" in speaker_at:
                self._data["micStatus"] = speaker_at["micEnable"].get("value")

        for idx, fan_key in enumerate(self.module_instances("fan")):
            fan_at = dtm.get(fan_key, {}).get("at", {})
            speed = fan_at.get("speed", {}).get("value")
            state = fan_at.get("moduleState", {}).get("value")
            if speed is None and state is None:
                continue
            if speed is not None:
                self._data[f"fan_speed_{idx}"] = speed
            self._data[f"fan_{idx}"] = (
                state if state is not None else (1 if (speed or 0) > 0 else 0)
            )
            if idx == 0:
                # Back-compat keys for the existing diagnostic sensor.
                self._data["fan_speed"] = self._data.get("fan_speed_0", 0)
                self._data["fan"] = self._data["fan_0"]

        if "camera" in self._modules or "securityCamera" in self._modules:
            cam_key = self._modules.get("camera") or self._modules.get("securityCamera")
            cam_at = dtm.get(cam_key, {}).get("at", {})
            if "moduleState" in cam_at:
                self._data["camera_state"] = bool(cam_at["moduleState"].get("value", 1))
            if "recordingState" in cam_at:
                self._data["camera_recording"] = bool(
                    cam_at["recordingState"].get("value", 0)
                )

    async def update(self) -> bool:
        """Update door status and module metadata from Ryobi."""
        if self.api_key is None and not await self.get_api_key():
            LOGGER.error("Problem obtaining API key")
            return False

        if not self.device_id:
            LOGGER.error("No device ID configured")
            return False

        url = self.get_url(f"{DEVICE_GET_ENDPOINT}/{self.device_id}")
        data = {"username": self.username, "password": self.password}
        request = await self._process_request(url, "get", data)
        if request is None:
            return False

        try:
            result_list = request.get("result", [])
            if not result_list:
                LOGGER.error("Empty result received for device %s", self.device_id)
                return False

            first_result = result_list[0]
            dtm = first_result.get("deviceTypeMap", {})

            await self._index_modules(dtm)
            self._parse_garage_door(dtm)
            self._parse_accessories(dtm)

            if "metaData" in first_result and "name" in first_result["metaData"]:
                self._data["device_name"] = first_result["metaData"]["name"]
            else:
                self._data.setdefault("device_name", f"Ryobi GDO {self.device_id}")

            self._data["server_type"] = (
                "Local Server" if self.is_local else "Ryobi Cloud"
            )
            self._data["is_local"] = self.is_local
            self._data["server_host"] = self.host
            self._parse_cloud_mirror(request.get("cloud_mirror"))

            LOGGER.debug("Updated data: %s", self._data)

            if not self.ws and self.api_key and self.device_id and self.session:
                self.ws = RyobiWebSocket(
                    self._process_message,
                    self.username,
                    self.api_key,
                    self.device_id,
                    session=self.session,
                    host=self.host,
                )

            return True

        except (KeyError, IndexError, TypeError) as error:
            LOGGER.error("Exception while parsing update response: %s", error)
            return False

    def _parse_cloud_mirror(self, mirror: Any) -> None:
        """Record ryobi-local-server's optional cloud mirror (beta) status.

        The block is present only when the server's cloud_mirror option is on.
        Without it nothing is stored, so no Cloud Mirror entity is created.
        """
        if not isinstance(mirror, dict) or mirror.get("enabled") is not True:
            self._data.pop("cloud_mirror", None)
            self._data.pop("cloud_mirror_attrs", None)
            return
        self._data["cloud_mirror"] = mirror.get("connected") is True
        self._data["cloud_mirror_attrs"] = {
            "status_only": mirror.get("status_only") is True,
            "last_error": mirror.get("last_error"),
            "since": mirror.get("since"),
        }

    async def _index_modules(self, dtm: dict) -> bool:
        """Index and add modules to dictionary, ignoring empty ports."""
        module_list = [
            "garageDoor",
            "backupCharger",
            "garageLight",
            "wifiModule",
            "parkAssistLaser",
            "inflator",
            "btSpeaker",
            "fan",
            "camera",
            "securityCamera",
            "extCord",
        ]
        frame: dict[str, str] = {}
        instances: dict[str, list[str]] = {}
        try:
            for key, val in dtm.items():
                if isinstance(val, dict):
                    meta = val.get("metaData", {})
                    module_id = meta.get("moduleId") if isinstance(meta, dict) else None
                    if module_id is None:
                        module_id = (
                            val.get("at", {})
                            .get("moduleId", {})
                            .get("value")
                        )
                    if module_id == 255 or str(module_id) == "255":
                        continue
                for module in module_list:
                    if module.lower() in key.lower():
                        instances.setdefault(module, []).append(key)
        except Exception as err:  # pylint: disable=broad-except
            LOGGER.error("Problem parsing module list: %s", err)
            return False
        for module, keys in instances.items():
            keys.sort()
            frame[module] = keys[0]
        self._modules = frame
        self._module_instances = instances
        LOGGER.debug(
            "Indexed active modules: %s",
            {module: len(keys) for module, keys in instances.items()},
        )
        return True

    def get_module(self, module: str, index: int = 0) -> int:
        """Return module port number for device."""
        keys = self.module_instances(module)
        if not keys or index < 0 or index >= len(keys):
            LOGGER.warning(
                "Module %s instance %s not found in indexed modules", module, index
            )
            if module in ("garageDoor", "garageLight"):
                return 7
            return 0
        val = str(keys[index])
        if "_" in val:
            parts = val.split("_")
            for part in parts:
                if part.isdigit():
                    return int(part)
        elif val.isdigit():
            return int(val)
        return 7 if module in ("garageDoor", "garageLight") else 0

    def get_module_type(self, module: str) -> int:
        """Return module type for device."""
        module_type = {
            "garageDoor": 5,
            "backupCharger": 6,
            "garageLight": 5,
            "wifiModule": 7,
            "parkAssistLaser": 1,
            "inflator": 4,
            "btSpeaker": 2,
            "fan": 3,
        }
        return module_type.get(module, 0)

    async def ws_connect(self) -> None:
        """Connect to websocket."""
        if self.api_key is None and not await self.get_api_key():
            raise APIKeyError("Could not retrieve API key for WebSocket")

        if not self.ws and self.session and self.api_key and self.device_id:
            self.ws = RyobiWebSocket(
                self._process_message,
                self.username,
                self.api_key,
                self.device_id,
                session=self.session,
                host=self.host,
            )

        if self.ws and (self._ws_listen_task is None or self._ws_listen_task.done()):
            self._ws_listen_task = asyncio.create_task(self.ws.listen())

    async def ws_disconnect(self) -> None:
        """Stop the WebSocket listener and wait for it to exit."""
        if self._ws_listen_task and not self._ws_listen_task.done():
            self._ws_listen_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._ws_listen_task
        if self.ws:
            await self.ws.close()

    async def _process_message(
        self, msg_type: str, msg: Any, error: str | None = None
    ) -> None:
        """Process websocket data and handle connection signaling."""
        LOGGER.debug(
            "Websocket callback msg_type: %s, msg: %s, err: %s", msg_type, msg, error
        )

        if msg_type == SIGNAL_CONNECTION_STATE:
            self.ws_connected = msg == STATE_CONNECTED
            if msg == STATE_STOPPED and error:
                LOGGER.error("Websocket stopped with error: %s", error)

            if self.callback is not None:
                await self.callback()

        elif msg_type == "data" and isinstance(msg, dict):
            message = msg
            if METHOD in message:
                if message[METHOD] == GARAGE_UPDATE_MSG and PARAMS in message:
                    await self.parse_message(message[PARAMS])
                elif message[METHOD] == WS_AUTH_OK:
                    authorized = message.get(PARAMS, {}).get("authorized", False)
                    if authorized:
                        LOGGER.debug("Websocket API key authorized")
                    else:
                        LOGGER.error("Websocket API key authorization failed")
            elif RESULT in message:
                result_obj = message.get(RESULT, {})
                if isinstance(result_obj, dict):
                    if result_obj.get(RESULT) == WS_OK:
                        LOGGER.debug("Websocket command ACK OK")
                    if result_obj.get("authorized"):
                        LOGGER.debug("Websocket user authorization OK")
        else:
            LOGGER.debug("Unknown websocket event: %s type: %s", msg, msg_type)

    def _parse_module_update(self, key: str, value_dict: dict[str, Any]) -> None:
        """Parse one module attribute update from WebSocket push data."""
        parts = key.split(".")
        module_name = parts[1] if len(parts) > 1 else key

        if "garageDoor" in key:
            if module_name == "doorState" and "value" in value_dict:
                self._update_door_state(value_dict["value"])
            elif module_name == "motionSensor" and "value" in value_dict:
                self._data["motion"] = value_dict["value"]
            elif module_name == "vacationMode" and "value" in value_dict:
                self._data["vacationMode"] = value_dict["value"]
            elif module_name == "sensorFlag" and "value" in value_dict:
                self._data["safety"] = value_dict["value"]
            elif module_name in POSITION_FIELDS and "value" in value_dict:
                self._update_door_position(module_name, value_dict["value"])
            # The cover's attributes describe its doorState. Position arrives
            # about every 1.5 s while the door moves and must not replace them.
            if module_name == "doorState":
                self._data["door_attributes"] = dict(value_dict)
        elif "garageLight" in key:
            if module_name == "lightState" and "value" in value_dict:
                self._data["light_state"] = value_dict["value"]
            self._data["light_attributes"] = dict(value_dict)
        elif "parkAssistLaser" in key:
            if module_name == "moduleState" and "value" in value_dict:
                self._data["park_assist"] = value_dict["value"]
        elif "btSpeaker" in key:
            if module_name == "moduleState" and "value" in value_dict:
                self._data["bt_speaker"] = value_dict["value"]
            elif module_name in ("micEnable", "micEnabled") and "value" in value_dict:
                self._data["micStatus"] = value_dict["value"]
        elif "inflator" in key:
            if module_name == "moduleState" and "value" in value_dict:
                self._data["inflator"] = value_dict["value"]
        elif "backupCharger" in key:
            if module_name in ("chargeLevel", "batteryLevel") and "value" in value_dict:
                self._update_battery(value_dict["value"])
        elif "wifiModule" in key:
            self._parse_wifi_update(module_name, value_dict)
        elif "fan" in key:
            fan_keys = self.module_instances("fan")
            idx = fan_keys.index(parts[0]) if parts[0] in fan_keys else 0
            if module_name == "speed" and "value" in value_dict:
                self._data[f"fan_speed_{idx}"] = value_dict["value"]
                self._data[f"fan_{idx}"] = 1 if value_dict["value"] > 0 else 0
            elif module_name == "moduleState" and "value" in value_dict:
                self._data[f"fan_{idx}"] = value_dict["value"]
            if idx == 0:
                self._data["fan_speed"] = self._data.get("fan_speed_0", 0)
                self._data["fan"] = self._data.get("fan_0", 0)

    async def parse_message(self, data: dict) -> None:
        """Parse incoming updated data from WebSocket push."""
        if not isinstance(data, dict):
            return

        if self.device_id and data.get("varName") != self.device_id:
            LOGGER.debug(
                "Websocket update for %s ignored (expected %s)",
                data.get("varName"),
                self.device_id,
            )
            return

        for key, value_dict in data.items():
            if key in ["topic", "varName", "id"] or not isinstance(value_dict, dict):
                continue

            LOGGER.debug("Websocket parsing update for item %s: %s", key, value_dict)
            self._parse_module_update(key, value_dict)

        if self.callback is not None:
            await self.callback()
