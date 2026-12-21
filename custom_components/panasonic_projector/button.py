from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ProjectorEntry
from .const import DOMAIN
from .entity import ProjectorEntity
from .protocol import Status

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ProjectorEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([Refresh(entry, "refresh")])


class Refresh(ProjectorEntity, ButtonEntity):
    async def async_press(self) -> None:
        reading = await self.monitor.refresh()
        if reading.status not in (Status.ON, Status.OFF):
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key=reading.status.value
            )
