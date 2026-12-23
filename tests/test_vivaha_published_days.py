"""Published wedding days of each tradition against that tradition's profile.

``tests/goldens/vivaha_published_days.json`` holds the days as facts, with their
sources. A published list is evidence, not the rule: most of them do not test the
rising sign, and one uses stars the wedding rules reject. So every day has a frozen
outcome, and either is held here:

* offered: the stated minute is clean, for the stated couple, and bands Fair or better;
* rejected: the named rules together veto every allowed minute of the day, whoever
  marries, so a rule that stops biting, or a day that opens, reds.

Never re-record this file to make a red test pass: a day that changes its outcome is
a change of the wedding rules, and says so in its review.
"""
import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import pytest

from bphs_core import vivaha as vv

_LISTS = json.loads(
    (Path(__file__).parent / "goldens" / "vivaha_published_days.json").read_text(
        encoding="utf-8"))["lists"]
_DAYS = [pytest.param(lst, day, id=f"{lst['id']}-{day['date']}")
         for lst in _LISTS for day in lst["days"]]
_OFFERED = [p for p in _DAYS if "at" in p.values[1]]
_REJECTED = [p for p in _DAYS if "at" not in p.values[1]]

# The rules that depend on who marries; a published list knows no couple.
_COUPLE_RULES = {"tara_bala", "chandra_bala", "ashtama_lagna", "janma_tara"}
# The most an ordinary couple adds to a minute: three points for a star and a Moon.
_ORDINARY_COUPLE = 6
_STEP = 20                                                    # minutes between samples


def _venue(lst):
    lat, lon, zone = lst["venue"]
    return vv.Venue(lat, lon, 5.5, zone)


def _couple(star="Rohini", moon_sign="Taurus"):
    return tuple(vv.Partner(role, star, moon_sign) for role in ("bride", "groom"))


@pytest.mark.parametrize("lst, day", _OFFERED)
def test_an_offered_day_is_offered_at_its_minute(lst, day):
    when, time = day["at"].split()
    v = vv.evaluate_instant(_venue(lst), _couple(**day["couple"]), when, time,
                            vv.VivahaOptions(profile=lst["profile"]))
    assert v["vetoes"] == [] and v["band"] is not None, v


def _minutes_of(ctx, lst, d):
    """The allowed instants of a published day: of the civil date, or for the north
    from its sunrise to the next."""
    lo, hi = ctx.opts.hours()
    if lst["profile"] != "north":
        return [(d, m) for m in range(lo, hi, _STEP)]
    both = [(c, m) for c in (d, d + timedelta(days=1)) for m in range(lo, hi, _STEP)]
    return [(c, m) for c, m in both
            if ctx.days.locate(c.isoformat(), m)[0]["date"] == d.isoformat()]


@pytest.mark.parametrize("lst, day", _REJECTED)
def test_a_rejected_day_is_rejected_by_its_named_rules(lst, day):
    named = set(day["rejected_by"])
    d = date.fromisoformat(day["date"])
    ctx = vv._Context(_venue(lst), _couple(), vv.VivahaOptions(profile=lst["profile"]),
                      d, d + timedelta(days=1), exhaustive=True)
    hit, below = Counter(), 0
    minutes = _minutes_of(ctx, lst, d)
    assert len(minutes) > 40
    for civil, m in minutes:
        v = ctx.base(civil, m)
        found = {x["rule"] for x in v.vetoes} & named
        if not found:                          # the guard band reaches this minute
            v = vv._guard(ctx, civil, m, v)
            found = {x["rule"] for x in v.vetoes} & named
        hit.update(found)
        if not found:
            assert day.get("below_50_minutes"), f"{civil} {m} min is open: {v.vetoes}"
            assert {x["rule"] for x in v.vetoes} <= _COUPLE_RULES
            alone = 50 + sum(a["delta"] for a in v.adjustments if a["rule"] not in _COUPLE_RULES)
            assert alone + _ORDINARY_COUPLE < 50, f"{civil} {m} min scores {alone}"
            below += 1
    assert named and hit, "no named rule vetoes any sampled minute"


def test_every_list_names_its_sources_and_every_profile_has_one():
    assert {lst["profile"] for lst in _LISTS} == set(vv._PROFILE_DEFAULTS)
    for lst in _LISTS:
        assert lst["urls"] and all(u.startswith("https://") for u in lst["urls"])
        days = [x["date"] for x in lst["days"]]
        assert days == sorted(set(days))
        for x in lst["days"]:
            assert ("at" in x) != bool(x.get("rejected_by")), x


def test_how_many_published_days_each_profile_offers():
    """The counts, so that a change of the rules is seen as one."""
    counts = {lst["id"]: (sum("at" in x for x in lst["days"]), len(lst["days"]))
              for lst in _LISTS}
    assert counts == {
        "north-delhi-2027": (19, 96), "north-delhi-2026": (25, 59),
        "north-india-2025": (26, 70), "tamil-nadu-2027": (6, 62),
        "jaffna-2023-24": (7, 16), "sinhala-2025-26": (6, 35),
    }


def test_the_libra_days_of_the_published_list_open_with_its_variant():
    """The publisher's list and its rules page disagree on Libra: the days it lists
    there after Chaturmas are closed by that rule, whatever the rising sign."""
    [delhi] = [lst for lst in _LISTS if lst["id"] == "north-delhi-2027"]
    libra = [x["date"] for x in delhi["days"] if "solar_month" in x.get("rejected_by", ())]
    assert libra == ["2027-11-10", "2027-11-11", "2027-11-15", "2027-11-16"]
    for when in libra[1:3]:
        for reading, closed in (("north", True), ("north_open_libra", False)):
            v = vv.evaluate_instant(_venue(delhi), _couple(), when, "12:00",
                                    vv.VivahaOptions(profile="north", solar_months=reading))
            assert ("solar_month" in {x["rule"] for x in v["vetoes"]}) is closed
