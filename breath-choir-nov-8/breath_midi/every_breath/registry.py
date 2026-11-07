from __future__ import annotations

import colorsys
import threading
from dataclasses import dataclass, replace

GOLDEN_RATIO_CONJUGATE = 0.618033988749895

# Sequential note assignment: device N gets (BASE + 2N, BASE + 2N + 1) as its
# inhale and exhale.  Device 1 -> 54/55, device 2 -> 56/57, and so on.
#
# This replaces an F#maj7 chord-tone table.  Chord tones baked a harmonic
# choice into the device registry, where it could not be changed without
# renumbering every performer; plain consecutive notes leave that choice to the
# instrument in the DAW.
_NOTE_BASE = 54
_NOTES_PER_DEVICE = 2


def generate_device_color(index: int) -> tuple[int, int, int]:
    """
    Generate a visually distinct RGB color for a given device index.
    Uses the Golden Ratio Conjugate to spread hues evenly across
    the color wheel regardless of how many devices connect.
    Saturation and lightness are fixed to ensure colors are vivid
    and readable on a dark background.
    """
    hue = (index * GOLDEN_RATIO_CONJUGATE) % 1.0
    r, g, b = colorsys.hls_to_rgb(hue, 0.55, 0.75)
    return (int(r * 255), int(g * 255), int(b * 255))


@dataclass(frozen=True)
class DeviceEntry:
    uuid: str
    inhale_note: int
    exhale_note: int
    display_order: int
    color: tuple[int, int, int]
    name: str
    muted: bool = False
    soloed: bool = False
    cc_mode: bool = False
    # 0 = gate off. Consistency gating is opt-in; most pieces want every
    # breath to sound, and a closed gate is confusing to debug live.
    cons_n: int = 0
    cons_tolerance: float = 0.30
    # 0 means the hold is silent — it releases whatever the inhale or exhale was
    # holding down and plays nothing.  That is the default, and it is why there
    # is no separate enable flag: the note number carries it.
    hold_note: int = 0
    # 1-16, the way MIDI is written wherever a musician reads it. Converted to
    # the wire's 0-15 in exactly one place, where the voice is set.
    midi_channel: int = 1
    # The one controller CC mode sends. Separate from the three notes, so
    # switching back to Note mode still has the notes you set. 0 is off.
    breath_cc: int = 74
    # Swap inhale and exhale for this device.
    #
    # The phone derives breath from device roll, whose sign depends on which
    # way round the phone is held, and the app corrects for that from gravity.
    # If that correction is ever wrong — a hold nobody anticipated, a phone
    # in a pocket — the breath arrives upside down and the piece answers the
    # room backwards.  Fixing that on the phone means a rebuild and a new
    # TestFlight round; fixing it here is a click, by whoever is watching the
    # waveform.  Applied to the normalised 0..1 amplitude as 1 - amp, not as
    # negation, because 0 is a full exhale rather than a midpoint.
    invert: bool = False


class DeviceRegistry:
    """
    Session-scoped registry mapping UUID → DeviceEntry.
    Persists across hub stop/start within the same session.
    Thread-safe for concurrent OSC thread reads/writes and UI thread reads.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: dict[str, DeviceEntry] = {}
        self._connected: set[str] = set()
        # Total devices ever seen this session — drives stable color/note assignment.
        # Never decremented so colors/notes are stable across disconnect/reconnect.
        self._next_index: int = 0

    def get_or_create(self, uuid: str) -> tuple[DeviceEntry, bool]:
        """Return (entry, is_new). If new, assigns notes/color from _next_index."""
        with self._lock:
            if uuid in self._entries:
                return self._entries[uuid], False
            idx = self._next_index
            self._next_index += 1
            inhale_note = _NOTE_BASE + idx * _NOTES_PER_DEVICE
            exhale_note = inhale_note + 1
            entry = DeviceEntry(
                uuid=uuid,
                inhale_note=inhale_note,
                exhale_note=exhale_note,
                display_order=idx,
                color=generate_device_color(idx),
                name=uuid[:15],
            )
            self._entries[uuid] = entry
            return entry, True

    def get(self, uuid: str) -> DeviceEntry | None:
        with self._lock:
            return self._entries.get(uuid)

    def all_entries(self) -> list[DeviceEntry]:
        """Return all entries sorted by display_order."""
        with self._lock:
            return sorted(self._entries.values(), key=lambda e: e.display_order)

    def connected_uuids(self) -> set[str]:
        with self._lock:
            return set(self._connected)

    def mark_connected(self, uuid: str) -> None:
        with self._lock:
            self._connected.add(uuid)

    def mark_disconnected(self, uuid: str) -> None:
        with self._lock:
            self._connected.discard(uuid)

    def remove(self, uuid: str) -> None:
        """
        Forget a device entirely.

        mark_disconnected only takes a device out of the connected set; the
        entry stays so a phone that drops and returns comes back to its own
        name, notes and channel.  That is right for a performer and wrong for
        the leftovers of a track that finished, which is what this is for.
        """
        with self._lock:
            self._entries.pop(uuid, None)
            self._connected.discard(uuid)

    def mark_all_disconnected(self) -> None:
        with self._lock:
            self._connected.clear()

    def set_name(self, uuid: str, name: str) -> None:
        with self._lock:
            if uuid in self._entries:
                self._entries[uuid] = replace(self._entries[uuid], name=name)

    def set_inhale_note(self, uuid: str, note: int) -> None:
        with self._lock:
            if uuid in self._entries:
                self._entries[uuid] = replace(self._entries[uuid], inhale_note=note)

    def set_exhale_note(self, uuid: str, note: int) -> None:
        with self._lock:
            if uuid in self._entries:
                self._entries[uuid] = replace(self._entries[uuid], exhale_note=note)

    def set_hold_note(self, uuid: str, note: int) -> None:
        with self._lock:
            if uuid in self._entries:
                self._entries[uuid] = replace(self._entries[uuid], hold_note=note)

    def set_color(self, uuid: str, color: tuple[int, int, int]) -> None:
        with self._lock:
            if uuid in self._entries:
                self._entries[uuid] = replace(self._entries[uuid], color=color)

    def set_invert(self, uuid: str, invert: bool) -> None:
        with self._lock:
            if uuid in self._entries:
                self._entries[uuid] = replace(self._entries[uuid], invert=invert)

    def set_muted(self, uuid: str, muted: bool) -> None:
        with self._lock:
            if uuid in self._entries:
                self._entries[uuid] = replace(self._entries[uuid], muted=muted)

    def set_cc_mode(self, uuid: str, cc_mode: bool) -> None:
        with self._lock:
            if uuid in self._entries:
                self._entries[uuid] = replace(self._entries[uuid], cc_mode=cc_mode)

    def set_breath_cc(self, uuid: str, cc_number: int) -> None:
        with self._lock:
            if uuid in self._entries:
                self._entries[uuid] = replace(
                    self._entries[uuid],
                    breath_cc=max(0, min(127, int(cc_number))),
                )

    def set_midi_channel(self, uuid: str, channel: int) -> None:
        """Clamped to 1-16. A device off the end of the range sends nowhere."""
        with self._lock:
            if uuid in self._entries:
                self._entries[uuid] = replace(
                    self._entries[uuid],
                    midi_channel=max(1, min(16, int(channel))),
                )

    def set_cons_n(self, uuid: str, n: int) -> None:
        with self._lock:
            if uuid in self._entries:
                self._entries[uuid] = replace(self._entries[uuid], cons_n=n)

    def set_cons_tolerance(self, uuid: str, tol: float) -> None:
        with self._lock:
            if uuid in self._entries:
                self._entries[uuid] = replace(self._entries[uuid], cons_tolerance=tol)

    def set_soloed(self, uuid: str, soloed: bool) -> None:
        """Solo this device and un-solo all others, or clear solo if soloed=False."""
        with self._lock:
            for uid in self._entries:
                new_soloed = (uid == uuid) if soloed else False
                self._entries[uid] = replace(self._entries[uid], soloed=new_soloed)

    def is_any_soloed(self) -> bool:
        with self._lock:
            return any(e.soloed for e in self._entries.values())

    def swap_order(self, uuid_a: str, uuid_b: str) -> None:
        with self._lock:
            if uuid_a in self._entries and uuid_b in self._entries:
                a = self._entries[uuid_a]
                b = self._entries[uuid_b]
                self._entries[uuid_a] = replace(a, display_order=b.display_order)
                self._entries[uuid_b] = replace(b, display_order=a.display_order)
