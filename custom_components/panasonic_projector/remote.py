"""Named remote buttons. Validate complete sequences before sending."""

import asyncio
from collections.abc import Iterable
from typing import Any

from homeassistant.components.remote import RemoteEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ProjectorEntry
from .const import DOMAIN
from .entity import ProjectorEntity
from .protocol import KEYS

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ProjectorEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([Remote(entry, "remote")])


class Remote(ProjectorEntity, RemoteEntity):
    @property
    def is_on(self) -> bool | None:
        return self.monitor.reading.power

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.monitor.power(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.monitor.power(False)

    async def async_toggle(self, **kwargs: Any) -> None:
        await self.monitor.toggle_power()

    async def async_send_command(self, command: Iterable[str], **kwargs: Any) -> None:
        keys = [key.lower() for key in command]
        repeats = kwargs.get("num_repeats", 1)
        delay = kwargs.get("delay_secs", 0.3)
        if (
            not 1 <= len(keys) * repeats <= 32
            or not 0 <= delay <= 5
            or kwargs.get("hold_secs")
            or any(k not in KEYS for k in keys)
            or ("blank" in keys and len(keys) * repeats != 1)
        ):
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="invalid_key"
            )
        for index, key in enumerate(keys * repeats):
            if index:
                await asyncio.sleep(delay)
            await self.monitor.command(KEYS[key])
