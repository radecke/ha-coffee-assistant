"""Tests for the scale-provider contract reference module."""

from types import SimpleNamespace

import pytest

from custom_components.coffee_assistant import provider_api as api


class Provider:
    def __init__(self, version=api.CONTRACT_VERSION, tare=False, **caps):
        self.contract_version = version
        self.capabilities = api.Capabilities(tare=tare, **caps)
        self.hub = api.ProviderEventHub()

    def add_listener(self, listener):
        return self.hub.add_listener(listener)

    async def async_stop_timer(self):
        pass

    async def async_request_timer_state(self):
        pass

    async def async_tare(self):
        pass


class Recorder:
    def __init__(self):
        self.calls = []

    def on_sample(self, *args):
        self.calls.append(("sample", args))

    def on_timer_state(self, *args):
        self.calls.append(("timer", args))

    def on_connection(self, *args):
        self.calls.append(("conn", args))


def test_registration_roundtrip():
    data = {}
    p = Provider(timer_count=True, flow=True)
    data.setdefault(api.DATA_PROVIDERS, {})["dev1"] = p
    caps = api.check_provider(data[api.DATA_PROVIDERS]["dev1"])
    assert caps.timer_count and caps.flow and not caps.tare
    assert caps.auto_stop_timing is None
    assert api.SIGNAL_PROVIDER_REGISTERED.format("dev1") == (
        "scale_provider_registered_dev1"
    )


def test_second_provider_other_capabilities():
    caps = api.check_provider(Provider(tare=True, auto_stop_timing=False))
    assert caps.tare and caps.auto_stop_timing is False


@pytest.mark.parametrize("version", ["1.0", "1.7", "1.0.3"])
def test_same_major_accepted(version):
    api.check_provider(Provider(version=version))


@pytest.mark.parametrize("version", ["0.9", "2.0", "10.0"])
def test_other_major_rejected(version):
    with pytest.raises(api.IncompatibleVersionError):
        api.check_provider(Provider(version=version))


@pytest.mark.parametrize("version", ["x", "1", ""])
def test_garbage_version_rejected(version):
    with pytest.raises(api.ProviderError):
        api.check_provider(Provider(version=version))


def test_missing_members():
    with pytest.raises(api.MissingMemberError, match="contract_version"):
        api.check_provider(SimpleNamespace())
    with pytest.raises(api.MissingMemberError, match="capabilities"):
        api.check_provider(SimpleNamespace(contract_version="1.0"))
    p = SimpleNamespace(
        contract_version="1.0",
        capabilities=api.Capabilities(),
        add_listener=lambda listener: None,
        async_stop_timer=lambda: None,
    )
    with pytest.raises(api.MissingMemberError, match="async_request_timer_state"):
        api.check_provider(p)


def test_tare_capability_requires_method():
    p = SimpleNamespace(
        contract_version="1.0",
        capabilities=SimpleNamespace(tare=True),
        add_listener=lambda listener: None,
        async_stop_timer=lambda: None,
        async_request_timer_state=lambda: None,
    )
    with pytest.raises(api.MissingMemberError, match="async_tare"):
        api.check_provider(p)
    p.capabilities.tare = False
    assert api.check_provider(p).tare is False


def test_listener_receives_all_events_including_unchanged_weight():
    p = Provider()
    rec = Recorder()
    p.add_listener(rec)
    p.hub.emit_sample(10.0, None, None, 1.0, 100.0)
    p.hub.emit_sample(10.0, 0.0, 3, 1.1, 100.1)
    p.hub.emit_timer_state(True, False)
    p.hub.emit_connection(False)
    assert rec.calls == [
        ("sample", (10.0, None, None, 1.0, 100.0)),
        ("sample", (10.0, 0.0, 3, 1.1, 100.1)),
        ("timer", (True, False)),
        ("conn", (False,)),
    ]


def test_listener_remove_and_idempotent_unsubscribe():
    hub = api.ProviderEventHub()
    a, b = Recorder(), Recorder()
    unsub_a = hub.add_listener(a)
    hub.add_listener(b)
    assert len(hub) == 2
    unsub_a()
    unsub_a()  # second call is a no-op
    hub.emit_connection(True)
    assert a.calls == [] and b.calls == [("conn", (True,))]
    assert len(hub) == 1


def test_same_object_twice_unsubscribes_one_registration():
    hub = api.ProviderEventHub()
    rec = Recorder()
    u1 = hub.add_listener(rec)
    hub.add_listener(rec)
    u1()
    u1()
    assert len(hub) == 1


def test_raising_listener_does_not_stop_others(caplog):
    hub = api.ProviderEventHub()

    class Bad:
        def on_sample(self, *a):
            raise RuntimeError("boom")

    good = Recorder()
    hub.add_listener(Bad())
    hub.add_listener(good)
    hub.emit_sample(1.0, None, None, 0.0, 0.0)
    assert good.calls == [("sample", (1.0, None, None, 0.0, 0.0))]
    assert "boom" in caplog.text


def test_listener_may_unsubscribe_during_emit():
    hub = api.ProviderEventHub()
    holder = {}

    class Once(Recorder):
        def on_connection(self, c):
            super().on_connection(c)
            holder["u"]()

    once, other = Once(), Recorder()
    holder["u"] = hub.add_listener(once)
    hub.add_listener(other)
    hub.emit_connection(True)
    hub.emit_connection(False)
    assert len(once.calls) == 1 and len(other.calls) == 2


def test_partial_listener_is_fine():
    hub = api.ProviderEventHub()

    class OnlySample:
        got = 0

        def on_sample(self, *a):
            self.got += 1

    s = OnlySample()
    hub.add_listener(s)
    hub.emit_timer_state(True, True)
    hub.emit_sample(1.0, 0.0, 0, 0.0, 0.0)
    assert s.got == 1


def test_clear_on_unload_drops_listeners():
    p = Provider()
    rec = Recorder()
    unsub = p.add_listener(rec)
    p.hub.clear()
    p.hub.emit_connection(True)
    assert rec.calls == []
    unsub()  # still safe after clear


def test_unconvertible_weight_is_delivered_as_none():
    p = Provider()
    rec = Recorder()
    p.add_listener(rec)
    p.hub.emit_sample(None, None, 5, 1.0, 100.0)
    assert rec.calls == [("sample", (None, None, 5, 1.0, 100.0))]
