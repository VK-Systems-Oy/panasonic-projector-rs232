"""Allowlisted diagnostics without serial paths, identifiers or proxy URLs."""

from typing import Any

from homeassistant.core import HomeAssistant

from . import ProjectorEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ProjectorEntry
) -> dict[str, Any]:
    return {
        "transport": "local" if entry.data["device"].startswith("/dev/") else "esphome",
        "poll": entry.data["poll"],
        "status": entry.runtime_data.reading.status.value,
    }
