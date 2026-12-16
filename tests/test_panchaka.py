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

import pytest

from bphs_core import lagna_shuddhi as ls
from bphs_core import muhurat, panchaka, utils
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
    assert len(segs) == 15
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
    with pytest.raises(muhurat.MuhurtaLimbError) as exc:
        panchaka.panchaka_at(_jd_local(DELHI, DELHI_DAY, "12:00"), DELHI)
    assert exc.value.limb == "panchaka"


def test_compute_muhurat_for_day_raises_when_a_segment_fails(monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("segment failed")
    monkeypatch.setattr(panchaka, "_limb_key", broken)
    with pytest.raises(muhurat.MuhurtaLimbError) as exc:
        muhurat.compute_muhurat_for_day(DELHI, DELHI_DAY)
    assert exc.value.limb == "panchaka"


def _seg(a: float, b: float, r: int) -> dict:
    return {"start_jd": a, "end_jd": b, **panchaka.classify(r)}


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
    assert detail["panchaka"] == {"remainder": 1, "name": "Mrityu", "is_free": False}


def test_panchaka_is_not_a_veto_or_a_weight_yet():
    """Recorded as a factor only, pending a ruling on its scope: two instants
    identical except for their panchaka score identically."""
    jd = _jd_local(DELHI, DELHI_DAY, "12:00")
    base = {"date": DELHI_DAY.isoformat(), "sunrise": "07:10",
            "panchanga": {"vaara": "Wednesday"}}
    scores = []
    for r in (0, 1):
        day = {**base, "panchaka_segments": [_seg(jd - 0.1, jd + 0.1, r)]}
        for activity in ("generic", "travel", "marriage"):
            score, detail = ls._score_instant(jd, "Aries", "Mars", day, 720, activity)
            scores.append((activity, r, score, detail["hard_excluded"]))
    by_activity = {}
    for activity, r, score, excluded in scores:
        by_activity.setdefault(activity, set()).add((score, excluded))
    for activity, seen in by_activity.items():
        assert len(seen) == 1, (activity, seen)
    for rule in ls._ACTIVITY_RULES.values():
        assert "panchaka" not in rule.hard_excludes
