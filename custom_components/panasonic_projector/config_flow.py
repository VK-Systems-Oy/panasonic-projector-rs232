"""Test only the selected serial port with explicit one-time consent."""

from typing import Any

import probatio as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.helpers.selector import SerialPortSelector

from .const import DOMAIN, MODELS, available_port
from .protocol import Projector


class ProjectorFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1
    _probe: Projector | None = None

    async def _test_port(self, device: str, entry: ConfigEntry | None) -> str | None:
        own_id = entry.entry_id if entry else None
        self._async_abort_entries_match({"device": device})
        port = await available_port(self.hass, device, own_id)
        if not port:
            return "invalid_port"
        # Share the running entry's lock and retry delay with manual reads and polling.
        if (
            entry
            and entry.state is ConfigEntryState.LOADED
            and entry.runtime_data.projector.port == port
        ):
            projector: Projector = entry.runtime_data.projector
        else:
            if self._probe is None or self._probe.port != port:
                self._probe = Projector(port)
            projector = self._probe
        reading = await projector.read(power_only=True)
        if reading.power is None:
            return reading.status.value
        if await available_port(self.hass, device, own_id) != port:
            return "invalid_port"
        return None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self.form("user", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self.form("reconfigure", user_input, self._get_reconfigure_entry())

    async def form(
        self, step: str, values: dict[str, Any] | None, entry: ConfigEntry | None = None
    ) -> ConfigFlowResult:
        previous = entry.data if entry else {}
        errors = {}
        if values:
            if not values["wiring_checked"]:
                errors["base"] = "check_wiring"
            elif not values["test_connection"]:
                errors["base"] = "consent_required"
            elif error := await self._test_port(values["device"], entry):
                errors["base"] = error
            else:
                model = values["model"]
                data = {
                    "device": values["device"],
                    "poll": values["poll"],
                    "model": model,
                }
                title = f"Panasonic {model}"
                if entry:
                    return self.async_update_reload_and_abort(
                        entry,
                        data=data,
                        title=title if model != previous.get("model") else entry.title,
                    )
                return self.async_create_entry(title=title, data=data)
        schema = vol.Schema(
            {
                vol.Required("model", default=previous.get("model", MODELS[0])): vol.In(
                    MODELS
                ),
                vol.Required("device"): SerialPortSelector(),
                vol.Required("poll", default=previous.get("poll", False)): bool,
                vol.Required("wiring_checked", default=False): bool,
                vol.Required("test_connection", default=False): bool,
            }
        )
        return self.async_show_form(
            step_id=step,
            errors=errors,
            data_schema=self.add_suggested_values_to_schema(
                schema, {**(values or previous), "test_connection": False}
            ),
        )
