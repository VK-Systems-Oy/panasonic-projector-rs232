"""Settings with manufacturer-defined value lists and readback."""

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ProjectorEntry
from .entity import ProjectorEntity
from .protocol import SETTINGS

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ProjectorEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(Setting(entry, key) for key in SETTINGS if key != "freeze")


class Setting(ProjectorEntity, SelectEntity):
    def __init__(self, entry: ProjectorEntry, key: str) -> None:
        super().__init__(entry, key)
        self.key = key
        self._attr_options = list(SETTINGS[key][2].values())
        self._attr_entity_registry_enabled_default = key != "waveform"

    @property
    def current_option(self) -> str | None:
        if self.key == "picture_mode":
            return self.monitor.reading.picture
        return self.monitor.settings.get(self.key)

    async def async_select_option(self, option: str) -> None:
        await self.monitor.setting(self.key, option)
