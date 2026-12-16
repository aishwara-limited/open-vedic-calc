"""Panchaka (panchaka-rahita) on the wire: per instant, never per day.

The classical rule (see ``tests/_panchanga_reference.py``): add the tithi
(1-30 from Shukla Prathama), the vaara (1-7 from Sunday, sunrise to sunrise),
the nakshatra (1-27 from Ashwini) and the lagna (1-12 from Mesha) in force AT
THE INSTANT, and divide by nine. Remainders 1 Mrityu, 2 Agni, 4 Raja, 6 Chora
and 8 Roga are the panchakas; 0, 3, 5 and 7 are free of them.

The defects this pins, on the code this replaced:

* the day carried ONE ``panchaka_free`` bool, read at local noon, although the
  rule is a property of the instant -- every day holds both free and not-free
  windows;
* that bool came from a library formula that adds 1 to a tithi index which is
  already 1-based, so the remainder was always one too high (the verdict flips
  in 8 of the 9 remainder classes);
* the library's rising-sign table came from a backward search that misses the
  sign entry by days to months, matched by hour of day only, with a window of
  about four minutes a day covered by no interval and served as "free".

What is served instead: the day's ``panchaka_segments`` -- the whole Vedic day,
sunrise to the next sunrise, cut at every lagna, tithi and nakshatra change --
and a ``panchaka`` object on every scored instant.

Every expected value is classical: the New Delhi table below is the published
day table for that date (it matches an independent minute-by-minute evaluation
of the rule), and the per-instant checks use the independent reference in
``tests/_panchanga_reference.py``, never the engine's own helpers. The data is
fictitious: a public city's coordinates and no birth data.

These tests use the wire, and one also reads the scan's lagna path
(``lagna_shuddhi.compute_lagna_at_jd``, which predates the panchaka) directly
at an instant the scan no longer serves. They import no engine module the
code they replaced lacked: on that code they fail on the assertions, not on
an import.
"""
from __future__ import annotations

import datetime as dt

import pytest
from fastapi.testclient import TestClient

from app.main import app
from bphs_core import lagna_shuddhi
from bphs_core.utils import SIGNS
from tests import _panchanga_reference as ref
from tests.conftest import SAMPLE_A

client = TestClient(app, headers={"X-Calc-Service-Token": "test"})

DELHI_LAT, DELHI_LON, DELHI_TZ = 28.6356, 77.2244, 5.5   # New Delhi (public)
DELHI_DAY = dt.date(2026, 12, 16)                        # a Wednesday: vaara 4

# The published panchaka-rahita table for New Delhi, 2026-12-16 (sunrise to the
# next sunrise; times IST on the vaara's extended clock, so 24:14 is 00:14 on
# the 17th). Each row: (start, remainder, name).
#
# The table's day runs 07:07 to 07:07. The engine's day begins at the centre of
# the Sun's disc on the true horizon (the declared sunrise convention), at
# 07:10:55 on the 16th and 07:11:31 on the 17th, so its Vedic day starts and
# ends about four minutes later. That moves the outer edges only: the first
# row starts at the engine's sunrise (checked against the independent sunrise
# below), and the day gains one closing row the published table assigns to
# the NEXT day. Dhanus rises at 07:12 on the 16th (row 2) and about 3.9
# minutes earlier each day, so at about 07:08 on the 17th -- before the
# engine's sunrise, still in Wednesday's vaara. There tithi 8 + vaara 4 +
# nakshatra 25 + lagna 9 = 46, remainder 1: Mrityu.
DELHI_TABLE = (
    (None, 7, "Shubha"),
    ("07:12", 8, "Roga"),
    ("09:16", 0, "Shubha"),
    ("10:58", 1, "Mrityu"),
    ("12:26", 2, "Agni"),
    ("13:51", 0, "Shubha"),
    ("14:03", 1, "Mrityu"),      # nakshatra 24 -> 25
    ("15:26", 2, "Agni"),
    ("17:21", 3, "Shubha"),
    ("19:36", 4, "Raja"),
    ("21:56", 5, "Shubha"),
    ("22:47", 6, "Chora"),       # tithi 7 -> 8
    ("24:14", 7, "Shubha"),
    ("26:30", 8, "Roga"),
    ("28:50", 0, "Shubha"),
    ("31:08", 1, "Mrityu"),      # the closing row described above
)
BOUNDARY_TOLERANCE_MIN = 2.0


def _minutes(hhmm: str) -> float:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _vaara_minutes(jd_ut: float, vaara_day: dt.date, tz: float) -> float:
    """Minutes after the local midnight that begins *vaara_day*, running past
    1440 for the vaara's after-midnight hours."""
    day, minutes = ref.local_from_jd_ut(jd_ut, tz)
    return (day - vaara_day).days * 1440.0 + minutes


def _muhurat_days(lat, lon, tz, start: dt.date, end: dt.date) -> list[dict]:
    body = {
        **SAMPLE_A, "latitude": lat, "longitude": lon, "timezone_offset_hours": tz,
        "start_date": start.isoformat(), "end_date": end.isoformat(),
    }
    r = client.post("/v1/muhurat", json=body)
    assert r.status_code == 200, r.text
    return r.json()["days"]


def _delhi_day() -> dict:
    return _muhurat_days(DELHI_LAT, DELHI_LON, DELHI_TZ, DELHI_DAY, DELHI_DAY)[0]


# ---------------------------------------------------------------------------
# The day: no day-level bool; a segment table instead
# ---------------------------------------------------------------------------

def test_the_day_serves_no_panchaka_free_bool():
    """A day-level panchaka verdict has no classical meaning: the rule belongs
    to the instant, and every day holds both free and not-free windows."""
    day = _delhi_day()
    assert "panchaka_free" not in day
    segments = day["panchaka_segments"]
    assert {s["is_free"] for s in segments} == {True, False}


def test_new_delhi_segment_table_matches_the_published_table():
    """T1: all 15 rows of the published table (and the closing row the later
    sunrise adds), boundaries within 2 minutes."""
    segments = _delhi_day()["panchaka_segments"]
    assert len(segments) == len(DELHI_TABLE), [
        (round(_vaara_minutes(s["start_jd"], DELHI_DAY, DELHI_TZ)), s["remainder"])
        for s in segments
    ]
    for seg, (start, remainder, name) in zip(segments, DELHI_TABLE):
        assert seg["remainder"] == remainder, (seg, start)
        assert seg["name"] == name, (seg, start)
        assert seg["is_free"] is (remainder not in ref.PANCHAKA_NOT_FREE), seg
        if start is not None:
            got = _vaara_minutes(seg["start_jd"], DELHI_DAY, DELHI_TZ)
            assert abs(got - _minutes(start)) <= BOUNDARY_TOLERANCE_MIN, (start, got)

    rise = ref.sunrise_minutes(DELHI_DAY, DELHI_LAT, DELHI_LON, DELHI_TZ)
    next_rise = 1440.0 + ref.sunrise_minutes(
        DELHI_DAY + dt.timedelta(days=1), DELHI_LAT, DELHI_LON, DELHI_TZ)
    assert abs(_vaara_minutes(segments[0]["start_jd"], DELHI_DAY, DELHI_TZ) - rise) < 0.1
    assert abs(_vaara_minutes(segments[-1]["end_jd"], DELHI_DAY, DELHI_TZ) - next_rise) < 0.1


def test_the_library_plus_one_form_gets_every_published_row_wrong():
    """The off-by-one this replaces, stated against the published table: the
    library's remainder is the classical one plus one, which names every one of
    the 15 rows wrongly. Served names must therefore never be the +1 names."""
    segments = _delhi_day()["panchaka_segments"]
    for seg, (_, remainder, _) in zip(segments, DELHI_TABLE):
        assert seg["name"] != ref.panchaka_name((remainder + 1) % 9)


def _assert_tiles(segments: list[dict]) -> None:
    assert segments, "no segments served"
    for a, b in zip(segments, segments[1:]):
        assert a["end_jd"] == b["start_jd"], (a, b)          # no gap, no overlap
        assert a["remainder"] != b["remainder"], (a, b)       # a real boundary
    for s in segments:
        assert s["end_jd"] > s["start_jd"], s
        assert 0 <= s["remainder"] <= 8
        assert s["name"] == ref.panchaka_name(s["remainder"])


def test_segments_tile_the_vedic_day_with_no_gap():
    """Gap test: the segments run from sunrise to the next sunrise with no gap
    (the old rising-sign table left about four minutes a day uncovered, and an
    instant there was served as free)."""
    for lat, lon, tz in ((0.0, 80.0, 5.5), (40.0, 151.0, 10.0), (-35.0, -58.0, -3.0)):
        days = _muhurat_days(lat, lon, tz, dt.date(2026, 3, 19), dt.date(2026, 3, 20))
        for served in days:
            day = dt.date.fromisoformat(served["date"])
            segs = served["panchaka_segments"]
            _assert_tiles(segs)
            rise = ref.sunrise_minutes(day, lat, lon, tz)
            next_rise = 1440.0 + ref.sunrise_minutes(day + dt.timedelta(days=1), lat, lon, tz)
            assert abs(_vaara_minutes(segs[0]["start_jd"], day, tz) - rise) < 0.1
            assert abs(_vaara_minutes(segs[-1]["end_jd"], day, tz) - next_rise) < 0.1
        # Adjacent days meet exactly: one day's last segment ends where the
        # next day's first begins.
        assert days[0]["panchaka_segments"][-1]["end_jd"] == pytest.approx(
            days[1]["panchaka_segments"][0]["start_jd"], abs=1e-6)


def test_every_segment_agrees_with_the_rule_at_its_midpoint():
    """Each served segment's remainder is the classical remainder at its middle,
    computed independently (vaara by sunrise, lagna straight from swisseph)."""
    for lat, lon, tz in ((DELHI_LAT, DELHI_LON, DELHI_TZ), (51.5, -0.13, 0.0)):
        for served in _muhurat_days(lat, lon, tz, dt.date(2026, 6, 1), dt.date(2026, 6, 2)):
            assert len(served["panchaka_segments"]) >= 10
            for s in served["panchaka_segments"]:
                want = ref.panchaka_remainder_at(
                    0.5 * (s["start_jd"] + s["end_jd"]), lat, lon, tz)
                assert s["remainder"] == want, s


# ---------------------------------------------------------------------------
# The instant: best_instant and every alternative carry their own panchaka
# ---------------------------------------------------------------------------

def _jd_of_instant(instant: str, tz: float) -> float:
    day_s, hhmm = instant.split(" ")
    return ref.local_jd_ut(dt.date.fromisoformat(day_s), _minutes(hhmm), tz)


def _assert_panchaka_of(instant: str, served: dict, lat: float, lon: float, tz: float) -> bool:
    """The served panchaka is the rule at the served instant, limb edges
    included (the reference reads the engine's declared frame, so it needs
    no edge margin and skips nothing)."""
    assert set(served) == {"remainder", "name", "is_free"}, served
    assert served["name"] == ref.panchaka_name(served["remainder"])
    assert served["is_free"] is (served["remainder"] not in ref.PANCHAKA_NOT_FREE)
    want = ref.panchaka_remainder_at(_jd_of_instant(instant, tz), lat, lon, tz)
    assert served["remainder"] == want, (instant, served, want)
    return True


def _assert_agrees_with_its_own_lagna(sample: dict, lat: float, lon: float, tz: float) -> None:
    """The panchaka a sample serves is the remainder of the limbs the SAME
    sample reports: its own ``lagna_sign`` and ``tithi``, with the nakshatra and
    vaara of its instant. Never skipped at a sign edge -- that is where a
    second ascendant convention would show."""
    jd = _jd_of_instant(sample["instant"], tz)
    lagna = SIGNS.index(sample["lagna_sign"]) + 1
    tithi = ref.TITHI_NAMES_30.index(sample["tithi"]) + 1
    want = (tithi + ref.vara_at(jd, lat, lon, tz) + ref.nakshatra_number(jd) + lagna) % 9
    assert sample["panchaka"]["remainder"] == want, (
        sample["instant"], sample["lagna_sign"], sample["tithi"], sample["panchaka"], want)


def test_lagna_shuddhi_best_instant_and_alternatives_carry_their_panchaka():
    lat, lon, tz = DELHI_LAT, DELHI_LON, DELHI_TZ
    body = {
        **SAMPLE_A, "latitude": lat, "longitude": lon, "timezone_offset_hours": tz,
        "start_date": "2026-12-15", "end_date": "2026-12-17",
        "activity_category": "travel", "step_seconds": 300,
    }
    r = client.post("/v1/muhurat/lagna-shuddhi", json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    best = out["best_instant"]
    checked = int(_assert_panchaka_of(best["instant"], best["panchaka"], lat, lon, tz))
    assert out["alternatives"]
    for alt in out["alternatives"]:
        checked += _assert_panchaka_of(alt["instant"], alt["panchaka"], lat, lon, tz)
    for s in out["top_samples"]:
        checked += _assert_panchaka_of(s["instant"], s["panchaka"], lat, lon, tz)
    assert checked >= 5


def test_family_scan_carries_each_members_panchaka():
    members = [
        {**SAMPLE_A, "name": "m1", "latitude": DELHI_LAT, "longitude": DELHI_LON,
         "timezone_offset_hours": DELHI_TZ},
        {**SAMPLE_A, "name": "m2", "latitude": 51.5, "longitude": -0.13,
         "timezone_offset_hours": 0.0},
    ]
    body = {
        "members": members, "start_date": "2026-12-16", "end_date": "2026-12-16",
        "event_latitude": DELHI_LAT, "event_longitude": DELHI_LON,
        "event_timezone": "Asia/Kolkata", "step_seconds": 600,
    }
    r = client.post("/v1/muhurat/family-lagna-shuddhi", json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["instant"]
    for md in out["per_member"]:
        _assert_panchaka_of(md["instant"], md["panchaka"], DELHI_LAT, DELHI_LON, DELHI_TZ)
    for alt in out["alternatives"]:
        names = [mp["name"] for mp in alt["member_panchaka"]]
        assert names == ["m1", "m2"]
        for mp in alt["member_panchaka"]:
            _assert_panchaka_of(alt["instant"], mp["panchaka"], DELHI_LAT, DELHI_LON, DELHI_TZ)


# ---------------------------------------------------------------------------
# One lagna per instant: the panchaka a sample serves agrees with the lagna the
# same sample reports, at every instant, sign edges included
# ---------------------------------------------------------------------------

EQUATOR = (0.0, -75.0, -5.0)
LONDON = (51.5, -0.12, 0.0)


def _solo(lat, lon, tz, day: str, activity: str, step: int = 60) -> dict:
    body = {
        **SAMPLE_A, "latitude": lat, "longitude": lon, "timezone_offset_hours": tz,
        "start_date": day, "end_date": day,
        "activity_category": activity, "step_seconds": step,
    }
    r = client.post("/v1/muhurat/lagna-shuddhi", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _assert_solo_consistent(out: dict, lat: float, lon: float, tz: float) -> None:
    samples = {s["instant"]: s for s in out["top_samples"]}
    _assert_agrees_with_its_own_lagna(out["best_instant"], lat, lon, tz)
    for s in out["top_samples"]:
        _assert_agrees_with_its_own_lagna(s, lat, lon, tz)
        _assert_panchaka_of(s["instant"], s["panchaka"], lat, lon, tz)
    for alt in out["alternatives"]:
        if alt["instant"] in samples:
            assert alt["panchaka"] == samples[alt["instant"]]["panchaka"]
        _assert_panchaka_of(alt["instant"], alt["panchaka"], lat, lon, tz)


def test_the_equatorial_best_instant_agrees_with_its_own_lagna():
    """At 0 N 75 W on 2026-12-01 the marriage scan used to recommend 02:49 as
    lagna Libra while its panchaka was computed for Virgo: 23 + 2 + 11 + 6 = 42,
    Chora, where Libra gives 43, free. The two lagnas differed by the nutation
    in longitude, which the scan's ascendant kept and the chart's does not."""
    lat, lon, tz = EQUATOR
    for activity in ("marriage", "travel"):
        _assert_solo_consistent(_solo(lat, lon, tz, "2026-12-01", activity), lat, lon, tz)


def _chart_lagna(lat: float, lon: float, tz: float, day: str, hhmmss: str) -> str:
    body = {"name": "x", "birth_date": day, "birth_time": hhmmss,
            "birth_place": "x", "latitude": lat, "longitude": lon,
            "timezone_offset_hours": tz}
    r = client.post("/v1/chart", json=body)
    assert r.status_code == 200, r.text
    return r.json()["lagna"]


def _reference_sign(jd: float, lat: float, lon: float) -> str:
    return SIGNS[int(ref.sidereal_ascendant(jd, lat, lon) // 30.0)]


def test_the_scan_lagna_is_the_charts_lagna_at_the_equatorial_instant():
    """At 0 N 75 W, 2026-12-01 02:49:00, the chart-convention ascendant is
    179.9986 deg (Virgo); the old scan's, the tropical ascendant less the mean
    ayanamsa, was 180.0011 (Libra), and the marriage scan served 02:49 as
    Libra. The scan now serves 02:50 instead, so its served samples no longer
    reach 02:49. This test therefore reads the scan's lagna path directly: at
    02:49:00, at 0.1 s either side of the Libra entry that follows it (under a
    second later), and at every instant the scan serves now. Each must name
    the chart's sign. Every check runs on every run: none depends on what the
    scan happens to serve."""
    lat, lon, tz = EQUATOR
    jd = ref.local_jd_ut(dt.date(2026, 12, 1), 2 * 60 + 49, tz)
    assert 179.99 < ref.sidereal_ascendant(jd, lat, lon) < 180.0
    chart = _chart_lagna(lat, lon, tz, "2026-12-01", "02:49:00")
    assert lagna_shuddhi.compute_lagna_at_jd(jd, lat, lon)[0] == "Virgo" == chart

    entries = ref.ascendant_sign_entries(jd - 1.0 / 1440.0, jd + 1.0 / 1440.0, lat, lon)
    assert len(entries) == 1, entries
    entry = entries[0]
    assert 0.0 < (entry - jd) * 86400.0 < 1.0
    for offset_s, want in ((-0.1, "Virgo"), (0.1, "Libra")):
        at = entry + offset_s / 86400.0
        got = lagna_shuddhi.compute_lagna_at_jd(at, lat, lon)[0]
        assert got == want == _reference_sign(at, lat, lon), (offset_s, got)

    out = _solo(lat, lon, tz, "2026-12-01", "marriage")
    checked = 0
    for s in [out["best_instant"], *out["top_samples"]]:
        day, hhmm = s["instant"].split(" ")
        assert s["lagna_sign"] == _chart_lagna(lat, lon, tz, day, f"{hhmm}:00"), s
        checked += 1
    assert checked >= 2, checked


def test_london_samples_agree_with_their_own_lagna():
    lat, lon, tz = LONDON
    _assert_solo_consistent(_solo(lat, lon, tz, "2026-12-17", "generic"), lat, lon, tz)


def test_family_members_agree_with_their_own_lagna():
    members = [
        {**SAMPLE_A, "name": "m1", "latitude": EQUATOR[0], "longitude": EQUATOR[1],
         "timezone_offset_hours": EQUATOR[2]},
        {**SAMPLE_A, "name": "m2", "latitude": LONDON[0], "longitude": LONDON[1],
         "timezone_offset_hours": LONDON[2]},
    ]
    body = {"members": members, "start_date": "2026-12-01", "end_date": "2026-12-01",
            "activity_category": "marriage", "step_seconds": 60}
    r = client.post("/v1/muhurat/family-lagna-shuddhi", json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["per_member"]
    # Without an event place each member is scored at their own place, and
    # the joint wall time is read on that member's own clock.
    places = {"m1": EQUATOR, "m2": LONDON}
    for md in out["per_member"]:
        lat, lon, tz = places[md["name"]]
        jd = _jd_of_instant(md["instant"], tz)
        lagna = SIGNS.index(md["lagna_sign"]) + 1
        tithi = ref.TITHI_NAMES_30.index(md["tithi"]) + 1
        want = (tithi + ref.vara_at(jd, lat, lon, tz) + ref.nakshatra_number(jd) + lagna) % 9
        assert md["panchaka"]["remainder"] == want, md
