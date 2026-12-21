"""Panasonic TQBJ0467 and TQBJ0466-1, pp. 102–105. Inquiry commands only."""

import asyncio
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
INQUIRIES: dict[str, set[str]] = {
    "QPW": set(POWER),
    "QIN": set(INPUTS),
    "QPM": set(PICTURES),
}
REPLY_TIMEOUT = 2.0
RETRY_DELAY = 11.0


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


async def inquire(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter, command: str
) -> str:
    allowed = INQUIRIES[command]
    async with asyncio.timeout(REPLY_TIMEOUT):
        writer.write(b"\x02" + command.encode("ascii") + b"\x03")
        await writer.drain()
        if await reader.readexactly(1) != b"\x02":
            raise InvalidReply
        data = bytearray()
        for _ in range(12):
            char = await reader.readexactly(1)
            if char == b"\x03":
                break
            data.extend(char)
        else:
            raise InvalidReply
    try:
        value = data.decode("ascii")
        # Some serial bridges preserve the command prefix.
        code = value.removeprefix(command + ":")
        if code not in allowed:
            raise InvalidReply
        return code
    except UnicodeDecodeError as err:
        raise InvalidReply from err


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
        self.writer: asyncio.StreamWriter | None = None

    async def read(self, *, power_only: bool = False) -> Reading:
        if self.closed:
            return Reading(Status.LINK)
        if self.lock.locked():
            return Reading(Status.BUSY)
        loop = asyncio.get_running_loop()
        if loop.time() < self.retry_after:
            return Reading(Status.WAIT)
        async with self.lock:
            try:
                async with asyncio.timeout(5):
                    reader, self.writer = await open_serial_connection(
                        url=self.port, baudrate=9600
                    )
                if self.closed:
                    return Reading(Status.LINK)
                try:
                    result = await self._exchange(reader, self.writer, power_only)
                except TimeoutError:
                    result = Reading(Status.SILENT)
                except InvalidReply:
                    result = Reading(Status.ERROR)
            except OSError, EOFError, ValueError, RuntimeError, SerialException:
                result = Reading(Status.LINK)
            finally:
                if self.writer is not None:
                    self.writer.close()
                    self.writer = None
            # A lamp start can prevent replies for 10 seconds. Don't send a
            # second command after a missing or malformed response.
            if result.status not in (Status.ON, Status.OFF):
                self.retry_after = loop.time() + RETRY_DELAY
            return result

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
