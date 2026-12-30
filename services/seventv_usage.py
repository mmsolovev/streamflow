"""Resolve chat tokens to 7TV emote IDs using half-open UTC intervals."""
from collections import Counter, defaultdict
from datetime import datetime
from typing import NamedTuple


class UsageWindow(NamedTuple):
    alias: str
    emote_id: str
    start: datetime
    end: datetime


def active_periods(start, end, active_id, switches):
    """A switch's old set describes the interval immediately before it."""
    periods = defaultdict(list)
    partial = False
    left = start
    current = switches[0].old_set_id if switches else active_id
    for switch in switches:
        right = min(end, switch.created_at)
        if left < right:
            if current != switch.old_set_id:
                partial = True
            elif current:
                periods[current].append((left, right))
        left = max(left, switch.created_at)
        current = switch.new_set_id
    if left < end:
        if current != active_id:
            partial = True
        elif current:
            periods[current].append((left, end))
    return periods, partial


def _membership(events, snapshot, start, end, catalog_available):
    """Reconstruct a single ID. A re-add starts a fresh membership."""
    spans = []
    partial = False
    since, alias = start, None
    added = snapshot.added_at if snapshot else None
    # The catalog often reaches further back than the archived feed.
    if added:
        since = added
    if events and events[0].kind == "rename":
        alias = events[0].old_alias
        if added and added > events[0].created_at:
            since = start
    for event in events:
        at = event.created_at
        if alias and since < at:
            if event.kind == "rename" and event.old_alias != alias:
                partial = True
            else:
                spans.append((alias, since, at))
        elif event.kind == "remove" and not alias and at > start:
            partial = True
        alias = None if event.kind == "remove" else event.alias
        since = at
    if snapshot:
        if not events or (added and added > since and alias != snapshot.alias):
            alias, since = snapshot.alias, added or start
        elif alias != snapshot.alias:
            # A new name with no timestamp cannot be backdated safely.
            alias = None
            partial = True
    elif alias and since < end:
        partial = True
        if catalog_available:
            # The image is absent today and its removal time is unknown.
            alias = None
    if alias and since < end:
        spans.append((alias, since, end))
    return spans, partial


def usage_windows(periods, events, snapshots, wanted):
    by_set = defaultdict(lambda: defaultdict(list))
    for event in events:
        by_set[event.set_id][event.emote_id].append(event)
    boundaries = defaultdict(list)
    partial = False
    for set_id, intervals in periods.items():
        members = by_set[set_id]
        live = {item.id: item for item in snapshots.get(set_id, [])}
        for emote_id in members.keys() | live.keys():
            spans, uncertain = _membership(
                members.get(emote_id, []), live.get(emote_id), intervals[0][0], intervals[-1][1],
                set_id in snapshots,
            )
            partial |= uncertain and emote_id in wanted
            for alias, since, until in spans:
                for start, end in intervals:
                    left, right = max(start, since), min(end, until)
                    if left < right:
                        boundaries[alias].extend([(left, 1, emote_id), (right, -1, emote_id)])

    # Incomplete history can give the same alias two owners. Skip only the
    # ambiguous slice, never credit both images for the same chat token.
    windows = []
    for alias, edges in boundaries.items():
        owners = Counter()
        previous = None
        for at, delta, emote_id in sorted(edges):
            if owners and previous < at:
                if len(owners) > 1:
                    partial = True
                else:
                    owner = next(iter(owners))
                    if owner in wanted:
                        windows.append(UsageWindow(alias, owner, previous, at))
            owners[emote_id] += delta
            if not owners[emote_id]:
                del owners[emote_id]
            previous = at
    return windows, partial
