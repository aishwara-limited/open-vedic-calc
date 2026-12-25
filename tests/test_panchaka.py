"""``bphs_core.panchaka``: the panchaka-rahita rule, per instant and per Vedic day.

The rule (named in the module; see also ``tests/_panchanga_reference.py``):
the remainder of (tithi 1-30 from Shukla Prathama + vaara 1-7 from Sunday,
sunrise to sunrise + nakshatra 1-27 from Ashwini + lagna 1-12 from Mesha),
all in force at the instant, divided by nine. 1 Mrityu, 2 Agni, 4 Raja,
6 Chora and 8 Roga are panchakas; 0, 3, 5 and 7 are free.

Every expected value is classical or independent: the published New Delhi
table, worked lagna boundaries, and the reference module that reads swisseph
directly. The data is fictitious: public city coordinates, no birth data.

This file exercises the new API, so on the code it replaces it fails to
import; ``tests/test_panchaka_wire.py`` pins the same behaviour through the
HTTP surface without importing anything new.
"""
from __future__ import annotations

import datetime as dt
import math

import pytest
import swisseph as swe

from bphs_core import event_clock, muhurat, panchaka, utils
from bphs_core import lagna_shuddhi as ls
from tests import _panchanga_reference as ref

DELHI = utils.make_place("new_delhi", 28.6356, 77.2244, 5.5)
DELHI_DAY = dt.date(2026, 12, 16)


def _jd_local(place, day: dt.date, hhmm: str) -> float:
    h, m = map(int, hhmm.split(":"))
    return ref.local_jd_ut(day, h * 60 + m, place.timezone)


# ---------------------------------------------------------------------------
# The rule itself
# ---------------------------------------------------------------------------

def test_remainder_is_the_plain_sum_mod_nine():
    # Wednesday (4), tithi 7, nakshatra 24, lagna 9 (Dhanus): 44 % 9 = 8.
    assert panchaka.remainder(tithi=7, vara=4, nakshatra=24, lagna=9) == 8
    # The library form adds one to the already 1-based tithi; the rule does not.
    assert panchaka.remainder(tithi=1, vara=1, nakshatra=1, lagna=1) == 4


@pytest.mark.parametrize("remainder,name,is_free", [
    (0, "Shubha", True), (1, "Mrityu", False), (2, "Agni", False),
    (3, "Shubha", True), (4, "Raja", False), (5, "Shubha", True),
    (6, "Chora", False), (7, "Shubha", True), (8, "Roga", False),
])
def test_classify_names_every_remainder(remainder, name, is_free):
    assert panchaka.classify(remainder) == {
        "remainder": remainder, "name": name, "is_free": is_free}


def test_classify_refuses_a_value_that_is_not_a_remainder():
    for bad in (-1, 9, 44):
        with pytest.raises(ValueError):
            panchaka.classify(bad)


def test_vara_counts_from_sunday():
    assert panchaka.vara_number(dt.date(2026, 12, 13)) == 1   # Sunday
    assert panchaka.vara_number(dt.date(2026, 12, 16)) == 4   # Wednesday
    assert panchaka.vara_number(dt.date(2026, 12, 19)) == 7   # Saturday


# ---------------------------------------------------------------------------
# T2: instants on the New Delhi day
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("hhmm,remainder,name,is_free", [
    ("09:30", 0, "Shubha", True),    # the library's +1 form says Mrityu
    ("12:00", 1, "Mrityu", False),
    ("13:55", 0, "Shubha", True),    # the library's +1 form says Mrityu
    ("17:30", 3, "Shubha", True),    # the library's +1 form says Raja
])
def test_panchaka_at_new_delhi_instants(hhmm, remainder, name, is_free):
    jd = _jd_local(DELHI, DELHI_DAY, hhmm)
    assert panchaka.panchaka_at(jd, DELHI) == {
        "remainder": remainder, "name": name, "is_free": is_free}


def test_an_instant_before_sunrise_takes_the_previous_vaara():
    """00:30 on Thursday the 17th belongs to Wednesday's vaara (published row
    00:14-02:30 Shubha, r7). Reading the vaara by civil date gives Thursday (5)
    and r8, Roga."""
    jd = _jd_local(DELHI, DELHI_DAY + dt.timedelta(days=1), "00:30")
    assert panchaka.panchaka_at(jd, DELHI)["remainder"] == 7


def test_panchaka_segments_matches_panchaka_at_across_the_day():
    segs = panchaka.panchaka_segments(DELHI, DELHI_DAY)
    # The 15 published rows and the closing row the engine's later sunrise
    # adds (see tests/test_panchaka_wire.py::DELHI_TABLE).
    assert len(segs) == 16
    for s in segs:
        mid = 0.5 * (s["start_jd"] + s["end_jd"])
        assert panchaka.panchaka_at(mid, DELHI)["remainder"] == s["remainder"]


# ---------------------------------------------------------------------------
# T3: lagna boundaries (worked examples). These three days happen to be
# served the classically right VERDICT by the old code, so they are used as
# boundary tests, not as tests of the flag.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("lat,lon,tz,day,entry_hours,sign,noon_free", [
    (0.0, 80.0, 5.5, dt.date(2026, 3, 19), 11.959, "Gemini", False),   # r8 Roga
    (50.0, 31.0, 2.0, dt.date(2026, 1, 4), 11.736, "Aries", True),     # r0
    (40.0, 151.0, 10.0, dt.date(2026, 5, 19), 11.149, "Leo", True),    # r7
])
def test_lagna_boundary_is_found_on_the_day_not_days_earlier(
        lat, lon, tz, day, entry_hours, sign, noon_free):
    place = utils.make_place("x", lat, lon, tz)
    segs = panchaka.panchaka_segments(place, day)
    entry = ref.local_jd_ut(day, entry_hours * 60.0, tz)
    nearest = min((s["start_jd"] for s in segs), key=lambda j: abs(j - entry))
    assert abs(nearest - entry) * 1440.0 <= 1.0, (nearest - entry) * 1440.0
    # The boundary IS the sign entry: the named sign rises just after it and
    # the previous one just before, read straight from swisseph.
    after = ref.sidereal_ascendant(nearest + 1.0 / 1440, lat, lon)
    before = ref.sidereal_ascendant(nearest - 1.0 / 1440, lat, lon)
    idx = utils.SIGNS.index(sign)
    assert int(after // 30) == idx
    assert int(before // 30) == (idx - 1) % 12
    noon = ref.local_jd_ut(day, 720.0, tz)
    assert panchaka.panchaka_at(noon, place)["is_free"] is noon_free


# ---------------------------------------------------------------------------
# T4: a latitude x date grid
# ---------------------------------------------------------------------------

_GRID = [
    (lat, lon, tz, day)
    for lat, lon, tz in ((0.0, -75.0, -5.0), (30.0, 31.0, 2.0), (-30.0, 151.0, 10.0),
                         (60.0, 10.0, 1.0), (-60.0, -68.0, -3.0))
    for day in (dt.date(2026, 1, 4), dt.date(2026, 7, 19), dt.date(2026, 11, 4))
]


@pytest.mark.parametrize("lat,lon,tz,day", _GRID)
def test_grid_segments_tile_and_follow_the_rule(lat, lon, tz, day):
    place = utils.make_place("x", lat, lon, tz)
    segs = panchaka.panchaka_segments(place, day)
    rise = ref.local_jd_ut(day, ref.sunrise_minutes(day, lat, lon, tz), tz)
    nxt = day + dt.timedelta(days=1)
    next_rise = ref.local_jd_ut(nxt, ref.sunrise_minutes(nxt, lat, lon, tz), tz)
    assert abs(segs[0]["start_jd"] - rise) * 1440.0 < 0.1
    assert abs(segs[-1]["end_jd"] - next_rise) * 1440.0 < 0.1
    for a, b in zip(segs, segs[1:]):
        assert a["end_jd"] == b["start_jd"]
    checked = 0
    for s in segs:
        assert s["end_jd"] > s["start_jd"]
        # A sign rises in at most about 3.2 hours at these latitudes; no
        # segment outlasts the limb that bounds it.
        assert (s["end_jd"] - s["start_jd"]) * 24.0 < 3.5
        want = ref.panchaka_remainder_at(0.5 * (s["start_jd"] + s["end_jd"]), lat, lon, tz)
        if want is not None:
            assert s["remainder"] == want, s
            checked += 1
    assert checked >= 10


# ---------------------------------------------------------------------------
# Fail closed: never free by default
# ---------------------------------------------------------------------------

def test_a_failed_lagna_raises_never_free(monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("houses unavailable")
    monkeypatch.setattr(panchaka.utils, "sidereal_houses", broken)
    with pytest.raises(muhurat.MuhurtaLimbError) as exc:
        panchaka.panchaka_segments(DELHI, DELHI_DAY)
    assert exc.value.limb == "panchaka"
    # The failure itself is carried, not replaced by a later symptom.
    assert isinstance(exc.value.__cause__, RuntimeError)
    with pytest.raises(muhurat.MuhurtaLimbError) as exc:
        panchaka.panchaka_at(_jd_local(DELHI, DELHI_DAY, "12:00"), DELHI)
    assert exc.value.limb == "panchaka"
    assert isinstance(exc.value.__cause__, RuntimeError)


def test_compute_muhurat_for_day_raises_when_a_segment_fails(monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("segment failed")
    monkeypatch.setattr(panchaka, "_limb_key", broken)
    with pytest.raises(muhurat.MuhurtaLimbError) as exc:
        muhurat.compute_muhurat_for_day(DELHI, DELHI_DAY)
    assert exc.value.limb == "panchaka"


def _seg(a: float, b: float, r: int, vara: int = 4) -> dict:
    return {"start_jd": a, "end_jd": b, **panchaka.classify(r),
            panchaka.SEGMENT_VAARA_KEY: vara}


def test_a_gap_in_the_segments_is_refused():
    with pytest.raises(muhurat.MuhurtaLimbError) as exc:
        panchaka.check_tiling(
            [_seg(10.0, 10.2, 3), _seg(10.203, 11.0, 4)], 10.0, 11.0, DELHI_DAY)
    assert exc.value.limb == "panchaka"
    for bad in ([_seg(10.0, 10.5, 3)],                               # short end
                [_seg(10.1, 11.0, 3)],                               # late start
                [_seg(10.0, 10.5, 3), _seg(10.4, 11.0, 4)],          # overlap
                [_seg(10.0, 10.0, 3), _seg(10.0, 11.0, 4)],          # empty
                []):
        with pytest.raises(muhurat.MuhurtaLimbError):
            panchaka.check_tiling(bad, 10.0, 11.0, DELHI_DAY)
    panchaka.check_tiling([_seg(10.0, 10.2, 3), _seg(10.2, 11.0, 4)], 10.0, 11.0, DELHI_DAY)


def test_an_instant_no_segment_covers_raises_never_free():
    segs = [_seg(10.0, 10.2, 3), _seg(10.2, 11.0, 4)]
    assert panchaka.segment_at(segs, 10.1, DELHI_DAY)["remainder"] == 3
    assert panchaka.segment_at(segs, 10.2, DELHI_DAY)["remainder"] == 4
    for jd in (9.99, 11.0, 12.0):
        with pytest.raises(muhurat.MuhurtaLimbError) as exc:
            panchaka.segment_at(segs, jd, DELHI_DAY)
        assert exc.value.limb == "panchaka"
    for missing in (None, []):
        with pytest.raises(muhurat.MuhurtaLimbError):
            panchaka.segment_at(missing, 10.1, DELHI_DAY)


def test_the_scorer_raises_when_the_instant_has_no_segment():
    """A day payload whose segments do not cover the instant fails the scan; it
    is never scored as free."""
    jd = _jd_local(DELHI, DELHI_DAY, "12:00")
    day = {
        "date": DELHI_DAY.isoformat(), "sunrise": "07:10",
        "panchanga": {"vaara": "Wednesday"},
        "panchaka_segments": [_seg(jd + 0.01, jd + 0.2, 3)],
    }
    with pytest.raises(muhurat.MuhurtaLimbError) as exc:
        ls._score_instant(jd, "Aries", "Mars", day, 720, "generic")
    assert exc.value.limb == "panchaka"
    day.pop("panchaka_segments")
    with pytest.raises(muhurat.MuhurtaLimbError):
        ls._score_instant(jd, "Aries", "Mars", day, 720, "generic")
    # A covering segment that names no vaara cannot give the instant one.
    for bad in (None, 0, 8, True):
        seg = _seg(jd - 0.1, jd + 0.1, 3)
        seg[panchaka.SEGMENT_VAARA_KEY] = bad
        day["panchaka_segments"] = [seg]
        with pytest.raises(muhurat.MuhurtaLimbError):
            ls._score_instant(jd, "Aries", "Mars", day, 720, "generic")


def test_the_scorer_records_panchaka_even_on_a_hard_excluded_instant():
    jd = _jd_local(DELHI, DELHI_DAY, "12:00")
    day = {
        "date": DELHI_DAY.isoformat(), "sunrise": "07:10",
        "panchanga": {"vaara": "Wednesday"},
        "inauspicious_periods": [{"label": "Rahu Kala", "start": "11:00", "end": "13:00"}],
        "panchaka_segments": [_seg(jd - 0.1, jd + 0.1, 1)],
    }
    score, detail = ls._score_instant(jd, "Aries", "Mars", day, 720, "generic")
    assert score == 0.0 and detail["hard_excluded"]
    # Summed from the instant's own limbs with the lagna the scorer was handed
    # (Aries, 1) and the segment's vaara (Wednesday, 4): tithi 7, nakshatra 24.
    assert detail["panchaka"] == panchaka.classify((7 + 4 + 24 + 1) % 9)


def test_panchaka_is_not_a_veto_or_a_weight_yet():
    """Recorded as a factor only, pending a ruling on its scope: two instants
    identical except for their panchaka score identically. (The vaara the
    segment names is the one input that moves only the panchaka: the scorer
    reads the vaara it scores on from the day itself.)"""
    jd = _jd_local(DELHI, DELHI_DAY, "12:00")
    base = {"date": DELHI_DAY.isoformat(), "sunrise": "07:10",
            "panchanga": {"vaara": "Wednesday"}}
    scores = []
    served = set()
    for vara in (4, 5):
        day = {**base, "panchaka_segments": [_seg(jd - 0.1, jd + 0.1, 0, vara)]}
        for activity in ("generic", "travel", "marriage"):
            score, detail = ls._score_instant(jd, "Aries", "Mars", day, 720, activity)
            scores.append((activity, vara, score, detail["hard_excluded"]))
            served.add(detail["panchaka"]["is_free"])
    assert served == {True, False}          # the two panchakas really differ
    by_activity = {}
    for activity, r, score, excluded in scores:
        by_activity.setdefault(activity, set()).add((score, excluded))
    for activity, seen in by_activity.items():
        assert len(seen) == 1, (activity, seen)
    for rule in ls._ACTIVITY_RULES.values():
        assert "panchaka" not in rule.hard_excludes


# ---------------------------------------------------------------------------
# The walk and the wiring
# ---------------------------------------------------------------------------

def test_a_change_within_the_last_bracket_opens_no_empty_segment(monkeypatch):
    """A limb change that resolves to the very end of the day is the next day's
    first boundary, not a zero-length segment of this one."""
    jd_start, jd_end = 2461390.0, 2461391.0
    edge = jd_end - 1e-8

    def key(jd, lat, lon):
        return (1, 1, 1) if jd < edge else (1, 1, 2)

    monkeypatch.setattr(panchaka, "_limb_key", key)
    segs = panchaka.segments_between(0.0, 0.0, jd_start, jd_end, DELHI_DAY)
    assert [(s["start_jd"], s["end_jd"]) for s in segs] == [(jd_start, jd_end)]


def test_two_changes_inside_one_step_are_both_found(monkeypatch):
    """A step that holds more than one change (a fast-rising sign, or a sign and
    a nakshatra close together) yields one boundary per change."""
    jd_start, jd_end = 2461390.0, 2461391.0
    a, b = jd_start + 0.10001, jd_start + 0.10101      # 1.44 minutes apart

    def key(jd, lat, lon):
        return (1, 1 + (jd >= b), 1 + (jd >= a))

    monkeypatch.setattr(panchaka, "_limb_key", key)
    segs = panchaka.segments_between(0.0, 0.0, jd_start, jd_end, DELHI_DAY)
    assert len(segs) == 3
    assert abs(segs[1]["start_jd"] - a) < 2e-6
    assert abs(segs[2]["start_jd"] - b) < 2e-6


def test_the_scan_reads_the_previous_vaara_in_the_minute_before_sunrise():
    """The served sunrise of 2026-12-16 is "07:10", but the exact sunrise is
    07:10:55: at 07:10:00 the previous vaara (Tuesday, 3) is still in force.
    Both ``_ScanDays.locate`` and the scorer must read Tuesday's vaara and
    segment -- not raise, and not take Wednesday's vaara."""
    lat, lon, tz = DELHI.latitude, DELHI.longitude, DELHI.timezone
    days = ls._ScanDays("x", lat, lon, event_clock.make_clock(tz, None),
                        DELHI_DAY, DELHI_DAY, None, None)
    view, mins = days.locate(DELHI_DAY.isoformat(), 7 * 60 + 10)
    assert view["date"] == (DELHI_DAY - dt.timedelta(days=1)).isoformat()
    assert mins == 1440 + 7 * 60 + 10
    jd = ls._jd_for_local(DELHI_DAY.isoformat(), 7 * 60 + 10, tz)
    assert jd < ref.local_jd_ut(DELHI_DAY, ref.sunrise_minutes(DELHI_DAY, lat, lon, tz), tz)
    _, detail = ls._score_instant(jd, "Scorpio", "Mars", view, mins, "generic")
    want = ref.panchaka_remainder_at(jd, lat, lon, tz)
    assert want == 6                                  # Tuesday's vaara: Chora
    assert detail["panchaka"] == panchaka.classify(want)


def test_an_empty_vedic_day_is_refused():
    with pytest.raises(muhurat.MuhurtaLimbError) as exc:
        panchaka.segments_between(0.0, 0.0, 2461390.5, 2461390.5, DELHI_DAY)
    assert exc.value.limb == "panchaka"


def test_an_instant_no_vedic_day_holds_is_refused(monkeypatch):
    """If neither the civil date's vaara nor the previous one holds the
    instant, there is no vaara to count: refuse rather than guess one."""
    monkeypatch.setattr(panchaka, "_vedic_day_frame", lambda place, day: (0.0, 1.0))
    with pytest.raises(muhurat.MuhurtaLimbError) as exc:
        panchaka.panchaka_at(_jd_local(DELHI, DELHI_DAY, "12:00"), DELHI)
    assert exc.value.limb == "panchaka"



# ---------------------------------------------------------------------------
# Boundaries to 10 ms, and one lagna convention across the engine
# ---------------------------------------------------------------------------

LONDON = utils.make_place("london", 51.5, -0.12, 0.0)
LONDON_DAY = dt.date(2026, 12, 17)
TEN_MS_DAYS = 0.010 / 86400.0


def test_the_bisection_tolerance_is_ten_milliseconds_or_better():
    assert panchaka._BOUNDARY_TOLERANCE_DAYS * 86400.0 <= 0.010


@pytest.mark.parametrize("place,day", [(DELHI, DELHI_DAY), (LONDON, LONDON_DAY)])
def test_every_stored_boundary_is_within_ten_ms_after_the_true_change(place, day):
    """A boundary is the upper end of its bisection bracket: the new limb holds
    AT it, and the old one 10 ms before it."""
    segs = panchaka.panchaka_segments(place, day)
    for prev, seg in zip(segs, segs[1:]):
        b = seg["start_jd"]
        assert panchaka.panchaka_at(b, place)["remainder"] == seg["remainder"]
        assert panchaka.panchaka_at(b - TEN_MS_DAYS, place)["remainder"] == prev["remainder"]


def test_london_0958_segment_and_instant_agree():
    """London, 2026-12-17 09:58:00 lies 17.8 ms after the lagna enters
    Capricorn. A boundary stored up to 0.09 s late served the instant from the
    previous segment (2, Agni) while the instant itself is 3, free."""
    jd = ref.local_jd_ut(LONDON_DAY, 9 * 60 + 58, 0.0)
    want = ref.panchaka_remainder_at(jd, LONDON.latitude, LONDON.longitude, 0.0)
    assert want == 3
    segs = panchaka.panchaka_segments(LONDON, LONDON_DAY)
    assert panchaka.segment_at(segs, jd, LONDON_DAY)["remainder"] == want
    assert panchaka.panchaka_at(jd, LONDON)["remainder"] == want


def test_the_scorer_serves_the_panchaka_of_the_instant_at_london_0958():
    lat, lon, tz = LONDON.latitude, LONDON.longitude, 0.0
    days = ls._ScanDays("x", lat, lon, event_clock.make_clock(tz, None),
                        LONDON_DAY, LONDON_DAY, None, None)
    view, mins = days.locate(LONDON_DAY.isoformat(), 9 * 60 + 58)
    jd = ls._jd_for_local(LONDON_DAY.isoformat(), 9 * 60 + 58, tz)
    sign, lord, lon_asc = ls.compute_lagna_at_jd(jd, lat, lon)
    _, detail = ls._score_instant(jd, sign, lord, view, mins, "generic", lagna_long=lon_asc)
    assert detail["panchaka"]["remainder"] == ref.panchaka_remainder_at(jd, lat, lon, tz) == 3


def test_segment_at_agrees_with_panchaka_at_every_minute_but_within_ten_ms():
    """Over the whole London Vedic day, minute by minute: the stored segments
    and a direct evaluation agree except within 10 ms after a boundary."""
    segs = panchaka.panchaka_segments(LONDON, LONDON_DAY)
    starts = [s["start_jd"] for s in segs[1:]]
    first, last = segs[0]["start_jd"], segs[-1]["end_jd"]
    jd = ref.local_jd_ut(LONDON_DAY, 0, 0.0)
    checked = 0
    while jd < last:
        if jd >= first and not any(0.0 <= b - jd <= TEN_MS_DAYS for b in starts):
            assert (panchaka.segment_at(segs, jd, LONDON_DAY)["remainder"]
                    == panchaka.panchaka_at(jd, LONDON)["remainder"]), jd
            checked += 1
        jd += 1.0 / 1440.0
    assert checked > 1400


@pytest.mark.parametrize("lat,lon,tz,day,hhmm", [
    (0.0, -75.0, -5.0, dt.date(2026, 12, 1), "02:49"),
    (51.5, -0.12, 0.0, dt.date(2026, 12, 17), "09:58"),
    (28.6356, 77.2244, 5.5, dt.date(2026, 12, 16), "12:00"),
])
def test_the_scan_lagna_is_the_charts_ascendant(lat, lon, tz, day, hhmm):
    """compute_lagna_at_jd reads the ascendant the chart reads (a sidereal
    house call, nutation out), not the tropical ascendant less the mean
    ayanamsa, which kept the nutation in and moved every sign entry by about a
    second."""
    jd = _jd_local(utils.make_place("x", lat, lon, tz), day, hhmm)
    sign, _, asc = ls.compute_lagna_at_jd(jd, lat, lon)
    want = ref.sidereal_ascendant(jd, lat, lon)
    assert asc == pytest.approx(want, abs=1e-9)
    assert sign == utils.SIGNS[int(want // 30)]


EQUATOR = utils.make_place("equator", 0.0, -75.0, -5.0)
EQUATOR_DAY = dt.date(2026, 12, 1)


@pytest.mark.parametrize("place,day", [
    (DELHI, DELHI_DAY), (LONDON, LONDON_DAY), (EQUATOR, EQUATOR_DAY),
])
def test_the_day_tables_sign_entries_are_the_charts(place, day):
    """Every sign entry of the Vedic day, located independently -- swisseph's
    sidereal house call, the chart's convention, bisected to 0.09 ms
    (``ref.ascendant_sign_entries``) -- is a stored boundary of
    the day table, at most 10 ms after the true entry and never before it.
    That is well inside one second, and tight enough to see a second
    ascendant convention: the tropical ascendant less the mean ayanamsa keeps
    the nutation in longitude in (5.4 to 14.8 arcsec over 2026-27, measured
    every 6 h at three sites on the Swiss data; up to about 19 arcsec of
    either sign in other years), which on these December 2026 days moves
    every entry about 0.3 to 0.9 s earlier. The engine's own ``panchaka_at`` reads
    the same ascendant the segments do, so a check against it cannot see
    that."""
    segs = panchaka.panchaka_segments(place, day)
    boundaries = [s["start_jd"] for s in segs[1:]]
    entries = ref.ascendant_sign_entries(
        segs[0]["start_jd"], segs[-1]["end_jd"], place.latitude, place.longitude)
    # All twelve signs rise in a Vedic day away from the polar circles.
    assert len(entries) >= 12, len(entries)
    for entry in entries:
        nearest = min(boundaries, key=lambda b: abs(b - entry))
        late_s = (nearest - entry) * 86400.0
        assert abs(late_s) < 1.0, (entry, late_s)
        assert (-ref.SIGN_ENTRY_TOLERANCE_DAYS
                <= nearest - entry <= TEN_MS_DAYS), (entry, late_s)


# ---------------------------------------------------------------------------
# The equal-house fallback of compute_lagna_at_jd: reachable, so pinned
# ---------------------------------------------------------------------------

def test_beyond_the_polar_circle_the_scan_lagna_is_the_equal_house_sidereal_ascendant():
    """Where the Placidus call raises, compute_lagna_at_jd takes the ascendant
    from the equal-house call, as Chart._compute does. The ascendant does not
    depend on the house system, so it is still the chart's sidereal one."""
    lat, lon = 70.0, 25.0
    jd = ref.local_jd_ut(DELHI_DAY, 12 * 60, 0.0)
    with pytest.raises(swe.Error):
        utils.sidereal_houses(jd, lat, lon, b"P")
    sign, lord, asc = ls.compute_lagna_at_jd(jd, lat, lon)
    want = ref.sidereal_ascendant_equal_house(jd, lat, lon)
    assert asc == pytest.approx(want, abs=1e-9)
    assert sign == utils.SIGNS[int(want // 30)]
    assert lord == utils.get_sign_lord(sign)


# A fortnightly peak of the true obliquity falls at about 04:24 UT on
# 2027-03-09, between two of the day frame's five probes and inside a
# favourable window of a scan at 0 E on UTC (measured on the Swiss data and on
# the Moshier fallback alike).
POLAR_SLIVER_DAY = "2027-03-09"
POLAR_SLIVER_LON = 0.0
# Equatorward of the polar circle at every instant of that scan by about
# 4e-6 deg, so the first scan below is an ordinary one.
POLAR_SLIVER_SAFE_LAT = 66.56214


@utils.serialized_ephemeris     # this thread's ephemeris state, as the scan reads it
def _true_obliquity(jd_ut: float) -> float:
    return swe.calc_ut(jd_ut, swe.ECL_NUT)[0][0]


def test_a_scan_reaches_the_equal_house_fallback_and_serves_the_charts_ascendant(monkeypatch):
    """The fallback is reachable from a real scan, so it stays, and is pinned.

    A polar day is refused before any scoring: the day frame probes the
    Placidus call at five instants across the day
    (``muhurat._require_rising_sign_table``), and the panchaka segments read
    it every 20 minutes and at each bisection. But Placidus is undefined where
    ``|latitude| >= 90 - true obliquity``, and the true obliquity moves with
    the nutation, so between those reads the polar circle can reach a
    latitude that every one of them found clear. The scan reads its lagna at
    every candidate minute. So at a latitude on the circle as it stands at the
    scanned minute of greatest obliquity, and clear of it at every other read,
    the scan alone finds Placidus undefined -- and must still serve the
    chart's ascendant there, never a tropical one."""
    real_houses = utils.sidereal_houses
    real_lagna = ls.compute_lagna_at_jd
    reads: dict[str, list] = {}
    in_scan_lagna = [False]

    def spy_houses(jd, lat, lon, house_system):
        if not in_scan_lagna[0]:
            if house_system == b"P":
                reads["other"].append(jd)
            return real_houses(jd, lat, lon, house_system)
        try:
            return real_houses(jd, lat, lon, house_system)
        except swe.Error:
            if house_system == b"P":
                reads["placidus_failed"].append(jd)
            raise

    def spy_lagna(jd, lat, lon):
        in_scan_lagna[0] = True
        try:
            result = real_lagna(jd, lat, lon)
        finally:
            in_scan_lagna[0] = False
        reads["scan"].append((jd, result))
        return result

    monkeypatch.setattr(utils, "sidereal_houses", spy_houses)
    monkeypatch.setattr(ls, "compute_lagna_at_jd", spy_lagna)

    def scan(lat: float) -> dict:
        reads.update(scan=[], other=[], placidus_failed=[])
        return ls.scan_lagna_shuddhi(lat, POLAR_SLIVER_LON, 0.0, None, None,
                                     POLAR_SLIVER_DAY, POLAR_SLIVER_DAY)

    scan(POLAR_SLIVER_SAFE_LAT)
    assert not reads["placidus_failed"]
    t_star = max((jd for jd, _ in reads["scan"]), key=_true_obliquity)
    assert _true_obliquity(t_star) > max(map(_true_obliquity, reads["other"]))

    # The first latitude at which Placidus is undefined at that minute.
    lat = 90.0 - _true_obliquity(t_star)
    for _ in range(1000):
        try:
            real_houses(t_star, lat, POLAR_SLIVER_LON, b"P")
        except swe.Error:
            break
        lat = math.nextafter(lat, 90.0)
    else:
        pytest.fail("no latitude near the polar circle failed Placidus")

    out = scan(lat)
    assert out["best_instant"]
    assert reads["placidus_failed"] == [t_star]
    (sign, lord, asc), = [r for jd, r in reads["scan"] if jd == t_star]
    want = ref.sidereal_ascendant_equal_house(t_star, lat, POLAR_SLIVER_LON)
    assert asc == pytest.approx(want, abs=1e-9)
    assert sign == utils.SIGNS[int(want // 30)]
    assert lord == utils.get_sign_lord(sign)
