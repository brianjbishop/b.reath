from __future__ import annotations

import socket
import struct
import threading
import time
from collections.abc import Callable

from breath_midi.types import BreathSample

SampleCb = Callable[[BreathSample], None]
DeviceCb = Callable[[str], None]
NameCb = Callable[[str, str], None]
ConfigProvider = Callable[[str], "tuple[int, tuple[int, int, int]] | None"]

_TIMEOUT_CHECK_INTERVAL = 2.0  # seconds between timeout sweeps


def _parse_osc_message(data: bytes) -> tuple[str, list[object]] | None:
    """
    Minimal OSC message parser (address + typed arguments).
    Copied inline from osc_source.py to keep this module self-contained
    and avoid importing a private function.
    """
    if not data or data[0:1] != b"/":
        return None
    try:
        end = data.index(0)
    except ValueError:
        return None
    address = data[:end].decode("ascii", errors="ignore")
    offset = end + 1
    while offset % 4 != 0 and offset < len(data):
        offset += 1
    if offset >= len(data) or data[offset : offset + 1] != b",":
        return address, []
    try:
        tag_end = data.index(0, offset)
    except ValueError:
        return address, []
    tags = data[offset + 1 : tag_end].decode("ascii", errors="ignore")
    offset = tag_end + 1
    while offset % 4 != 0 and offset < len(data):
        offset += 1

    args: list[object] = []
    for tag in tags:
        if tag == "f" and offset + 4 <= len(data):
            args.append(struct.unpack(">f", data[offset : offset + 4])[0])
            offset += 4
        elif tag == "d" and offset + 8 <= len(data):
            args.append(struct.unpack(">d", data[offset : offset + 8])[0])
            offset += 8
        elif tag == "i" and offset + 4 <= len(data):
            args.append(struct.unpack(">i", data[offset : offset + 4])[0])
            offset += 4
        elif tag == "s":
            # Phones send their display name as an OSC string.  Strings are
            # null-terminated and padded to a 4-byte boundary, like addresses.
            try:
                str_end = data.index(0, offset)
            except ValueError:
                break
            args.append(data[offset:str_end].decode("utf-8", errors="replace"))
            offset = str_end + 1
            while offset % 4 != 0 and offset < len(data):
                offset += 1
    return address, args


def _build_osc_message(address: str, args: "list[int | float | str]") -> bytes:
    """
    Build an OSC message. The mirror of _parse_osc_message, and the only place
    this app encodes OSC — phones are the usual senders, not us.
    """

    def _padded(raw: bytes) -> bytes:
        raw = raw + b"\0"
        while len(raw) % 4 != 0:
            raw += b"\0"
        return raw

    tags = ","
    body = b""
    for arg in args:
        # bool before int: bool subclasses int, and ",i" with True would be a
        # silent 1 rather than an obvious mistake.
        if isinstance(arg, bool):
            raise TypeError("OSC has no bool type; send an int")
        if isinstance(arg, int):
            tags += "i"
            body += struct.pack(">i", arg)
        elif isinstance(arg, float):
            tags += "f"
            body += struct.pack(">f", arg)
        elif isinstance(arg, str):
            tags += "s"
            body += _padded(arg.encode("utf-8"))
        else:
            raise TypeError(f"unsupported OSC argument type: {type(arg)!r}")

    return _padded(address.encode("ascii")) + _padded(tags.encode("ascii")) + body


class MultiDeviceOscSource:
    """
    Single UDP socket listener that tracks all unique source_ids simultaneously.

    on_new_device_cb(uuid)  — called once when a uuid is seen for the first time
    on_sample_cb(sample)    — called for every valid breath packet
    on_timeout_cb(uuid)     — called when no packet arrives from uuid for timeout_s
    on_name_cb(uuid, name)  — optional; a phone told us what it calls itself
    config_provider(uuid)   — optional; returns (midi_channel, (r, g, b)) to
                              send back to that phone, or None to send nothing

    The reply is strictly additive.  A phone that never receives one keeps its
    own defaults and streams exactly as before, so an older app and an older
    desktop both stay compatible in every direction.
    """

    def __init__(
        self,
        port: int,
        on_sample_cb: SampleCb,
        on_new_device_cb: DeviceCb,
        on_timeout_cb: DeviceCb,
        timeout_s: float = 5.0,
        on_name_cb: NameCb | None = None,
        config_provider: ConfigProvider | None = None,
        config_interval_s: float = 1.0,
    ) -> None:
        self._port = int(port)
        self._on_sample = on_sample_cb
        self._on_new_device = on_new_device_cb
        self._on_timeout = on_timeout_cb
        self._timeout_s = timeout_s
        self._on_name = on_name_cb
        self._config_provider = config_provider
        self._config_interval_s = float(config_interval_s)

        # uuid -> (ip, port) the phone sent from.  UDP has no connection, but
        # recvfrom hands us the source address, and a phone's socket stays
        # bound to the same local port for the life of its stream.  That is
        # what makes a reply possible without the phone listening on a port
        # of its own, and without either side knowing the other in advance.
        self._addrs: dict[str, tuple[str, int]] = {}
        self._last_config_send = 0.0

        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._running = False

        self._last_seen: dict[str, float] = {}  # uuid → monotonic time
        self._t0: float | None = None
        self._last_timeout_check = 0.0

    def start(self) -> None:
        if self._running:
            return
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # Deliberately NOT setting SO_REUSEADDR.  On macOS it lets a second
        # process bind the same UDP port successfully, after which the kernel
        # hands each datagram to only one of the two sockets — so a port clash
        # showed up as phones randomly failing to appear rather than as an
        # error.  Without it, bind() raises and the caller reports it.
        self._sock.bind(("0.0.0.0", self._port))
        self._sock.settimeout(0.5)
        self._running = True
        self._t0 = None
        self._last_seen = {}
        self._last_timeout_check = time.monotonic()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._sock:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None
        self._last_seen = {}
        self._addrs = {}
        self._t0 = None

    def _loop(self) -> None:
        assert self._sock is not None
        while self._running:
            try:
                data, addr = self._sock.recvfrom(4096)
            except socket.timeout:
                self._check_timeouts()
                self._maybe_send_configs()
                continue
            except OSError:
                break

            parsed = _parse_osc_message(data)
            if parsed is None:
                continue
            address, args = parsed

            # A phone telling us its name.  Handled before the breath guard
            # below, and like every other callback here it must not be able to
            # take the receive loop down with it.
            if address.startswith("/device/name/") and args:
                name_uuid = address.split("/")[-1]
                if name_uuid and isinstance(args[0], str):
                    self._addrs[name_uuid] = addr
                    if self._on_name is not None:
                        try:
                            self._on_name(name_uuid, args[0])
                        except Exception:
                            pass
                continue

            if not address.startswith("/breath_value/") or not args:
                continue

            uuid = address.split("/")[-1]
            if not uuid:
                continue

            # Remember where to answer this phone.  Rebound every packet so a
            # phone that reconnects on a new local port is followed rather
            # than answered at a stale address.
            self._addrs[uuid] = addr

            try:
                amp = float(args[0])
            except Exception:
                continue

            now = time.monotonic()
            if self._t0 is None:
                self._t0 = now
            t_rel = now - self._t0

            is_new = uuid not in self._last_seen
            self._last_seen[uuid] = now

            if is_new:
                try:
                    self._on_new_device(uuid)
                except Exception:
                    pass

            try:
                self._on_sample(BreathSample(t=t_rel, amp=amp, source_id=uuid))
            except Exception:
                pass

            # Check timeouts every _TIMEOUT_CHECK_INTERVAL seconds
            if now - self._last_timeout_check >= _TIMEOUT_CHECK_INTERVAL:
                self._check_timeouts()

            self._maybe_send_configs()

    def _maybe_send_configs(self) -> None:
        """
        Tell each known phone its colour and MIDI channel, about once a second.

        Repeated rather than sent once on connect because UDP drops packets
        with no complaint and a phone that missed the only reply would show
        the wrong colour all night.  At one small datagram per phone per
        second this is noise next to the 100 packets/sec each phone sends us.

        Every failure here is swallowed deliberately.  Breath data flows one
        way and must keep flowing whatever happens to the reply: a phone that
        has gone, a route that has dropped, a socket that is closing.
        """
        if self._config_provider is None or self._sock is None:
            return

        now = time.monotonic()
        if now - self._last_config_send < self._config_interval_s:
            return
        self._last_config_send = now

        for uuid, addr in list(self._addrs.items()):
            try:
                config = self._config_provider(uuid)
            except Exception:
                continue
            if config is None:
                continue
            try:
                channel, (red, green, blue) = config
                packet = _build_osc_message(
                    "/device/config",
                    [int(channel), int(red), int(green), int(blue)],
                )
                self._sock.sendto(packet, addr)
            except Exception:
                # Drop it. The phone keeps its last known config, or its
                # defaults, and the next sweep tries again.
                continue

    def _check_timeouts(self) -> None:
        now = time.monotonic()
        self._last_timeout_check = now
        timed_out = [
            uuid
            for uuid, last in list(self._last_seen.items())
            if (now - last) >= self._timeout_s
        ]
        for uuid in timed_out:
            del self._last_seen[uuid]
            self._addrs.pop(uuid, None)
            try:
                self._on_timeout(uuid)
            except Exception:
                pass
