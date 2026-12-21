"""Screen freeze supports explicit on and off commands."""

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ProjectorEntry
from .const import DOMAIN
from .entity import ProjectorEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ProjectorEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([Freeze(entry, "freeze")])


class Freeze(ProjectorEntity, SwitchEntity):
    @property
    def is_on(self) -> bool | None:
        value = self.monitor.settings.get("freeze")
        return None if value is None else value == "On"

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.monitor.setting("freeze", "On")

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.monitor.setting("freeze", "Off")

    async def async_toggle(self, **kwargs: Any) -> None:
        if self.is_on is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="unknown_freeze"
            )
        await self.monitor.setting("freeze", "Off" if self.is_on else "On")
