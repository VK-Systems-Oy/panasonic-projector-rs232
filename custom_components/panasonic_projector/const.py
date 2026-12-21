"""Supported serial endpoints and port ownership."""

import os
import re
import stat

from homeassistant.core import HomeAssistant
from yarl import URL

DOMAIN = "panasonic_projector"
MODELS = ("PT-AT6000E", "PT-AE8000U")


def _local_port(device: str) -> str | None:
    try:
        path = os.path.realpath(device, strict=True)
        if re.fullmatch(
            r"/dev/tty(?:USB|ACM|AMA|S|AP|XRUSB|THS)\d+", path
        ) and stat.S_ISCHR(os.stat(path).st_mode):
            return path
    except OSError, ValueError:
        pass
    return None


def proxy_endpoint(device: str) -> tuple[str, str] | None:
    try:
        url = URL(device)
        if (
            url.scheme == "esphome-hass"
            and url.raw_authority == "esphome"
            and not url.fragment
            and re.fullmatch(r"/[\w-]+", url.path)
            and len(list(url.query.items())) == 1
            and url.query.get("port_name", "").strip()
        ):
            return url.path[1:], url.query["port_name"]
    except ValueError:
        pass
    return None


async def available_port(
    hass: HomeAssistant, device: str, own_id: str | None = None
) -> str | None:
    """Check known reservations without opening a port or sending probes."""
    local = device.startswith("/dev/")
    if local:
        path = await hass.async_add_executor_job(_local_port, device)
        if not path:
            return None
    else:
        proxy = proxy_endpoint(device)
        if not proxy:
            return None
        parent = hass.config_entries.async_get_entry(proxy[0])
        if not parent or parent.domain != "esphome":
            return None
    for entry in hass.config_entries.async_entries():
        if entry.entry_id == own_id:
            continue
        for key in ("device", "serial_port", "port"):
            other = entry.data.get(key)
            if not isinstance(other, str):
                continue
            if local and other.startswith("/dev/"):
                if await hass.async_add_executor_job(_local_port, other) == path:
                    return None
            elif (
                not local
                and other.startswith("esphome-hass://")
                and proxy_endpoint(other) == proxy
            ):
                return None
    return path if local else device
