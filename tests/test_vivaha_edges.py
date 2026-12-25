"""Wedding (vivaha) muhurta: the edges of the vetoes, in real time.

Every case here is one where a rule and the clock disagree about where something
begins or ends: an eclipse that crosses civil midnight, a lunar month that turns
after noon, a clock change inside the guard band, a veto that opens or closes
between two whole minutes, a window that reaches the end of the date, a window
that would run through a low-scoring stretch, the two edges of Chaturmas, a
sunset after midnight, a sunrise within minutes of midnight, the twelve hours
round a sankranti, the ghati round a tithi's end, Saturday's Durmuhurtam, and the
two ends of the allowed hours.

Pins hold under both ephemeris runtimes: an instant that must sit on a limb
boundary is solved from the engine inside the test, never written down.
Synthetic couples, no personal data.
"""
import math
from datetime import date, datetime, timedelta

import pytest
import swisseph as swe
from jhora.panchanga import drik

from bphs_core import eclipses, event_clock, muhurat, utils
from bphs_core import lagna_shuddhi as ls
from bphs_core import vivaha as vv

COLOMBO = vv.Venue(6.9271, 79.8612, 5.5, "Asia/Colombo")
CHENNAI = vv.Venue(13.0827, 80.2707, 5.5, "Asia/Kolkata")
SYDNEY = vv.Venue(-33.87, 151.21, 0.0, "Australia/Sydney")
NEW_YORK = vv.Venue(40.7128, -74.006, 0.0, "America/New_York")
HAVANA = vv.Venue(23.1, -82.4, 0.0, "America/Havana")
LONDON = vv.Venue(51.5074, -0.1278, 0.0, "Europe/London")
FAIRBANKS = vv.Venue(64.8378, -147.7164, 0.0, "America/Anchorage")

ROHINI_ANURADHA = (vv.Partner("bride", "Rohini", "Taurus"),
                   vv.Partner("groom", "Anuradha", "Scorpio"))
ASHWINI_MAGHA = (vv.Partner("bride", "Ashwini", "Aries"),
                 vv.Partner("groom", "Magha", "Leo"))
PUSHYA_REVATI = (vv.Partner("bride", "Pushya", "Cancer"),
                 vv.Partner("groom", "Revati", "Pisces"))
ALL_DAY = (0, 1440)
# The strictest reading of every rule the north profile only scores: a test of where a
# veto begins and ends asks for the vetoes it reads.
ALL_VETOES = dict(
    rikta="veto", tuesday="veto", weekday_tithi="veto", day_windows="veto",
    combustion="orb", combustion_buffer_days=0, partner_bala="both",
    panchaka="veto_mrityu_roga", house_rule="relaxed", malefics_in_8="all",
    kartari="any", lagna_faults="standard", fault_exceptions="off", lagna_sign="veto")


def at(date_str, hhmm, venue=COLOMBO, partners=ROHINI_ANURADHA, **opts):
    return vv.evaluate_instant(venue, partners, date_str, hhmm, vv.VivahaOptions(**opts))


def rules(v):
    return {x["rule"] for x in v["vetoes"]}


def adjusted(v, rule):
    return [x["delta"] for x in v["adjustments"] if x["rule"] == rule]


def hhmm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def scan(venue, partners, first, last, **opts):
    return vv.scan_vivaha(venue, partners, first, last, vv.VivahaOptions(**opts))["windows"]


def spans(windows):
    return [(w["date"], w["start"], w["end"]) for w in windows]


def solve(holds, lo, hi):
    """The first instant in (lo, hi] at which *holds* is True, to a millisecond."""
    assert not holds(lo) and holds(hi)
    while hi - lo > 1e-8:
        mid = (lo + hi) / 2.0
        lo, hi = (lo, mid) if holds(mid) else (mid, hi)
    return hi


def local_seconds(jd, offset_hours):
    """Seconds after local midnight of a UT instant, on a fixed offset."""
    return ((jd + 0.5 + offset_hours / 24.0) % 1.0) * 86400.0


# ---------------------------------------------------------------------------
# An eclipse vetoes every date its visible phase touches
# ---------------------------------------------------------------------------
# Sydney, 2032-04-25/26: a total lunar eclipse from 22:22 to 04:05 local, its
# maximum at 01:13 on the 26th. Read by the date of the maximum, the evening of
# the 25th was not an eclipse day, and the scan's best window was 23:30-23:58 --
# wholly inside the umbral phase.

@pytest.mark.parametrize("vedha", ["penalty", "off"])
@pytest.mark.parametrize("profile", [
    {"profile": "tamil"}, {"profile": "north", "solar_months": "tamil"}])
def test_no_window_is_served_inside_an_eclipse_that_crosses_midnight(profile, vedha):
    out = scan(SYDNEY, ASHWINI_MAGHA, "2032-04-25", "2032-04-26",
               allowed_hours=ALL_DAY, eclipse_vedha=vedha, **profile)
    assert out == []


@pytest.mark.parametrize("date_str, time", [
    ("2032-04-25", "08:00"), ("2032-04-25", "23:30"), ("2032-04-25", "23:57"),
    ("2032-04-26", "00:30"), ("2032-04-26", "04:00"), ("2032-04-26", "20:00")])
def test_both_dates_of_an_eclipse_across_midnight_are_vetoed(date_str, time):
    v = at(date_str, time, SYDNEY, ASHWINI_MAGHA, profile="tamil", eclipse_vedha="off")
    [eclipse] = [x["detail"] for x in v["vetoes"] if x["rule"] == "eclipse"]
    assert eclipse.startswith("lunar eclipse visible 2032-04-25 22:2")


@pytest.mark.parametrize("time", ["00:30", "01:00"])
def test_the_date_after_the_maximum_is_vetoed_too(time):
    # Chennai: the eclipse of 2025-09-07 (maximum 23:42) runs until 02:25 on the 8th.
    assert "eclipse" in rules(at("2025-09-08", time, CHENNAI, profile="tamil"))


def test_only_the_visible_phase_counts():
    # The penumbral eclipse of 2027-02-20/21 begins at 02:42 on the 21st at
    # Colombo: the 20th is not an eclipse date there, and it is in New York.
    colombo = vv.eclipse_dates(COLOMBO, event_clock.make_clock(5.5, "Asia/Colombo"),
                               date(2027, 2, 15), date(2027, 2, 28))
    new_york = vv.eclipse_dates(NEW_YORK, event_clock.make_clock(0, "America/New_York"),
                                date(2027, 2, 15), date(2027, 2, 28))
    assert list(colombo) == [date(2027, 2, 21)]
    assert list(new_york) == [date(2027, 2, 20)]


def test_an_eclipse_is_clipped_to_the_dates_asked_for():
    clock = event_clock.make_clock(0, "Australia/Sydney")
    for d in (date(2032, 4, 25), date(2032, 4, 26)):
        assert list(vv.eclipse_dates(SYDNEY, clock, d, d)) == [d]


def test_the_vedha_covers_three_dates_either_side_of_every_eclipse_date():
    # One eclipse date (21 February): 18-20 and 22-24 carry the vedha.
    for day in range(16, 27):
        v = at(f"2027-02-{day}", "08:14")
        near = day != 21 and abs(day - 21) <= 3
        assert adjusted(v, "eclipse_vedha") == ([-10] if near else []), day
        assert ("eclipse" in rules(v)) is (day == 21), day
        veto = at(f"2027-02-{day}", "08:14", eclipse_vedha="veto")
        assert ("eclipse_vedha" in rules(veto)) is near, day


def test_the_guard_reads_the_vedha_of_the_date_beyond_the_run():
    # The vedha as a veto begins at 00:00 on the 18th and ends with the 24th; the
    # last minutes of the 17th and the first of the 25th are within its guard.
    for date_str, time, source in (("2027-02-17", "23:58", "D11"), ("2027-02-17", "23:59", "D9"),
                                   ("2027-02-25", "00:00", "D11"), ("2027-02-25", "00:01", "D11")):
        v = at(date_str, time, eclipse_vedha="veto")
        assert [x["disagreement"] for x in v["vetoes"] if x["rule"] == "eclipse_vedha"] == [
            source], (date_str, time)
    assert "eclipse_vedha" not in rules(at("2027-02-17", "23:50", eclipse_vedha="veto"))


def test_the_vedha_of_a_two_date_eclipse_counts_from_both():
    for day, near in ((21, False), (22, True), (24, True), (27, True), (29, True), (30, False)):
        v = at(f"2032-04-{day}", "12:00", SYDNEY, ASHWINI_MAGHA, profile="tamil")
        assert adjusted(v, "eclipse_vedha") == ([-10] if near else []), day


def test_an_eclipse_that_cannot_be_looked_for_fails_closed(monkeypatch):
    def broken(kind, jd, place):
        raise RuntimeError("no eclipse table")

    monkeypatch.setattr(eclipses, "next_visible", broken)
    ctx = vv._Context(COLOMBO, ROHINI_ANURADHA, vv.VivahaOptions(),
                      date(2027, 2, 11), date(2027, 2, 11))
    with pytest.raises(muhurat.MuhurtaLimbError, match="eclipse"):
        _ = ctx.eclipse_dates


# ---------------------------------------------------------------------------
# Adhika masa is read at the instant, in every profile
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("profile", ["sinhala", "tamil", "north"])
def test_an_adhika_month_that_begins_after_noon_vetoes_from_its_new_moon(profile):
    # New York, 2026-05-16: the new moon that opens Adhika Jyeshtha is at 16:01.
    before = at("2026-05-16", "15:00", NEW_YORK, profile=profile)
    assert "adhika_masa" not in rules(before) and before["limbs"]["tithi_index"] == 30
    for time in ("17:00", "21:00", "23:30"):
        v = at("2026-05-16", time, NEW_YORK, profile=profile)
        assert [x["detail"] for x in v["vetoes"] if x["rule"] == "adhika_masa"] == [
            "Adhika (intercalary) Jyeshtha"], time


def test_an_adhika_month_that_ends_in_the_morning_vetoes_until_its_new_moon():
    # Colombo, 2026-06-15: the new moon that closes it is at 08:24, before the
    # noon the day frame reads.
    assert "adhika_masa" in rules(at("2026-06-15", "07:00"))
    after = at("2026-06-15", "09:00")
    assert "adhika_masa" not in rules(after)
    assert after["limbs"]["lunar_month"] == "Jyeshtha"


# ---------------------------------------------------------------------------
# The guard band is real time, across a clock change
# ---------------------------------------------------------------------------

def test_a_window_after_a_clock_change_keeps_its_guard():
    # Havana, 2032-11-07: 00:00-00:59 happens twice, so no scan offers it, but it
    # is real. A lagna veto lasts until 00:59 on the second pass; the first
    # offered minute, 01:00, is one minute from it, not clear of it.
    out = scan(HAVANA, ASHWINI_MAGHA, "2032-11-07", "2032-11-07",
               profile="tamil", allowed_hours=ALL_DAY)
    assert out[0]["start"] == "01:02"
    for time in ("01:00", "01:01"):
        v = at("2032-11-07", time, HAVANA, ASHWINI_MAGHA, profile="tamil")
        assert [(x["rule"], x["disagreement"]) for x in v["vetoes"]] == [
            ("lagna_class", "D11"), ("lagna_gandanta", "D11")], time


@pytest.mark.parametrize("vetoed_utc, changed, untouched", [
    # Spring forward, 2027-03-14 (02:00 -> 03:00). 00:00 EST is 05:00 UT.
    (datetime(2027, 3, 14, 5, 0),
     [("2027-03-13", 23 * 60 + 57), ("2027-03-13", 23 * 60 + 59)],
     [("2027-03-13", 23 * 60 + 56), ("2027-03-14", 3 * 60)]),
    # 01:59 EST is 06:59 UT, one minute before the first minute offered, 03:00.
    (datetime(2027, 3, 14, 6, 59),
     [("2027-03-14", 3 * 60), ("2027-03-14", 3 * 60 + 1)],
     [("2027-03-14", 3 * 60 + 2), ("2027-03-13", 23 * 60 + 59)]),
    # Fall back, 2027-11-07 (02:00 -> 01:00). 00:01 EDT is 04:01 UT.
    (datetime(2027, 11, 7, 4, 1),
     [("2027-11-06", 23 * 60 + 58), ("2027-11-06", 23 * 60 + 59)],
     [("2027-11-06", 23 * 60 + 57), ("2027-11-07", 2 * 60)]),
    # 01:59 EST, the second pass, is 06:59 UT; the first offered is 02:00.
    (datetime(2027, 11, 7, 6, 59),
     [("2027-11-07", 2 * 60), ("2027-11-07", 2 * 60 + 1)],
     [("2027-11-07", 2 * 60 + 2), ("2027-11-06", 23 * 60 + 59)]),
])
def test_the_guard_reads_the_real_instants_of_a_clock_change(
        monkeypatch, vetoed_utc, changed, untouched):
    """One real instant is vetoed; exactly the minutes within two real minutes of
    it are, whether or not its own wall time can be offered."""
    target = swe.julday(vetoed_utc.year, vetoed_utc.month, vetoed_utc.day,
                        vetoed_utc.hour + vetoed_utc.minute / 60.0)

    def one_instant(ctx, civil, minute, *, exhaustive=True):
        v = vv.Verdict("x")
        if abs(ctx.jd(civil, minute) - target) < 1e-5:
            v.veto("the_instant", "")
        return v

    monkeypatch.setattr(vv, "evaluate", one_instant)
    for (d, m), hit in [(x, True) for x in changed] + [(x, False) for x in untouched]:
        v = vv.evaluate_instant(NEW_YORK, ROHINI_ANURADHA, d, hhmm(m))
        assert ("the_instant" in rules(v)) is hit, (d, hhmm(m))


def test_after_counts_real_minutes_across_a_clock_change():
    ctx = vv._Context(NEW_YORK, ROHINI_ANURADHA, vv.VivahaOptions(),
                      date(2027, 3, 13), date(2027, 3, 14))
    # 23:59 EST + 1 min is 00:00 EST, which the 14th's own (noon) offset calls 01:00.
    assert ctx.after(date(2027, 3, 13), 1439, 1) == (date(2027, 3, 14), 60)
    assert ctx.wall(date(2027, 3, 14), 60) == "2027-03-14 00:00"
    assert ctx.after(date(2027, 3, 14), 180, -1) == (date(2027, 3, 14), 179)
    assert ctx.wall(date(2027, 3, 14), 179) == "2027-03-14 01:59"
    # An ordinary midnight.
    assert ctx.after(date(2027, 3, 12), 1439, 2) == (date(2027, 3, 13), 1)
    assert ctx.after(date(2027, 3, 13), 0, -1) == (date(2027, 3, 12), 1439)


def test_an_instant_on_the_other_side_of_a_clock_change_is_refused():
    for d, time in (("2027-03-14", "00:30"),      # real, before the change
                    ("2027-03-14", "02:30"),      # never happens
                    ("2027-11-07", "01:30")):     # happens twice
        with pytest.raises(ValueError, match="not a usable wall time"):
            at(d, time, NEW_YORK)
    assert at("2027-03-14", "03:00", NEW_YORK)["instant"] == "2027-03-14 03:00"


@pytest.mark.parametrize("step", [1, 45, 60])
@pytest.mark.parametrize("day, first", [(date(2027, 3, 14), 180), (date(2027, 11, 7), 120)])
def test_a_scan_offers_no_minute_before_the_clock_changes(monkeypatch, day, first, step):
    """Those instants guard the ones after the change; they are never candidates,
    even on a date where everything is clean."""
    monkeypatch.setattr(vv, "evaluate", lambda *a, **k: vv.Verdict("x"))
    ctx = vv._Context(NEW_YORK, ROHINI_ANURADHA, vv.VivahaOptions(), day, day)
    assert vv._refined_minutes(ctx, day, 0, 1440, step) == list(range(first, 1440))


@pytest.mark.parametrize("step", [1, 7, 45, 60])
@pytest.mark.parametrize("lo, hi", [(730, 770), (725, 730), (725, 726), (0, 1440), (719, 1439)])
@pytest.mark.parametrize("clean", ["first", "last", "all"])
def test_a_scan_samples_both_ends_of_the_allowed_hours(monkeypatch, lo, hi, step, clean):
    """A window that touches either end of the allowed hours is found at any step,
    also one longer than the hours themselves; and a sample that clears the
    panchanga opens every minute out to its neighbours, never one outside."""
    wanted = {"first": {lo}, "last": {hi - 1}, "all": set(range(lo, hi))}[clean]

    def only(ctx, civil, minute, *, exhaustive=True):
        v = vv.Verdict("x")
        if minute not in wanted:
            v.veto("elsewhere", "")
        return v

    monkeypatch.setattr(vv, "evaluate", only)
    day = date(2027, 2, 11)
    ctx = vv._Context(COLOMBO, ROHINI_ANURADHA, vv.VivahaOptions(), day, day)
    minutes = vv._refined_minutes(ctx, day, lo, hi, step)
    assert wanted <= set(minutes) <= set(range(lo, hi))
    assert minutes == sorted(set(minutes))


def test_the_clock_answers_the_wall_time_of_every_instant():
    zone = event_clock.make_clock(0.0, "America/New_York")
    assert zone.local(datetime(2027, 3, 14, 6, 59)) == datetime(2027, 3, 14, 1, 59)
    assert zone.local(datetime(2027, 3, 14, 7, 0)) == datetime(2027, 3, 14, 3, 0)
    assert zone.local(datetime(2027, 11, 7, 6, 30)) == datetime(2027, 11, 7, 1, 30)
    fixed = event_clock.make_clock(5.5, None)
    assert fixed.local(datetime(2027, 3, 14, 18, 30)) == datetime(2027, 3, 15, 0, 0)


# ---------------------------------------------------------------------------
# A minute is served whole: clean from the second it opens to the second it closes
# ---------------------------------------------------------------------------

def _rahu_seconds():
    """Rahu kalam of 2027-02-11 at Colombo, in seconds of the local day."""
    place = drik.Place("Colombo", COLOMBO.lat, COLOMBO.lon, 5.5)
    pair = drik.raahu_kaalam(swe.julday(2027, 2, 11, 12.0), place)
    return tuple(sum(int(x) * k for x, k in zip(s.split(":"), (3600, 60, 1))) for s in pair)


@pytest.mark.parametrize("guard", [0, 1, 2, 5])
def test_a_minute_is_vetoed_exactly_when_it_comes_within_the_guard_of_rahu(guard):
    """Against the window's own seconds, not the HH:MM it is served as."""
    start, end = _rahu_seconds()
    assert start % 60 and end % 60          # both edges fall inside a minute
    for edge in (start, end):
        for m in range(edge // 60 - guard - 3, edge // 60 + guard + 4):
            clear = (m + 1) * 60 <= start - guard * 60 or m * 60 >= end + guard * 60
            v = at("2027-02-11", hhmm(m), guard_minutes=guard)
            assert ("rahu_kalam" in rules(v)) is not clear, (guard, hhmm(m))


@pytest.mark.parametrize("guard", [0, 2])
def test_a_minute_is_vetoed_exactly_when_it_comes_within_the_guard_of_a_limb(guard):
    # Vishti (Bhadra) begins on the morning of 2027-05-23 at Colombo.
    def vishti(jd):
        return muhurat.panchanga_at_instant(jd).karana == "Vishti"

    start = local_seconds(solve(vishti, swe.julday(2027, 5, 23, 1.5),
                                swe.julday(2027, 5, 23, 3.0)), 5.5)
    first = math.floor(start / 60.0)
    for m in range(first - guard - 3, first + 4):
        clear = (m + 1) * 60 <= start - guard * 60
        v = at("2027-05-23", hhmm(m), guard_minutes=guard)
        assert ("vishti" in rules(v)) is not clear, (guard, hhmm(m))


def test_a_veto_that_begins_inside_the_minute_is_the_rules_own():
    start, _ = _rahu_seconds()
    v = at("2027-02-11", hhmm(start // 60), guard_minutes=0)
    [rahu] = [x for x in v["vetoes"] if x["rule"] == "rahu_kalam"]
    assert rahu["disagreement"] is None and "within this minute" in rahu["detail"]
    guarded = at("2027-02-11", hhmm(start // 60 - 1), guard_minutes=1)
    [rahu] = [x for x in guarded["vetoes"] if x["rule"] == "rahu_kalam"]
    assert rahu["disagreement"] == "D11" and rahu["detail"].startswith("guard band (1 min)")


# ---------------------------------------------------------------------------
# A window that reaches the end of the date, and the 50-point floor
# ---------------------------------------------------------------------------

def test_a_window_that_reaches_midnight_ends_at_24_00():
    [w] = scan(COLOMBO, PUSHYA_REVATI, "2028-02-27", "2028-02-27",
               profile="tamil", allowed_hours=(20 * 60, 24 * 60))
    assert (w["start"] < w["end"], w["end"], w["core_end"]) == (True, "24:00", "24:00")


def test_no_window_holds_a_minute_that_scores_below_fifty():
    # Colombo, 2027-02-28: the clean Taurus stretch opens at 11:00 with minutes
    # scoring 41, below Fair; only its later part is offered.
    [w] = scan(COLOMBO, PUSHYA_REVATI, "2027-02-28", "2027-02-28", profile="north",
               **ALL_VETOES)
    assert w["min_score"] >= 50 and w["start"] > "11:30"
    low = at("2027-02-28", "11:15", partners=PUSHYA_REVATI, profile="north", **ALL_VETOES)
    assert not low["vetoed"] and low["score"] < 50 and low["band"] is None


def _sample(m, score, lagna="Taurus", nav="Gemini"):
    v = vv.Verdict("x")
    v.adjust("x", score - 50, "")
    v.limbs.update({"lagna": lagna, "navamsa": nav, "navamsa_class": "best",
                    "tithi_index": 5})
    return m, v


def test_a_low_scoring_stretch_splits_a_run():
    run = [_sample(600 + i, s) for i, s in enumerate((60, 60, 49, 70, 50, 50))]
    assert [(w["start"], w["end"], w["min_score"]) for w in vv._windows_for_day(run, 1)] == [
        ("10:00", "10:02", 60), ("10:03", "10:06", 50)]
    assert vv._windows_for_day([_sample(600, 49)], 1) == []


# ---------------------------------------------------------------------------
# Chaturmas: one start, three readings of the end (D20)
# ---------------------------------------------------------------------------

def test_chaturmas_starts_at_the_instant_ekadashi_begins():
    # Ashadha Shukla Ekadashi of 2027 begins around noon on 13 July at Colombo.
    begins = local_seconds(solve(lambda jd: vv._tithi_at(jd) >= 11,
                                 swe.julday(2027, 7, 13, 3.0), swe.julday(2027, 7, 13, 12.0)), 5.5)
    first = math.floor(begins / 60.0)
    for m, hit in ((first - 1, False), (first, True), (first + 1, True), (first + 60, True)):
        v = at("2027-07-13", hhmm(m), profile="north", guard_minutes=0)
        assert ("chaturmas" in rules(v)) is hit, hhmm(m)


# Colombo, 2027: Ekadashi runs from 07:35 on 9 November to 09:12 on the 10th and
# Dwadashi to 10:08 on the 11th, so the sunrise tithi is Dashami on the 9th,
# Ekadashi on the 10th and Dwadashi on the 11th.
_KARTIKA_2027 = [
    ("2027-11-09", "07:00", set()),
    ("2027-11-09", "09:00", {"ekadashi_instant"}),
    ("2027-11-10", "05:00", {"ekadashi_instant"}),        # before sunrise: the 9th's vaara
    ("2027-11-10", "07:00", {"ekadashi_instant", "ekadashi_sunrise"}),
    ("2027-11-10", "20:00", {"ekadashi_instant", "ekadashi_sunrise"}),   # Dwadashi by now
    ("2027-11-11", "05:00", {"ekadashi_instant", "ekadashi_sunrise"}),
    ("2027-11-11", "07:00", {"ekadashi_instant", "ekadashi_sunrise", "dwadashi_sunrise"}),
    ("2027-11-20", "09:00", {"ekadashi_instant", "ekadashi_sunrise", "dwadashi_sunrise"}),
]


@pytest.mark.parametrize("end", ["dwadashi_sunrise", "ekadashi_sunrise", "ekadashi_instant"])
@pytest.mark.parametrize("date_str, time, open_under", _KARTIKA_2027)
def test_the_end_of_chaturmas_is_an_explicit_reading(date_str, time, open_under, end):
    v = at(date_str, time, profile="north", chaturmas_end=end)
    assert ("chaturmas" in rules(v)) is (end not in open_under)


def test_the_strictest_end_of_chaturmas_is_the_default():
    assert vv.VivahaOptions().chaturmas_end == "dwadashi_sunrise"
    assert vv.VivahaOptions(profile="north").selectors()["D20"] == "dwadashi_sunrise"
    with pytest.raises(ValueError, match="chaturmas_end"):
        vv.VivahaOptions(chaturmas_end="tulsi")
    v = at("2027-11-09", "09:00", profile="north")
    assert [x["disagreement"] for x in v["vetoes"] if x["rule"] == "chaturmas"] == ["D20"]


def test_a_dwadashi_that_no_sunrise_sees_still_opens_the_season():
    # 2026: Dwadashi runs from 06:32 on 21 November to 04:57 on the 22nd, so the
    # sunrise tithi goes from Ekadashi (21st) to Trayodashi (22nd).
    assert "chaturmas" in rules(at("2026-11-21", "20:00", profile="north"))
    assert "chaturmas" not in rules(at("2026-11-22", "09:00", profile="north"))


@pytest.mark.parametrize("end, dates", [
    ("ekadashi_instant", ["2026-11-20", "2026-11-21"]),
    ("ekadashi_sunrise", ["2026-11-21"]),
    ("dwadashi_sunrise", []),
])
def test_the_end_of_chaturmas_decides_which_dates_are_offered(end, dates):
    # The north's own solar table masks the edge (the Sun is in Libra or Scorpio);
    # the tamil table (D3) exposes it.
    out = scan(COLOMBO, PUSHYA_REVATI, "2026-11-20", "2026-11-21",
               profile="north", solar_months="tamil", chaturmas_end=end)
    assert sorted({w["date"] for w in out}) == dates


# ---------------------------------------------------------------------------
# The served windows, checked second by second against the raw limbs
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("guard", [0, 2])
def test_a_served_window_is_clear_of_every_solved_edge(guard):
    """2027-02-11 at Colombo: the Taurus window opens on the lagna leaving an
    avoided sign and closes on Rahu kalam. Both margins are at least the guard,
    and less than a minute more, measured in seconds."""
    [w] = [x for x in scan(COLOMBO, ROHINI_ANURADHA, "2027-02-11", "2027-02-11",
                           guard_minutes=guard) if x["lagna"] == "Taurus"]

    def second(text):
        return (int(text[:2]) * 60 + int(text[3:])) * 60

    rahu, _ = _rahu_seconds()
    assert guard * 60 <= rahu - second(w["end"]) < (guard + 1) * 60

    def clean(jd):
        ctx = vv._Context(COLOMBO, ROHINI_ANURADHA, vv.VivahaOptions(),
                          date(2027, 2, 11), date(2027, 2, 11))
        minutes = (jd - ctx.jd(date(2027, 2, 11), 0)) * 1440.0
        return not vv.evaluate(ctx, date(2027, 2, 11), minutes).vetoed

    opens_near = swe.julday(2027, 2, 11, second(w["start"]) / 3600.0 - 5.5)
    opened = local_seconds(solve(clean, opens_near - (guard + 2) / 1440.0, opens_near), 5.5)
    assert guard * 60 <= second(w["start"]) - opened < (guard + 1) * 60


def test_utc_of_reads_a_julian_day_to_the_second():
    jd = swe.julday(2032, 4, 25, 12.0 + 22.0 / 60.0)
    assert vv._utc_of(jd) == datetime(2032, 4, 25, 12, 22)
    assert vv._utc_of(swe.julday(2032, 4, 25, 23.9999999)) == datetime(2032, 4, 26)
    assert vv._utc_of(jd + 1.0) - vv._utc_of(jd) == timedelta(days=1)


# ---------------------------------------------------------------------------
# A venue where the Sun sets after midnight
# ---------------------------------------------------------------------------
# Fairbanks, Monday 2033-06-06: sunrise 03:37:46.7, sunset 00:03:30.3 on the 7th,
# so Rahu kalam (the day's second eighth) runs from 06:10:59.7 to 08:44:12.6. The
# sunset that closed the day BEFORE, at 00:01, used to close this one: every
# window of the day had a negative length, and the best window served was
# 07:35-10:06 with its core at 08:05-08:30, inside Rahu kalam.

BOTH_UTTARA_BHADRAPADA = (vv.Partner("bride", "Uttara Bhadrapada", "Pisces"),
                          vv.Partner("groom", "Uttara Bhadrapada", "Pisces"))


def _eighths(venue, day):
    """The eight day parts of *day* in hours after its local midnight, from the
    ephemeris alone: the sunset is searched for from the sunrise."""
    offset = event_clock.make_clock(venue.tz_offset, venue.tz_name).offset_for(day)
    midnight = swe.julday(day.year, day.month, day.day, -offset)
    geopos = (venue.lon, venue.lat, 0.0)

    def event(start, word):
        status, times = swe.rise_trans(start, swe.SUN, swe.BIT_HINDU_RISING | word, geopos)
        assert status == 0
        return times[0]

    rise = event(midnight, swe.CALC_RISE)
    sets = event(event(rise + 0.01, swe.CALC_SET) - 0.25, swe.CALC_SET)
    return [((rise + (sets - rise) * k / 8) - midnight) * 24 for k in range(9)]


def test_no_window_is_served_inside_rahu_kalam_where_the_sun_sets_after_midnight():
    parts = _eighths(FAIRBANKS, date(2033, 6, 6))
    assert parts[8] > 24.0
    opens, closes = parts[1] * 60, parts[2] * 60
    windows = scan(FAIRBANKS, BOTH_UTTARA_BHADRAPADA, "2033-06-06", "2033-06-06")
    assert windows
    for w in windows:
        start, end = (int(w[k][:2]) * 60 + int(w[k][3:]) for k in ("start", "end"))
        assert end + 2 <= opens or start >= closes + 2, (w["start"], w["end"], opens, closes)


@pytest.mark.parametrize("rule, part", [
    ("rahu_kalam", 1), ("yamagandam", 3), ("gulika_kalam", 5)])
def test_every_day_part_vetoes_where_the_sun_sets_after_midnight(rule, part):
    parts = _eighths(FAIRBANKS, date(2033, 6, 6))
    lo, hi = parts[part] * 60, parts[part + 1] * 60
    for m, inside in ((lo - 5, False), (lo + 2, True), ((lo + hi) / 2, True),
                      (hi - 2, True), (hi + 5, False)):
        v = at("2033-06-06", hhmm(int(m)), FAIRBANKS, BOTH_UTTARA_BHADRAPADA)
        assert (rule in rules(v)) is inside, (hhmm(int(m)), rule)


@pytest.mark.parametrize("time, inside", [("13:30", False), ("15:45", True)])
def test_rahu_kalam_is_the_weekday_s_own_where_the_sun_rises_after_noon(time, inside):
    # Dawson City, Sunday 2033-12-18: sunrise 12:25, sunset 16:03. Sunday's Rahu
    # kalam is the eighth part of the day, 15:36 to 16:03, not Saturday's third.
    dawson = vv.Venue(64.0601, -139.4333, 0.0, "America/Dawson")
    v = at("2033-12-18", time, dawson)
    assert v["limbs"]["vara"] == "Sunday"
    assert ("rahu_kalam" in rules(v)) is inside


@pytest.mark.parametrize("date_str, time, evening", [
    ("2033-06-06", "10:00", False),
    ("2033-06-06", "23:50", False),        # the Sun is still up
    ("2033-06-07", "00:10", True),         # the night of the 6th
])
def test_the_evening_preference_waits_for_a_sunset_after_midnight(date_str, time, evening):
    v = at(date_str, time, FAIRBANKS, BOTH_UTTARA_BHADRAPADA, profile="north")
    assert adjusted(v, "time_preference") == ([5] if evening else [])


# ---------------------------------------------------------------------------
# A sunrise within minutes of midnight
# ---------------------------------------------------------------------------
# On the coast of Chukotka near the solstice, or on a clock far from the Sun, a
# sunrise falls within the guard band of midnight. The band of the date's last
# minute then ends in the vaara of the date after, and that of its first minute
# begins in the vaara of two dates before. Those vaaras are read like any other: a
# date asked for alone gets the verdicts it gets inside a longer run.

DHAKA_UTC = vv.Venue(23.81, 90.41, 0.0, "UTC")
CHUKOTKA = vv.Venue(66.16, -169.83, 0.0, "Asia/Anadyr")
BOTH_ASHWINI = (vv.Partner("bride", "Ashwini", "Aries"), vv.Partner("groom", "Ashwini", "Aries"))


@pytest.mark.parametrize("venue, day, guard", [
    (CHUKOTKA, date(2026, 6, 19), 10),      # sunrise 00:05 on the 20th
    (DHAKA_UTC, date(2030, 3, 23), 2),      # sunrise 00:02 on the 24th
    (DHAKA_UTC, date(2028, 3, 29), 5),      # sunrise 23:56 on the 28th
    (DHAKA_UTC, date(2027, 4, 10), 0),      # a Varjyam of the 8th's vaara ends at 00:41
    (COLOMBO, date(2027, 2, 11), 10),       # an ordinary sunrise
])
def test_a_date_alone_is_judged_as_it_is_inside_a_longer_run(venue, day, guard):
    opts = vv.VivahaOptions(profile="north", guard_minutes=guard, **ALL_VETOES)

    def judged(first, last):
        ctx = vv._Context(venue, BOTH_ASHWINI, opts, first, last, exhaustive=True)
        return {m: sorted(x["rule"] for x in vv._guard(ctx, day, m, ctx.base(day, m)).vetoes)
                for m in (*range(0, 60, 7), *range(1425, 1440))}

    alone = judged(day, day)
    assert alone == judged(day - timedelta(days=2), day + timedelta(days=1))
    if day == date(2027, 4, 10):
        assert [m for m in alone if "varjyam" in alone[m]] == [0, 7, 14, 21, 28, 35]


def test_a_varjyam_of_two_dates_before_vetoes_the_generic_scan_too():
    """Dhaka on UTC, 2027-04-10: the sunrise that opens the 9th's vaara is at 23:46
    on the 9th, and a Varjyam that began before it runs to 00:41 on the 10th."""
    clock = event_clock.make_clock(0.0, "UTC")
    day = date(2027, 4, 10)
    days = ls._ScanDays("Dhaka", DHAKA_UTC.lat, DHAKA_UTC.lon, clock, day, day, None, None)
    for minute, inside in ((0, True), (40, True), (41, False), (60, False)):
        view, m = days.locate(day.isoformat(), minute)
        assert any(w["label"] == "Varjyam"
                   and ls._hhmm_to_mins(w["start"]) <= m < ls._hhmm_to_mins(w["end"])
                   for w in view["inauspicious_periods"]) is inside, minute


def test_a_scan_does_not_fail_for_a_day_it_never_reads():
    """Apia skipped 2011-12-30, so that date has no noon and no day. The 28th reads
    the 27th to the 29th and is answered; the 29th's vaara would end on the 30th."""
    apia = vv.Venue(-13.83, -171.77, 0.0, "Pacific/Apia")
    assert vv.scan_vivaha(apia, BOTH_ASHWINI, "2011-12-28", "2011-12-28",
                          vv.VivahaOptions(profile="north"), 3600)["profile"] == "north"
    with pytest.raises(muhurat.MuhurtaLimbError, match="utc_offset"):
        vv.scan_vivaha(apia, BOTH_ASHWINI, "2011-12-29", "2011-12-29",
                       vv.VivahaOptions(profile="north"), 3600)


# ---------------------------------------------------------------------------
# Twelve hours either side of a sankranti, one ghati either side of a tithi's end
# ---------------------------------------------------------------------------

def _clock_time(jd):
    """(date, HH:MM) at Colombo of the minute that holds a UT instant."""
    y, mo, d, h = swe.revjul(jd + 5.5 / 24)
    return f"{y}-{mo:02d}-{d:02d}", hhmm(int(h * 60 + 1e-6))


@pytest.mark.parametrize("hours, vetoed", [
    (-12.1, False), (-11.9, True), (-0.1, True), (0.1, True), (11.9, True), (12.1, False)])
def test_a_sankranti_vetoes_twelve_hours_either_side(hours, vetoed):
    # Kumbha sankranti, 2027-02-13 about 10:01 at Colombo.
    ingress = solve(lambda jd: utils.graha_sidereal_longitude(jd, "Sun") >= 300.0,
                    swe.julday(2027, 2, 13, 0.0), swe.julday(2027, 2, 13, 12.0))
    v = at(*_clock_time(ingress + hours / 24))
    assert ("sankranti" in rules(v)) is vetoed


# (the tithi that ends, the day on which it does): 5, 10 and 15 of either paksha.
@pytest.mark.parametrize("ending, day", [
    (5, date(2027, 1, 13)), (10, date(2027, 1, 18)), (15, date(2027, 1, 22)),
    (20, date(2027, 1, 27)), (25, date(2027, 2, 1)), (30, date(2027, 2, 6))])
@pytest.mark.parametrize("limb_reference", ["instant", "sunrise"])
def test_the_tithi_gandanta_is_one_ghati_either_side(ending, day, limb_reference):
    midnight = swe.julday(day.year, day.month, day.day, -5.5)
    turn = solve(lambda jd: vv._tithi_at(jd) == ending % 30 + 1, midnight, midnight + 1.0)
    for minutes, side in ((-60, None), (-26, None), (-22, "last"), (-2, "last"),
                          (2, "first"), (22, "first"), (26, None), (60, None)):
        v = at(*_clock_time(turn + minutes / 1440), limb_reference=limb_reference)
        found = [x["detail"] for x in v["adjustments"] if x["rule"] == "tithi_gandanta"]
        if side is None:
            assert found == [], minutes
        else:
            tithi = ending if side == "last" else ending % 30 + 1
            assert found == [f"{side} ghati of {muhurat.get_tithi_name(tithi)}"], minutes
            assert adjusted(v, "tithi_gandanta") == [-10]


def test_sunrise_limbs_do_not_stretch_the_tithi_gandanta():
    """Colombo 2030-04-09: the sunrise tithi (Panchami) is not the one at 04:35
    (Shashthi), and the penalty of one ghati was charged for as long as the two
    differed."""
    couple = (vv.Partner("bride", "Dhanishta", "Aquarius"),
              vv.Partner("groom", "Ashwini", "Aries"))
    v = at("2030-04-09", "04:35", partners=couple, profile="tamil", limb_reference="sunrise")
    assert adjusted(v, "tithi_gandanta") == []
    assert not v["vetoed"] and v["score"] == 97


def test_sunrise_reference_uses_one_moment_for_all_reported_lunar_limbs():
    """Delhi 2027-02-02 18:00 under limb_reference='sunrise': sunrise star is
    Jyeshtha (Scorpio) while the instant star has moved to Mula (Sagittarius).
    The reported nakshatra, moon_sign, partner tara/chandra and 4-limb panchaka
    must all agree with that one sunrise reference moment."""
    delhi = vv.Venue(28.6139, 77.2090, 0.0, "Asia/Kolkata")
    couple = (vv.Partner("bride", "Rohini", "Taurus"),
              vv.Partner("groom", "Hasta", "Virgo"))
    v = at("2027-02-02", "18:00", venue=delhi, partners=couple,
           profile="sinhala", limb_reference="sunrise")
    limbs = v["limbs"]
    assert limbs["nakshatra"] == "Jyeshtha"
    assert limbs["moon_sign"] == "Scorpio"
    # Tara and Chandra house must come from Jyeshtha/Scorpio, not instant Mula/Sagittarius.
    assert limbs["bride_tara"] == vv.tara_of(
        utils.NAKSHATRAS.index(limbs["nakshatra"]) + 1,
        utils.NAKSHATRAS.index("Rohini") + 1,
    ) == "Sadhana"
    assert limbs["groom_tara"] == vv.tara_of(
        utils.NAKSHATRAS.index(limbs["nakshatra"]) + 1,
        utils.NAKSHATRAS.index("Hasta") + 1,
    ) == "Sadhana"
    assert limbs["bride_chandra_house"] == vv.chandra_house("Scorpio", "Taurus") == 7
    assert limbs["groom_chandra_house"] == vv.chandra_house("Scorpio", "Virgo") == 3
    assert "tara_bala" not in rules(v)
    # 4-limb panchaka matches the reported tithi, vara, nakshatra and lagna.
    vara_num = next(k for k, name in vv._VARA_NAMES.items() if name == limbs["vara"])
    expected_pk = vv.panchaka.panchaka_from_limbs(
        limbs["tithi_index"], vara_num,
        utils.NAKSHATRAS.index(limbs["nakshatra"]) + 1,
        utils.SIGNS.index(limbs["lagna"]) + 1,
    )["name"]
    assert limbs["panchaka"] == expected_pk


# ---------------------------------------------------------------------------
# The lunar month belongs to the instant, whatever the limbs are read at (D1)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("limb_reference", ["instant", "sunrise"])
def test_the_adhika_month_is_read_at_the_instant_under_either_reference(limb_reference):
    # New York: Adhika Jyeshtha begins at the new moon of 2026-05-16, 16:01 there.
    before = at("2026-05-16", "15:30", NEW_YORK, limb_reference=limb_reference)
    after = at("2026-05-16", "16:30", NEW_YORK, limb_reference=limb_reference)
    assert (before["limbs"]["lunar_month"], after["limbs"]["lunar_month"]) == (
        "Vaishakha", "Jyeshtha")
    assert "adhika_masa" not in rules(before)
    assert "adhika_masa" in rules(after)


@pytest.mark.parametrize("limb_reference", ["instant", "sunrise"])
def test_chaturmas_begins_at_ekadashi_under_either_reference(limb_reference):
    day = date(2027, 7, 14)
    midnight = swe.julday(day.year, day.month, day.day, -5.5)
    ekadashi = solve(lambda jd: vv._tithi_at(jd) == 11, midnight - 1.0, midnight + 0.4)
    opts = {"profile": "north", "limb_reference": limb_reference}
    assert "chaturmas" not in rules(at(*_clock_time(ekadashi - 5 / 1440), **opts))
    assert "chaturmas" in rules(at(*_clock_time(ekadashi + 2 / 1440), **opts))


# ---------------------------------------------------------------------------
# A vaara opens at its sunrise, not at the minute the sunrise is printed as
# ---------------------------------------------------------------------------

def _tithi_opens(tithi, near):
    """The instant tithi 1..15 begins, in the lunation that holds the UT instant
    *near*: found from the ephemeris alone."""
    def reached(jd):
        elongation = (swe.calc_ut(jd, swe.MOON, utils.POSITION_FLAGS)[0][0]
                      - swe.calc_ut(jd, swe.SUN, utils.POSITION_FLAGS)[0][0]) % 360.0
        return elongation >= (tithi - 1) * 12.0
    return solve(reached, near - 0.7, near + 0.7)


def _venue_with_sunrise(jd, day, lat, offset):
    """A venue on a fixed offset whose Sun rises on *day* at the UT instant *jd*."""
    clock_hours = ((jd + 0.5 + offset / 24) % 1.0) * 24
    west, east = offset * 15 - 25.0, offset * 15 + 25.0
    while east - west > 1e-7:
        lon = (west + east) / 2.0
        if _eighths(vv.Venue(lat, lon, offset), day)[0] > clock_hours:
            west = lon                              # the Sun rises too late: go east
        else:
            east = lon
    return vv.Venue(lat, east, offset)


def _sunrise_seconds_after(tithi, near, day, offset, seconds=10.0):
    """A venue whose sunrise on *day* follows the start of *tithi* by *seconds*,
    in the same clock minute, so the printed sunrise reads before that start."""
    start = _tithi_opens(tithi, near)
    assert 5.0 < start_second(start) < 45.0
    venue = _venue_with_sunrise(start + seconds / 86400, day, 10.0, offset)
    sunrise = _eighths(venue, day)[0]
    assert abs(sunrise * 3600 - local_seconds(start, offset) - seconds) < 1.0
    return venue


def start_second(jd):
    return ((jd + 0.5) % 1.0) * 86400.0 % 60.0


def test_sunrise_limbs_are_those_of_the_sunrise_not_of_its_printed_minute():
    """Fairbanks 2026-03-11: the Sun rises at 08:30:57 and Mula begins at 08:30:26.
    Read at 08:30:00, the whole vaara was Jyeshtha."""
    sunrise = _eighths(FAIRBANKS, date(2026, 3, 11))[0]
    assert hhmm(int(sunrise * 60)) == "08:30" and sunrise * 60 % 1 > 0.8
    for time in ("08:31", "12:00", "23:30"):
        limbs = at("2026-03-11", time, FAIRBANKS, limb_reference="sunrise")["limbs"]
        assert (limbs["nakshatra"], limbs["pada"]) == ("Mula", 1), time


def test_a_rikta_tithi_that_begins_in_the_sunrise_minute_bars_the_vaara():
    # Phalguna Shukla Chaturthi begins 10 seconds before the sunrise (06:08 there).
    day = date(2027, 3, 11)
    venue = _sunrise_seconds_after(4, swe.julday(2027, 3, 11, 10.0), day, -4.0)
    for time in ("06:09", "12:00", "20:00"):
        v = at("2027-03-11", time, venue, limb_reference="sunrise")
        assert v["limbs"]["tithi_index"] == 4 and "rikta_tithi" in rules(v), time


def test_the_minute_of_a_sunrise_opens_in_the_vaara_before_it():
    """That minute opens before the Sun rises, so its limbs are the ones the Sun
    rose with the day before, as its weekday is."""
    venue = _sunrise_seconds_after(4, swe.julday(2027, 3, 11, 10.0), date(2027, 3, 11), -4.0)
    v = at("2027-03-11", "06:08", venue, limb_reference="sunrise", guard_minutes=0)
    assert v["limbs"]["vara"] == "Wednesday"
    assert v["limbs"]["tithi_index"] == at(
        "2027-03-10", "12:00", venue, limb_reference="sunrise")["limbs"]["tithi_index"] == 2


def test_chaturmas_ends_at_a_sunrise_that_dwadashi_beats_by_seconds():
    # Kartika Shukla Dwadashi begins 10 seconds before the sunrise (06:42 there):
    # it prevails at that sunrise, so the vaara is open.
    day = date(2027, 11, 10)
    venue = _sunrise_seconds_after(12, swe.julday(2027, 11, 10, 3.7), day, 3.0)
    before = at("2027-11-10", "06:30", venue, profile="north")
    assert before["limbs"]["tithi_index"] == 11 and "chaturmas" in rules(before)
    for time in ("06:50", "12:00", "20:00"):
        v = at("2027-11-10", time, venue, profile="north")
        assert v["limbs"]["tithi_index"] == 12 and "chaturmas" not in rules(v), time


# ---------------------------------------------------------------------------
# A bonus window holds the minutes that open inside it
# ---------------------------------------------------------------------------

def _night_hours(venue, day):
    parts, following = _eighths(venue, day), _eighths(venue, day + timedelta(days=1))
    return following[0] + 24.0 - parts[8]


@pytest.mark.parametrize("venue, day", [
    (COLOMBO, date(2027, 2, 12)), (COLOMBO, date(2027, 6, 18)), (CHENNAI, date(2027, 9, 10)),
    (LONDON, date(2027, 5, 14)), (LONDON, date(2027, 11, 26)), (SYDNEY, date(2027, 1, 15))])
def test_abhijit_and_godhuli_follow_the_sun_to_the_minute(venue, day):
    """Both windows are printed cut to the minute. A minute earns the bonus when it
    OPENS inside the true window: not the one the window begins in, but the one it
    ends in."""
    parts = _eighths(venue, day)
    rise, sets = parts[0] * 60, parts[8] * 60
    muhurta, night_muhurta = (sets - rise) / 15, _night_hours(venue, day) * 60 / 15
    windows = {"abhijit": (rise + 7 * muhurta, rise + 8 * muhurta),
               "godhuli": (sets - muhurta / 4, sets + night_muhurta / 4)}
    for rule, edges in windows.items():
        for edge, inside_after in zip(edges, (True, False)):
            assert 1.0 < edge * 60 % 60 < 59.0, (rule, "an edge too close to a whole minute")
            for minute, after in ((int(edge), False), (int(edge) + 1, True)):
                v = at(day.isoformat(), hhmm(minute), venue, profile="north")
                assert (adjusted(v, rule) == [5]) is (after is inside_after), (rule, hhmm(minute))


def test_the_evening_begins_after_the_sunset():
    sunset = _eighths(COLOMBO, date(2027, 2, 12))[8] * 60
    assert 0.02 < sunset % 1 < 0.98
    for minute, earned in ((int(sunset), []), (int(sunset) + 1, [5])):
        v = at("2027-02-12", hhmm(minute), profile="north")
        assert adjusted(v, "time_preference") == earned, hhmm(minute)


# ---------------------------------------------------------------------------
# Two partners of one role
# ---------------------------------------------------------------------------

def test_two_partners_of_one_role_are_both_reported():
    brides = (vv.Partner("bride", "Rohini", "Taurus"),
              vv.Partner("bride", "Anuradha", "Scorpio"))
    v = at("2027-02-11", "13:20", partners=brides)["limbs"]
    mixed = at("2027-02-11", "13:20")["limbs"]
    assert (mixed["bride_tara"], mixed["groom_tara"]) == (v["bride_1_tara"], v["bride_2_tara"])
    assert (mixed["bride_chandra_house"], mixed["groom_chandra_house"]) == (
        v["bride_1_chandra_house"], v["bride_2_chandra_house"])
    assert mixed["bride_tara"] != mixed["groom_tara"]
    assert "bride_tara" not in v

    [w] = scan(COLOMBO, brides, "2027-02-11", "2027-02-11")
    assert {k for k in w["limbs"] if k.startswith("bride")} == {
        "bride_1_tara", "bride_2_tara", "bride_1_chandra_house", "bride_2_chandra_house"}
    # A veto says which of the two it is about: Sagittarius lagna, Moon in Aries.
    vetoed = at("2027-02-13", "04:00", partners=(brides[0], brides[0]))
    for rule in ("tara_bala", "chandra_bala", "ashtama_lagna"):
        assert [x["detail"].split(":")[0] for x in vetoed["vetoes"] if x["rule"] == rule] == [
            "bride_1", "bride_2"], rule


# ---------------------------------------------------------------------------
# Saturday's Durmuhurtam (D21)
# ---------------------------------------------------------------------------
# Most weekdays have one table. For Saturday the sources give either the first
# two of the day's fifteen muhurtas or the third.

@pytest.mark.parametrize("reading, vetoed", [
    ("both", (1, 2, 3)), ("first_two", (1, 2)), ("third", (3,))])
def test_saturday_durmuhurtam_is_an_explicit_reading(reading, vetoed):
    day = date(2027, 2, 13)
    parts = _eighths(COLOMBO, day)
    muhurta = (parts[8] - parts[0]) * 60 / 15
    for n in range(1, 7):
        middle = parts[0] * 60 + (n - 0.5) * muhurta
        v = at("2027-02-13", hhmm(int(middle)), durmuhurtam_saturday=reading)
        assert v["limbs"]["vara"] == "Saturday"
        # The reading that is not the day panel's says which selector chose it.
        assert [x["disagreement"] for x in v["vetoes"] if x["rule"] == "durmuhurtam"] == (
            [] if n not in vetoed else ["D21"] if n < 3 else [None]), n


def test_saturday_durmuhurtam_defaults_to_the_strictest_reading():
    assert vv.VivahaOptions().selectors()["D21"] == "both"


def test_the_saturday_reading_moves_no_other_day():
    for time in ("06:40", "07:30", "08:20", "11:00"):        # Friday 2027-02-12
        answers = {"durmuhurtam" in rules(at("2027-02-12", time, durmuhurtam_saturday=r))
                   for r in ("both", "first_two", "third")}
        assert len(answers) == 1, time


def test_a_saturday_without_its_muhurtas_fails_closed(monkeypatch):
    """The first two muhurtas come from the day's table of thirty, which the day
    panel serves empty when the library cannot give it."""
    def broken(jd, place):
        raise RuntimeError("no muhurtas")

    monkeypatch.setattr(muhurat.drik, "muhurthas", broken)
    with pytest.raises(muhurat.MuhurtaLimbError, match="durmuhurtam"):
        at("2027-02-13", "09:00")
    assert at("2027-02-13", "09:00", durmuhurtam_saturday="third")["vetoed"] in (True, False)


@pytest.mark.parametrize("bad", [{"durmuhurtam_saturday": "second"}])
def test_an_unknown_saturday_reading_is_refused(bad):
    with pytest.raises(ValueError, match="durmuhurtam_saturday"):
        vv.VivahaOptions(**bad)
