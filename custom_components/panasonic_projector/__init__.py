"""On-demand status for Panasonic serial projectors."""

import asyncio
import logging
from collections.abc import Callable

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN, available_port, proxy_endpoint
from .protocol import Projector, Reading, Status, check_transport

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.BUTTON]
EXPIRY = 60
POLL_INTERVAL = 30
_LOGGER = logging.getLogger(__name__)
type ProjectorEntry = ConfigEntry[Monitor]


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

    def publish(self, reading: Reading) -> None:
        self.reading = reading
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
            await self.refresh()

    async def close(self) -> None:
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
