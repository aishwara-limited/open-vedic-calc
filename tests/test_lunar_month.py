"""The amanta lunar month of an instant, and its Adhika flag.

One rule answers both readers: the wedding scan, which asks at any minute of the
day (Adhika masa, Chaturmas), and the day panel, which asks at local noon
(``is_adhik_maasa``). The month is the Sun's sign at the two new moons that
bracket the INSTANT, so nothing in it depends on the place, its clock or its
sunrise.

The library's own ``drik.lunar_month`` guesses each new moon from the date's
SUNRISE and the instant's tithi, and interpolates within two days of the guess.
Away from the sunrise the new moon can lie outside those two days, and it then
extrapolates without saying so: up to 7 minutes wrong at 2.5 days and 8 hours at
3.0 for a new moon past them, and by any amount for one before them. A new moon
that close to a sankranti gets the wrong sign, so a regular month reads as Adhika
or an Adhika month as regular.

Expected months come from an oracle that shares no code with the engine: it
walks the raw elongation in steps of six hours until it wraps, and bisects.
"""
from datetime import date, datetime, timedelta

import pytest
import swisseph as swe
from jhora.panchanga import drik

from bphs_core import muhurat, utils
from bphs_core import vivaha as vv


def _longitude(jd: float, body: int) -> float:
    return swe.calc_ut(jd, body, utils.POSITION_FLAGS)[0][0]


def _elongation(jd: float) -> float:
    return (_longitude(jd, swe.MOON) - _longitude(jd, swe.SUN)) % 360.0


def _new_moon(jd: float, direction: int) -> float:
    """The new moon nearest to *jd* before it (-1) or after it (+1)."""
    here = jd
    while True:
        there = here + direction * 0.25
        lo, hi = min(here, there), max(here, there)
        if _elongation(lo) > _elongation(hi):
            break
        here = there
    while hi - lo > 1e-8:
        mid = (lo + hi) / 2.0
        lo, hi = (mid, hi) if _elongation(mid) > 180.0 else (lo, mid)
    return hi


def oracle(jd: float) -> tuple[int, bool]:
    """(1 Chaitra .. 12 Phalguna, Adhika) of the lunation that holds *jd*."""
    opening, closing = (int(_longitude(_new_moon(jd, s), swe.SUN) // 30) for s in (-1, 1))
    names = {11: 1}                                    # the Sun in Pisces: Chaitra
    names.update({sign: sign + 2 for sign in range(11)})
    return names[opening], opening == closing


def ut(year: int, month: int, day: int, hour: float = 0.0) -> float:
    return swe.julday(year, month, day, hour)


# Lunations whose new moon stands within a quarter of a degree of a sankranti, on
# either side of it: (a UT date inside the lunation, the month, Adhika).
NEAR_A_SANKRANTI = [
    (ut(1869, 4, 29), (2, True)),       # Sun at 0.17 of Aries, then 28.93
    (ut(2045, 6, 24), (3, False)),      # 29.95 of Taurus, then 27.91 of Gemini
    (ut(2199, 10, 30), (7, False)),     # 29.97 of Virgo, then 29.48 of Libra
    (ut(2205, 6, 29), (4, True)),       # 0.08 of Gemini, then 28.10
    (ut(2359, 11, 8), (7, False)),      # 29.99 of Virgo, then 29.57 of Libra
]


@pytest.mark.parametrize("jd, expected", NEAR_A_SANKRANTI)
def test_every_hour_of_a_lunation_gives_one_month(jd, expected):
    """The month belongs to the lunation: no hour of any of its days reads
    another one, however far that hour is from a sunrise."""
    opened, closes = _new_moon(jd, -1), _new_moon(jd, 1)
    minute = 1 / 1440
    instants = [opened + minute, closes - minute]
    step = 7 / 24                                      # every hour of the day in turn
    instants += [opened + minute + k * step
                 for k in range(1, int((closes - opened) / step))]
    assert {muhurat.lunar_month_at(t) for t in instants} == {expected}
    assert oracle(jd) == expected
    assert muhurat.lunar_month_at(opened - minute) == oracle(opened - minute) != expected
    assert muhurat.lunar_month_at(closes + minute) == oracle(closes + minute) != expected


def test_the_month_of_any_instant_matches_a_walk_to_its_new_moons():
    # 157.37 days: every phase of the Moon and every hour of the day, 1800 to 2399.
    first, last = ut(1800, 2, 1, 0.3), ut(2399, 12, 1)
    instants = [first + k * 157.37 for k in range(int((last - first) / 157.37))][::8]
    assert len(instants) > 150
    wrong = [t for t in instants if muhurat.lunar_month_at(t) != oracle(t)]
    assert wrong == []
    months = {muhurat.lunar_month_at(t)[0] for t in instants}
    assert months == set(range(1, 13))


def test_a_lunation_opens_at_its_new_moon():
    """The instant of the new moon belongs to the lunation it opens, as it does to
    the tithi it opens; the instant before it does not."""
    # 2026-05-16 20:01 UT: Vaishakha ends and Adhika Jyeshtha begins.
    opens = _new_moon(ut(2026, 5, 20), -1)
    second = 1 / 86400
    for k in (0, 1, 30):
        assert muhurat.lunar_month_at(opens + k * second) == (3, True), k
    for k in (1, 30):
        assert muhurat.lunar_month_at(opens - k * second) == (2, False), k
    # A lunation bracket is searched for on both sides of the instant.
    for t in (opens, opens + second, opens + 14.7, opens + 29.0):
        lo, hi = muhurat.lunation(t)
        assert lo <= t < hi and 29.2 < hi - lo < 29.9
        assert abs(lo - opens) < second


def test_the_regular_and_the_adhika_month_of_one_name_are_told_apart():
    assert muhurat.lunar_month_at(ut(2023, 8, 1)) == (5, True)       # Adhika Shravana
    assert muhurat.lunar_month_at(ut(2023, 9, 1)) == (5, False)      # Nija Shravana
    assert muhurat.lunar_month_at(ut(2027, 3, 15)) == (12, False)    # Phalguna
    assert muhurat.lunar_month_at(ut(2027, 4, 15)) == (1, False)     # Chaitra


# ---------------------------------------------------------------------------
# The day panel's flag, at local noon
# ---------------------------------------------------------------------------
# On a clock six hours from the Sun, noon is twelve hours after the sunrise.

@pytest.mark.parametrize("lat, lon, day, adhika", [
    (0.0, -92.0, date(1869, 4, 28), True),       # was False: the veto was missed
    (0.0, -92.0, date(1869, 5, 1), True),
    (45.0, -88.0, date(2199, 10, 30), False),    # was True: the month was barred
    (45.0, -88.0, date(2199, 11, 3), False),
    (23.81, -88.0, date(2359, 11, 8), False),
])
def test_the_day_flag_on_a_clock_far_from_the_sun(lat, lon, day, adhika):
    place = drik.Place("far clock", lat, lon, -12.0)
    noon = swe.julday(day.year, day.month, day.day, 12.0)
    assert oracle(noon + 0.5)[1] is adhika
    assert muhurat._is_adhik_maasa(noon, place, day) is adhika
    assert muhurat.compute_muhurat_for_day(place, day)["is_adhik_maasa"] is adhika


@pytest.mark.parametrize("offset, adhika", [(-10.0, True), (-4.0, False), (5.5, False)])
def test_the_day_flag_is_read_at_the_noon_of_the_place(offset, adhika):
    """Adhika Jyeshtha opens on 2026-05-16 at 20:01 UT: before that date's noon at
    ten hours behind UT, and after it everywhere further east."""
    noon = swe.julday(2026, 5, 16, 12.0)
    place = drik.Place("any", 20.0, offset * 15, offset)
    assert muhurat._is_adhik_maasa(noon, place, date(2026, 5, 16)) is adhika


@pytest.mark.parametrize("day", [date(2027, 1, 10), date(2027, 3, 21)])
def test_the_day_flag_needs_no_sunrise(day):
    """The month of a place in its polar night is the month everywhere else."""
    tromso = drik.Place("Tromso", 69.65, 18.96, 1.0)
    noon = swe.julday(day.year, day.month, day.day, 12.0)
    assert muhurat._is_adhik_maasa(noon, tromso, day) is False


# ---------------------------------------------------------------------------
# The wedding scan, at any minute
# ---------------------------------------------------------------------------

VANCOUVER = vv.Venue(49.28, -123.12, 0.0, "America/Vancouver")
DUNEDIN = vv.Venue(-45.87, 170.5, 0.0, "Pacific/Auckland")
DHAKA_ON_UTC = vv.Venue(23.81, 90.41, 0.0, "UTC")


def couple(bride: tuple[str, str], groom: tuple[str, str]) -> tuple[vv.Partner, vv.Partner]:
    return vv.Partner("bride", *bride), vv.Partner("groom", *groom)


KRITTIKA_TWICE = couple(("Krittika", "Taurus"), ("Krittika", "Taurus"))
ROHINI_ANURADHA = couple(("Rohini", "Taurus"), ("Anuradha", "Scorpio"))
ASHWINI_SHRAVANA = couple(("Ashwini", "Aries"), ("Shravana", "Capricorn"))


def month_vetoes(venue, partners, day, hhmm, **opts):
    v = vv.evaluate_instant(venue, partners, day, hhmm, vv.VivahaOptions(**opts))
    return v["limbs"]["lunar_month"], [
        x["detail"] for x in v["vetoes"] if x["rule"] in ("adhika_masa", "chaturmas")]


def spans(venue, partners, day, **opts):
    out = vv.scan_vivaha(venue, partners, day, day, vv.VivahaOptions(**opts))
    return [(w["start"], w["end"]) for w in out["windows"]]


def test_no_window_is_served_inside_an_adhika_month():
    """Vancouver 2205-06-28: the Sun is in Gemini at both new moons (18 June and
    17 July), so the whole lunation is Adhika Ashadha. 23:04 to 23:23 was served."""
    for hhmm in ("00:30", "12:00", "17:00", "21:00", "22:00", "23:10", "23:59"):
        assert month_vetoes(VANCOUVER, KRITTIKA_TWICE, "2205-06-28", hhmm) == (
            "Ashadha", ["Adhika (intercalary) Ashadha"]), hhmm
    assert spans(VANCOUVER, KRITTIKA_TWICE, "2205-06-28", allowed_hours=(17 * 60, 1440)) == []


@pytest.mark.parametrize("hhmm", ["00:30", "12:00", "19:00", "22:00", "23:00", "23:59"])
def test_an_evening_reads_the_month_of_its_noon(hhmm):
    """Vancouver 2045-06-23 is in a regular Jyeshtha all day. At 23:00 it was Adhika
    Ashadha, and inside Chaturmas."""
    assert month_vetoes(VANCOUVER, ROHINI_ANURADHA, "2045-06-23", hhmm,
                        profile="north") == ("Jyeshtha", [])


def test_a_month_that_can_be_computed_is_not_refused():
    """Both ran the library's extrapolation away from the data, and the whole
    request was a 422 for the limb ``lunar_month``."""
    # Inside Chaturmas (Ashadha Shukla Ekadashi began on 7 July): an answer, and
    # no window.
    assert spans(DUNEDIN, ROHINI_ANURADHA, "2033-07-10", profile="north") == []
    assert month_vetoes(DUNEDIN, ROHINI_ANURADHA, "2033-07-10", "12:00", profile="north") == (
        "Ashadha", ["Chaturmas: Ashadha Shukla Trayodashi"])
    assert spans(DHAKA_ON_UTC, ASHWINI_SHRAVANA, "2026-05-09", profile="north",
                 moderate_nakshatras="allow", day_windows="veto",
                 guard_minutes=10) == [("00:00", "00:51")]


# ---------------------------------------------------------------------------
# It fails closed
# ---------------------------------------------------------------------------

def _no_new_moon(*_args):
    raise RuntimeError("no new moon found")


@pytest.mark.parametrize("profile", ["north", "tamil", "sinhala"])
def test_a_wedding_scan_without_its_lunar_month_is_refused(monkeypatch, profile):
    day = date(2027, 8, 20)
    ctx = vv._Context(vv.Venue(6.9271, 79.8612, 5.5, "Asia/Colombo"), ROHINI_ANURADHA,
                      vv.VivahaOptions(profile=profile), day, day, exhaustive=True)
    vv.evaluate(ctx, day, 9 * 60)                 # its days are computed, flags and all
    ctx._masa.clear()
    monkeypatch.setattr(muhurat, "lunation", _no_new_moon)
    with pytest.raises(muhurat.MuhurtaLimbError, match="'lunar_month'") as exc:
        vv.evaluate(ctx, day, 9 * 60)
    assert exc.value.target_date == day
    assert isinstance(exc.value.__cause__, RuntimeError)


def test_a_day_without_its_adhika_flag_is_refused(monkeypatch):
    monkeypatch.setattr(muhurat, "lunation", _no_new_moon)
    with pytest.raises(muhurat.MuhurtaLimbError) as exc:
        muhurat.compute_muhurat_for_day(drik.Place("sample", 7.0, 80.0, 5.5), date(2026, 5, 26))
    assert exc.value.limb == "adhik_maasa"


def test_a_new_moon_outside_its_search_is_refused(monkeypatch):
    """A guess that misses the new moon is an error, never an extrapolation."""
    monkeypatch.setattr(muhurat, "_NEW_MOON_SEARCH_DAYS", 0.001)
    jd = ut(2026, 6, 1)
    with pytest.raises(ValueError, match="no crossing"):
        muhurat.lunation(jd)


def test_the_search_holds_every_new_moon_with_room_to_spare():
    """The guess is the mean motion's. Its worst error, over the whole range of the
    shipped data, has to stay well inside the search."""
    worst = 0.0
    t = ut(1800, 2, 1)
    moons = []
    while t < ut(2399, 12, 1):
        moons.append(muhurat.lunation(t)[1])
        t = moons[-1] + 25 * 29.530588 - 10.0
    assert len(moons) > 290
    for new_moon in moons:
        for days in range(1, 30, 2):
            opened, closes = muhurat._new_moon_guesses(new_moon + days)
            worst = max(worst, abs(opened - new_moon))
            opened, closes = muhurat._new_moon_guesses(new_moon - days)
            worst = max(worst, abs(closes - new_moon))
    assert 0.5 < worst < muhurat._NEW_MOON_SEARCH_DAYS - 0.4, worst


def test_the_scan_asks_at_civil_minutes_not_at_sunrise():
    """Guards the fixtures above: the instants they use are hours from a sunrise."""
    view = muhurat.compute_muhurat_for_day(
        drik.Place("Vancouver", 49.28, -123.12, -7.0), date(2045, 6, 23))
    sunrise = datetime.strptime(view["sunrise"], "%H:%M")
    assert datetime.strptime("23:00", "%H:%M") - sunrise > timedelta(hours=17)
