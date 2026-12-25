"""Venus's and Jupiter's own setting and rising (Asta), against published dates.

The north profile bars a wedding while either star is lost in the Sun's glare, as
the days between its last and first appearance at the venue. The dates and clock
times below are Drik Panchang's, read from its public pages for each city:

* https://www.drikpanchang.com/planet/asta/shukra-asta-date-time.html
* https://www.drikpanchang.com/planet/asta/guru-asta-date-time.html

All twenty-nine events found on those pages are here, and one set of thresholds
(``vivaha._VISIBLE_DEPRESSION``) gives the published day of each. The flat curves of
the high latitudes make it a sharp test: at Berlin in April 2027 the Sun's depression
changes by 0.06 degrees a day.
"""
from datetime import date, timedelta

import pytest
import swisseph as swe

from bphs_core import muhurat, utils
from bphs_core import vivaha as vv

DELHI = (28.6139, 77.2090, 5.5)
BERLIN = (52.52, 13.405, 2.0)
LONDON = (51.5074, -0.1278, 1.0)
SYDNEY = (-33.8688, 151.2093, 10.0)
TEHRAN = (35.69, 51.39, 3.5)
DUBAI = (25.20, 55.27, 4.0)
JEDDAH = (21.49, 39.19, 3.0)

# (star, place, day of the event, rising?): the last set or rise before the star is
# lost ("begins"), or the first after ("ends").
EVENTS = [
    ("Venus", DELHI, "2025-03-19", False, "begins"),
    ("Venus", DELHI, "2025-03-23", True, "ends"),
    ("Venus", DELHI, "2025-12-11", True, "begins"),
    ("Venus", DELHI, "2026-02-01", False, "ends"),
    ("Venus", DELHI, "2026-10-12", False, "begins"),
    ("Venus", DUBAI, "2026-10-28", True, "ends"),
    ("Venus", JEDDAH, "2026-10-28", True, "ends"),
    ("Venus", DELHI, "2027-07-21", True, "begins"),
    ("Venus", DELHI, "2027-09-09", False, "ends"),
    ("Venus", LONDON, "2025-12-05", True, "begins"),
    ("Venus", LONDON, "2026-02-08", False, "ends"),
    ("Venus", LONDON, "2026-09-16", False, "begins"),
    ("Venus", LONDON, "2026-10-31", True, "ends"),
    ("Venus", BERLIN, "2025-12-04", True, "begins"),
    ("Venus", BERLIN, "2026-02-09", False, "ends"),
    ("Venus", BERLIN, "2026-09-13", False, "begins"),
    ("Venus", BERLIN, "2026-10-31", True, "ends"),
    ("Venus", BERLIN, "2027-04-17", True, "begins"),
    ("Venus", BERLIN, "2027-10-22", False, "ends"),
    ("Jupiter", DELHI, "2025-06-12", False, "begins"),
    ("Jupiter", DELHI, "2025-07-09", True, "ends"),
    ("Jupiter", BERLIN, "2026-06-30", False, "begins"),
    ("Jupiter", BERLIN, "2026-08-15", True, "ends"),
    ("Jupiter", LONDON, "2026-07-01", False, "begins"),
    ("Jupiter", LONDON, "2026-08-14", True, "ends"),
    ("Jupiter", SYDNEY, "2026-07-18", False, "begins"),
    ("Jupiter", SYDNEY, "2026-08-20", True, "ends"),
    ("Jupiter", TEHRAN, "2026-07-13", False, "begins"),
    ("Jupiter", TEHRAN, "2026-08-12", True, "ends"),
]
COUPLE = (vv.Partner("bride", "Rohini", "Taurus"), vv.Partner("groom", "Anuradha", "Scorpio"))


def context(place, day, **opts):
    lat, lon, offset = place
    d = date.fromisoformat(day)
    return vv._Context(vv.Venue(lat, lon, offset), COUPLE,
                       vv.VivahaOptions(profile="north", **opts), d, d)


def noon_of(place, day):
    """The number of the local mean noon of a civil date (``_star_seen``)."""
    d = date.fromisoformat(day)
    return round(swe.julday(d.year, d.month, d.day, 12.0))


@pytest.mark.parametrize("star, place, day, rising, edge", EVENTS)
def test_the_star_is_last_and_first_seen_on_the_published_day(star, place, day, rising, edge):
    ctx, n = context(place, day), noon_of(place, day)
    beyond = 1 if edge == "begins" else -1
    assert ctx._star_seen(star, n, rising)
    assert not ctx._star_seen(star, n + beyond, rising)


def test_the_depression_is_taken_at_the_published_minute():
    """Venus rose at Delhi at 06:35 on 11 December 2025, by the publisher, and the Sun
    was then 6.55 degrees below the horizon."""
    jd = swe.julday(2025, 12, 10, 18.5)                         # 00:00 at Delhi
    assert utils.sun_depression_at_horizon(jd, "Venus", DELHI[0], DELHI[1], True) == (
        pytest.approx(6.55, abs=0.02))


def asta_days(star, place, first, last, buffer=0):
    out = []
    d, end = date.fromisoformat(first), date.fromisoformat(last)
    ctx = context(place, first, combustion_buffer_days=buffer)
    while d <= end:
        sunrise = swe.julday(d.year, d.month, d.day, 7.0 - place[2])       # 07:00, near enough
        if ctx.days_from_asta(star, d, sunrise) is not None:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def test_the_closed_days_of_venus_at_delhi():
    """The winter of 2025-26: the star is lost from the daylight of 11 December to that
    of 1 February, and the published list closes 2 to 4 February too and opens on the
    5th (https://www.drikpanchang.com/shubh-dates/shubh-marriage-dates-with-muhurat.html?year=2026)."""
    around = ("2025-12-01", "2026-02-10")
    bare = asta_days("Venus", DELHI, *around)
    assert (bare[0], bare[-1], len(bare)) == ("2025-12-11", "2026-02-01", 53)
    listed = asta_days("Venus", DELHI, *around, buffer=3)
    assert (listed[0], listed[-1], len(listed)) == ("2025-12-08", "2026-02-04", 59)


def test_the_retrograde_setting_of_venus_lasts_days_not_weeks():
    """The publisher's list marks 9 to 11 October 2026 as the star's old age and the
    12th as its first day of Asta, at Delhi."""
    assert asta_days("Venus", DELHI, "2025-03-10", "2025-03-31") == [
        "2025-03-19", "2025-03-20", "2025-03-21", "2025-03-22"]
    assert asta_days("Venus", DELHI, "2026-10-01", "2026-10-20")[0] == "2026-10-12"
    assert asta_days("Venus", DELHI, "2026-10-01", "2026-10-20", buffer=3)[0] == "2026-10-09"


def test_far_from_the_equator_the_star_is_lost_for_months():
    """The publisher has Venus set at Berlin for 189 days of 2027, from 17 April to 22
    October, and at Delhi for 51 days, from 21 July to 9 September."""
    berlin = asta_days("Venus", BERLIN, "2027-04-10", "2027-10-31")
    assert (berlin[0], berlin[-1], len(berlin)) == ("2027-04-17", "2027-10-22", 189)
    delhi = asta_days("Venus", DELHI, "2027-07-01", "2027-09-30")
    assert (delhi[0], delhi[-1], len(delhi)) == ("2027-07-21", "2027-09-09", 51)


def test_the_north_profile_bars_the_days_of_asta_and_names_the_buffer():
    venue = vv.Venue(DELHI[0], DELHI[1], 5.5, "Asia/Kolkata")

    def combust(day, **opts):
        v = vv.evaluate_instant(venue, COUPLE, day, "12:00",
                                vv.VivahaOptions(profile="north", **opts))
        return [(x["rule"], x["disagreement"]) for x in v["vetoes"]
                if x["rule"].startswith("combust")]

    assert combust("2025-12-07") == []
    assert combust("2025-12-08") == [("combust_buffer", "D8")]
    assert combust("2025-12-08", combustion_buffer_days=0) == []
    assert combust("2025-12-11") == [("combust", "D24")]
    assert combust("2026-02-01") == [("combust", "D24")]
    assert combust("2026-02-04") == [("combust_buffer", "D8")]
    assert combust("2026-02-05") == []
    # A fixed distance: 6.4 degrees on 11 December, 6.6 on the 10th.
    assert combust("2025-12-11", combustion="narrow_orb") == [("combust", "D24")]
    assert combust("2025-12-10", combustion="narrow_orb",
                   combustion_buffer_days=0) == []
    # The orb of the other profiles still closes the 5th: Venus is 7.2 degrees away.
    assert combust("2026-02-05", combustion="orb") == [("combust", "D24")]
    assert combust("2026-02-05", combustion="penalty") == []


def test_a_star_far_from_the_sun_is_always_seen():
    assert asta_days("Jupiter", LONDON, "2026-01-01", "2026-01-31", buffer=3) == []


def test_a_star_that_never_rises_or_sets_is_not_seen(monkeypatch):
    """It stays below the horizon, so the day is one of its Asta, not an error."""
    monkeypatch.setattr(utils, "sun_depression_at_horizon", lambda *a: None)
    monkeypatch.setattr(utils, "altitude", lambda *a: -1.0)
    ctx, sunrise = context(DELHI, "2026-01-05"), swe.julday(2026, 1, 5, 1.5)
    assert ctx.days_from_asta("Venus", date(2026, 1, 5), sunrise) == 0
    assert not ctx.stays_up("Venus", sunrise)
    assert not ctx._star_seen("Venus", noon_of(DELHI, "2026-01-05"), True)


@pytest.mark.parametrize("sun, seen", [(-5.4, False), (-6.4, True)])
def test_a_star_that_never_sets_is_seen_when_the_night_is_dark_enough(monkeypatch, sun, seen):
    monkeypatch.setattr(utils, "sun_depression_at_horizon", lambda *a: None)
    monkeypatch.setattr(utils, "altitude",
                        lambda jd, graha, lat, lon: sun if graha == "Sun" else 2.0)
    ctx, n = context(DELHI, "2026-01-05"), noon_of(DELHI, "2026-01-05")
    assert (ctx._star_seen("Venus", n, True), ctx._star_seen("Venus", n, False)) == (seen, seen)


def test_a_star_that_stays_up_closes_its_own_day_alone(monkeypatch):
    """It is in sight, so the days beside it are not days of an Asta or its buffer."""
    real, day = utils.sun_depression_at_horizon, noon_of(DELHI, "2026-03-20")
    noon = day - DELHI[1] / 360.0
    monkeypatch.setattr(utils, "sun_depression_at_horizon", lambda jd, *a: (
        None if a[0] == "Jupiter" and abs(jd - noon) < 0.1 else real(jd, *a)))
    monkeypatch.setattr(utils, "altitude", lambda jd, graha, *a: -30.0 if graha == "Sun" else 5.0)
    monkeypatch.setattr(vv, "combustion", lambda *a: (False, 60.0))
    ctx = context(DELHI, "2026-03-20", combustion_buffer_days=3)
    away = {d: ctx.days_from_asta("Jupiter", date(2026, 3, d), swe.julday(2026, 3, d, 1.0))
            for d in range(17, 24)}
    # The search from the noon of the 20th is the evening of the 20th and the dawn of the 21st.
    assert away == {17: None, 18: None, 19: None, 20: 0, 21: 0, 22: None, 23: None}


def test_a_rising_that_cannot_be_computed_still_fails_closed(monkeypatch):
    def broken(*a):
        raise swe.Error("no data")
    monkeypatch.setattr(utils, "sun_depression_at_horizon", broken)
    ctx = context(DELHI, "2026-01-05")
    with pytest.raises(muhurat.MuhurtaLimbError) as e:
        ctx.days_from_asta("Venus", date(2026, 1, 5), swe.julday(2026, 1, 5, 1.5))
    assert e.value.limb == "combustion"


REYKJAVIK = vv.Venue(64.15, -21.94, 0.0, "Atlantic/Reykjavik")


def test_a_day_on_which_venus_never_rises_closes_that_day_and_not_the_search():
    """Reykjavik, 14 April 2028: Venus does not rise, because it does not set. A search over
    that day used to be refused whole."""
    jd = swe.julday(2028, 4, 13, 13.5)
    assert utils.sun_depression_at_horizon(jd, "Venus", 64.15, -21.94, True) is None
    v = vv.evaluate_instant(REYKJAVIK, COUPLE, "2028-04-14", "12:00",
                            vv.VivahaOptions(profile="north"))
    assert [(x["detail"][:29], x["disagreement"]) for x in v["vetoes"]
            if x["rule"] == "combust"] == [("Venus stays above the horizon", "D24")]
    out = vv.scan_vivaha(REYKJAVIK, COUPLE, "2028-04-10", "2028-04-20",
                         vv.VivahaOptions(profile="north"), 1800)
    assert out["windows"] == [] and out["profile"] == "north"


def test_a_search_offers_its_open_dates_beside_a_day_without_a_rising():
    """The same day in a search that also has dates the star does not close."""
    real = utils.sun_depression_at_horizon
    lost = swe.julday(2027, 3, 4, 0.0)

    def one_day_lost(jd, graha, lat, lon, rising):
        if graha == "Venus" and lost <= jd < lost + 1.0:
            return None
        return real(jd, graha, lat, lon, rising)

    delhi = vv.Venue(DELHI[0], DELHI[1], 5.5, "Asia/Kolkata")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(utils, "sun_depression_at_horizon", one_day_lost)
        patch.setattr(utils, "altitude", lambda *a: -1.0)
        out = vv.scan_vivaha(delhi, COUPLE, "2027-02-27", "2027-03-09",
                             vv.VivahaOptions(profile="north"), 1800)
    assert out["windows"]


def test_a_body_that_never_crosses_the_horizon_is_none():
    jd = swe.julday(2026, 6, 21, 12.0)
    assert utils.sun_depression_at_horizon(jd, "Sun", 80.0, 20.0, True) is None


def test_a_search_that_fails_is_not_read_as_never_rising(monkeypatch):
    monkeypatch.setattr(swe, "rise_trans", lambda *a: (-1, (0.0,) * 10))
    with pytest.raises(swe.Error):
        utils.sun_depression_at_horizon(swe.julday(2026, 6, 21, 12.0), "Venus", 28.6, 77.2, True)


def test_the_sun_stands_on_its_own_horizon():
    jd = swe.julday(2026, 3, 21, 0.0)
    at_rise = utils.sun_depression_at_horizon(jd, "Sun", 6.9271, 79.8612, True)
    assert at_rise == pytest.approx(0.55, abs=0.03)      # refraction lifts it into view


def test_one_minute_scan_does_not_poison_asta_cache_on_falsely_good_day():
    """Delhi 2026-07-12 is inside Jupiter's Asta buffer. A 1-minute scan visits
    the sunrise minute before exact sunrise and must still veto the day, matching
    evaluate_instant and a 60-minute scan."""
    venue = vv.Venue(28.6139, 77.2090, 0.0, "Asia/Kolkata")
    couple = (vv.Partner("bride", "Krittika", "Aries"),
              vv.Partner("groom", "Ashwini", "Aries"))
    opts = vv.VivahaOptions(profile="north")
    instant = vv.evaluate_instant(venue, couple, "2026-07-12", "05:59", opts)
    assert any(v["rule"] == "combust_buffer" for v in instant["vetoes"])
    coarse = vv.scan_vivaha(venue, couple, "2026-07-12", "2026-07-12", opts,
                            step_seconds=3600)
    fine = vv.scan_vivaha(venue, couple, "2026-07-12", "2026-07-12", opts,
                          step_seconds=60)
    assert coarse["windows"] == []
    assert fine["windows"] == []


def test_one_minute_scan_does_not_poison_asta_cache_on_falsely_empty_day():
    """Jaipur 2026-02-05 is clear after Venus's Asta buffer ends. A 1-minute
    scan must find the same clean windows as a 60-minute scan."""
    venue = vv.Venue(26.9124, 75.7873, 0.0, "Asia/Kolkata")
    couple = (vv.Partner("bride", "Rohini", "Taurus"),
              vv.Partner("groom", "Hasta", "Virgo"))
    opts = vv.VivahaOptions(profile="north")
    instant = vv.evaluate_instant(venue, couple, "2026-02-05", "12:30", opts)
    assert not instant["vetoed"]
    coarse = vv.scan_vivaha(venue, couple, "2026-02-05", "2026-02-05", opts,
                            step_seconds=3600)
    fine = vv.scan_vivaha(venue, couple, "2026-02-05", "2026-02-05", opts,
                          step_seconds=60)
    assert coarse["windows"]
    assert fine["windows"] == coarse["windows"]


@pytest.mark.parametrize("place, star, day, expected_today", [
    (DELHI, "Venus", "2027-07-18", 3),
    (DELHI, "Venus", "2027-09-13", None),
    (LONDON, "Venus", "2027-04-22", 3),
    (LONDON, "Venus", "2027-10-22", None),
])
def test_asta_cache_keys_by_sunrise_noon_not_vedic_day(place, star, day, expected_today):
    """Reading yesterday's sunrise under today's vedic_day must not cache
    yesterday's Asta distance for today's sunrise."""
    d = date.fromisoformat(day)
    ctx = context(place, day, combustion_buffer_days=3)
    yesterday_rise = swe.julday(d.year, d.month, d.day, 7.0 - place[2]) - 1.0
    today_rise = swe.julday(d.year, d.month, d.day, 7.0 - place[2])
    prev_val = ctx.days_from_asta(star, d, yesterday_rise)
    today_val = ctx.days_from_asta(star, d, today_rise)
    assert today_val == expected_today
    assert prev_val != today_val

