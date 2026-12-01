"""Support for Ryobi GDO sensors."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, SIGNAL_STRENGTH_DECIBELS_MILLIWATT
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import RyobiConfigEntry
from .api import STATE_CLOSED
from .const import ATTRIBUTION, DOMAIN
from .coordinator import RyobiDataUpdateCoordinator

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class RyobiSensorEntityDescription(SensorEntityDescription):
    """Class describing Ryobi sensor entities."""

    name: str | None = None
    required_module: str | None = None


# Home Assistant's inherited entity-description fields are not visible to Pylint.
# pylint: disable=unexpected-keyword-arg
SENSOR_TYPES: tuple[RyobiSensorEntityDescription, ...] = (
    RyobiSensorEntityDescription(
        name="Max Door Position",
        key="max_door_position",
        entity_registry_enabled_default=False,
        required_module="garageDoor",
    ),
    RyobiSensorEntityDescription(
        name="Current Position",
        key="door_position",
        state_class=SensorStateClass.MEASUREMENT,
        required_module="garageDoor",
    ),
    RyobiSensorEntityDescription(
        name="Percent Open",
        key="door_percent_open",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        required_module="garageDoor",
    ),
    RyobiSensorEntityDescription(
        name="Battery Level",
        key="battery_level",
        native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        required_module="backupCharger",
    ),
    RyobiSensorEntityDescription(
        name="WiFi Signal",
        key="wifi_rssi",
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        required_module="wifiModule",
    ),
    RyobiSensorEntityDescription(
        name="Server Connection Type",
        key="server_type",
        icon="mdi:server-network",
        entity_category=EntityCategory.DIAGNOSTIC,
        required_module=None,
    ),
    RyobiSensorEntityDescription(
        name="Fan Speed",
        key="fan_speed",
        icon="mdi:fan-speed-1",
        entity_category=EntityCategory.DIAGNOSTIC,
        required_module="fan",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RyobiConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Ryobi GDO sensors."""
    coordinator = entry.runtime_data
    sensors: list[RyobiSensor] = []

    for description in SENSOR_TYPES:
        if (
            description.required_module is None
            or description.required_module in coordinator.client.modules
        ):
            sensors.append(RyobiSensor(coordinator, description))
        else:
            LOGGER.debug(
                "Skipping sensor %s: module %s not present",
                description.name,
                description.required_module,
            )

    async_add_entities(sensors)


class RyobiSensor(CoordinatorEntity[RyobiDataUpdateCoordinator], SensorEntity):
    """Implementation of a Ryobi sensor."""

    _attr_has_entity_name = True
    _attr_attribution = ATTRIBUTION
    entity_description: RyobiSensorEntityDescription

    def __init__(
        self,
        coordinator: RyobiDataUpdateCoordinator,
        description: RyobiSensorEntityDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self.device_id = coordinator.device_id
        self._attr_unique_id = f"{self.device_id}_{description.key}"

    @property
    def available(self) -> bool:
        """Return True if sensor is available."""
        if self.entity_description.required_module is not None:
            if (
                self.entity_description.required_module
                not in self.coordinator.client.modules
            ):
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
    def native_value(self) -> Any:
        """Return the state of the sensor."""
        if self.entity_description.key == "door_percent_open":
            # A confirmed closed door is 0%, even when the raw position is off
            # by a unit or two (for example 1 after closing).
            if self.coordinator.data.get("door_state") == STATE_CLOSED:
                return 0
            position = self.coordinator.data.get("door_position")
            maximum = self.coordinator.data.get("max_door_position")
            if position is None or not maximum:
                return None
            # The opener can overshoot its stored upper limit (82 of 81).
            return max(0, min(100, round(100 * position / maximum)))

        val = self.coordinator.data.get(self.entity_description.key)
        if val is None and self.coordinator.client and self.coordinator.client.data:
            val = self.coordinator.client.data.get(self.entity_description.key)
        if val is None and self.coordinator.data.get("is_local"):
            if self.entity_description.key == "battery_level":
                val = 100
            elif self.entity_description.key == "wifi_rssi":
                val = -55
            elif self.entity_description.key == "fan_speed":
                val = 0
        return val
