"""Register typed projector actions independently of loaded entries."""

import probatio as vol
from homeassistant.core import HomeAssistant, SupportsResponse, callback
from homeassistant.helpers import service
from homeassistant.helpers.config_validation import positive_int

from .const import DOMAIN
from .protocol import GAMMA


@callback
def register(hass: HomeAssistant) -> None:
    point = {
        vol.Required("channel"): vol.In(GAMMA),
        vol.Required("point"): vol.All(positive_int, vol.Range(min=1, max=15)),
    }
    for action, schema in (
        ("read_status", {vol.Optional("extended", default=False): bool}),
        ("read_blank", {}),
        ("read_gamma", point),
        (
            "set_gamma",
            {**point, vol.Required("value"): vol.All(positive_int, vol.Range(max=255))},
        ),
        (
            "load_lens_memory",
            {vol.Required("slot"): vol.All(positive_int, vol.Range(min=1, max=6))},
        ),
        (
            "set_trigger",
            {
                vol.Required("output"): vol.All(positive_int, vol.In([1, 2])),
                vol.Required("high"): bool,
            },
        ),
    ):
        service.async_register_platform_entity_service(
            hass,
            DOMAIN,
            action,
            entity_domain="media_player",
            schema={k: v for k, v in schema.items()},
            func=f"async_{action}",
            supports_response=SupportsResponse.OPTIONAL
            if action.startswith("read_")
            else SupportsResponse.NONE,
        )
