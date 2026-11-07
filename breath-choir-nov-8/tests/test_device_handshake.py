"""
The desktop answering a phone, and the invert that rescues a wrong hold.

Breath has always travelled one way: the phone sends, the desktop listens.
These tests cover the reply that was added on top of that — colour and MIDI
channel going back to the phone, and the phone's own name coming the other
way — and they exist mainly to pin down the promise that matters: the reply
is additive, and no failure in it may interrupt the breath stream.
"""

from __future__ import annotations

import socket
import time

import pytest

from breath_midi.every_breath.hub import EveryBreathHub
from breath_midi.every_breath.multi_osc import (
    MultiDeviceOscSource,
    _build_osc_message,
    _parse_osc_message,
)
from breath_midi.types import BreathSample

from .test_hold_triggers import base_config

UUID = "11112222-3333-4444-5555-666677778888"


def _phone(port: int):
    """A socket standing in for a phone: sends breath, may receive a reply."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    sock.settimeout(2.0)
    return sock


def _run_source(port: int, **kwargs):
    received: list[BreathSample] = []
    source = MultiDeviceOscSource(
        port=port,
        on_sample_cb=received.append,
        on_new_device_cb=lambda _u: None,
        on_timeout_cb=lambda _u: None,
        config_interval_s=0.05,
        **kwargs,
    )
    source.start()
    time.sleep(0.15)
    return source, received


# --- the wire format ------------------------------------------------------


def test_osc_roundtrips_ints_floats_and_strings():
    """The encoder and the parser have to agree, or the phone reads noise."""
    packet = _build_osc_message("/device/config", [7, 160, 240, 222])
    assert _parse_osc_message(packet) == ("/device/config", [7, 160, 240, 222])

    packet = _build_osc_message("/device/name/abc", ["iPhone 17 Pro"])
    assert _parse_osc_message(packet) == ("/device/name/abc", ["iPhone 17 Pro"])

    address, args = _parse_osc_message(_build_osc_message("/x", [0.5]))
    assert address == "/x"
    assert args[0] == pytest.approx(0.5)


def test_osc_refuses_a_bool():
    """bool subclasses int; sending True as ",i" would be a silent 1."""
    with pytest.raises(TypeError):
        _build_osc_message("/x", [True])


# --- the reply ------------------------------------------------------------


def test_phone_is_told_its_channel_and_colour():
    source, _ = _run_source(18201, config_provider=lambda u: (7, (160, 240, 222)))
    phone = _phone(18201)
    try:
        phone.sendto(_build_osc_message(f"/breath_value/{UUID}", [0.5]), ("127.0.0.1", 18201))
        data, _ = phone.recvfrom(4096)
        assert _parse_osc_message(data) == ("/device/config", [7, 160, 240, 222])
    finally:
        source.stop()
        phone.close()


def test_a_phone_that_has_not_been_heard_from_is_not_answered():
    """No address, no reply — nothing is broadcast at the network."""
    asked: list[str] = []
    source, _ = _run_source(18202, config_provider=lambda u: asked.append(u) or (1, (0, 0, 0)))
    try:
        time.sleep(0.2)
        assert asked == []
    finally:
        source.stop()


def test_name_from_the_phone_reaches_the_callback():
    names: list[tuple[str, str]] = []
    source, _ = _run_source(18203, on_name_cb=lambda u, n: names.append((u, n)))
    phone = _phone(18203)
    try:
        phone.sendto(_build_osc_message(f"/device/name/{UUID}", ["Ama"]), ("127.0.0.1", 18203))
        deadline = time.monotonic() + 2.0
        while not names and time.monotonic() < deadline:
            time.sleep(0.02)
        assert names == [(UUID, "Ama")]
    finally:
        source.stop()
        phone.close()


# --- the promise: breath survives anything the reply does -----------------


@pytest.mark.parametrize(
    "label,kwargs",
    [
        ("no provider at all", {}),
        ("provider raises", {"config_provider": lambda u: (_ for _ in ()).throw(RuntimeError("boom"))}),
        ("provider returns nonsense", {"config_provider": lambda u: ("not", "a", "pair")}),
        ("provider returns None", {"config_provider": lambda u: None}),
        ("name callback raises", {"on_name_cb": lambda u, n: (_ for _ in ()).throw(RuntimeError("boom"))}),
    ],
)
def test_breath_keeps_flowing_however_the_reply_fails(label, kwargs):
    port = 18210 + abs(hash(label)) % 50
    source, received = _run_source(port, **kwargs)
    phone = _phone(port)
    try:
        for value in (0.1, 0.2, 0.3):
            phone.sendto(_build_osc_message(f"/breath_value/{UUID}", [value]), ("127.0.0.1", port))
            time.sleep(0.05)
        time.sleep(0.2)
        assert [round(s.amp, 2) for s in received] == [0.1, 0.2, 0.3], label
    finally:
        source.stop()
        phone.close()


# --- the hub's side -------------------------------------------------------


def test_hub_offers_the_colour_the_grid_already_draws():
    hub = EveryBreathHub(config=base_config(), osc_port=18301)
    entry, _ = hub.registry.get_or_create(UUID)
    assert hub._device_config(UUID) == (entry.midi_channel, entry.color)


def test_hub_answers_nothing_for_an_unknown_device():
    hub = EveryBreathHub(config=base_config(), osc_port=18302)
    assert hub._device_config("never-seen") is None


def test_phone_name_is_taken_while_the_name_is_automatic():
    hub = EveryBreathHub(config=base_config(), osc_port=18303)
    hub.registry.get_or_create(UUID)
    hub._on_device_name(UUID, "Ama")
    assert hub.registry.get(UUID).name == "Ama"


def test_phone_name_does_not_overwrite_a_rename():
    """
    Phones repeat their name every couple of seconds. Taking it every time
    would undo a name typed here, over and over, which is worse than never
    taking it at all.
    """
    hub = EveryBreathHub(config=base_config(), osc_port=18304)
    hub.registry.get_or_create(UUID)
    hub.set_name(UUID, "Ama")
    hub._on_device_name(UUID, "iPhone 6789")
    assert hub.registry.get(UUID).name == "Ama"


def test_blank_phone_name_is_ignored():
    hub = EveryBreathHub(config=base_config(), osc_port=18305)
    entry, _ = hub.registry.get_or_create(UUID)
    hub._on_device_name(UUID, "   ")
    assert hub.registry.get(UUID).name == entry.name


# --- invert ---------------------------------------------------------------


def test_invert_is_off_by_default():
    hub = EveryBreathHub(config=base_config(), osc_port=18306)
    entry, _ = hub.registry.get_or_create(UUID)
    assert entry.invert is False


def test_invert_flips_the_normalised_amplitude_about_the_middle():
    """
    0..1 with 0 a full exhale, so the mirror is 1 - amp. Negation would send
    every breath below zero and nothing would sound.
    """
    hub = EveryBreathHub(config=base_config(), osc_port=18307)
    hub.registry.get_or_create(UUID)
    hub.set_invert(UUID, True)

    seen: list[float] = []
    hub._ws = None
    hub._recorder = type("R", (), {"note": lambda self, u, a: seen.append(a)})()

    for value in (0.0, 0.25, 0.5, 1.0):
        hub._on_sample(BreathSample(t=0.0, amp=value, source_id=UUID))

    assert seen == [1.0, 0.75, 0.5, 0.0]


def test_invert_leaves_breath_alone_when_off():
    hub = EveryBreathHub(config=base_config(), osc_port=18308)
    hub.registry.get_or_create(UUID)

    seen: list[float] = []
    hub._ws = None
    hub._recorder = type("R", (), {"note": lambda self, u, a: seen.append(a)})()

    for value in (0.0, 0.25, 1.0):
        hub._on_sample(BreathSample(t=0.0, amp=value, source_id=UUID))

    assert seen == [0.0, 0.25, 1.0]


def test_invert_survives_a_device_the_registry_has_forgotten():
    """A sample can arrive a moment after a device is cleared."""
    hub = EveryBreathHub(config=base_config(), osc_port=18309)
    hub._ws = None
    hub._recorder = None
    hub._on_sample(BreathSample(t=0.0, amp=0.4, source_id="ghost"))
