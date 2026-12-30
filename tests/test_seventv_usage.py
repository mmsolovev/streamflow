from datetime import datetime
from types import SimpleNamespace

from services.seventv_usage import active_periods, usage_windows


def day(n):
    return datetime(2026, 1, n)


def event(n, kind, emote_id, alias=None, old_alias=None):
    return SimpleNamespace(created_at=day(n), kind=kind, set_id="main", emote_id=emote_id,
                           alias=alias, old_alias=old_alias)


def current(key, alias, n):
    return SimpleNamespace(id=key, alias=alias, added_at=day(n))


def test_alias_replacement_readd_and_rename():
    events = [
        event(2, "add", "a", "Cat"),
        event(3, "rename", "a", "CAT", "Cat"),
        event(4, "remove", "a"),
        event(5, "add", "b", "CAT"),
        event(6, "add", "a", "Kitty"),
    ]
    live = {"main": [current("a", "Kitty", 6), current("b", "CAT", 5)]}
    spans, partial = usage_windows({"main": [(day(1), day(9))]}, events, live, {"a", "b"})
    assert not partial
    assert set(spans) == {
        ("Cat", "a", day(2), day(3)), ("CAT", "a", day(3), day(4)),
        ("CAT", "b", day(5), day(9)), ("Kitty", "a", day(6), day(9)),
    }


def test_conflicting_owners_and_catalog_added_at():
    live = {"main": [current("a", "Cat", 2), current("b", "Cat", 4), current("x", "New", 3)]}
    spans, partial = usage_windows({"main": [(day(1), day(8))]},
                                   [event(5, "rename", "x", "New", "Old")], live, {"a", "x"})
    assert partial
    assert set(spans) == {
        ("Cat", "a", day(2), day(4)), ("Old", "x", day(3), day(5)), ("New", "x", day(5), day(8)),
    }


def test_switches_outside_period_and_broken_chain():
    switches = [
        SimpleNamespace(created_at=day(3), old_set_id="main", new_set_id="winter"),
        SimpleNamespace(created_at=day(6), old_set_id="unknown", new_set_id="main"),
    ]
    periods, partial = active_periods(day(2), day(7), "main", switches)
    assert partial and periods == {"main": [(day(2), day(3)), (day(6), day(7))]}
    assert active_periods(day(1), day(2), "main", switches) == ({"main": [(day(1), day(2))]}, False)
    assert active_periods(day(6), day(8), "winter", switches) == ({}, True)
