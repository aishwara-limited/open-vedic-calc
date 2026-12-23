"""When an eclipse can be seen from a place: its visible contact interval.

An eclipse is an INTERVAL, not an instant. It lasts hours, so it can begin on
one civil date and reach its maximum on the next, and a rule that asks "is there
an eclipse on this date?" by the date of the maximum answers "no" while the
Moon is already in the shadow. Everything here is therefore stated as the
interval in which some part of the eclipse is visible at the place.

The interval runs from the first contact to the last while the eclipsed body is
above the horizon: a contact below the horizon is replaced by the rise or the
set of the body during the eclipse. For the Moon the contacts are the outermost
ones (penumbral begin and end), because the finders below serve a penumbral
eclipse as an eclipse, and a reading that opened at the umbral contact would
treat the same shadow two ways. When the body sets and rises again inside one
eclipse (a winter full Moon near the polar circle) the two visible pieces are
served as one interval, from the first contact to the last.

Errors propagate. A caller that serves a recommendation wraps the call in its
own limb guard, so an eclipse that cannot be looked for is a failure and never
"no eclipse".
"""
from __future__ import annotations

from typing import Literal, NamedTuple

import swisseph as swe
from jhora.panchanga import drik

from . import utils

Kind = Literal["solar", "lunar"]

# Eclipses of one kind are at least one lunation (29.5 days) apart and last a
# few hours, so a search resumed one day after the last visible contact can
# neither find the same eclipse again nor step over the next one. The same day
# of margin before the interval asked for catches the eclipse already under way
# when it opens: the finders search by the time of the MAXIMUM.
_CLEAR_OF_ONE_ECLIPSE_DAYS = 1.0


class VisibleEclipse(NamedTuple):
    """One eclipse as seen from a place; both ends are UT Julian Days."""
    kind: Kind
    first: float
    last: float


@utils.serialized_ephemeris
def next_visible(kind: Kind, jd_ut: float, place: drik.Place) -> VisibleEclipse:
    """The next eclipse of *kind* visible at *place* whose maximum is after *jd_ut*.

    The search routinely reads past the end of the shipped ephemeris files (the
    next eclipse is rarely near the instant asked about) and the C library then
    KEEPS its analytical fallback, so the ephemeris state is restored on the way
    out, whatever happened: every later lookup on this thread must answer from
    the data files again.
    """
    try:
        if kind == "solar":
            t = drik.next_solar_eclipse(jd_ut, place)[1]
            first, last, rise, sets = t[1], t[4], t[5], t[6]
        else:
            t = drik.next_lunar_eclipse(jd_ut, place)[1]
            first, last, rise, sets = t[6], t[7], t[8], t[9]
        # 0.0 is the library's "did not happen": no rise or set during the
        # eclipse, or a lunar contact below the horizon.
        if rise and sets and sets < rise:
            if kind == "lunar":       # both contacts were blanked: read them whole
                whole = swe.lun_eclipse_when(sets - _CLEAR_OF_ONE_ECLIPSE_DAYS)[1]
                first, last = whole[6], whole[7]
        else:
            first, last = rise or first, sets or last
        return VisibleEclipse(kind, first, last)
    finally:
        utils.restore_ephemeris_state()


def visible_between(jd_lo: float, jd_hi: float, place: drik.Place) -> tuple[VisibleEclipse, ...]:
    """Every eclipse visible at *place* at some instant of ``[jd_lo, jd_hi)`` (UT),
    in time order. Each search is its own short hold of the ephemeris lock."""
    out: list[VisibleEclipse] = []
    kinds: tuple[Kind, ...] = ("solar", "lunar")
    for kind in kinds:
        e = next_visible(kind, jd_lo - _CLEAR_OF_ONE_ECLIPSE_DAYS, place)
        while e.first < jd_hi:
            if e.last >= jd_lo:
                out.append(e)
            e = next_visible(kind, e.last + _CLEAR_OF_ONE_ECLIPSE_DAYS, place)
    return tuple(sorted(out, key=lambda e: e.first))
