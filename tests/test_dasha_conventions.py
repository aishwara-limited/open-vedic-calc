"""The per-request position-conventions selector on ``POST /v1/dashas``.

The selector ``POST /v1/chart`` accepts --

    "conventions": {"node_model": "true" | "mean",
                    "position_type": "geometric" | "apparent"}

-- is accepted by ``POST /v1/dashas`` too, with the same closed enums, the same
defaults and the same echo. Every period this route serves is projected
arithmetically off ONE number, the natal Moon's sidereal longitude: the
Vimshottari mahadashas and antardashas from the Moon's nakshatra and the
fraction of it already traversed, the Yogini dashas from the same nakshatra and
fraction. So:

* ``position_type`` moves the Moon's longitude (the apparent Moon is where it is
  SEEN: light-time and aberration, under 1 arcsec from geometric), and with it
  the balance of the first dasha and therefore EVERY boundary in the timeline,
  by the same interval.
* ``node_model`` moves nothing here. Rahu's longitude enters no dasha this route
  computes -- Rahu is a dasha LORD, never a position the timeline reads -- so
  the mean and the true node give the same timeline to the last microsecond.
  The selector still accepts and echoes it, so one request shape means the same
  thing on both routes that serve it.

WHAT THIS MODULE PROVES
-----------------------
1. A request without the selector is answered byte for byte as before: the
   SHA-256 of every response body below was recorded from the service at the
   commit this change is based on, once per ephemeris runtime.
2. The selector is a closed, validated enum here exactly as on /v1/chart.
3. The echo is present exactly when the selector was sent, and carries the
   conventions the timeline was computed under.
4. The numbers are right: the shift of the first mahadasha boundary between
   the geometric and the apparent Moon equals what the two Moon longitudes,
   read from swisseph directly, predict -- and the node model moves nothing.
   4b. Where the two Moons straddle a nakshatra boundary the FIRST lord
   differs, each timeline is rebuilt from its own Moon to the microsecond, and
   the shift between them is not d / (360/27) x Y for a single Y.
5. The default keeps the pinned library path; no declaration or library global
   moves. (Concurrency, interleaved with chart requests, is proven in
   tests/test_position_conventions.py, which owns the shared pin set.)
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
from pathlib import Path

import pytest
import swisseph as swe
from fastapi.testclient import TestClient
from jhora.panchanga import drik

from app.main import app
from bphs_core import dashas as dashas_mod
from bphs_core import utils
from tests.conftest import SAMPLE_A
from tests.test_position_conventions import (
    _GOLDEN_CHARTS,
    _direct,
    _jd_utc,
    _pins,
    _runtime,
)

_HEADERS = {"X-Calc-Service-Token": "test"}
_GOLDENS = Path(__file__).resolve().parent / "goldens" / "dashas_default_conventions.json"
_UPDATE_ENV = "UPDATE_DEFAULT_DASHA_CONVENTION_GOLDENS"
_PATH = "/v1/dashas"

client = TestClient(app, headers=_HEADERS)

_ALTERNATIVES = (
    {"node_model": "mean", "position_type": "geometric"},
    {"node_model": "true", "position_type": "apparent"},
    {"node_model": "mean", "position_type": "apparent"},
)
_DECLARED_ECHO = {"node_model": "true", "position_type": "geometric", "position_flags": 65810}


def _dasha_body(chart: dict, systems=("vimshottari", "yogini")) -> dict:
    """A century of timeline from the birth date -- inside MAX_DASHA_DAYS and
    inside the served date span for every chart here."""
    year = int(chart["birth_date"][:4])
    body = {**chart, "from_date": chart["birth_date"], "to_date": f"{year + 100}-01-01"}
    if systems is not None:
        body["systems"] = list(systems)
    return body


# Both systems on every synthetic chart the chart goldens use, plus the
# route's own default (systems omitted, Vimshottari only) once.
_GOLDEN_BODIES = {
    **{name: _dasha_body(chart) for name, chart in _GOLDEN_CHARTS.items()},
    "sample_a_default_systems": _dasha_body(SAMPLE_A, systems=None),
}


def _post(body: dict):
    return client.post(_PATH, json=body)


def _with(body: dict, conventions) -> dict:
    return {**body, "conventions": conventions}


def _periods_and_echo(response) -> tuple[list, dict]:
    """Split an answer carrying the echo into (periods, echo)."""
    body = response.json()
    assert isinstance(body, dict), body
    assert set(body) == {"periods", "conventions"}, sorted(body)
    return body["periods"], body["conventions"]


# ---------------------------------------------------------------------------
# 1. The default is byte-identical to the service before the selector existed
# ---------------------------------------------------------------------------


def _record_goldens() -> None:
    if "CI" in os.environ:
        raise RuntimeError(
            f"{_UPDATE_ENV} is refused whenever CI is set: a CI run must never "
            "write the evidence it is checking"
        )
    existing = json.loads(_GOLDENS.read_text(encoding="utf-8")) if _GOLDENS.exists() else {}
    runtime = _runtime()
    responses = existing.get("responses", {})
    responses[runtime] = {}
    for name, body in _GOLDEN_BODIES.items():
        r = _post(body)
        assert r.status_code == 200, r.text
        responses[runtime][name] = {
            "sha256": hashlib.sha256(r.content).hexdigest(),
            "bytes": len(r.content),
        }
    existing.update({
        "_comment": [
            "SHA-256 of the exact POST /v1/dashas response body for each request",
            "below, sent WITHOUT a conventions selector, one table per ephemeris",
            "runtime. Recorded from the service at recorded_from_commit, the commit",
            "the dasha conventions selector was built on, so the table pins what a",
            "caller that never sends the selector was served before /v1/dashas",
            "accepted it. Asserted by tests/test_dasha_conventions.py. Re-record",
            "ONLY in a change that deliberately moves the default timeline, and say",
            "so in that change's description.",
        ],
        "requests": _GOLDEN_BODIES,
        "responses": responses,
    })
    # newline="\n": text mode would otherwise write CRLF on Windows.
    _GOLDENS.write_text(json.dumps(existing, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8", newline="\n")


def _goldens() -> dict:
    if os.environ.get(_UPDATE_ENV) == "1":
        _record_goldens()
    return json.loads(_GOLDENS.read_text(encoding="utf-8"))


@pytest.mark.parametrize("ci_value", ["true", ""], ids=["CI=true", "CI=empty"])
def test_the_recorder_refuses_whenever_ci_is_set(monkeypatch, ci_value) -> None:
    """PRESENCE, not truthiness: an empty CI is still CI. The refusal comes
    before anything is written, so the committed file is byte-identical after."""
    before = _GOLDENS.read_bytes()
    monkeypatch.setenv(_UPDATE_ENV, "1")
    monkeypatch.setenv("CI", ci_value)
    with pytest.raises(RuntimeError, match="refused whenever CI is set"):
        _goldens()
    assert _GOLDENS.read_bytes() == before


def test_the_goldens_cover_both_runtimes_and_every_request() -> None:
    goldens = _goldens()
    assert goldens["recorded_from_commit"], "the goldens must name the commit they pin"
    assert goldens["requests"] == _GOLDEN_BODIES
    assert set(goldens["responses"]) == {"swiss", "moshier"}
    for runtime, table in goldens["responses"].items():
        assert set(table) == set(_GOLDEN_BODIES), runtime
    # The two runtimes place the Moon differently by a fraction of an arcsecond,
    # which moves every boundary by microseconds to seconds, so distinct hashes
    # prove each table was measured on its own runtime.
    for name in _GOLDEN_BODIES:
        assert (goldens["responses"]["swiss"][name]["sha256"]
                != goldens["responses"]["moshier"][name]["sha256"]), name


@pytest.mark.parametrize("name", sorted(_GOLDEN_BODIES))
def test_a_request_without_the_selector_is_served_byte_for_byte_as_before(name) -> None:
    expected = _goldens()["responses"][_runtime()][name]
    r = _post(_GOLDEN_BODIES[name])
    assert r.status_code == 200, r.text
    assert isinstance(r.json(), list), "the default answer is the bare list of periods"
    assert len(r.content) == expected["bytes"], (
        f"{name}: the default timeline is {len(r.content)} bytes, it was "
        f"{expected['bytes']} before /v1/dashas accepted the selector"
    )
    assert hashlib.sha256(r.content).hexdigest() == expected["sha256"], (
        f"{name}: the default timeline's response body changed. A request that "
        "does not send the conventions selector must be served exactly as before."
    )


def test_a_null_selector_means_no_selector() -> None:
    """A client that serialises an unset optional field as null has not asked
    for anything: it is served the default, unwrapped and unechoed."""
    body = _GOLDEN_BODIES["sample_b"]
    r = _post(_with(body, None))
    assert r.status_code == 200
    assert r.content == _post(body).content


@pytest.mark.parametrize("name", ["sample_a", "sample_a_default_systems", "pada_flip", "polar"])
def test_an_explicit_default_selector_serves_the_same_timeline(name) -> None:
    """Spelling the declared conventions out changes nothing but the echo."""
    body = _GOLDEN_BODIES[name]
    plain = _post(body).json()
    for selector in ({}, {"node_model": "true"}, {"position_type": "geometric"},
                     {"node_model": "true", "position_type": "geometric"}):
        periods, echo = _periods_and_echo(_post(_with(body, selector)))
        assert echo == _DECLARED_ECHO, selector
        assert periods == plain, selector


def test_the_default_still_serves_through_the_pinned_library_path(monkeypatch) -> None:
    """The declared conventions keep reaching swisseph through the library path
    the import-time pins govern; only an alternative takes the per-call path."""
    per_call: list = []
    library: list = []
    real_natal = utils.natal_positions
    real_dhasavarga = drik.dhasavarga
    monkeypatch.setattr(utils, "natal_positions",
                        lambda *a, **k: per_call.append(a) or real_natal(*a, **k))
    monkeypatch.setattr(drik, "dhasavarga",
                        lambda *a, **k: library.append(a) or real_dhasavarga(*a, **k))

    body = _GOLDEN_BODIES["sample_a"]
    assert _post(body).status_code == 200
    assert _post(_with(body, {})).status_code == 200
    assert (len(library), len(per_call)) == (2, 0)

    for selector in _ALTERNATIVES:
        assert _post(_with(body, selector)).status_code == 200
    assert (len(library), len(per_call)) == (2, len(_ALTERNATIVES))


# ---------------------------------------------------------------------------
# 2. A closed, validated enum -- never a silent default
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("selector", [
    {"node_model": "osculating"},
    {"node_model": "TRUE"},
    {"node_model": ""},
    {"node_model": None},
    {"node_model": 1},
    {"position_type": "true"},
    {"position_type": "astrometric"},
    {"position_type": "Apparent"},
    {"position_type": None},
    {"position_type": 65794},
    {"node_model": "mean", "nodel_model": "mean"},   # a typo'd key is not ignored
    {"position_flags": 65794},                        # the echo is not an input
    "mean",
    ["mean", "apparent"],
    42,
])
def test_an_unknown_selector_value_or_key_is_refused(selector) -> None:
    r = _post(_with(_GOLDEN_BODIES["sample_a"], selector))
    assert r.status_code == 422, (selector, r.status_code, r.text[:300])
    assert any("conventions" in [str(p) for p in err["loc"]] for err in r.json()["detail"]), r.text


# ---------------------------------------------------------------------------
# 3. The echo
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("selector,flags", [
    ({"node_model": "mean"}, 65810),
    ({"position_type": "apparent"}, 65794),
    ({"node_model": "mean", "position_type": "apparent"}, 65794),
])
def test_the_effective_conventions_are_echoed(selector, flags) -> None:
    _, echo = _periods_and_echo(_post(_with(_GOLDEN_BODIES["sample_a"], selector)))
    effective = {"node_model": "true", "position_type": "geometric", **selector}
    assert echo == {**effective, "position_flags": flags}


def test_the_echo_is_what_the_timeline_was_computed_under(monkeypatch) -> None:
    """Built from the snapshot the periods were projected off, never copied from
    the request: if the engine computed under something else, the echo says so."""
    from bphs_core import chart as chart_mod

    real_init = chart_mod.Chart.__init__
    forced = utils.PositionConventions(node_model="mean", position_type="apparent")

    def init(self, person, conventions=utils.DECLARED_CONVENTIONS):
        real_init(self, person, forced)

    monkeypatch.setattr(chart_mod.Chart, "__init__", init)
    _, echo = _periods_and_echo(_post(_with(_GOLDEN_BODIES["sample_a"], {})))
    assert echo == {"node_model": "mean", "position_type": "apparent", "position_flags": 65794}


# ---------------------------------------------------------------------------
# 4. The numbers: the Moon decides every boundary; the node decides none
# ---------------------------------------------------------------------------


def _parse(stamp: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(stamp)


def _first_boundary(periods: list, system: str) -> tuple[str, datetime.datetime, datetime.datetime]:
    """(lord, start, end) of the first mahadasha the timeline serves for *system*."""
    first = next(p for p in periods if p["system"] == system and p["level"] == "mahadasha")
    return first["lord"], _parse(first["start_date"]), _parse(first["end_date"])


@pytest.mark.parametrize("name", ["sample_a", "sample_b", "sample_c", "pada_flip"])
def test_the_node_model_moves_no_dasha_boundary(name) -> None:
    """Vimshottari and Yogini read the Moon alone, and the node model does not
    move the Moon: the mean-node timeline is the true-node timeline exactly,
    under either position type."""
    body = _GOLDEN_BODIES[name]
    for position_type in ("geometric", "apparent"):
        true_node, _ = _periods_and_echo(_post(_with(body, {"node_model": "true",
                                                             "position_type": position_type})))
        mean_node, echo = _periods_and_echo(_post(_with(body, {"node_model": "mean",
                                                               "position_type": position_type})))
        assert echo["node_model"] == "mean"
        assert mean_node == true_node, (name, position_type)


# The known-value chart. Its Moon is ~1086 arcsec short of the end of Rohini
# under both position types (same nakshatra asserted below), so the two differ
# only in the balance of the first dasha.
_KNOWN = SAMPLE_A


def _moon_pair(body: dict) -> tuple[float, float]:
    """(geometric, apparent) sidereal Moon longitude straight from swisseph."""
    jd_utc = _jd_utc(body)
    geometric, _ = _direct(jd_utc, swe.MOON, utils.PositionConventions().flags)
    apparent, _ = _direct(jd_utc, swe.MOON,
                          utils.PositionConventions(position_type="apparent").flags)
    return geometric, apparent


def _predicted_shift(geometric: float, apparent: float, years: float) -> datetime.timedelta:
    """How far every boundary moves when the Moon moves from *geometric* to
    *apparent*, for a first dasha of *years*: the balance already elapsed at
    birth is (fraction of the nakshatra traversed) x years, so a Moon that is
    d degrees further on has elapsed d / (360/27) x years more, and every
    boundary comes EARLIER by that interval. Computed from the two longitudes
    alone, independently of the engine's dasha arithmetic."""
    nakshatra = 360.0 / 27.0
    assert int(geometric // nakshatra) == int(apparent // nakshatra), "nakshatra changed"
    delta_deg = apparent - geometric
    return datetime.timedelta(days=-(delta_deg / nakshatra) * years * 365.25)


_MICROSECOND = datetime.timedelta(microseconds=2)


def test_the_first_vimshottari_boundary_shifts_by_what_the_two_moons_predict() -> None:
    """KNOWN VALUE. SAMPLE_A (1950-06-15 06:00 at UTC+5:30). Measured on the
    real Swiss data files: geometric Moon 53.0316658 deg, apparent Moon
    0.6761 arcsec BEHIND it (light-time and aberration: the Moon is seen where
    it was a little over a second earlier, and it moves about 0.55 arcsec per
    second) -- both 97.7% of the way through Rohini, ruled by the Moon, a
    10-year mahadasha. The apparent Moon has traversed LESS of Rohini, so less
    of the Moon dasha had elapsed at birth and every boundary comes LATER, by
    0.6761 / 48000 x 10 x 365.25 days = +4445.1 s (1 h 14 min 5 s) on Swiss
    data. The test derives the prediction from the two longitudes in whichever
    runtime it runs on and asserts the served shift equals it to timedelta
    resolution; the stated Swiss figure is pinned by the swiss-gated test below."""
    body = _GOLDEN_BODIES["sample_a_default_systems"]
    geometric_moon, apparent_moon = _moon_pair(_KNOWN)
    assert apparent_moon < geometric_moon, "the apparent Moon lags (light-time)"

    plain = _post(body).json()
    apparent, _ = _periods_and_echo(_post(_with(body, {"position_type": "apparent"})))
    lord_g, start_g, end_g = _first_boundary(plain, "vimshottari")
    lord_a, start_a, end_a = _first_boundary(apparent, "vimshottari")
    assert lord_g == lord_a == "Moon"

    predicted = _predicted_shift(geometric_moon, apparent_moon,
                                 dashas_mod.VIMSHOTTARI_YEARS["Moon"])
    assert predicted > datetime.timedelta(0), "the boundary comes later"
    assert abs((end_a - end_g) - predicted) <= _MICROSECOND, (end_a - end_g, predicted)
    assert abs((start_a - start_g) - predicted) <= _MICROSECOND, (start_a - start_g, predicted)

    # And EVERY later boundary moves by the same interval -- antardashas included.
    vim_g = [p for p in plain if p["system"] == "vimshottari"]
    vim_a = [p for p in apparent if p["system"] == "vimshottari"]
    assert [(p["lord"], p["level"]) for p in vim_g] == [(p["lord"], p["level"]) for p in vim_a]
    assert len(vim_g) > 20
    for g, a in zip(vim_g, vim_a):
        assert abs((_parse(a["end_date"]) - _parse(g["end_date"])) - predicted) <= _MICROSECOND


def test_the_first_yogini_boundary_shifts_by_what_the_two_moons_predict() -> None:
    """The Yogini timeline is projected off the same Moon, from the same
    nakshatra fraction: Rohini (index 3) starts the yogini (3 + 3) mod 8 = 6,
    Siddha (Venus), 7 years, so the same Moon shift moves its boundaries by
    0.6761 / 48000 x 7 x 365.25 days = +3111.6 s (51 min 52 s) on Swiss data."""
    body = _GOLDEN_BODIES["sample_a"]
    geometric_moon, apparent_moon = _moon_pair(_KNOWN)
    plain = _post(body).json()
    apparent, _ = _periods_and_echo(_post(_with(body, {"position_type": "apparent"})))
    lord_g, _, end_g = _first_boundary(plain, "yogini")
    lord_a, _, end_a = _first_boundary(apparent, "yogini")
    assert lord_g == lord_a == "Venus"  # Siddha's planet
    predicted = _predicted_shift(geometric_moon, apparent_moon, dashas_mod.YOGINI_YEARS["Siddha"])
    assert abs((end_a - end_g) - predicted) <= _MICROSECOND, (end_a - end_g, predicted)


def test_the_stated_known_value_is_the_swiss_measurement(swiss_ephemeris) -> None:
    """The figures in the two docstrings above, on the real data files."""
    geometric_moon, apparent_moon = _moon_pair(_KNOWN)
    assert geometric_moon == pytest.approx(53.0316658, abs=5e-8)
    assert (apparent_moon - geometric_moon) * 3600 == pytest.approx(-0.6761, abs=5e-5)
    vimshottari = _predicted_shift(geometric_moon, apparent_moon, 10).total_seconds()
    yogini = _predicted_shift(geometric_moon, apparent_moon, 7).total_seconds()
    assert vimshottari == pytest.approx(4445.1, abs=0.05)
    assert yogini == pytest.approx(3111.6, abs=0.05)


# ---------------------------------------------------------------------------
# 4b. The crossing case: the two Moons in DIFFERENT nakshatras
# ---------------------------------------------------------------------------
#
# The apparent Moon lags the geometric one by 0.66-0.76 arcsec, so for about a
# second either side of every nakshatra boundary crossing the geometric Moon is
# already in the next nakshatra while the apparent one is still in the last. The
# FIRST dasha lord then differs between the two conventions, and the shift
# between the timelines is no longer d / (360/27) x Y for a single Y: the
# apparent timeline has an extra, nearly finished first dasha of the previous
# lord, and the default timeline's first dasha has barely begun.
#
# The instants are SEARCHED, not hard-coded, because the boundary second is a
# property of the ephemeris runtime (Moshier places the Moon 1-2 s away from the
# Swiss data here). Each anchor is a whole UTC minute; the search walks the next
# 120 whole seconds and takes the first one at which swisseph itself puts the
# geometric and the apparent Moon in different nakshatras.

_NAKSHATRA = 360.0 / 27.0
_CROSSING_ANCHORS = ("1975-03-03T13:22:00", "2003-03-03T06:03:00", "2031-03-04T00:53:00")
_CROSSING_SEARCH_SECONDS = 120


def _crossing_body(instant: datetime.datetime) -> dict:
    return {
        "name": "crossing", "birth_date": instant.date().isoformat(),
        "birth_time": instant.time().isoformat(), "birth_place": "Sample City",
        "latitude": 10.0, "longitude": 20.0, "timezone_offset_hours": 0.0,
    }


def _find_crossing(anchor: str) -> tuple[dict, float, float]:
    """(body, geometric Moon, apparent Moon) at the first whole second after
    *anchor* where the two Moons lie in different nakshatras."""
    start = datetime.datetime.fromisoformat(anchor)
    for second in range(_CROSSING_SEARCH_SECONDS):
        body = _crossing_body(start + datetime.timedelta(seconds=second))
        geometric, apparent = _moon_pair(body)
        if int(geometric // _NAKSHATRA) != int(apparent // _NAKSHATRA):
            return body, geometric, apparent
    raise AssertionError(f"no nakshatra crossing within {_CROSSING_SEARCH_SECONDS} s of {anchor}")


def _reconstructed_timeline(moon: float, body: dict) -> list[dict]:
    """The /v1/dashas answer for *body* rebuilt from ONE number, the Moon
    longitude read from swisseph, by the classical rules alone: the nakshatra
    index n picks the n-mod-9th Vimshottari lord (Ashwini = Ketu) and the
    ((n + 3) mod 8)th yogini; the fraction of the nakshatra traversed is the
    fraction of that first dasha already elapsed; each later boundary is the
    previous one plus that lord's years (365.25-day years); antardashas split a
    mahadasha in proportion to their own lords' years, starting from its lord."""
    index = int(moon // _NAKSHATRA)
    fraction = (moon - index * _NAKSHATRA) / _NAKSHATRA
    birth = datetime.datetime.fromisoformat(f"{body['birth_date']}T{body['birth_time']}")
    window_start = datetime.datetime.fromisoformat(body["from_date"])
    window_end = datetime.datetime.fromisoformat(body["to_date"])

    def years(y: float) -> datetime.timedelta:
        return datetime.timedelta(days=y * 365.25)

    def in_window(start, end) -> bool:
        return not (end < window_start or start > window_end)

    periods: list[dict] = []
    order, vim_years = dashas_mod.VIMSHOTTARI_ORDER, dashas_mod.VIMSHOTTARI_YEARS
    first = index % 9
    start = birth - years(fraction * vim_years[order[first]])
    for i in range(27):
        lord = order[(first + i) % 9]
        end = start + years(vim_years[lord])
        if in_window(start, end):
            periods.append({"lord": lord, "level": "mahadasha", "system": "vimshottari",
                            "start": start, "end": end, "years": vim_years[lord]})
            sub_start = start
            for j in range(9):
                sub = order[(order.index(lord) + j) % 9]
                sub_years = vim_years[sub] * vim_years[lord] / 120.0
                sub_end = sub_start + years(sub_years)
                if in_window(sub_start, sub_end):
                    periods.append({"lord": sub, "level": "antardasha", "system": "vimshottari",
                                    "start": sub_start, "end": sub_end, "years": sub_years})
                sub_start = sub_end
        start = end

    yogini_order, yogini_years = dashas_mod.YOGINI_ORDER, dashas_mod.YOGINI_YEARS
    first = (index + 3) % 8
    start = birth - years(fraction * yogini_years[yogini_order[first]])
    for i in range(8 * 5):
        yogini = yogini_order[(first + i) % 8]
        end = start + years(yogini_years[yogini])
        if in_window(start, end):
            periods.append({"lord": dashas_mod.YOGINI_PLANET_MAP[yogini], "level": "mahadasha",
                            "system": "yogini", "start": start, "end": end,
                            "years": yogini_years[yogini]})
        start = end
    periods.sort(key=lambda p: (p["start"], p["level"]))
    return periods


def _assert_served_is_reconstructed(served: list, expected: list, label: str) -> None:
    assert [(p["system"], p["level"], p["lord"]) for p in served] == [
        (p["system"], p["level"], p["lord"]) for p in expected], label
    for got, want in zip(served, expected):
        assert got["duration_years"] == round(want["years"], 4), (label, got)
        assert abs(_parse(got["start_date"]) - want["start"]) <= _MICROSECOND, (label, got, want)
        assert abs(_parse(got["end_date"]) - want["end"]) <= _MICROSECOND, (label, got, want)


def _first_two_lords(periods: list, system: str) -> list[str]:
    return [p["lord"] for p in periods
            if p["system"] == system and p["level"] == "mahadasha"][:2]


@pytest.mark.parametrize("anchor", _CROSSING_ANCHORS)
def test_a_moon_crossing_a_nakshatra_changes_the_first_dasha_lord(anchor) -> None:
    body, geometric_moon, apparent_moon = _find_crossing(anchor)
    geometric_index = int(geometric_moon // _NAKSHATRA)
    apparent_index = int(apparent_moon // _NAKSHATRA)
    # The apparent Moon lags: it is still in the nakshatra the geometric one left.
    assert apparent_index == geometric_index - 1, (geometric_index, apparent_index)
    assert (geometric_moon - apparent_moon) * 3600 == pytest.approx(0.71, abs=0.06)

    timeline = _dasha_body(body)
    plain = _post(timeline).json()
    apparent, echo = _periods_and_echo(_post(_with(timeline, {"position_type": "apparent"})))
    assert echo["position_type"] == "apparent"

    # Each timeline is exactly what its OWN Moon dictates, to the microsecond.
    _assert_served_is_reconstructed(plain, _reconstructed_timeline(geometric_moon, timeline),
                                    f"{anchor} geometric")
    _assert_served_is_reconstructed(apparent, _reconstructed_timeline(apparent_moon, timeline),
                                    f"{anchor} apparent")

    # The FIRST lord differs, as the two nakshatras say it must ...
    order = dashas_mod.VIMSHOTTARI_ORDER
    geometric_lords = _first_two_lords(plain, "vimshottari")
    apparent_lords = _first_two_lords(apparent, "vimshottari")
    assert geometric_lords[0] == order[geometric_index % 9]
    assert apparent_lords[0] == order[apparent_index % 9]
    assert apparent_lords[0] != geometric_lords[0]
    # ... and the apparent timeline's nearly finished first dasha hands over to
    # the default timeline's first lord.
    assert apparent_lords[1] == geometric_lords[0]
    yogini_g = _first_two_lords(plain, "yogini")
    yogini_a = _first_two_lords(apparent, "yogini")
    assert yogini_a[0] != yogini_g[0] and yogini_a[1] == yogini_g[0]

    # The shift is NOT d / (360/27) x Y for any single Y. Matched by lord, the
    # apparent timeline's boundaries come later by the remainder of the
    # previous lord's dasha plus the elapsed part of the next lord's -- two
    # different Y's -- which the in-nakshatra rule gets wrong for either.
    previous, following = apparent_lords[0], geometric_lords[0]
    years_previous = dashas_mod.VIMSHOTTARI_YEARS[previous]
    years_following = dashas_mod.VIMSHOTTARI_YEARS[following]
    assert years_previous != years_following
    remainder = 1.0 - (apparent_moon % _NAKSHATRA) / _NAKSHATRA
    elapsed = (geometric_moon % _NAKSHATRA) / _NAKSHATRA
    shift = datetime.timedelta(days=(remainder * years_previous
                                     + elapsed * years_following) * 365.25)
    g_start = _first_boundary(plain, "vimshottari")[1]
    a_start = next(_parse(p["start_date"]) for p in apparent
                   if p["system"] == "vimshottari" and p["level"] == "mahadasha"
                   and p["lord"] == following)
    assert abs((a_start - g_start) - shift) <= _MICROSECOND, (a_start - g_start, shift)
    d_fraction = ((geometric_moon - apparent_moon) % 360.0) / _NAKSHATRA
    for single_y in (years_previous, years_following):
        naive = datetime.timedelta(days=d_fraction * single_y * 365.25)
        assert abs((a_start - g_start) - naive) > datetime.timedelta(seconds=60), single_y


# Measured on the real Swiss data files at lat 10, lon 20, UTC: the first whole
# second after each anchor at which the two Moons straddle a nakshatra boundary,
# and the first Vimshottari lord each convention gives there.
_SWISS_CROSSINGS = {
    "1975-03-03T13:22:00": ("13:22:24", "Saturn", "Jupiter"),    # Anuradha | Vishakha
    "2003-03-03T06:03:00": ("06:03:33", "Jupiter", "Rahu"),      # Purva Bhadrapada | Shatabhisha
    "2031-03-04T00:53:00": ("00:53:17", "Jupiter", "Rahu"),      # Punarvasu | Ardra
}


@pytest.mark.parametrize("anchor", _CROSSING_ANCHORS)
def test_the_stated_crossings_are_the_swiss_measurement(swiss_ephemeris, anchor) -> None:
    body, geometric_moon, apparent_moon = _find_crossing(anchor)
    instant, geometric_lord, apparent_lord = _SWISS_CROSSINGS[anchor]
    assert body["birth_time"] == instant
    order = dashas_mod.VIMSHOTTARI_ORDER
    assert order[int(geometric_moon // _NAKSHATRA) % 9] == geometric_lord
    assert order[int(apparent_moon // _NAKSHATRA) % 9] == apparent_lord


# ---------------------------------------------------------------------------
# 5. No declaration moves
# ---------------------------------------------------------------------------


def test_an_alternative_request_moves_no_declaration_or_library_global() -> None:
    body = _GOLDEN_BODIES["sample_c"]
    before = _pins()
    for selector in _ALTERNATIVES:
        assert _post(_with(body, selector)).status_code == 200
        assert _pins() == before, selector
    # And the next default request is still the default.
    plain = _post(body).json()
    assert isinstance(plain, list)
    periods, _ = _periods_and_echo(_post(_with(body, {})))
    assert periods == plain
