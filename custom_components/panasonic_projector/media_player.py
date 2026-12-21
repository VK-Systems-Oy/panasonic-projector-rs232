"""Projector power, inputs and device-specific actions."""

from typing import Any

from homeassistant.components.media_player import (
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ProjectorEntry
from .const import DOMAIN
from .entity import ProjectorEntity
from .protocol import INPUTS, SETTINGS, Status, gamma_command

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ProjectorEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([Player(entry, "projector")])


class Player(ProjectorEntity, MediaPlayerEntity):
    _attr_name = None
    _attr_supported_features = (
        MediaPlayerEntityFeature.TURN_ON
        | MediaPlayerEntityFeature.TURN_OFF
        | MediaPlayerEntityFeature.SELECT_SOURCE
    )
    _attr_source_list = list(INPUTS.values())

    @property
    def state(self) -> MediaPlayerState | None:
        power = self.monitor.reading.power
        if power is None:
            return None
        return MediaPlayerState.ON if power else MediaPlayerState.OFF

    @property
    def source(self) -> str | None:
        return self.monitor.reading.source

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        r = self.monitor.reading
        return {
            "query_status": r.status.value,
            "last_read": r.checked.isoformat() if r.checked else None,
            "polling_paused": self.monitor.projector.pause_poll,
        }

    async def async_turn_on(self) -> None:
        await self.monitor.power(True)

    async def async_turn_off(self) -> None:
        await self.monitor.power(False)

    async def async_toggle(self) -> None:
        await self.monitor.toggle_power()

    async def async_select_source(self, source: str) -> None:
        for code, label in INPUTS.items():
            if source == label:
                await self.monitor.command("IIS:" + code)
                if (await self.monitor.refresh()).source != source:
                    raise HomeAssistantError(
                        translation_domain=DOMAIN, translation_key="unconfirmed"
                    )
                return
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="invalid_setting"
        )

    async def async_read_status(self, extended: bool = False) -> dict[str, Any]:
        r = await self.monitor.refresh()
        if r.status not in (Status.ON, Status.OFF):
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key=r.status.value
            )
        result: dict[str, Any] = {
            "power": r.power,
            "source": r.source,
            "picture_mode": r.picture,
        }
        if extended and r.power:
            for name in SETTINGS:
                if name != "picture_mode":
                    result[name] = await self.monitor.setting(name)
        return result

    async def async_read_blank(self) -> dict[str, bool]:
        return {"blank": await self.monitor.command("QSH") == "1"}

    async def async_read_gamma(self, channel: str, point: int) -> dict[str, int]:
        return {"value": int(await self.monitor.command(gamma_command(channel, point)))}

    async def async_set_gamma(self, channel: str, point: int, value: int) -> None:
        try:
            command = gamma_command(channel, point, value)
        except ValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="invalid_setting"
            ) from err
        await self.monitor.command(command)

    async def async_load_lens_memory(self, slot: int) -> None:
        await self.monitor.command(f"VXX:LMLI0=+{slot - 1:05}")

    async def async_set_trigger(self, output: int, high: bool) -> None:
        await self.monitor.command(f"VXX:TROI{output - 1}=+{int(high):05}")
