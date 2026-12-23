"""The one table of what each tradition vetoes, scores and leaves open.

``bphs_core/vivaha_sources.py`` prints the README's table and is where the response's
``disputed_rules`` comes from. Held here: the page is what the table prints; the answer is
every open cell of it; every rule that can veto a minute, and every variant, has a row; a
cell without a source is open; a reason names the sources its cell cites, or says that none
was found; and what a reason counts on the published lists is what is there.
"""
import ast
import json
import re
from datetime import date
from pathlib import Path

import pytest

from bphs_core import vivaha as vv
from bphs_core import vivaha_sources as vs

_ROOT = Path(__file__).resolve().parents[1]
_CELLS = [pytest.param(r, p, getattr(r, p), id=f"{r.rules[0]}-{r.disagreement}-{p}")
          for r in vs.RULES for p in vs.PROFILES]
_NONE_FOUND = re.compile(r"\b[Nn]o (other )?\w+( Nadu)? source was found\b")


def test_the_readme_is_what_the_table_prints():
    readme = (_ROOT / "README.md").read_text(encoding="utf-8")
    assert vs.rebuilt(readme, vv.DISAGREEMENT_SELECTORS) == readme, (
        "run python -m bphs_core.vivaha_sources")


@pytest.mark.parametrize("profile", vs.PROFILES)
def test_the_answer_lists_every_open_cell_and_no_other(profile):
    o = vv.VivahaOptions(profile=profile)
    expected = [(r.rules[0], r.disagreement, getattr(r, profile).open)
                for r in vs.RULES if getattr(r, profile).open]
    assert [(x["rule"], x["disagreement"], x["reason"]) for x in o.disputed()] == expected


# What is open, written out by hand. A point leaves or joins this list when the evidence
# for it changes, and the review of that change sees it here.
_OPEN = {
    "north": """
        solar_month/D3 chaturmas/D20 eclipse_vedha/D9 tuesday/D5 purnima/D4 rikta_tithi/D2
        ashtami/D6 dagdha_tithi/D22 durmuhurtam/D21 prohibited_yoga/None combust/D24
        chandra_bala/D26 tara_bala/D27 janma_tara/D16 panchaka/D12 navamsa/D33
        malefic_in_8/D28 papa_kartari/D29""",
    "tamil": """
        adhika_masa/D25 sankranti/None eclipse_vedha/D9 purnima/D4 rikta_tithi/D2
        dagdha_tithi/D22 durmuhurtam/D21 allowed_hours/D13 nakshatra/D7 gandanta_pada/None
        prohibited_yoga/None vishti/D10 fixed_karana/None combust/D24 tara_bala/D27
        janma_tara/D16 lagna_class/D32 lagna_gandanta/None benefic_in_7/D15
        papa_kartari/D29 venus_in_6/None ashtama_lagna/None""",
    "tamil_jaffna": """
        adhika_masa/D25 sankranti/None eclipse/None eclipse_vedha/D9 amavasya/None purnima/D4
        rikta_tithi/D2 ashtami/D6 dagdha_tithi/D22 durmuhurtam/D21 allowed_hours/D13
        gandanta_pada/None prohibited_yoga/None vishti/D10 fixed_karana/None janma_tara/D16
        panchaka/D12 lagna_class/D32 lagna_gandanta/None malefic_in_lagna/D34
        malefic_in_7/None benefic_in_7/D15 venus_in_6/None ashtama_lagna/None""",
    "sinhala": """
        solar_month/D3 adhika_masa/D25 sankranti/None eclipse/None eclipse_vedha/D9 tuesday/D5
        rikta_tithi/D2 ashtami/D6 dagdha_tithi/D22 rahu_kalam/D23 durmuhurtam/D21
        allowed_hours/D13 nakshatra/D7 prohibited_yoga/None fixed_karana/None combust/D24
        chandra_bala/D26 tara_bala/D27 janma_tara/D16 panchaka/D12 lagna_class/D32
        navamsa/D33 lagna_gandanta/None malefic_in_lagna/D34 benefic_in_7/D15
        benefic_in_8/D15 papa_kartari/D29 venus_in_6/None ashtama_lagna/None""",
}


@pytest.mark.parametrize("profile", vs.PROFILES)
def test_the_open_points_are_the_ones_reviewed(profile):
    served = [f"{x['rule']}/{x['disagreement']}"
              for x in vv.VivahaOptions(profile=profile).disputed()]
    assert served == _OPEN[profile].split()


def _rules_the_engine_vetoes_by():
    """Every rule name a veto of ``vivaha.py`` can carry: the literals its ``veto`` and
    ``fault`` calls and its rule tables hold, and how many calls take the name from
    elsewhere."""
    tree = ast.parse((_ROOT / "bphs_core" / "vivaha.py").read_text(encoding="utf-8"))
    names, computed = set(), 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        called = node.func.attr if isinstance(node.func, ast.Attribute) else (
            node.func.id if isinstance(node.func, ast.Name) else None)
        if called not in ("veto", "fault"):
            continue
        if isinstance(node.args[0], ast.Constant):
            names.add(node.args[0].value)
        else:
            computed += 1
    return names, computed


def test_every_rule_that_can_veto_has_a_row():
    names, computed = _rules_the_engine_vetoes_by()
    # Taken from elsewhere: the day windows, the weekday-tithi doshas (twice), the two of
    # tara and Moon, the benefics of the 7th and 8th, the lagna faults, the two kartaris,
    # ``fault`` handing its own rule on, and the guard repeating a neighbour's (twice).
    assert computed == 10
    names |= {rule for rule, _ in vv._TIME_VETOES}
    names |= {"dagdha_tithi", "hutashana", "tara_bala", "chandra_bala", "benefic_in_7",
              "benefic_in_8", "saturn_in_12", "mars_in_10", "venus_in_3", "lagna_lord_in_6",
              "lagna_lord_in_8", "moon_in_lagna", "papa_kartari", "papa_kartari_7th"}
    assert len(names) > 40
    assert names - {rule for r in vs.RULES for rule in r.rules} == set()


def test_every_variant_has_a_row_or_is_a_way_of_reading_one():
    rows = {r.disagreement for r in vs.RULES} - {None}
    assert rows | vs.READINGS == set(vv.DISAGREEMENT_SELECTORS)
    assert not rows & vs.READINGS


@pytest.mark.parametrize("row, profile, cell", _CELLS)
def test_a_cell_without_a_source_is_open(row, profile, cell):
    """The README's own test: open where the sources disagree or are silent."""
    if not cell.sources and cell.does not in ("not used", "the whole day"):
        assert cell.open, "no source, and not said to be open"
    if cell.open is None:
        return
    cited = {n for n, s in vs.SOURCES.items() if s.name in cell.open}
    assert cited == set(cell.sources), "the reason and the cell name different sources"
    assert cited or _NONE_FOUND.search(cell.open)
    if len(cited) == 1 and not _NONE_FOUND.search(cell.open):
        # One source and no silence: it must be set against the reading in force, or itself.
        assert re.search(r"reading in force|own yearly list|own column|its |list|offers",
                         cell.open)


@pytest.mark.parametrize("row, profile, cell", _CELLS)
def test_a_cell_says_what_the_engine_does(row, profile, cell):
    now = vv.VivahaOptions(profile=profile).selectors()
    if row.disagreement in ("D2", "D4", "D5", "D6", "D9", "D22", "D25", "D32", "D34"):
        word = {"veto": "veto", "penalty": "score", "allow": "not barred"}[now[row.disagreement]]
        assert cell.does.startswith(word)
    elif row.disagreement == "D15":
        strict = now["D15"] == "strict" or (
            now["D15"] == "eighth_empty" and row.rules == ("benefic_in_8",))
        assert cell.does == ("veto" if strict else "score")
    elif row.disagreement in ("D30", "D31"):
        on = now[row.disagreement] in ("extended", "on")
        assert (cell.does != "not used") is on
    elif row.disagreement == "D8":
        assert cell.does == (f"veto, {now['D8']} days" if now["D8"] else "not used")


# (profile, rule, does every minute of the allowed hours carry it?, how many of the listed
# days, the words of the reason). A listed day is one of the published wedding days.
_COUNTED = [
    ("sinhala", "adhika_masa", True, 6, "six of the 35"),
    ("sinhala", "nakshatra", True, 5, "Five of the 35"),
    ("sinhala", "combust", True, 6, "six of the 35"),
    ("sinhala", "prohibited_yoga", True, 3, "three of the 35"),
    ("sinhala", "rikta_tithi", True, 1, "one day in Divaina's"),
    ("sinhala", "solar_month", True, 2, "two days in Gemini"),
    ("tamil", "nakshatra", True, 20, "Twenty of its 62"),
    ("tamil", "combust", True, 9, "nine of the 62"),
    ("tamil", "rikta_tithi", True, 4, "four of the 62"),
    ("tamil_jaffna", "rikta_tithi", False, 1, "One of the 16"),
    ("tamil_jaffna", "sankranti", False, 2, "two wedding days, 17 September 2023 and 13 April"),
    ("tamil_jaffna", "adhika_masa", False, 0, "lists no wedding in the extra month"),
]


@pytest.fixture(scope="module")
def carried():
    """profile -> rule -> [how much of each published day carries it]."""
    lists = json.loads((_ROOT / "tests" / "goldens" / "vivaha_published_days.json").read_text(
        encoding="utf-8"))["lists"]
    pair = tuple(vv.Partner(role, "Rohini", "Taurus") for role in ("bride", "groom"))
    out = {}
    for lst in lists:
        if lst["profile"] == "north":
            continue
        lat, lon, zone = lst["venue"]
        opts = vv.VivahaOptions(profile=lst["profile"], combustion="orb", eclipse_vedha="off")
        by_rule = out.setdefault(lst["profile"], {})
        for day in lst["days"]:
            d = date.fromisoformat(day["date"])
            ctx = vv._Context(vv.Venue(lat, lon, 5.5, zone), pair, opts, d, d, exhaustive=True)
            seen = [{x["rule"] for x in ctx.base(d, m).vetoes} for m in range(270, 1140, 60)]
            for rule in {r for _, r, *_ in _COUNTED}:
                by_rule.setdefault(rule, []).append(sum(rule in s for s in seen) / len(seen))
    return out


@pytest.mark.parametrize("profile, rule, whole, count, words", _COUNTED)
def test_what_a_reason_counts_is_on_the_published_lists(carried, profile, rule, whole, count,
                                                        words):
    shares = carried[profile][rule]
    assert sum(s == 1 if whole else s > 0 for s in shares) == count
    [reason] = [x["reason"] for x in vv.VivahaOptions(profile=profile).disputed()
                if x["rule"] == rule]
    assert words in reason


def test_the_other_facts_the_reasons_state():
    lists = {lst["id"]: [x["date"] for x in lst["days"]] for lst in json.loads(
        (_ROOT / "tests" / "goldens" / "vivaha_published_days.json").read_text(
            encoding="utf-8"))["lists"]}
    tuesdays = [d for d in lists["sinhala-2025-26"] if date.fromisoformat(d).weekday() == 1]
    assert len(tuesdays) == 1
    assert "2027-11-10" in lists["north-delhi-2027"]
    # The extra month of the almanac's year, 18 July to 16 August 2023, lay in Cancer.
    venue = vv.Venue(9.6615, 80.0255, 5.5, "Asia/Colombo")
    pair = tuple(vv.Partner(role, "Rohini", "Taurus") for role in ("bride", "groom"))
    for when in ("2023-07-19", "2023-08-01", "2023-08-15"):
        v = vv.evaluate_instant(venue, pair, when, "12:00", vv.VivahaOptions(profile="tamil_jaffna"))
        assert {"adhika_masa", "solar_month"} <= {x["rule"] for x in v["vetoes"]}
        assert v["limbs"]["sun_sign"] == "Cancer"


def test_the_2nd_house_is_named_as_a_rule_not_applied():
    [rule] = [x for x in vv.RULES_NOT_APPLIED if x["rule"] == "second_house_empty"]
    for name in ("nithramatrimony", "mronlineastro", "Sithmalaya"):
        assert name in rule["reason"]


def test_every_source_is_cited_and_linked():
    cited = {n for r in vs.RULES for p in vs.PROFILES for n in getattr(r, p).sources}
    assert cited == set(vs.SOURCES)
    assert all(url.startswith("https://") for s in vs.SOURCES.values() for _, url in s.links)


def test_the_readme_markers_must_stand_once():
    with pytest.raises(ValueError):
        vs.rebuilt("no markers", vv.DISAGREEMENT_SELECTORS)
