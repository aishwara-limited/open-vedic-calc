"""bphs_core/eclipses.py: the interval in which an eclipse is VISIBLE at a place.

The whole-eclipse contacts of 2032-04-25 and 2029-12-20 are the published ones
(eclipsewise.com, UT1: P1 12:21:52 and P4 18:05:10; P1 19:42:28 and P4 01:41:22).
The others are this engine's own, pinned, with the local rise or set of the body
where it happens during the eclipse. A tolerance of a few minutes covers the
difference between the two ephemeris runtimes and between shadow models.
"""
import swisseph as swe

from bphs_core import eclipses, utils

SYDNEY = utils.make_place("Sydney", -33.87, 151.21, 0.0)
LONDON = utils.make_place("London", 51.5074, -0.1278, 0.0)
MADRID = utils.make_place("Madrid", 40.4168, -3.7038, 0.0)
FAIRBANKS = utils.make_place("Fairbanks", 64.0, -150.0, 0.0)
REYKJAVIK = utils.make_place("Reykjavik", 64.0, -20.0, 0.0)
COLOMBO = utils.make_place("Colombo", 6.9271, 79.8612, 0.0)


def ut(y, m, d, hhmm="00:00"):
    return swe.julday(y, m, d, int(hhmm[:2]) + int(hhmm[3:]) / 60.0)


def near(jd, expected, minutes=2.0):
    return abs(jd - expected) * 1440.0 <= minutes


def test_a_whole_lunar_eclipse_runs_from_first_to_last_penumbral_contact():
    e = eclipses.next_visible("lunar", ut(2032, 4, 20), SYDNEY)
    assert e.kind == "lunar"
    assert near(e.first, ut(2032, 4, 25, "12:22"))
    assert near(e.last, ut(2032, 4, 25, "18:05"))


def test_moonrise_opens_and_moonset_closes_the_visible_phase():
    # 2025-09-07: penumbral begin 15:28 UT, but the Moon rises on London at 18:34.
    rising = eclipses.next_visible("lunar", ut(2025, 9, 1), LONDON)
    assert near(rising.first, ut(2025, 9, 7, "18:34"), 5)
    assert near(rising.last, ut(2025, 9, 7, "20:55"))
    # 2025-03-14: penumbral end 10:00 UT, but the Moon sets on London at 06:20.
    setting = eclipses.next_visible("lunar", ut(2025, 3, 10), LONDON)
    assert near(setting.first, ut(2025, 3, 14, "03:57"))
    assert near(setting.last, ut(2025, 3, 14, "06:20"), 5)


def test_a_solar_eclipse_is_closed_by_sunset():
    e = eclipses.next_visible("solar", ut(2026, 8, 1), MADRID)
    assert near(e.first, ut(2026, 8, 12, "17:37"))
    assert near(e.last, ut(2026, 8, 12, "19:14"), 5)          # fourth contact is 19:25


def test_a_moon_up_only_in_the_middle_is_the_piece_between_rise_and_set():
    # Midsummer near the polar circle: the full Moon is up for a few hours only.
    e = eclipses.next_visible("lunar", ut(1964, 6, 20), REYKJAVIK)
    assert near(e.first, ut(1964, 6, 24, "23:44"), 5)
    assert near(e.last, ut(1964, 6, 25, "02:59"), 5)


def test_a_moon_that_sets_and_rises_again_keeps_both_visible_ends():
    # Midwinter near the polar circle: it sets at 19:47 and rises at 00:09 inside
    # one eclipse, so the visible phase opens at the first contact, before the
    # set, and closes at the last, after the rise.
    e = eclipses.next_visible("lunar", ut(2029, 12, 15), FAIRBANKS)
    assert near(e.first, ut(2029, 12, 20, "19:42"))
    assert near(e.last, ut(2029, 12, 21, "01:41"))


def test_visible_between_reads_the_interval_not_the_maximum():
    first, last = ut(2032, 4, 25, "12:22"), ut(2032, 4, 25, "18:05")
    before_the_maximum = eclipses.visible_between(ut(2032, 4, 25), ut(2032, 4, 25, "14:00"), SYDNEY)
    after_the_maximum = eclipses.visible_between(ut(2032, 4, 25, "17:00"), ut(2032, 4, 26), SYDNEY)
    assert [e.kind for e in before_the_maximum] == ["lunar"] == [e.kind for e in after_the_maximum]
    assert eclipses.visible_between(ut(2032, 4, 24), first - 0.01, SYDNEY) == ()
    assert eclipses.visible_between(last + 0.01, ut(2032, 4, 28), SYDNEY) == ()


def test_visible_between_serves_every_eclipse_of_a_long_span_in_time_order():
    found = eclipses.visible_between(ut(2027, 1, 1), ut(2029, 1, 1), COLOMBO)
    assert [e.first for e in found] == sorted(e.first for e in found)
    assert {e.kind for e in found} == {"solar", "lunar"}
    days = {(e.kind, *swe.revjul(e.first)[:3]) for e in found}
    assert len(days) == len(found)
    assert {("lunar", 2027, 2, 20), ("lunar", 2028, 7, 6), ("lunar", 2028, 12, 31),
            ("solar", 2027, 8, 2)} <= days


def test_an_eclipse_below_the_horizon_is_not_served():
    # The 2026-08-12 solar eclipse is not visible from Colombo.
    assert eclipses.visible_between(ut(2026, 8, 12), ut(2026, 8, 13), COLOMBO) == ()


def test_each_search_holds_the_ephemeris_lock_and_the_loop_does_not():
    assert getattr(eclipses.next_visible, "_holds_ephemeris_lock", False)
    assert not getattr(eclipses.visible_between, "_holds_ephemeris_lock", False)


def test_the_search_restores_the_ephemeris_state(monkeypatch):
    calls = []
    real = utils.restore_ephemeris_state
    monkeypatch.setattr(utils, "restore_ephemeris_state", lambda: (calls.append(1), real())[1])
    eclipses.next_visible("lunar", ut(2032, 4, 20), SYDNEY)
    assert calls == [1]

    def broken(jd, place):
        raise RuntimeError("no eclipse table")

    monkeypatch.setattr(eclipses.drik, "next_lunar_eclipse", broken)
    try:
        eclipses.next_visible("lunar", ut(2032, 4, 20), SYDNEY)
    except RuntimeError:
        pass
    else:
        raise AssertionError("a finder failure must propagate, never read as no eclipse")
    assert calls == [1, 1]
