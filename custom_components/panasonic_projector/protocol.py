"""Panasonic TQBJ0467 and TQBJ0466-1, pp. 102–105."""

import asyncio
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from serialx import open_serial_connection
from serialx.common import SerialException

INPUTS = {
    "HD1": "HDMI 1",
    "HD2": "HDMI 2",
    "HD3": "HDMI 3",
    "CP1": "Component",
    "SVD": "S-Video",
    "VID": "Video",
    "RG1": "Computer",
}
PICTURES = {
    "NOR": "Normal",
    "DYN": "Dynamic",
    "709": "Rec. 709",
    "DCN": "D-Cinema",
    "CN1": "Cinema 1",
    "CN2": "Cinema 2",
    "GM1": "Game",
}
POWER = {"000": False, "001": True}
KEYS = {
    "menu": "OMN",
    "enter": "OEN",
    "back": "OBK",
    "up": "OCU",
    "down": "OCD",
    "left": "OCL",
    "right": "OCR",
    "lens": "OLE",
    "default": "OST",
    "function": "FC1",
    "blank": "OSH",
    "picture": "OVM",
    "memory": "OMM",
    "aspect": "VS1",
    "picture_adjust": "DPA",
    "color_management": "DCM",
    "viera_link": "OVL",
    "sub_menu": "OSM",
    "keystone": "KST",
    "advanced": "DAM",
    "auto_setup": "OAS",
    "3d_settings": "O3D",
}
SETTINGS = {
    "picture_mode": ("VPM", "QPM", PICTURES),
    "sleep_timer": (
        "OOT",
        "QOT",
        {
            str(i): v
            for i, v in enumerate(
                [
                    "Off",
                    "60 min",
                    "90 min",
                    "120 min",
                    "150 min",
                    "180 min",
                    "210 min",
                    "240 min",
                ]
            )
        },
    ),
    "waveform": (
        "OWM",
        "QWM",
        {
            str(i): v
            for i, v in enumerate(
                [
                    "Off",
                    *[
                        f"{mode} ({c})"
                        for mode in ("Full scan", "Single line")
                        for c in "YRGB"
                    ],
                ]
            )
        },
    ),
    "format_3d": (
        "VXX:DIFI1=",
        "QVX:DIFI1",
        {
            "+00000": "Auto",
            "+00001": "Native",
            "+00003": "Side by side",
            "+00004": "Top and bottom",
        },
    ),
    "freeze": ("OFZ", "QFZ", {"0": "Off", "1": "On"}),
}
GAMMA = {
    "input": "AGIS0",
    "y": "AGOS0",
    "red": "AGOS1",
    "green": "AGOS2",
    "blue": "AGOS3",
}
INQUIRIES: dict[str, set[str]] = {
    "QPW": set(POWER),
    "QIN": set(INPUTS),
    "QPM": set(PICTURES),
    "QSH": {"0", "1"},
    **{query: set(options) for _, query, options in SETTINGS.values()},
}


def setting_command(name: str, code: str) -> str:
    prefix = SETTINGS[name][0]
    return prefix + ("" if prefix.endswith("=") else ":") + code


CONTROLS = {
    "PON",
    "POF",
    *KEYS.values(),
    *(f"IIS:{code}" for code in INPUTS),
    *(
        setting_command(name, code)
        for name, (_, _, options) in SETTINGS.items()
        for code in options
    ),
    *(f"VXX:LMLI0=+{i:05}" for i in range(6)),
    *(f"VXX:TROI{i}=+{level:05}" for i in range(2) for level in range(2)),
}
REPLY_TIMEOUT = 2.0
RETRY_DELAY = 11.0
# Acknowledgement can precede the actual picture change. Keep the port
# reserved while the projector applies these two settings.
# The PT-AT6000E can acknowledge and ignore a second freeze command
# even after the first change is visible through QFZ.
SETTING_SETTLE = {"OFZ": 3.0, "VPM": 1.0}


class Status(StrEnum):
    NEVER = "not_checked"
    ON = "on"
    OFF = "off"
    SILENT = "no_response"
    ERROR = "invalid_reply"
    LINK = "connection_error"
    BUSY = "busy"
    WAIT = "retry_delay"
    EXPIRED = "expired"


@dataclass(frozen=True)
class Reading:
    status: Status
    source: str | None = None
    picture: str | None = None
    checked: datetime | None = None

    power: bool | None = None


class InvalidReply(Exception):
    """Unrecognized, corrupt or inappropriate reply."""


class CommandError(Exception):
    """A user-facing command failure."""


def gamma_command(channel: str, point: int, value: int | None = None) -> str:
    prefix = GAMMA[channel]
    if not 1 <= point <= 15:
        raise ValueError
    if value is None:
        return f"QVX:{prefix}={point:02}"
    if channel == "input":
        if not 1 <= value <= 99:
            raise ValueError
        return f"VXX:{prefix}={point:02}{value:03}"
    if not 0 <= value <= 255:
        raise ValueError
    return f"VXX:{prefix}={point:02}{value:04}"


def validate(command: str) -> None:
    if command in CONTROLS or command in INQUIRIES:
        return
    if match := re.fullmatch(
        r"(QVX|VXX):(AGIS0|AGOS[0-3])=([0-9]{2})([0-9]{0,4})", command
    ):
        _, prefix, point, value = match.groups()
        channel = next(k for k, v in GAMMA.items() if v == prefix)
        if command == gamma_command(channel, int(point), int(value) if value else None):
            return
    raise ValueError


async def frame(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter, command: str
) -> str:
    """Exchange exactly one framed message. Callers validate before writing."""
    async with asyncio.timeout(REPLY_TIMEOUT):
        writer.write(b"\x02" + command.encode("ascii") + b"\x03")
        await writer.drain()
        if await reader.readexactly(1) != b"\x02":
            raise InvalidReply
        data = bytearray()
        for _ in range(24):
            char = await reader.readexactly(1)
            if char == b"\x03":
                break
            data.extend(char)
        else:
            raise InvalidReply
    try:
        return data.decode("ascii")
    except UnicodeDecodeError as err:
        raise InvalidReply from err


def response(command: str, value: str) -> str:
    if value == "ER401":
        raise CommandError("rejected")
    if command.startswith("QVX:"):
        prefix = command[4:].split("=")[0]
        value = value.removeprefix("QVX:").removeprefix(prefix + "=")
        if prefix != "DIFI1":
            point = command[-2:]
            width = 3 if prefix == "AGIS0" else 4
            code = value.removeprefix(point) if len(value) == width + 2 else value
            if (
                len(code) == width
                and code.isdecimal()
                and (1 <= int(code) <= 99 if width == 3 else int(code) <= 255)
            ):
                return code
            raise InvalidReply
    if command in INQUIRIES:
        code = value.removeprefix(command + ":")
        if code in INQUIRIES[command]:
            return code
    elif value in (command, command[:3], command[4:]) and value:
        return value
    raise InvalidReply


async def inquire(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter, command: str
) -> str:
    if command not in INQUIRIES:
        raise KeyError(command)
    value = await frame(reader, writer, command)
    if value == "ER401":
        raise InvalidReply
    return response(command, value)


async def check_transport(port: str) -> bool:
    """Check that the configured adapter opens. Never write to the projector."""
    try:
        async with asyncio.timeout(5):
            _, writer = await open_serial_connection(url=port, baudrate=9600)
            writer.close()
            await writer.wait_closed()
    except OSError, EOFError, ValueError, RuntimeError, SerialException:
        return False
    return True


class Projector:
    """Single bounded transaction at a time; never queue or reuse a positive reply."""

    def __init__(self, port: str) -> None:
        self.port = port
        self.lock = asyncio.Lock()
        self.closed = False
        self.retry_after = 0.0
        self.cool_until = 0.0
        self.blank_until = 0.0
        self.pause_poll = False
        self.writer: asyncio.StreamWriter | None = None

    @asynccontextmanager
    async def connection(
        self,
    ) -> AsyncIterator[tuple[asyncio.StreamReader, asyncio.StreamWriter]]:
        if self.closed:
            raise CommandError(Status.LINK)
        if self.lock.locked():
            raise CommandError(Status.BUSY)
        loop = asyncio.get_running_loop()
        if loop.time() < self.retry_after:
            raise CommandError(Status.WAIT)
        async with self.lock:
            try:
                async with asyncio.timeout(5):
                    reader, self.writer = await open_serial_connection(
                        url=self.port, baudrate=9600
                    )
                if self.closed:
                    raise CommandError(Status.LINK)
                self.pause_poll = False
                yield reader, self.writer
            except TimeoutError as err:
                self.retry_after = loop.time() + RETRY_DELAY
                raise CommandError(Status.SILENT) from err
            except InvalidReply as err:
                self.retry_after = loop.time() + RETRY_DELAY
                raise CommandError(Status.ERROR) from err
            except (
                OSError,
                EOFError,
                ValueError,
                RuntimeError,
                SerialException,
            ) as err:
                self.retry_after = loop.time() + RETRY_DELAY
                raise CommandError(Status.LINK) from err
            finally:
                if self.writer is not None:
                    self.writer.close()
                    self.writer = None

    async def execute(self, command: str) -> str:
        validate(command)
        loop = asyncio.get_running_loop()
        if command == "PON" and loop.time() < self.cool_until:
            raise CommandError("cooling")
        if command == "OSH" and loop.time() < self.blank_until:
            raise CommandError("blank_delay")
        async with self.connection() as (reader, writer):
            if command == "OSH":
                self.blank_until = loop.time() + 3
                self.pause_poll = True
            if command == "PON":
                self.retry_after = loop.time() + RETRY_DELAY
            if command == "POF":
                self.cool_until = loop.time() + 85
            reply = response(command, await frame(reader, writer, command))
            if delay := SETTING_SETTLE.get(command[:3]):
                await asyncio.sleep(delay)
            return reply

    async def read(self, *, power_only: bool = False) -> Reading:
        try:
            async with self.connection() as (reader, writer):
                result = await self._exchange(reader, writer, power_only)
                if result.status not in (Status.ON, Status.OFF):
                    self.retry_after = asyncio.get_running_loop().time() + RETRY_DELAY
                return result
        except CommandError as err:
            return Reading(Status(err.args[0]))

    async def _exchange(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        power_only: bool,
    ) -> Reading:
        async def query(command: str) -> str:
            if self.closed:
                raise ConnectionError
            return await inquire(reader, writer, command)

        power = POWER[await query("QPW")]
        checked = datetime.now(UTC)
        if not power:
            return Reading(Status.OFF, checked=checked, power=False)
        if power_only:
            return Reading(Status.ON, checked=checked, power=True)
        source = picture = None
        try:
            source = INPUTS[await query("QIN")]
            picture = PICTURES[await query("QPM")]
            status = Status.ON
        except TimeoutError:
            status = Status.SILENT
        except InvalidReply:
            status = Status.ERROR
        except OSError, EOFError, SerialException:
            status = Status.LINK
        return Reading(status, source, picture, checked, True)

    async def close(self) -> None:
        self.closed = True
        if self.writer:
            self.writer.close()
            self.writer = None
        async with self.lock:
            pass
