"""Panchaka-rahita: the five panchakas, evaluated at an instant.

THE RULE. Add four numbers, each the one in force AT THE INSTANT being judged:

* the tithi, 1-30 counted from Shukla Prathama;
* the vaara, 1-7 counted from Sunday -- the Vedic day, which runs from one
  sunrise to the next ("udayad udayam vaarah"), so an instant before sunrise
  belongs to the previous vaara;
* the nakshatra, 1-27 counted from Ashwini;
* the lagna (rising sign), 1-12 counted from Mesha;

and divide the sum by nine. Remainder 1 is Mrityu panchaka, 2 Agni, 4 Raja,
6 Chora and 8 Roga; remainders 0, 3, 5 and 7 are free of panchaka.

SOURCE, AND WHAT IS NOT VERIFIED. This is the remainder rule of the muhurta
literature, as published in daily panchanga tables (Drik Panchang's "Panchaka
Rahita" table, which this module reproduces for New Delhi on 2026-12-16 --
``tests/test_panchaka_wire.py``) and commonly attributed to Muhurta
Chintamani. The attribution is NOT verified against a printed edition. The
remainder-to-NAME mapping above is the commonly published one and also needs
verification: at least one other published source attaches the five names to
the five remainders differently. The free and not-free SETS are the same in
every source consulted, so the ``is_free`` verdict does not depend on which
name a source uses; only the ``name`` label does.

WHY IT IS COMPUTED HERE. The library this engine otherwise reads
(``drik.panchaka_rahitha``) adds one to a tithi index that is already 1-based,
so its remainder is always the rule's plus one -- the verdict flips in 8 of
the 9 remainder classes and the name is always wrong -- and it builds its
rising-sign table from a backward search (``next_ascendant_entry_date``) that
measured hours to 136 days away from the real sign entry, matched by hour of
day only. Nothing here calls either.

WHAT IS COMPUTED.

* :func:`panchaka_at` -- the panchaka at one instant.
* :func:`panchaka_segments` -- the whole Vedic day, sunrise to the next
  sunrise, cut at every change of lagna, tithi and nakshatra, by fixed-step
  bracketing and bisection on full Julian Days. The segments tile the day
  exactly; :func:`check_tiling` refuses anything else.

The lagna is the sidereal (Lahiri) ascendant at the instant, taken the way the
chart is (``utils.sidereal_houses(..., b"P")`` -> ``ascmc[0]``, see
``bphs_core.chart``) and as the electional scans take every instant's
``lagna_sign`` (``lagna_shuddhi.compute_lagna_at_jd``), so a scored instant's
panchaka, its lagna and the chart for that instant agree; the tithi and nakshatra come from the engine's own
sidereal Sun and Moon through the same helpers as the per-instant panchanga
(``muhurat.tithi_index_from_longitudes`` / ``nakshatra_index_from_longitude``).

FAIL CLOSED. Every failure -- a limb that cannot be computed, segments that do
not tile the day, an instant no segment covers -- raises
``MuhurtaLimbError(limb="panchaka")``. Nothing here ever defaults to free.

NOT A VETO (YET). Panchaka is recorded on each scored instant as a factor; it
is not in any activity's hard excludes and carries no scoring weight, pending
a ruling on which panchakas bar which activities.
"""
from __future__ import annotations

from datetime import date as date_type
from datetime import timedelta

import swisseph as swe
from jhora.panchanga import drik

from . import muhurat, utils

LIMB = "panchaka"

NOT_FREE_NAMES: dict[int, str] = {1: "Mrityu", 2: "Agni", 4: "Raja", 6: "Chora", 8: "Roga"}
FREE_NAME = "Shubha"
FREE_REMAINDERS = frozenset({0, 3, 5, 7})

# The day is walked in steps of this length, and every step whose two ends
# disagree on (tithi, nakshatra, lagna) is bisected. Each of the three only
# ever moves forward, and none comes back to a value within a step, so a step
# that holds several changes is bisected once per change: the step length
# decides only how much work the walk does, never what it can see. (Measured
# at New Delhi, 2026-12-16: 10-, 20-, 30- and 60-minute steps cut the same
# segments; 20 minutes costs about 40% fewer limb evaluations than 10.)
_SCAN_STEP_DAYS = 20.0 / 1440.0

# Bisection stops at this bracket width, 1e-7 day = 8.64 ms, and a boundary
# is stored at the bracket's UPPER end: the new limb holds at the stored
# instant, and the true change lies at most 8.64 ms before it. So
# ``segment_at`` and ``panchaka_at`` agree at every instant except within
# 10 ms after a boundary (pinned by tests/test_panchaka.py). It used to be
# 1e-6 day (86 ms): London, 2026-12-17 09:58:00 lies 17.8 ms after a change and
# was served from the previous segment. (The electional scorer does not read
# a segment's remainder at all: it sums its own instant's limbs, and takes
# only the vaara from the segments -- see ``panchaka_from_limbs``.) One
# consequence, stated: a rising sign that lasts LESS than the bracket is not
# given a segment of its own; it is folded into the next sign's. That happens
# only within a few hundredths of a degree of the polar circle, where signs
# rise in a fraction of a second, and the day still tiles exactly.
_BOUNDARY_TOLERANCE_DAYS = 1e-7

# Each segment also carries, under this key, the vaara (1-7 from Sunday) of
# the Vedic day it belongs to. It is NOT on the wire -- the served
# ``PanchakaSegment`` declares no such field, so the response model drops it --
# and is how the electional scorer learns which vaara holds an instant.
SEGMENT_VAARA_KEY = "_vaara"

_HINT = (
    "the panchaka-rahita limb (tithi + vaara + nakshatra + lagna, mod 9) could "
    "not be computed or did not cover the instant; it is never assumed free"
)


def remainder(tithi: int, vara: int, nakshatra: int, lagna: int) -> int:
    """The panchaka remainder of the four 1-based limb numbers."""
    return (tithi + vara + nakshatra + lagna) % 9


def classify(rem: int) -> dict:
    """``{remainder, name, is_free}`` for a remainder 0-8."""
    if isinstance(rem, bool) or not isinstance(rem, int) or not 0 <= rem <= 8:
        raise ValueError(f"not a panchaka remainder: {rem!r}")
    return {
        "remainder": rem,
        "name": NOT_FREE_NAMES.get(rem, FREE_NAME),
        "is_free": rem in FREE_REMAINDERS,
    }


def vara_number(vedic_day: date_type) -> int:
    """1-7 counted from Sunday, for the vaara that begins at *vedic_day*'s sunrise."""
    return vedic_day.isoweekday() % 7 + 1


def _limb_key(jd_utc: float, lat: float, lon: float) -> tuple[int, int, int]:
    """``(tithi 1-30, nakshatra 1-27, lagna 1-12)`` at a UTC Julian Day."""
    sun = utils.graha_sidereal_longitude(jd_utc, "Sun")
    moon = utils.graha_sidereal_longitude(jd_utc, "Moon")
    asc = utils.sidereal_houses(jd_utc, lat, lon, b"P")[1][0]
    return (
        muhurat.tithi_index_from_longitudes(sun, moon),
        muhurat.nakshatra_index_from_longitude(moon),
        int((asc % 360.0) // 30.0) % 12 + 1,
    )


def _remainder_of(key: tuple[int, int, int], vara: int) -> int:
    tithi, nakshatra, lagna = key
    return remainder(tithi, vara, nakshatra, lagna)


def _first_change(lo: float, hi: float, key_lo, lat: float, lon: float) -> float:
    """The first instant in (*lo*, *hi*] at which the limb key leaves *key_lo*,
    given that it differs at *hi*. Returns the upper end of the final bracket,
    which lies in the new limb."""
    while hi - lo > _BOUNDARY_TOLERANCE_DAYS:
        mid = 0.5 * (lo + hi)
        if _limb_key(mid, lat, lon) == key_lo:
            lo = mid
        else:
            hi = mid
    return hi


def _change_points(lat: float, lon: float, jd_start: float, jd_end: float):
    """``[(jd, key), ...]``: *jd_start* and every instant in (jd_start, jd_end)
    at which the limb key changes, with the key from that instant on."""
    key = _limb_key(jd_start, lat, lon)
    points = [(jd_start, key)]
    t = jd_start
    while t < jd_end:
        step_end = min(t + _SCAN_STEP_DAYS, jd_end)
        key_end = _limb_key(step_end, lat, lon)
        while key_end != key:
            change = _first_change(t, step_end, key, lat, lon)
            key = _limb_key(change, lat, lon)
            if change < jd_end:
                points.append((change, key))
            t = change
        t = step_end    # the inner loop has left key == key_end
    return points


def check_tiling(segments: list[dict], jd_start: float, jd_end: float,
                 vedic_day: date_type) -> None:
    """Refuse segments that do not tile ``[jd_start, jd_end)`` exactly."""
    ok = bool(segments) and segments[0]["start_jd"] == jd_start \
        and segments[-1]["end_jd"] == jd_end
    if ok:
        for a, b in zip(segments, segments[1:]):
            if a["end_jd"] != b["start_jd"]:
                ok = False
                break
    if ok:
        ok = all(s["end_jd"] > s["start_jd"] for s in segments)
    if not ok:
        raise muhurat.MuhurtaLimbError(
            LIMB, vedic_day,
            "the panchaka segments do not tile the Vedic day from sunrise to "
            "the next sunrise; a gap is never served as free",
        )


@utils.serialized_ephemeris
def segments_between(lat: float, lon: float, jd_start: float, jd_end: float,
                     vedic_day: date_type) -> list[dict]:
    """The panchaka segments of the Vedic day *vedic_day*, whose sunrise and
    next sunrise are the UTC Julian Days *jd_start* and *jd_end*.

    ``compute_muhurat_for_day`` calls this with the sunrise floats it already
    serves, so the segments and the day frame cannot disagree. An empty or
    reversed day yields a segment that is not longer than zero, which
    :func:`check_tiling` refuses.
    """
    with muhurat._require(LIMB, vedic_day, "muhurat_panchaka_failed", _HINT):
        vara = vara_number(vedic_day)
        segments: list[dict] = []
        # Every change moves the remainder: a single limb steps by 1, or by 7
        # when the tithi or the lagna wraps (30 -> 1, 12 -> 1) and by 1 when
        # the nakshatra wraps (27 -> 1), none of them 0 mod 9; and the change
        # points are distinct instants. So each change point opens a segment.
        for jd, key in _change_points(lat, lon, jd_start, jd_end):
            if segments:
                segments[-1]["end_jd"] = jd
            segments.append({
                "start_jd": jd, "end_jd": jd_end,
                **classify(_remainder_of(key, vara)),
                SEGMENT_VAARA_KEY: vara,
            })
    check_tiling(segments, jd_start, jd_end, vedic_day)
    return segments


def _vedic_day_frame(place: drik.Place, day: date_type) -> tuple[float, float]:
    """UTC Julian Days of the sunrise that opens *day*'s vaara and of the next
    sunrise, computed exactly as ``compute_muhurat_for_day`` computes them."""
    jd_local_noon = swe.julday(day.year, day.month, day.day, 12.0)
    rise, next_rise = muhurat._vaara_sunrises(place, jd_local_noon)
    return (
        muhurat._local_hours_to_utc_jd(day, rise, place.timezone),
        muhurat._local_hours_to_utc_jd(day + timedelta(days=1), next_rise, place.timezone),
    )


@utils.serialized_ephemeris
def panchaka_segments(place: drik.Place, vedic_day: date_type) -> list[dict]:
    """``[{start_jd, end_jd, remainder, name, is_free}, ...]`` for the Vedic day
    that begins at sunrise on *vedic_day* at *place*, in time order, tiling
    sunrise to the next sunrise. Julian Days are UTC."""
    with muhurat._require(LIMB, vedic_day, "muhurat_panchaka_failed", _HINT):
        jd_start, jd_end = _vedic_day_frame(place, vedic_day)
    return segments_between(place.latitude, place.longitude, jd_start, jd_end, vedic_day)


@utils.serialized_ephemeris
def panchaka_at(jd_utc: float, place: drik.Place) -> dict:
    """``{remainder, name, is_free}`` at the UTC Julian Day *jd_utc* at *place*.

    The vaara is the one whose sunrise-to-sunrise span holds the instant.
    """
    y, m, d, _ = swe.revjul(jd_utc + place.timezone / 24.0)
    civil = date_type(y, m, d)
    with muhurat._require(LIMB, civil, "muhurat_panchaka_failed", _HINT):
        for vedic_day in (civil, civil - timedelta(days=1)):
            jd_start, jd_end = _vedic_day_frame(place, vedic_day)
            if jd_start <= jd_utc < jd_end:
                break
        else:
            raise ValueError(f"no Vedic day at {place!r} holds JD {jd_utc}")
        key = _limb_key(jd_utc, place.latitude, place.longitude)
        return classify(_remainder_of(key, vara_number(vedic_day)))


def panchaka_from_limbs(tithi: int, vara: int, nakshatra: int, lagna: int) -> dict:
    """``{remainder, name, is_free}`` for the four 1-based limb numbers."""
    return classify(remainder(tithi, vara, nakshatra, lagna))


def _segment_holding(segments: list[dict] | None, jd_utc: float,
                     vedic_day: date_type) -> dict:
    for s in segments or ():
        if s["start_jd"] <= jd_utc < s["end_jd"]:
            return s
    raise muhurat.MuhurtaLimbError(
        LIMB, vedic_day,
        f"no panchaka segment covers JD {jd_utc}; an uncovered instant is "
        f"never served as free",
    )


def vaara_at(segments: list[dict] | None, jd_utc: float, vedic_day: date_type) -> int:
    """The vaara (1-7 from Sunday) of the Vedic day whose segment holds
    *jd_utc*. RAISES, like :func:`segment_at`, when no segment holds it or
    the segment carries no vaara."""
    vara = _segment_holding(segments, jd_utc, vedic_day).get(SEGMENT_VAARA_KEY)
    if isinstance(vara, bool) or not isinstance(vara, int) or not 1 <= vara <= 7:
        raise muhurat.MuhurtaLimbError(
            LIMB, vedic_day,
            f"the panchaka segment holding JD {jd_utc} names no vaara ({vara!r})",
        )
    return vara


def vaara_sunrise(segments: list[dict] | None, jd_utc: float, vedic_day: date_type) -> float:
    """The UTC Julian Day of the sunrise that opened the vaara holding *jd_utc*,
    exact where the served ``sunrise`` is cut to its minute. RAISES as
    :func:`vaara_at` does. *segments* are those of at most three days running, so
    no two of its vaaras share a weekday."""
    vara = vaara_at(segments, jd_utc, vedic_day)
    return min(s["start_jd"] for s in segments or () if s[SEGMENT_VAARA_KEY] == vara)


def segment_at(segments: list[dict] | None, jd_utc: float,
               vedic_day: date_type) -> dict:
    """``{remainder, name, is_free}`` of the segment holding *jd_utc*.

    Segments are half-open, ``[start_jd, end_jd)``. RAISES when none holds the
    instant -- including when there are no segments at all -- because an
    instant with no computed panchaka is not a free one.
    """
    s = _segment_holding(segments, jd_utc, vedic_day)
    return {"remainder": s["remainder"], "name": s["name"], "is_free": s["is_free"]}
