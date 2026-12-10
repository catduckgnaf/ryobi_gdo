"""Binary sensor platform for Ryobi GDO."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import RyobiConfigEntry
from .const import DOMAIN
from .coordinator import RyobiDataUpdateCoordinator

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class RyobiBinarySensorEntityDescription(BinarySensorEntityDescription):
    """Class describing Ryobi binary sensor entities."""

    name: str | None = None
    required_module: str | None = None
    # Created only when the server reports this key (optional server features).
    required_data_key: str | None = None


# Home Assistant's inherited entity-description fields are not visible to Pylint.
# pylint: disable=unexpected-keyword-arg
BINARY_SENSORS: tuple[RyobiBinarySensorEntityDescription, ...] = (
    RyobiBinarySensorEntityDescription(
        name="Motion",
        key="motion",
        device_class=BinarySensorDeviceClass.MOTION,
        required_module="garageDoor",
    ),
    RyobiBinarySensorEntityDescription(
        name="Safety Sensor",
        key="safety",
        device_class=BinarySensorDeviceClass.PROBLEM,
        icon="mdi:laser-pointer",
        required_module="garageDoor",
    ),
    RyobiBinarySensorEntityDescription(
        name="Door Fault",
        key="door_fault",
        device_class=BinarySensorDeviceClass.PROBLEM,
        required_module="garageDoor",
    ),
    RyobiBinarySensorEntityDescription(
        name="Vacation Mode",
        key="vacationMode",
        icon="mdi:wallet-travel",
        required_module="garageDoor",
    ),
    RyobiBinarySensorEntityDescription(
        name="Park Assist Laser",
        key="park_assist",
        icon="mdi:laser-pointer",
        required_module="parkAssistLaser",
    ),
    RyobiBinarySensorEntityDescription(
        name="Bluetooth Speaker",
        key="bt_speaker",
        icon="mdi:speaker",
        required_module="btSpeaker",
    ),
    RyobiBinarySensorEntityDescription(
        name="Microphone",
        key="micStatus",
        icon="mdi:microphone",
        required_module="btSpeaker",
    ),
    RyobiBinarySensorEntityDescription(
        name="Inflator Running",
        key="inflator",
        device_class=BinarySensorDeviceClass.RUNNING,
        icon="mdi:tire",
        required_module="inflator",
    ),
    RyobiBinarySensorEntityDescription(
        name="Fan Running",
        key="fan",
        device_class=BinarySensorDeviceClass.RUNNING,
        icon="mdi:fan",
        required_module="fan",
    ),
    RyobiBinarySensorEntityDescription(
        name="Server Connection",
        key="websocket",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        required_module=None,
    ),
    RyobiBinarySensorEntityDescription(
        name="Cloud Mirror",
        key="cloud_mirror",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        icon="mdi:cloud-sync",
        entity_category=EntityCategory.DIAGNOSTIC,
        required_data_key="cloud_mirror",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RyobiConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Define the binary_sensor platform."""
    coordinator = entry.runtime_data
    binary_sensors: list[RyobiBinarySensor] = []

    for description in BINARY_SENSORS:
        if (
            description.required_data_key is not None
            and description.required_data_key not in (coordinator.data or {})
        ):
            continue
        # Check module presence
        if (
            description.required_module is None
            or description.required_module in coordinator.client.modules
        ):
            binary_sensors.append(RyobiBinarySensor(coordinator, description))
        else:
            LOGGER.debug(
                "Skipping binary sensor %s: module %s not present on device",
                description.name,
                description.required_module,
            )

    async_add_entities(binary_sensors)


class RyobiBinarySensor(
    CoordinatorEntity[RyobiDataUpdateCoordinator], BinarySensorEntity
):
    """Ryobi GDO binary sensor class."""

    _attr_has_entity_name = True
    entity_description: RyobiBinarySensorEntityDescription

    def __init__(
        self,
        coordinator: RyobiDataUpdateCoordinator,
        description: RyobiBinarySensorEntityDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self.device_id = coordinator.device_id
        self._key = description.key
        self._attr_unique_id = f"{self.device_id}_{description.key}"

    @property
    def available(self) -> bool:
        """Return True if binary sensor is available."""
        if self.entity_description.required_module is not None:
            if (
                self.entity_description.required_module
                not in self.coordinator.client.modules
            ):
                return False
        if (
            self.entity_description.required_data_key is not None
            and self.entity_description.required_data_key
            not in (self.coordinator.data or {})
        ):
            # The server option was turned off after setup.
            return False
        return super().available

    @property
    def device_info(self) -> DeviceInfo:
        """Return device registry information for this entity."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.device_id)},
            manufacturer="Ryobi",
            model="GDO",
            name=self.coordinator.data.get(
                "device_name", f"Ryobi GDO {self.device_id}"
            ),
            serial_number=self.device_id,
        )

    @property
    def is_on(self) -> bool | None:
        """Return True if the binary sensor is on."""
        if self._key == "websocket":
            return bool(self.coordinator.client.ws_connected)

        val = self.coordinator.data.get(self._key)
        if val is None:
            return None
        return bool(val == 1 or val is True)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return entity specific state attributes."""
        if self._key == "websocket":
            is_local = bool(self.coordinator.client.is_local)
            server_type = "Local Server" if is_local else "Ryobi Cloud"
            return {
                "server_type": server_type,
                "is_local": is_local,
                "server_host": self.coordinator.client.host,
                "websocket_listening": bool(self.coordinator.client.ws_connected),
            }
        if self._key == "cloud_mirror":
            return dict(self.coordinator.data.get("cloud_mirror_attrs") or {})
        return {}
