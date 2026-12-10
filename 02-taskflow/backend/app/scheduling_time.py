"""Resolve calendar wall times without silently choosing a DST offset."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo


def resolve_instant(
    local_date: date,
    local_time: time,
    zone_name: str,
    offset: timedelta | None = None,
) -> datetime:
    if local_time.tzinfo is not None:
        raise ValueError("Use a local wall time")
    zone = ZoneInfo(zone_name)
    wall_time = datetime.combine(local_date, local_time)
    options = {}
    overflowed = False
    for fold in (0, 1):
        local = wall_time.replace(tzinfo=zone, fold=fold)
        try:
            instant = local.astimezone(UTC)
            round_trip = instant.astimezone(zone).replace(tzinfo=None)
        except OverflowError:
            overflowed = True
            continue
        if round_trip == wall_time:
            options[instant] = local.utcoffset()

    if overflowed:
        raise ValueError("utc_instant_out_of_range")
    if not options:
        raise ValueError("nonexistent_local_time")
    if offset is not None:
        for instant, candidate_offset in options.items():
            if candidate_offset == offset:
                return instant
        raise ValueError("invalid_utc_offset")
    if len(options) != 1:
        raise ValueError("ambiguous_local_time")
    return next(iter(options))
