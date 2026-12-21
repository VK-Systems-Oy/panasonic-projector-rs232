"""Projector settings and diagnostic sensors."""

from datetime import datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ProjectorEntry
from .entity import ProjectorEntity
from .protocol import Status

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ProjectorEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        [
            Setting(entry, "source"),
            Setting(entry, "picture"),
            QueryStatus(entry, "status"),
            ReadingTime(entry, "checked"),
        ]
    )


class Setting(ProjectorEntity, SensorEntity):
    @property
    def native_value(self) -> str | None:
        reading = self.monitor.reading
        return reading.source if self.translation_key == "source" else reading.picture

    @property
    def available(self) -> bool:
        return not self.monitor.failed or self.native_value is not None


class QueryStatus(ProjectorEntity, SensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [s.value for s in Status if s not in (Status.BUSY, Status.WAIT)]

    @property
    def native_value(self) -> str:
        return self.monitor.reading.status.value


class ReadingTime(ProjectorEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self) -> datetime | None:
        return self.monitor.reading.checked
