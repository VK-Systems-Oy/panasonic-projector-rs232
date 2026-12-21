"""Control and monitor Panasonic serial projectors."""

import asyncio
import logging
from collections.abc import Callable

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import (
    ConfigEntryNotReady,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.typing import ConfigType

from .actions import register
from .const import DOMAIN, available_port, proxy_endpoint
from .protocol import (
    RETRY_DELAY,
    SETTINGS,
    CommandError,
    Projector,
    Reading,
    Status,
    check_transport,
    setting_command,
)

PLATFORMS = [
    Platform.BUTTON,
    Platform.MEDIA_PLAYER,
    Platform.REMOTE,
    Platform.SELECT,
    Platform.SWITCH,
]
EXPIRY = 60
POLL_INTERVAL = 30
_LOGGER = logging.getLogger(__name__)
type ProjectorEntry = ConfigEntry[Monitor]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    register(hass)
    return True


async def resolve_port(hass: HomeAssistant, entry: ProjectorEntry) -> str | None:
    """Raise a repair only for a removed proxy, never for a sleeping device."""
    device = entry.data["device"]
    port = await available_port(hass, device, entry.entry_id)
    endpoint = proxy_endpoint(device)
    issue = f"missing_proxy_{entry.entry_id}"
    if endpoint and hass.config_entries.async_get_entry(endpoint[0]) is None:
        ir.async_create_issue(
            hass,
            DOMAIN,
            issue,
            config_entry_id=entry.entry_id,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key="missing_proxy",
            translation_placeholders={"name": entry.title},
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, issue)
    return port


class Monitor:
    """Share one status snapshot across all entities of an entry."""

    def __init__(self, hass: HomeAssistant, entry: ProjectorEntry, port: str) -> None:
        self.hass = hass
        self.entry = entry
        self.projector = Projector(port)
        self.reading = Reading(Status.NEVER)
        self.listeners: set[Callable[[], None]] = set()
        self.expiry: asyncio.TimerHandle | None = None
        self.task: asyncio.Task[None] | None = None
        self.failed = False
        self.settings: dict[str, str] = {}
        self.timers: dict[str, asyncio.TimerHandle] = {}
        self.followup: asyncio.Task[None] | None = None

    def clear_setting(self, name: str) -> None:
        self.settings.pop(name, None)
        if timer := self.timers.pop(name, None):
            timer.cancel()
        self.notify()

    async def command(self, command: str) -> str:
        port = await resolve_port(self.hass, self.entry)
        if not port:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="invalid_port"
            )
        self.projector.port = port
        try:
            return await self.projector.execute(command)
        except CommandError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key=err.args[0]
            ) from err
        except ValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="invalid_setting"
            ) from err
        finally:
            self.notify()

    async def toggle_power(self) -> None:
        """Do not infer a direction from a missing or expired power state."""
        state = self.reading.power
        if state is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="unknown_power"
            )
        await self.power(not state)

    async def power(self, on: bool) -> None:
        await self.command("PON" if on else "POF")
        if self.expiry:
            self.expiry.cancel()
        self.publish(Reading(Status.NEVER))
        if self.followup:
            self.followup.cancel()
        self.followup = self.entry.async_create_background_task(
            self.hass, self.verify_power(on), "Verify projector power"
        )

    async def verify_power(self, on: bool) -> None:
        """Check once more if the lamp is on but the video path isn't ready."""
        await asyncio.sleep(RETRY_DELAY if on else 2)
        if self.projector.pause_poll:
            return
        first = await self.refresh()
        if not (on and first.power and first.status in (Status.ERROR, Status.SILENT)):
            return
        # Respect the serial retry guard. A newer observation supersedes this one.
        await asyncio.sleep(RETRY_DELAY)
        if self.reading is first and not self.projector.pause_poll:
            await self.refresh()

    async def setting(self, name: str, option: str | None = None) -> str:
        _, _, options = SETTINGS[name]
        if option is not None:
            code = next((k for k, v in options.items() if v == option), None)
            if code is None:
                raise ServiceValidationError(
                    translation_domain=DOMAIN, translation_key="invalid_setting"
                )
            await self.command(setting_command(name, code))
        value = await self.read_setting(name)
        if (
            option is not None
            and value is not None
            and value != option
            and name in ("picture_mode", "freeze")
        ):
            # Only a valid but different value warrants a second read. Never
            # repeat a write, or resume a paused projector for a delayed check.
            await asyncio.sleep(1)
            if not self.projector.pause_poll and not self.projector.closed:
                value = await self.read_setting(name)
        if value is None or option is not None and value != option:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="unconfirmed"
            )
        return value

    async def read_setting(self, name: str) -> str | None:
        """Publish the actual value, including when a write did not take effect."""
        if name == "picture_mode":
            return (await self.refresh()).picture
        _, query, options = SETTINGS[name]
        self.clear_setting(name)
        value = options[await self.command(query)]
        self.settings[name] = value
        self.timers[name] = self.hass.loop.call_later(EXPIRY, self.clear_setting, name)
        self.notify()
        return value

    def publish(self, reading: Reading) -> None:
        if reading.power is not True:
            self.settings.clear()
            for timer in self.timers.values():
                timer.cancel()
            self.timers.clear()
        self.reading = reading
        self.notify()

    def notify(self) -> None:
        for listener in tuple(self.listeners):
            listener()

    def expire(self) -> None:
        self.expiry = None
        self.publish(Reading(Status.EXPIRED, checked=self.reading.checked))

    async def refresh(self) -> Reading:
        port = await resolve_port(self.hass, self.entry)
        if port is None:
            reading = Reading(Status.LINK)
        else:
            self.projector.port = port
            reading = await self.projector.read()
        if reading.status in (Status.BUSY, Status.WAIT) or self.projector.closed:
            return reading
        failed = reading.status not in (Status.ON, Status.OFF)
        if failed != self.failed:
            self.failed = failed
            if failed:
                _LOGGER.warning("Projector status incomplete: %s", reading.status)
            else:
                _LOGGER.info("Projector status available again")
        if self.expiry:
            self.expiry.cancel()
            self.expiry = None
        self.publish(reading)
        if reading.checked:
            self.expiry = self.hass.loop.call_later(EXPIRY, self.expire)
        return reading

    async def poll(self) -> None:
        while True:
            await asyncio.sleep(POLL_INTERVAL)
            if not self.projector.pause_poll:
                await self.refresh()

    async def close(self) -> None:
        if self.followup:
            self.followup.cancel()
            await asyncio.gather(self.followup, return_exceptions=True)
        for timer in self.timers.values():
            timer.cancel()
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        if self.expiry:
            self.expiry.cancel()
        await self.projector.close()


async def async_setup_entry(hass: HomeAssistant, entry: ProjectorEntry) -> bool:
    """Verify the transport without sending a command that might cancel BLANK."""
    port = await resolve_port(hass, entry)
    if not port:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN, translation_key="invalid_port"
        )
    if not await check_transport(port):
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN, translation_key="connection_error"
        )
    monitor = entry.runtime_data = Monitor(hass, entry, port)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    if entry.data["poll"]:
        monitor.task = entry.async_create_background_task(
            hass, monitor.poll(), "Panasonic status"
        )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ProjectorEntry) -> bool:
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.close()
    return True
