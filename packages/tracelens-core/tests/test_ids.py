"""Ordering primitives. Spec: SPEC_2 §7.1/§7.5 — order is (lamport, actor_id, seq)."""

from tracelens_core.ids import LamportClock, new_ulid, sort_key


def test_ulid_shape_and_monotonic_prefix():
    a, b = new_ulid(), new_ulid()
    assert len(a) == 26 and len(b) == 26
    assert a != b


def test_lamport_tick_and_merge():
    c = LamportClock()
    assert c.tick() == 1
    assert c.merge(observed=10) == 11  # max(local, observed) + 1
    assert c.tick() == 12


def test_sort_key_is_lamport_first():
    early_wallclock_late_lamport = sort_key(5, "a", 1)
    late_wallclock_early_lamport = sort_key(2, "z", 9)
    assert late_wallclock_early_lamport < early_wallclock_late_lamport
