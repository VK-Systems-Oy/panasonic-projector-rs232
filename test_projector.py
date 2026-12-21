"""HA, serialx and the HA ESPHome proxy with a simulated two-port API client."""

import asyncio
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from aioesphomeapi import (
    APIVersion,
    SerialProxyDataReceived,
    SerialProxyInfo,
    SerialProxyStatus,
)
from homeassistant import bootstrap, loader
from homeassistant.components.esphome import serial_proxy
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError

from custom_components.panasonic_projector import (
    Monitor,
    async_setup_entry,
    async_unload_entry,
    const,
)
from custom_components.panasonic_projector import protocol as p
from custom_components.panasonic_projector.const import DOMAIN, available_port
from custom_components.panasonic_projector.diagnostics import (
    async_get_config_entry_diagnostics,
)

PROXY = "01AAAAAAAAAAAAAAAAAAAAAAAA"
URL = str(serial_proxy.build_url(PROXY, port_name="RS-232 Port 2"))
FIRST = str(serial_proxy.build_url(PROXY, port_name="RS-232 Port 1"))


class ProtocolTest(unittest.IsolatedAsyncioTestCase):
    async def test_local_adapter(self):
        hass = Mock()
        hass.async_add_executor_job = AsyncMock(side_effect=lambda fn, *args: fn(*args))
        hass.config_entries.async_entries.return_value = [
            SimpleNamespace(entry_id="other", data={"device": "/dev/ttyUSB6"})
        ]
        with patch.object(const, "os") as system:
            system.path.realpath.side_effect = lambda path, **kwargs: (
                "/dev/ttyUSB7" if "by-id" in path else path
            )
            system.stat.return_value.st_mode = stat.S_IFCHR
            self.assertEqual(
                await available_port(hass, "/dev/serial/by-id/example"), "/dev/ttyUSB7"
            )
            system.stat.return_value.st_mode = stat.S_IFREG
            self.assertIsNone(await available_port(hass, "/dev/ttyUSB7"))
            system.path.realpath.side_effect = FileNotFoundError
            self.assertIsNone(await available_port(hass, "/dev/ttyUSB7"))

    async def test_missing_proxy(self):
        hass = Mock()
        hass.config_entries.async_get_entry.return_value = None
        entry = SimpleNamespace(
            entry_id="example", title="Example", data={"device": URL}
        )
        issue = patch("custom_components.panasonic_projector.ir.async_create_issue")
        create = issue.start()
        self.addCleanup(issue.stop)
        with self.assertRaises(ConfigEntryNotReady):
            await async_setup_entry(hass, entry)
        create.assert_called_once()
        monitor = Monitor(hass, entry, URL)
        self.assertEqual((await monitor.refresh()).status, p.Status.LINK)
        hass.config_entries.async_unload_platforms = AsyncMock(return_value=False)
        self.assertFalse(await async_unload_entry(hass, entry))
        await monitor.close()

    async def test_unreachable_adapter(self):
        hass = Mock()
        hass.config_entries.async_get_entry.return_value = SimpleNamespace(
            domain="esphome"
        )
        hass.config_entries.async_entries.return_value = []
        entry = SimpleNamespace(entry_id="example", data={"device": URL})
        with (
            patch.object(p, "open_serial_connection", side_effect=OSError),
            patch(
                "custom_components.panasonic_projector.ir.async_delete_issue"
            ) as clear,
            self.assertRaises(ConfigEntryNotReady),
        ):
            await async_setup_entry(hass, entry)
        clear.assert_called_once_with(hass, DOMAIN, "missing_proxy_example")

    async def test_disconnect_during_query(self):
        reader, writer = asyncio.StreamReader(), Mock()
        writer.drain = AsyncMock()

        def send(data):
            if data == b"\x02QPW\x03":
                reader.feed_data(b"\x02001\x03")
            else:
                reader.feed_eof()

        writer.write.side_effect = send
        machine = p.Projector(URL)
        with patch.object(p, "open_serial_connection", return_value=(reader, writer)):
            result = await machine.read()
        self.assertTrue(result.power)
        self.assertEqual(result.status, p.Status.LINK)
        writer.close.assert_called_once()

    async def test_close_during_reply_stops_follow_up(self):
        machine = p.Projector(URL)
        reader, writer = asyncio.StreamReader(), Mock()
        started = asyncio.Event()
        writer.write.side_effect = lambda _: started.set()
        writer.drain = AsyncMock()
        writer.close.side_effect = lambda: reader.feed_data(b"\x02001\x03")
        with patch.object(p, "open_serial_connection", return_value=(reader, writer)):
            task = asyncio.create_task(machine.read())
            await started.wait()
            await machine.close()
            self.assertEqual((await task).status, p.Status.LINK)
        writer.write.assert_called_once_with(b"\x02QPW\x03")
        writer.close.assert_called_once()

    async def test_close_while_opening(self):
        machine = p.Projector(URL)
        started = asyncio.Event()
        writer = Mock()

        async def opening(**kwargs):
            started.set()
            await asyncio.sleep(0)
            return asyncio.StreamReader(), writer

        with patch.object(p, "open_serial_connection", side_effect=opening):
            task = asyncio.create_task(machine.read())
            await started.wait()
            await machine.close()
            self.assertEqual((await task).status, p.Status.LINK)
        writer.write.assert_not_called()
        writer.close.assert_called_once()

    async def exchange(self, packets):
        reader, writer = asyncio.StreamReader(), Mock()
        writer.drain = AsyncMock()
        writer.write.side_effect = lambda _: reader.feed_data(packets.pop(0))
        machine = p.Projector(URL)
        with (
            patch.object(p, "open_serial_connection", return_value=(reader, writer)),
            patch.object(p, "REPLY_TIMEOUT", 0.04),
        ):
            reading = await machine.read()
            if not reading.checked:
                self.assertEqual((await machine.read()).status, p.Status.WAIT)
        writer.close.assert_called_once()
        return reading, [c.args[0] for c in writer.write.call_args_list]

    async def test_standby(self):
        reading, frames = await self.exchange([b"\x02000\x03"])
        self.assertEqual(reading.status, p.Status.OFF)
        self.assertEqual(frames, [b"\x02QPW\x03"])
        self.assertIs(reading.power, False)

    async def test_malformed_and_silent(self):
        for reply in [
            b"",
            b"\x02001",
            b"\x02ER401\x03",
            b"\x02QPW\x03",
            b"\x02\xff\x03",
            b"001",
            b"\x02QIN:001\x03",
            b"\x02" + b"1" * 40 + b"\x03",
        ]:
            with self.subTest(reply=reply):
                reading, frames = await self.exchange([reply])
                self.assertIsNone(reading.power)
                self.assertEqual(len(frames), 1)
                self.assertIn(reading.status, (p.Status.SILENT, p.Status.ERROR))

    async def test_partial_read(self):
        reading, _ = await self.exchange(
            [b"\x02001\x03", b"\x02HD2\x03", b"\x02000\x03"]
        )
        self.assertEqual(reading.status, p.Status.ERROR)
        self.assertIs(reading.power, True)
        self.assertEqual(reading.source, "HDMI 2")
        self.assertIsNone(reading.picture)
        reading, _ = await self.exchange([b"\x02001\x03", b""])
        self.assertEqual(reading.status, p.Status.SILENT)
        self.assertTrue(reading.power)

    async def test_wrong_input_response(self):
        reading, frames = await self.exchange([b"\x02001\x03", b"\x02001\x03"])
        self.assertEqual(len(frames), 2)
        self.assertEqual(reading.status, p.Status.ERROR)

    async def test_inputs(self):
        for code, source in p.INPUTS.items():
            reading, frames = await self.exchange(
                [b"\x02QPW:001\x03", b"\x02" + code.encode() + b"\x03", b"\x02709\x03"]
            )
            self.assertEqual(reading.source, source)
            self.assertTrue(reading.power)
            self.assertEqual(frames, [b"\x02QPW\x03", b"\x02QIN\x03", b"\x02QPM\x03"])

    async def test_busy_and_disconnect(self):
        machine = p.Projector(URL)
        async with machine.lock:
            self.assertEqual((await machine.read()).status, p.Status.BUSY)
        with patch.object(p, "open_serial_connection", side_effect=OSError):
            self.assertEqual((await machine.read()).status, p.Status.LINK)
        await machine.close()
        self.assertIsNone((await machine.read()).power)

    async def test_cancel_releases_port(self):
        started = asyncio.Event()
        reader, writer = asyncio.StreamReader(), Mock()
        writer.write.side_effect = lambda _: started.set()
        writer.drain = AsyncMock()
        machine = p.Projector(URL)
        with patch.object(p, "open_serial_connection", return_value=(reader, writer)):
            task = asyncio.create_task(machine.read())
            await asyncio.wait_for(started.wait(), 1)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        writer.close.assert_called_once()
        self.assertFalse(machine.lock.locked())

    async def test_no_control_frames(self):
        writer = Mock()
        for key in ("PON", "POF", "IIS:HD1", "OSH", "QPW\x03\x02PON"):
            with self.assertRaises(KeyError):
                await p.inquire(None, writer, key)
        writer.write.assert_not_called()

    async def test_reserved_ports(self):
        hass = Mock()
        hass.config_entries.async_get_entry.return_value = SimpleNamespace(
            domain="esphome"
        )
        hass.config_entries.async_entries.return_value = []
        for port in (
            URL,
            FIRST,
            str(serial_proxy.build_url(PROXY, port_name="Cinema")),
        ):
            self.assertEqual(await available_port(hass, port), port)
        hass.async_add_executor_job = AsyncMock(return_value="/dev/ttyUSB0")
        self.assertEqual(
            await available_port(hass, "/dev/serial/by-id/example"), "/dev/ttyUSB0"
        )
        for invalid in [
            URL + "&port_name=other",
            "esphome-hass://[",
            "socket://localhost:23",
        ]:
            self.assertIsNone(await available_port(hass, invalid))
        hass.config_entries.async_entries.return_value = [
            SimpleNamespace(
                entry_id="other",
                data={"device": URL.replace("+", "%20"), "port": "/dev/ttyUSB0"},
            )
        ]
        self.assertIsNone(await available_port(hass, URL))
        self.assertIsNone(await available_port(hass, "/dev/serial/by-id/example"))
        self.assertEqual(await available_port(hass, FIRST), FIRST)


class FakeAux:
    """Model the device-side API only. No sockets or physical UARTs."""

    is_connected = True
    api_version = APIVersion(1, 17)

    def __init__(self):
        self._loop = asyncio.get_running_loop()
        self.commands = []
        self.clients = set()
        self.answers = {b"QPW": b"001", b"QIN": b"HD1", b"QPM": b"709"}
        self.settings = []

    async def device_info(self):
        return SimpleNamespace(
            serial_proxies=[SerialProxyInfo(name=f"RS-232 Port {n}") for n in (1, 2)]
        )

    def subscribe_serial_proxy_data(self, callback):
        self.clients.add(callback)
        return lambda: self.clients.discard(callback)

    def add_connection_closed_callback(self, _):
        return lambda: None

    subscribe_serial_proxy_identity = add_connection_closed_callback

    async def serial_proxy_subscribe_await_response(self, instance, **kwargs):
        assert instance in (0, 1)

    async def serial_proxy_set_mode_await_response(self, **kwargs):
        return SimpleNamespace(status=SerialProxyStatus.OK)

    async def serial_proxy_configure_await_response(self, **kwargs):
        self.settings.append(kwargs)

    async def serial_proxy_set_modem_pins_await_response(self, **kwargs):
        pass

    async def serial_proxy_get_modem_pins(self, **kwargs):
        return SimpleNamespace(line_states=0)

    async def serial_proxy_flush(self, **kwargs):
        pass

    def serial_proxy_unsubscribe(self, instance):
        assert instance in (0, 1)

    def serial_proxy_write(self, *, instance, data):
        self.commands.append((instance, data))
        assert instance in (0, 1) and data[:1] == b"\x02" and data[-1:] == b"\x03"
        answer = self.answers[data[1:-1]]
        if answer is not None:
            for part in (b"\x02", answer + b"\x03"):
                for callback in list(self.clients):
                    self._loop.call_soon(
                        callback, SerialProxyDataReceived(instance=instance, data=part)
                    )


class IntegrationTest(unittest.IsolatedAsyncioTestCase):
    async def test_configure_query_and_unload(self):
        with tempfile.TemporaryDirectory() as root:
            await asyncio.to_thread(
                Path(root, "custom_components").symlink_to,
                Path(__file__).parent.resolve() / "custom_components",
            )
            hass = HomeAssistant(root)
            loader.async_setup(hass)
            hass.config.skip_pip = True
            await bootstrap.async_from_config_dict(
                {
                    "homeassistant": {
                        "time_zone": "UTC",
                        "latitude": 0,
                        "longitude": 0,
                        "elevation": 1,
                    }
                },
                hass,
            )
            await hass.async_start()
            api = FakeAux()
            proxy = SimpleNamespace(domain="esphome")
            old_get = hass.config_entries.async_get_entry
            unregister = serial_proxy.register_serialx_transport(hass.loop)
            try:
                with (
                    patch.object(
                        type(hass.config_entries),
                        "async_get_entry",
                        lambda _, eid: proxy if eid == PROXY else old_get(eid),
                    ),
                    patch.object(serial_proxy, "_resolve_client", return_value=api),
                ):
                    await self.exercise(hass, api)
            finally:
                unregister(None)
                await hass.async_stop(force=True)

    async def exercise(self, hass, api):
        flow = hass.config_entries.flow
        form = await flow.async_init(DOMAIN, context={"source": "user"})
        fid = form["flow_id"]
        values = {
            "model": "PT-AT6000E",
            "device": FIRST,
            "wiring_checked": True,
            "test_connection": True,
            "poll": False,
        }
        denied = await flow.async_configure(fid, {**values, "wiring_checked": False})
        self.assertEqual(denied["errors"]["base"], "check_wiring")
        denied = await flow.async_configure(
            fid, {**values, "device": "socket://localhost:23"}
        )
        self.assertEqual(denied["errors"]["base"], "invalid_port")
        denied = await flow.async_configure(fid, {**values, "test_connection": False})
        self.assertEqual(denied["errors"]["base"], "consent_required")
        self.assertFalse(api.commands)
        with patch(
            "custom_components.panasonic_projector.config_flow.available_port",
            side_effect=[FIRST, None],
        ):
            lost = await flow.async_configure(fid, values)
        self.assertEqual(lost["errors"]["base"], "invalid_port")
        self.assertEqual(api.commands, [(0, b"\x02QPW\x03")])
        api.commands.clear()
        api.answers[b"QPW"] = None
        with patch.object(p, "REPLY_TIMEOUT", 0.06):
            failed = await flow.async_configure(fid, values)
        self.assertEqual(failed["errors"]["base"], "no_response")
        consent = next(
            k for k in failed["data_schema"].schema if k == "test_connection"
        )
        self.assertFalse(consent.description["suggested_value"])
        self.assertFalse(consent.default())
        delayed = await flow.async_configure(fid, values)
        self.assertEqual(delayed["errors"]["base"], "retry_delay")
        self.assertEqual(api.commands, [(0, b"\x02QPW\x03")])
        self.assertFalse(hass.config_entries.async_entries(DOMAIN))
        api.commands.clear()
        api.answers[b"QPW"] = b"001"
        flow.async_abort(fid)
        form = await flow.async_init(DOMAIN, context={"source": "user"})
        fid = form["flow_id"]
        result = await flow.async_configure(fid, values)
        entry = result["result"]
        await hass.async_block_till_done()
        self.assertEqual(entry.state.value, "loaded")
        self.assertNotIn("test_connection", entry.data)
        self.assertTrue(await hass.config_entries.async_reload(entry.entry_id))
        await hass.async_block_till_done()
        self.assertEqual(api.commands, [(0, b"\x02QPW\x03")])
        api.commands.clear()
        power = "binary_sensor.panasonic_pt_at6000e_power"
        self.assertTrue(hass.states.is_state(power, "unknown"))
        await hass.services.async_call(
            "button",
            "press",
            {"entity_id": "button.panasonic_pt_at6000e_read_status"},
            blocking=True,
        )
        self.assertTrue(hass.states.is_state(power, "on"))
        self.assertTrue(
            hass.states.is_state("sensor.panasonic_pt_at6000e_picture_mode", "Rec. 709")
        )
        self.assertEqual(
            [x[1] for x in api.commands],
            [b"\x02QPW\x03", b"\x02QIN\x03", b"\x02QPM\x03"],
        )
        self.assertEqual(api.settings[0]["baudrate"], 9600)

        self.assertEqual({i for i, _ in api.commands}, {0})
        self.assertEqual(
            await async_get_config_entry_diagnostics(hass, entry),
            {"transport": "esphome", "poll": False, "status": "on"},
        )
        duplicate = await flow.async_init(
            DOMAIN, context={"source": "user"}, data=values
        )
        self.assertEqual(duplicate["reason"], "already_configured")
        self.assertEqual(len(api.commands), 3)

        async def press():
            await hass.services.async_call(
                "button",
                "press",
                {"entity_id": "button.panasonic_pt_at6000e_read_status"},
                blocking=True,
            )

        await hass.async_block_till_done()
        with patch("custom_components.panasonic_projector.EXPIRY", 0.05):
            await press()
        await asyncio.sleep(0.1)
        self.assertTrue(hass.states.is_state(power, "unknown"))
        await press()
        await hass.async_block_till_done()
        api.answers[b"QPW"] = None
        with patch.object(p, "REPLY_TIMEOUT", 0.08):
            with self.assertRaises(HomeAssistantError):
                await press()
        self.assertTrue(hass.states.is_state(power, "unavailable"))
        with self.assertRaises(HomeAssistantError):
            await press()
        entry.runtime_data.projector.retry_after = 0
        api.answers[b"QPW"] = b"001"
        await press()
        self.assertTrue(hass.states.is_state(power, "on"))
        form = await flow.async_init(
            DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
        )
        api.commands.clear()
        async with entry.runtime_data.projector.lock:
            busy = await flow.async_configure(form["flow_id"], values)
        self.assertEqual(busy["errors"]["base"], "busy")
        self.assertFalse(api.commands)
        api.answers[b"QPW"] = b"ER401"
        failed = await flow.async_configure(form["flow_id"], {**values, "device": URL})
        self.assertEqual(failed["errors"]["base"], "invalid_reply")
        self.assertEqual(entry.data["device"], FIRST)
        self.assertEqual(api.commands, [(1, b"\x02QPW\x03")])
        api.commands.clear()
        flow.async_abort(form["flow_id"])
        form = await flow.async_init(
            DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
        )
        api.answers[b"QPW"] = b"000"
        with patch("custom_components.panasonic_projector.POLL_INTERVAL", 0.1):
            result = await flow.async_configure(
                form["flow_id"],
                {**values, "model": "PT-AE8000U", "device": URL, "poll": True},
            )
            self.assertEqual(result["reason"], "reconfigure_successful")
            self.assertEqual(api.commands, [(1, b"\x02QPW\x03")])
            self.assertEqual(entry.title, "Panasonic PT-AE8000U")
            await hass.async_block_till_done()
            await asyncio.sleep(0.18)
            self.assertTrue(hass.states.is_state(power, "off"))
            self.assertTrue(await hass.config_entries.async_unload(entry.entry_id))
        self.assertEqual(api.commands[-1], (1, b"\x02QPW\x03"))
        await hass.async_block_till_done()
        self.assertFalse(api.clients)


if __name__ == "__main__":
    unittest.main()
