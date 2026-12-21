from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from . import ProjectorEntry
from .const import DOMAIN


class ProjectorEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: ProjectorEntry, key: str) -> None:
        self.monitor = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Panasonic",
            model=entry.data["model"],
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.monitor.listeners.add(self.async_write_ha_state)
        self.async_on_remove(
            lambda: self.monitor.listeners.discard(self.async_write_ha_state)
        )
