"""The day frame: the sunrise of a date, the sunset that FOLLOWS it, the next sunrise.

Every window of a Vedic day is cut from three instants. The library behind the
engine searches for each of them from the date's local midnight, and that search
answers wrongly in two ways, both at high latitudes in summer:

* where the Sun sets after midnight, the first sunset of a date closed the day
  BEFORE it. The day then ran from its sunrise back to an earlier sunset
  (Fairbanks 2033-06-06: sunset "00:01", hours before the 03:37 sunrise) and
  every window cut from it ran backwards. A scan placed those windows on the next
  date, each nearly 24 hours long. So the first date of a run of such dates lost
  its Rahu kalam, Yamagandam and Gulika, and every later one was vetoed from
  sunrise to midnight by the windows of the date before;
* where the previous sunset fell in the minutes just before midnight, the search
  starts right after it and swisseph returns the wanted one up to 20 minutes
  early (Fairbanks 2027-06-03: 23:36 for a sunset at 23:54).

In winter the same places met a third fault: the weekday a window table is read
by was the one in force at the date's NOON, and where the Sun rises after noon
that is still the day before.

The expected instants here come from an oracle that never calls
``swe.rise_trans``: the Sun's altitude, bisected to the horizon.
"""
from __future__ import annotations

import datetime as dt
import functools

import pytest
import swisseph as swe
from jhora.panchanga import drik

from bphs_core import event_clock, lagna_shuddhi, muhurat, panchaka, utils

# (name, latitude, longitude, zone). All of them have dates on which the Sun sets
# after local midnight.
FAIRBANKS = ("Fairbanks", 64.8378, -147.7164, "America/Anchorage")
SUBPOLAR = (
    FAIRBANKS,
    ("Dawson City", 64.0601, -139.4333, "America/Dawson"),
    ("Akureyri", 65.6885, -18.1262, "Atlantic/Reykjavik"),
    ("Rovaniemi", 66.5039, 25.7294, "Europe/Helsinki"),
    ("Nome", 64.5011, -165.4064, "America/Nome"),
)
SEASON = tuple(dt.date(2027, 5, 15) + dt.timedelta(days=k) for k in range(80))

# The oracle's altitude and the engine's search differ by up to 3 s above 65
# degrees, where swisseph changes method.
TOLERANCE_HOURS = 5.0 / 3600.0


def _place(where, day):
    name, lat, lon, zone = where
    offset = event_clock.make_clock(0.0, zone).offset_for(day)
    return utils.make_place(name, lat, lon, offset)


def _midnight(day):
    """Local midnight of *day* as the library's local-clock Julian Day."""
    return swe.julday(day.year, day.month, day.day, 0.0)


def _altitude(jd, place):
    """The Sun's altitude under the declared convention: the disc's centre, no
    refraction, on the ecliptic."""
    lon = swe.calc_ut(jd, swe.SUN, swe.FLG_SWIEPH)[0][0]
    geopos = (place.longitude, place.latitude, 0.0)
    return swe.azalt(jd, swe.ECL2HOR, geopos, 0.0, 0.0, (lon, 0.0, 1.0))[1]


@functools.lru_cache(maxsize=None)
def _crossings(place, day):
    """[(kind, hours after *day*'s local midnight), ...] from a little before
    that midnight to 50 hours after it."""
    out = []
    start = _midnight(day) - place.timezone / 24.0
    step = 1.0 / 480.0                                       # three minutes
    before = _altitude(start - step, place)
    for k in range(int(50 / 24 / step)):
        t = start + k * step
        after = _altitude(t, place)
        if (before < 0) != (after < 0):
            lo, hi = t - step, t
            for _ in range(25):
                mid = 0.5 * (lo + hi)
                if (_altitude(mid, place) < 0) == (before < 0):
                    lo = mid
                else:
                    hi = mid
            out.append(("rise" if before < 0 else "set", (hi - start) * 24.0))
        before = after
    return tuple(out)


def _true_frame(place, day):
    """(sunrise, the sunset after it, the sunrise after that), in hours from
    *day*'s local midnight."""
    events = _crossings(place, day)
    rise = next(h for kind, h in events if kind == "rise" and h >= 0)
    sunset = next(h for kind, h in events if kind == "set" and h > rise)
    following = next(h for kind, h in events if kind == "rise" and h > sunset)
    return rise, sunset, following


def _label(hours):
    return muhurat.float_hours_to_hhmm(hours)


def _minutes(hhmm):
    return int(hhmm[:2]) * 60 + int(hhmm[3:5])


# ---------------------------------------------------------------------------
# The three instants
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("where", SUBPOLAR, ids=[w[0] for w in SUBPOLAR])
def test_the_sunset_of_a_day_is_the_one_that_follows_its_sunrise(where):
    after_midnight = 0
    for day in SEASON:
        place = _place(where, day)
        rise, sunset, _ = _true_frame(place, day)
        jd = _midnight(day) + 0.5
        assert drik.sunrise(jd, place)[0] == pytest.approx(rise, abs=TOLERANCE_HOURS), day
        assert drik.sunset(jd, place)[0] == pytest.approx(sunset, abs=TOLERANCE_HOURS), day
        first = next(h for kind, h in _crossings(place, day) if kind == "set" and h >= 0)
        after_midnight += first < rise
    # The faulty dates really are in the sample.
    assert after_midnight >= 15


@pytest.mark.parametrize("where, day", [
    (FAIRBANKS, dt.date(2033, 6, 6)),                   # sunset 00:03 on the 7th
    (FAIRBANKS, dt.date(2027, 6, 3)),                   # sunset 23:54 on the 3rd
    (("Colombo", 6.9271, 79.8612, "Asia/Colombo"), dt.date(2027, 2, 11)),
], ids=["after midnight", "before midnight", "ordinary"])
def test_an_event_s_three_readings_name_one_instant(where, day):
    """``[hours after the date's midnight, clock, local-clock Julian Day]``: a
    sunset at 24:03 on the 6th is 00:03 on the 7th, and its Julian Day is the
    7th's. It was served a whole day early, from the clock reading alone."""
    place = _place(where, day)
    rise, sunset, _ = _true_frame(place, day)
    for served, hours in ((drik.sunrise(_midnight(day) + 0.5, place), rise),
                          (drik.sunset(_midnight(day) + 0.5, place), sunset)):
        assert served[2] == pytest.approx(_midnight(day) + served[0] / 24.0, abs=1.0 / 86400)
        assert (served[2] - _midnight(day)) * 24.0 == pytest.approx(hours, abs=TOLERANCE_HOURS)
        y, m, d, _ = swe.revjul(served[2])
        assert dt.date(y, m, d) == day + dt.timedelta(days=int(hours // 24))
        # The clock reading is the library's: rounded to the second.
        seconds = sum(int(x) * k for x, k in zip(served[1][:8].split(":"), (3600, 60, 1)))
        assert seconds == round((served[0] % 24.0) * 3600)


def test_a_date_without_an_event_keeps_the_no_event_sentinel():
    """No event is Julian Day 0, whichever of the three readings is asked."""
    place = utils.make_place("80 N", 80.0, 20.0, 2.0)
    for served in (drik.sunrise(_midnight(dt.date(2027, 6, 21)), place),
                   drik.sunset(_midnight(dt.date(2027, 6, 21)), place)):
        assert served[0] < 0 and served[2] == pytest.approx(2.0 / 24.0, abs=1e-6)


def test_a_sunset_just_before_midnight_is_not_served_twenty_minutes_early():
    """The previous sunset fell at 23:52 the evening before, eight minutes before
    the midnight the library searches from."""
    day = dt.date(2027, 6, 3)
    place = _place(FAIRBANKS, day)
    events = _crossings(place, day - dt.timedelta(days=1))
    assert any(kind == "set" and 23.8 < h < 24.0 for kind, h in events)
    served = muhurat.compute_muhurat_for_day(place, day)
    assert (served["sunrise"], served["sunset"]) == ("03:45", "23:54")


# Clock-odd but legal inputs: a zone three hours behind the Sun, and the coast of
# Chukotka, where the Sun can rise just before the zone's midnight.
@pytest.mark.parametrize("lat, lon, tz", [(60.0, 20.0, -1.667), (64.8, 20.0, -0.667)])
def test_a_sunrise_just_before_midnight_is_not_served_late(lat, lon, tz):
    place = utils.make_place("x", lat, lon, tz)
    close = 0
    for k in range(0, 365, 2):
        day = dt.date(2027, 1, 1) + dt.timedelta(days=k)
        rise = next(h for kind, h in _crossings(place, day) if kind == "rise" and h >= 0)
        close += rise > 23.8
        assert drik.sunrise(_midnight(day), place)[0] == pytest.approx(
            rise, abs=TOLERANCE_HOURS), day
    assert close >= 2


@pytest.mark.parametrize("lat, lon, tz", [
    (6.9271, 79.8612, 5.5), (28.6139, 77.2090, 5.5), (51.5074, -0.1278, 0.0),
    (60.1699, 24.9384, 2.0), (-33.8688, 151.2093, 10.0), (-45.0, 170.0, 12.0),
])
def test_an_ordinary_day_keeps_the_library_s_own_frame(lat, lon, tz):
    """Where the Sun sets before midnight the day is the one it always was: to a
    hundredth of a second, and to the served minute."""
    place = utils.make_place("x", lat, lon, tz)
    for k in range(0, 366, 5):
        jd = _midnight(dt.date(2027, 1, 1)) + k
        for served, word in ((drik.sunrise(jd, place), swe.CALC_RISE),
                             (drik.sunset(jd, place), swe.CALC_SET)):
            raw = swe.rise_trans(jd - tz / 24.0, swe.SUN, swe.BIT_HINDU_RISING | word,
                                 (lon, lat, 0.0), 0.0, 0.0, utils.POSITION_FLAGS)[1][0]
            hours = (raw - jd) * 24.0 + tz
            assert served[0] == pytest.approx(hours, abs=0.01 / 3600.0)
            assert served[1][:5] == _label(served[0]) == _label(hours)


# ---------------------------------------------------------------------------
# What is cut from them
# ---------------------------------------------------------------------------

def test_fairbanks_2033_06_06_by_hand():
    """Sunrise 03:37:46.7, sunset 00:03:30.3 the next night: a day of 20:25:43.6.
    Monday's Rahu kalam is its second eighth, 06:10:59.7 to 08:44:12.6 (a start
    within half a second of the minute is served as that minute); Yamagandam the
    fourth, 11:17:25.6 to 13:50:38.5; Gulika the sixth, 16:23:51.5 to 18:57:04.4."""
    day = dt.date(2033, 6, 6)
    out = muhurat.compute_muhurat_for_day(_place(FAIRBANKS, day), day)
    assert (out["sunrise"], out["sunset"]) == ("03:37", "00:03")
    windows = {w["label"]: (w["start"], w["end"]) for w in out["inauspicious_periods"]}
    assert windows["Rahu Kala"] == ("06:11", "08:44")
    assert windows["Yamagandam"] == ("11:17", "13:50")
    assert windows["Gulika"] == ("16:23", "18:57")


@pytest.mark.parametrize("where", SUBPOLAR, ids=[w[0] for w in SUBPOLAR])
def test_every_window_lies_forwards_inside_its_own_day(where):
    """The eight day and eight night chogadiya tile sunrise to the next sunrise,
    and every other window has the length its rule gives it."""
    for day in (dt.date(2027, 6, 13) + dt.timedelta(days=k) for k in range(7)):  # every weekday
        place = _place(where, day)
        rise, sunset, following = _true_frame(place, day)
        length, night = sunset - rise, following - sunset
        out = muhurat.compute_muhurat_for_day(place, day)
        placed = lagna_shuddhi._place_day_windows(out, 0)

        spans = [(s, e) for s, e, _ in placed["chogadiya"]]
        assert len(spans) == 16
        assert all(a[1] == b[0] for a, b in zip(spans, spans[1:])), (day, spans)
        assert spans[0][0] == pytest.approx(rise * 60, abs=1.1)
        assert spans[8][0] == pytest.approx(sunset * 60, abs=1.1)
        assert spans[15][1] == pytest.approx(following * 60, abs=1.1)

        expected = {
            "Rahu Kala": length / 8, "Yamagandam": length / 8, "Gulika": length / 8,
            "Abhijit Muhurta": length / 15, "Vijaya Muhurtha": length / 15,
            "Brahma Muhurtha": night / 15, "Nishita Muhurtha": night / 15,
            "Godhuli Muhurtha": length / 60 + night / 60,
            "Durmuhurtam Period 1": length / 15,
            "Durmuhurtam Period 2": (night if day.weekday() == 1 else length) / 15,
        }
        seen = {}
        for s, e, w in placed["auspicious_muhurtas"] + placed["inauspicious_periods"]:
            if w["label"] in expected:
                seen[w["label"]] = e - s
                assert e - s == pytest.approx(expected[w["label"]] * 60, abs=1.1), (day, w)
        assert {"Rahu Kala", "Yamagandam", "Gulika", "Durmuhurtam Period 1"} <= set(seen)


# Which part of the day each weekday's window is, from Monday: Rahu Kala,
# Yamagandam and Gulika in eighths of the day; the first chogadiya of the day.
_EIGHTHS = {
    "Rahu Kala": (2, 7, 5, 6, 4, 3, 8),
    "Yamagandam": (4, 3, 2, 1, 7, 6, 5),
    "Gulika": (6, 5, 4, 3, 2, 1, 7),
}
_FIRST_CHOGADIYA = ("Amrit", "Rog", "Labh", "Shubh", "Chara", "Kaal", "Udveg")
# The muhurtas (of the day's fifteen) the first Durmuhurtam of each weekday is.
_FIRST_DURMUHURTAM = (9, 4, 8, 6, 4, 3, 14)


@pytest.mark.parametrize("where, first", [
    (("Dawson City", 64.0601, -139.4333, "America/Dawson"), dt.date(2033, 12, 12)),
    (("Nome", 64.5011, -165.4064, "America/Nome"), dt.date(2027, 12, 20)),
    (("Akureyri", 65.6885, -18.1262, "Atlantic/Reykjavik"), dt.date(2027, 12, 20)),
    (FAIRBANKS, dt.date(2027, 6, 7)),
    (("Colombo", 6.9271, 79.8612, "Asia/Colombo"), dt.date(2027, 2, 8)),
], ids=lambda x: x[0] if isinstance(x, tuple) else str(x))
def test_a_window_table_is_read_by_the_weekday_of_its_own_date(where, first):
    """Dawson City, Sunday 2033-12-18: sunrise 12:25, sunset 16:03. Sunday's Rahu
    Kala is the eighth part, 15:36 to 16:03; it was served as Saturday's third
    part, 13:20 to 13:47, because at noon the Sun had not risen."""
    assert first.weekday() == 0
    for k in range(7):
        day = first + dt.timedelta(days=k)
        place = _place(where, day)
        rise, sunset, _ = _true_frame(place, day)
        length = (sunset - rise) * 60
        out = muhurat.compute_muhurat_for_day(place, day)
        placed = lagna_shuddhi._place_day_windows(out, 0)
        starts = {w["label"]: s for s, _, w in placed["inauspicious_periods"]}
        for label, parts in _EIGHTHS.items():
            expected = rise * 60 + (parts[k] - 1) * length / 8
            assert starts[label] == pytest.approx(expected, abs=1.1), (day, label)
        expected = rise * 60 + (_FIRST_DURMUHURTAM[k] - 1) * length / 15
        assert starts["Durmuhurtam Period 1"] == pytest.approx(expected, abs=1.1), day
        assert out["chogadiya"][0]["label"].split()[0] == _FIRST_CHOGADIYA[k], day


@pytest.mark.parametrize("hhmm, flag", [
    ("06:28", "in_rahu_kala"), ("08:15", "in_rahu_kala"),
    ("12:30", "in_yamaganda"), ("17:40", "in_gulika"),
])
def test_an_instant_inside_a_subpolar_veto_is_vetoed(hhmm, flag):
    """The reported instant: 06:28 was offered for a marriage with
    ``in_rahu_kala`` false, inside the Rahu kalam of 06:11 to 08:44."""
    name, lat, lon, zone = FAIRBANKS
    day = dt.date(2033, 6, 6)
    clock = event_clock.make_clock(0.0, zone)
    days = lagna_shuddhi._ScanDays(name, lat, lon, clock, day, day, None, None)
    view, minute = days.locate(day.isoformat(), _minutes(hhmm))
    jd = lagna_shuddhi._jd_for_local(day.isoformat(), minute, clock.offset_for(day))
    sign, lord, longitude = lagna_shuddhi.compute_lagna_at_jd(jd, lat, lon)
    score, detail = lagna_shuddhi._score_instant(
        jd, sign, lord, view, minute, "marriage", longitude)
    assert detail[flag] is True
    assert score == 0


def test_a_date_within_a_run_of_late_sunsets_keeps_its_own_vetoes_and_no_others():
    """Fairbanks, Sunday 2027-06-13, inside the run of 7 June to 9 July: the
    windows of the 12th, read backwards, vetoed every minute from the 13th's
    sunrise to its midnight, so the scan had only the minutes just after midnight
    to answer with (0.0, Avoid). Its own windows are the fifth, seventh and eighth
    parts of the day, and 13:43 is in none of them."""
    name, lat, lon, zone = FAIRBANKS
    day = dt.date(2027, 6, 13)
    clock = event_clock.make_clock(0.0, zone)
    days = lagna_shuddhi._ScanDays(name, lat, lon, clock, day, day, None, None)
    rise, sunset, _ = _true_frame(_place(FAIRBANKS, day), day)
    eighth = (sunset - rise) * 60 / 8
    own = [(rise * 60 + (_EIGHTHS[label][6] - 1) * eighth, label) for label in _EIGHTHS]
    for m in range(int(rise * 60) + 1, 1440):
        view, minute = days.locate(day.isoformat(), m)
        served = {w["label"] for w in view["inauspicious_periods"]
                  if _minutes(w["start"]) <= minute < _minutes(w["end"])} & set(_EIGHTHS)
        if any(abs(m - edge) < 2 for start, _ in own for edge in (start, start + eighth)):
            continue                                          # an edge, to the minute
        assert served == {label for start, label in own if start <= m < start + eighth}, m
    assert not any(start <= _minutes("13:43") < start + eighth for start, _ in own)


# ---------------------------------------------------------------------------
# A frame that is not one day is refused
# ---------------------------------------------------------------------------

# Inchoun, on the Chukotka coast, keeps a clock on which the Sun rises within
# minutes of midnight near the solstice.
INCHOUN = (66.3, -170.3, 12.0)


def _sunrises_on(place, day):
    return [h for kind, h in _crossings(place, day) if kind == "rise" and 0 <= h < 24]


@pytest.mark.parametrize("count", [0, 2])
def test_a_date_with_no_sunrise_or_two_has_no_vaara(count):
    """When the sunrise moves across local midnight one date holds two sunrises
    and, on the way back, one holds none. "The first sunrise after midnight" then
    names a vaara of two days or of no length. It is refused, never served."""
    place = utils.make_place("Inchoun", *INCHOUN)
    days = [dt.date(2027, 5, 20) + dt.timedelta(days=k) for k in range(70)]
    odd = [d for d in days if len(_sunrises_on(place, d)) == count]
    assert len(odd) == 1, odd
    with pytest.raises(muhurat.MuhurtaLimbError) as exc:
        muhurat.compute_muhurat_for_day(place, odd[0])
    assert exc.value.limb == "sunrise"
    with pytest.raises(muhurat.MuhurtaLimbError):
        panchaka.panchaka_segments(place, odd[0])


def test_the_sun_that_rises_and_does_not_set_again_has_no_sunset():
    """The last sunrise before the midnight sun: the sunset the library found on
    that date was the one BEFORE the sunrise. On the next date the Sun neither
    rises nor sets. Neither date has a sunset, and neither is served."""
    place = utils.make_place("67 N", 67.0, 20.0, 2.0)
    day = next(
        d for d in (dt.date(2027, 5, 20) + dt.timedelta(days=k) for k in range(30))
        if _crossings(place, d)[-1][0] == "rise" and _crossings(place, d)[-1][1] < 24
    )
    assert drik.sunrise(_midnight(day), place)[0] > 0
    for d in (day, day + dt.timedelta(days=1)):
        assert drik.sunset(_midnight(d), place)[0] < 0
        with pytest.raises(muhurat.MuhurtaLimbError):
            muhurat.compute_muhurat_for_day(place, d)


@pytest.mark.parametrize("sunset", [42.3, 0.05, 6.0])
def test_a_sunset_outside_its_day_is_refused(monkeypatch, sunset):
    """Colombo, sunrise about 05:55. A search that skipped a night of a few
    minutes would answer with the next day's sunset, and one that began at
    midnight with the previous day's. Either gives a day or a night of negative
    length, whose windows veto the wrong minutes."""
    day = dt.date(2033, 6, 6)
    place = utils.make_place("Colombo", 6.9271, 79.8612, 5.5)
    real = drik.sunset
    monkeypatch.setattr(drik, "sunset", lambda jd, where: [sunset, *real(jd, where)[1:]])
    if sunset == 6.0:                                        # after the sunrise: a day
        assert muhurat.compute_muhurat_for_day(place, day)["sunset"] == "06:00"
        return
    with pytest.raises(muhurat.MuhurtaLimbError) as exc:
        muhurat.compute_muhurat_for_day(place, day)
    assert exc.value.limb == "sunset"


# ---------------------------------------------------------------------------
# The library is held to this frame
# ---------------------------------------------------------------------------

def test_the_library_cuts_its_windows_from_the_engine_s_frame():
    """The eight window functions of the library call its own ``sunrise`` and
    ``sunset``, so those two names must be the engine's."""
    assert drik.sunrise is utils.sunrise_of_date
    assert drik.sunset is utils.sunset_of_day


def test_the_frame_pin_is_read_back(monkeypatch):
    class _SwallowsWrites:
        def __setattr__(self, name, value):
            pass
        sunrise = sunset = None

    monkeypatch.setattr(utils, "drik", _SwallowsWrites())
    with pytest.raises(RuntimeError, match="did not take effect"):
        utils.apply_day_frame()
