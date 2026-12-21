"""The per-request position-conventions selector on ``POST /v1/chart``.

(``POST /v1/dashas`` serves the same selector; its own contract is
tests/test_dasha_conventions.py. The route audit and the concurrency test here
cover both routes.)

WHAT THE SELECTOR IS
--------------------
Two astronomical conventions decide every graha longitude this engine serves,
and both are DECLARED in ``bphs_core/utils.py`` rather than inherited:

* the lunar node model -- ``LUNAR_NODE_MODEL = "true"`` (the osculating node);
* the position-flag word -- ``POSITION_FLAGS = 65810``, which decomposes as
  ``FLG_SWIEPH | FLG_TRUEPOS | FLG_SPEED | FLG_SIDEREAL``: Swiss Ephemeris data,
  GEOMETRIC ("true") positions with no light-time, aberration or deflection
  correction, daily speed, and the sidereal (Lahiri) zodiac.

A caller may now ask for a chart under the other member of either pair, per
request, without changing what any other request is served:

    "conventions": {"node_model": "true" | "mean",
                    "position_type": "geometric" | "apparent"}

``apparent`` is the same word with ``FLG_TRUEPOS`` cleared (65794): Swiss
Ephemeris then applies light-time, annual aberration and gravitational
deflection. It does NOT apply nutation, and neither does the declared word:
for any ``FLG_SIDEREAL`` request swisseph adds ``FLG_NONUT`` to its return flag
unasked, because the sidereal zodiac is measured from the MEAN equinox of date.
Measured: requesting 65794 returns 65858 (``FLG_NONUT`` added), requesting
65810 returns 67410. So the two position types differ by exactly light-time,
aberration and deflection, and both stay in the frame the ascendant and the
cusps are served in (see ``HOUSE_FLAGS``).

WHAT THIS MODULE PROVES
-----------------------
1. The default is untouched. A request without the selector is answered
   byte-for-byte as it was before the selector existed: the SHA-256 of every
   response body below was recorded from the service at the commit this change
   is based on, once per ephemeris runtime, and is re-measured here.
2. The selector is a validated, closed enum: an unknown value, an unknown key,
   or the selector on an endpoint that does not serve it is a 422, never a
   silent default.
3. The effective conventions are echoed in the response whenever the request
   carried a selector, with the swisseph flag word that produced the numbers.
4. The numbers are right: computed against swisseph directly, and against
   known values (the Sun's aberration, the mean node at J2000).
5. Everything the chart derives from a longitude follows the selector, and
   everything that does not read a graha longitude is unchanged.
6. Concurrent default and alternative requests do not leak into each other,
   and no module-level declaration or library global moves.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import random
import threading
from pathlib import Path

import pytest
import swisseph as swe
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient
from jhora import const as jhora_const
from jhora.horoscope.chart import charts
from jhora.panchanga import drik

from app import main as app_main
from app import schemas
from app.main import app
from bphs_core import chart as chart_mod
from bphs_core import utils
from bphs_core.chart import Chart, PersonalData
from tests.conftest import SAMPLE_A, SAMPLE_B, SAMPLE_C, swiss_ephemeris_required

_HEADERS = {"X-Calc-Service-Token": "test"}
_GOLDENS = Path(__file__).resolve().parent / "goldens" / "chart_default_conventions.json"
_UPDATE_ENV = "UPDATE_DEFAULT_CONVENTION_GOLDENS"

client = TestClient(app, headers=_HEADERS)

# Synthetic charts only. The last two were found by scanning, and are kept
# because the selector visibly moves something in them:
#   * NODE_FLIP: the true node is in Capricorn (299.79 deg sidereal) while the
#     mean node is in Aquarius (301.19 deg), both more than 0.2 deg from the
#     sign boundary -- so the node model changes Rahu's AND Ketu's rasi.
#   * PADA_FLIP: Mercury's geometric longitude (170.0053 deg) and its apparent
#     longitude (169.9914 deg) sit on either side of the 170 deg pada boundary,
#     19 and 31 arcsec clear of it -- so the position type changes a pada.
_SOUTH_WEST = {
    "name": "south_west", "birth_date": "1988-08-08", "birth_time": "21:45:00",
    "birth_place": "Sample City", "latitude": -34.6, "longitude": -58.4,
    "timezone_offset_hours": -3.0,
}
_POLAR = {
    "name": "polar", "birth_date": "2010-12-21", "birth_time": "10:00:00",
    "birth_place": "Sample City", "latitude": 69.6, "longitude": 18.9,
    "timezone_offset_hours": 1.0,
}
NODE_FLIP = {
    "name": "node_flip", "birth_date": "1952-06-20", "birth_time": "12:00:00",
    "birth_place": "Sample City", "latitude": 7.0, "longitude": 80.0,
    "timezone_offset_hours": 5.5,
}
PADA_FLIP = {
    "name": "pada_flip", "birth_date": "1952-10-01", "birth_time": "12:00:00",
    "birth_place": "Sample City", "latitude": 7.0, "longitude": 80.0,
    "timezone_offset_hours": 5.5,
}
_GOLDEN_CHARTS = {
    "sample_a": SAMPLE_A, "sample_b": SAMPLE_B, "sample_c": SAMPLE_C,
    "south_west": _SOUTH_WEST, "polar": _POLAR,
    "node_flip": NODE_FLIP, "pada_flip": PADA_FLIP,
}

_ALTERNATIVES = (
    {"node_model": "mean", "position_type": "geometric"},
    {"node_model": "true", "position_type": "apparent"},
    {"node_model": "mean", "position_type": "apparent"},
)


def _runtime() -> str:
    """Which ephemeris runtime this process computes on, from swisseph's own
    return flag. A process where the Sun and the Moon disagree is a broken data
    set, not a runtime, and is refused rather than classified."""
    sun = utils.probe_ephemeris_source()[0]
    moon = utils.probe_ephemeris_source(body=swe.MOON)[0]
    assert sun == moon, f"Sun on Swiss data: {sun}, Moon on Swiss data: {moon}"
    if swiss_ephemeris_required():
        assert sun, "REQUIRE_SWISS_EPHEMERIS=1 but this process computes on Moshier"
    return "swiss" if sun else "moshier"


def _post(body: dict, path: str = "/v1/chart"):
    return client.post(path, json=body)


def _with(body: dict, conventions) -> dict:
    return {**body, "conventions": conventions}


def _person(body: dict) -> PersonalData:
    return PersonalData(
        name=body["name"],
        birth_date=datetime.datetime.fromisoformat(body["birth_date"]),
        birth_time=datetime.time.fromisoformat(body["birth_time"]),
        birth_place=body["birth_place"],
        latitude=body["latitude"],
        longitude=body["longitude"],
        timezone_offset_hours=body["timezone_offset_hours"],
    )


def _jd_utc(body: dict) -> float:
    d = datetime.datetime.fromisoformat(f"{body['birth_date']}T{body['birth_time']}")
    local = swe.julday(d.year, d.month, d.day, d.hour + d.minute / 60 + d.second / 3600)
    return local - body["timezone_offset_hours"] / 24.0


def _arcsec(a: float, b: float) -> float:
    """Signed a - b in arcseconds, on the short way round the circle."""
    return ((a - b + 180.0) % 360.0 - 180.0) * 3600.0


def _direct(jd_utc: float, body: int, flags: int) -> tuple[float, float]:
    """(sidereal longitude, distance) straight from swisseph, under the lock and
    on this thread's configured ephemeris state."""
    with utils.EPHEMERIS_LOCK:
        utils._ensure_thread_ephemeris_state()
        drik.set_ayanamsa_mode("LAHIRI")
        values, _ = swe.calc_ut(jd_utc, body, flags)
    return values[0] % 360.0, values[2]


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
    for name, body in _GOLDEN_CHARTS.items():
        r = _post(body)
        assert r.status_code == 200, r.text
        responses[runtime][name] = {
            "sha256": hashlib.sha256(r.content).hexdigest(),
            "bytes": len(r.content),
        }
    existing.update({
        "_comment": [
            "SHA-256 of the exact POST /v1/chart response body for each synthetic",
            "chart below, sent WITHOUT a conventions selector, one table per",
            "ephemeris runtime. Recorded from the service at recorded_from_commit,",
            "the commit the conventions selector was built on, so the table pins",
            "what a caller that never sends the selector was served before the",
            "selector existed. Asserted by tests/test_position_conventions.py.",
            "Re-record ONLY in a change that deliberately moves the default chart,",
            "and say so in that change's description.",
        ],
        "charts": _GOLDEN_CHARTS,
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
    """PRESENCE, not truthiness: an empty CI is still CI. The refusal must come
    before anything is written, so the committed file is byte-identical after."""
    before = _GOLDENS.read_bytes()
    monkeypatch.setenv(_UPDATE_ENV, "1")
    monkeypatch.setenv("CI", ci_value)
    with pytest.raises(RuntimeError, match="refused whenever CI is set"):
        _goldens()
    assert _GOLDENS.read_bytes() == before


def test_the_goldens_cover_both_runtimes_and_every_chart() -> None:
    goldens = _goldens()
    assert goldens["recorded_from_commit"], "the goldens must name the commit they pin"
    assert goldens["charts"] == _GOLDEN_CHARTS
    assert set(goldens["responses"]) == {"swiss", "moshier"}
    for runtime, table in goldens["responses"].items():
        assert set(table) == set(_GOLDEN_CHARTS), runtime
    # The two runtimes give different numbers, so a table recorded on the wrong
    # one would be unfalsifiable here; distinct hashes prove both were measured.
    for name in _GOLDEN_CHARTS:
        assert (goldens["responses"]["swiss"][name]["sha256"]
                != goldens["responses"]["moshier"][name]["sha256"]), name


@pytest.mark.parametrize("name", sorted(_GOLDEN_CHARTS))
def test_a_request_without_the_selector_is_served_byte_for_byte_as_before(name) -> None:
    expected = _goldens()["responses"][_runtime()][name]
    r = _post(_GOLDEN_CHARTS[name])
    assert r.status_code == 200, r.text
    assert "conventions" not in r.json()
    assert len(r.content) == expected["bytes"], (
        f"{name}: the default chart is {len(r.content)} bytes, it was "
        f"{expected['bytes']} before the selector existed"
    )
    assert hashlib.sha256(r.content).hexdigest() == expected["sha256"], (
        f"{name}: the default chart's response body changed. A request that does "
        "not send the conventions selector must be served exactly as before."
    )


@pytest.mark.parametrize("name", ["sample_a", "node_flip", "pada_flip", "polar"])
def test_an_explicit_default_selector_serves_the_same_numbers(name) -> None:
    """Runtime-independent restatement of the golden above: spelling the declared
    conventions out changes nothing but the echo."""
    body = _GOLDEN_CHARTS[name]
    plain = _post(body).json()
    for selector in ({}, {"node_model": "true"}, {"position_type": "geometric"},
                     {"node_model": "true", "position_type": "geometric"}):
        explicit = _post(_with(body, selector)).json()
        echo = explicit.pop("conventions")
        assert echo == {"node_model": "true", "position_type": "geometric",
                        "position_flags": 65810}, selector
        assert explicit == plain, selector


def test_the_default_still_serves_through_the_pinned_library_path(monkeypatch) -> None:
    """The declared conventions keep reaching swisseph through the library path
    the import-time pins govern (``drik.dhasavarga`` / ``drik.planets_in_retrograde``),
    so every existing tripwire on those pins still guards the default. Only an
    alternative convention takes the per-call path."""
    per_call: list = []
    library: list = []
    real_natal = utils.natal_positions
    real_dhasavarga = drik.dhasavarga
    monkeypatch.setattr(utils, "natal_positions",
                        lambda *a, **k: per_call.append(a) or real_natal(*a, **k))
    monkeypatch.setattr(drik, "dhasavarga",
                        lambda *a, **k: library.append(a) or real_dhasavarga(*a, **k))

    assert _post(SAMPLE_A).status_code == 200
    assert _post(_with(SAMPLE_A, {})).status_code == 200
    assert (len(library), len(per_call)) == (2, 0)

    for selector in _ALTERNATIVES:
        assert _post(_with(SAMPLE_A, selector)).status_code == 200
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
    r = _post(_with(SAMPLE_A, selector))
    assert r.status_code == 422, (selector, r.status_code, r.text[:300])
    assert any("conventions" in [str(p) for p in err["loc"]] for err in r.json()["detail"]), r.text


def test_a_null_selector_means_no_selector() -> None:
    """A client that serialises an unset optional field as null has not asked for
    anything: it is served the default, and the default is not echoed."""
    r = _post(_with(SAMPLE_A, None))
    assert r.status_code == 200
    assert r.json() == _post(SAMPLE_A).json()


# The refusal names every route that DOES serve the selector, so a caller who
# sent it to the wrong one is told where it belongs.
_SERVED_BY = "accepted only by POST /v1/chart and POST /v1/dashas"
# The routes that serve the selector; every other POST route refuses it.
_SERVING_ROUTES = {"/v1/chart": "ChartRequest", "/v1/dashas": "DashaRequest"}


@pytest.mark.parametrize("path,extra", [
    ("/v1/strength", {}),
    ("/v1/yogas", {}),
    ("/v1/special-points", {}),
    ("/v1/profile", {}),
    ("/v1/transits", {"at_date": "2026-01-01"}),
])
@pytest.mark.parametrize("value", [{"node_model": "mean"}, None], ids=["selector", "null"])
def test_the_selector_is_refused_where_it_is_not_served(path, extra, value) -> None:
    """Every other endpoint taking the chart's person shape would otherwise drop
    the key and answer under the declared conventions -- a caller asking for the
    mean node would be handed the true node with nothing to say so. The KEY is
    refused, whatever its value: ``null`` included."""
    body = {**SAMPLE_A, **extra, "conventions": value}
    r = _post(body, path)
    assert r.status_code == 422, (path, r.status_code, r.text[:300])
    assert _SERVED_BY in r.text, r.text
    assert _post({**SAMPLE_A, **extra}, path).status_code == 200


def test_the_selector_is_refused_inside_a_compat_person() -> None:
    person_b = {**SAMPLE_B, "conventions": {"position_type": "apparent"}}
    r = _post({"person_a": SAMPLE_A, "person_b": person_b}, "/v1/compat")
    assert r.status_code == 422, r.text[:300]


# The electional routes read a natal chart too (the muhurat scorer and both
# lagna-shuddhi scans build one from the person fields), and none of them serves
# a convention, so each refuses the key -- at the top level, and for the family
# scan on every member as well. Bodies are the smallest the routes accept.
_MUHURAT_REQ = {**SAMPLE_A, "start_date": "2026-05-26", "end_date": "2026-05-26"}
_SOLO_REQ = {**SAMPLE_A, "start_date": "2026-05-26", "end_date": "2026-05-26",
             "activity_category": "generic", "step_seconds": 3600}
_FAMILY_REQ = {"members": [SAMPLE_A, SAMPLE_B], "start_date": "2026-05-26",
               "end_date": "2026-05-26", "activity_category": "generic",
               "step_seconds": 3600}
_COMPAT_REQ = {"person_a": SAMPLE_A, "person_b": SAMPLE_B}
_STAR_MATCH_REQ = {"bride": {"birth": SAMPLE_A}, "groom": {"birth": SAMPLE_B}}
_VIVAHA_REQ = {
    "venue_latitude": 6.9, "venue_longitude": 79.8, "venue_timezone": "Asia/Colombo",
    "start_date": "2026-03-04", "end_date": "2026-03-04",
    "partners": [
        {"role": "bride", "birth_nakshatra": "Rohini", "moon_sign": "Taurus"},
        {"role": "groom", "birth_nakshatra": "Anuradha", "moon_sign": "Scorpio"},
    ],
}
_ELECTIONAL_AND_COMPAT_ROUTES = {
    "/v1/muhurat": (_MUHURAT_REQ, 200),
    "/v1/muhurat/lagna-shuddhi": (_SOLO_REQ, 200),
    "/v1/muhurat/lagna-shuddhi/async": (_SOLO_REQ, 202),
    "/v1/muhurat/family-lagna-shuddhi": (_FAMILY_REQ, 200),
    "/v1/muhurat/family-lagna-shuddhi/async": (_FAMILY_REQ, 202),
    "/v1/muhurat/vivaha": (_VIVAHA_REQ, 200),
    "/v1/compat": (_COMPAT_REQ, 200),
    "/v1/compat/porutham": (_STAR_MATCH_REQ, 200),
    "/v1/compat/porondam": (_STAR_MATCH_REQ, 200),
}
# None is on this list deliberately: on a route that does not serve the selector
# the KEY is refused whatever its value, so "conventions": null is a 422 there
# too -- it is "no selector" only on the two serving routes (pinned below by
# test_a_null_selector_has_the_documented_outcome_on_every_post_route).
_SELECTOR_VALUES = ({"node_model": "mean", "position_type": "apparent"}, {}, "garbage", 42, None)
_SELECTOR_IDS = ["selector", "empty", "garbage", "int", "null"]


def _with_member_selector(body: dict, value) -> dict:
    members = [dict(m) for m in body["members"]]
    members[1]["conventions"] = value
    return {**body, "members": members}


@pytest.mark.parametrize("path", sorted(_ELECTIONAL_AND_COMPAT_ROUTES))
@pytest.mark.parametrize("value", _SELECTOR_VALUES, ids=_SELECTOR_IDS)
def test_the_selector_is_refused_at_the_top_of_every_other_route(path, value) -> None:
    body, _ = _ELECTIONAL_AND_COMPAT_ROUTES[path]
    r = _post({**body, "conventions": value}, path)
    assert r.status_code == 422, (path, value, r.status_code, r.text[:300])
    assert _SERVED_BY in r.text, r.text[:300]


@pytest.mark.parametrize("path", ["/v1/muhurat/family-lagna-shuddhi",
                                  "/v1/muhurat/family-lagna-shuddhi/async"])
@pytest.mark.parametrize("value", _SELECTOR_VALUES, ids=_SELECTOR_IDS)
def test_the_selector_is_refused_on_a_family_member(path, value) -> None:
    r = _post(_with_member_selector(_FAMILY_REQ, value), path)
    assert r.status_code == 422, (path, value, r.status_code, r.text[:300])
    assert _SERVED_BY in r.text, r.text[:300]


@pytest.mark.parametrize("path", sorted(_ELECTIONAL_AND_COMPAT_ROUTES))
def test_the_refusal_bodies_are_otherwise_accepted(path) -> None:
    """Positive control: without the key each body above is served, so every
    422 above is the selector's and not some other defect in the body."""
    body, status = _ELECTIONAL_AND_COMPAT_ROUTES[path]
    r = _post(body, path)
    assert r.status_code == status, (path, r.status_code, r.text[:300])


# Every POST route, with the smallest body it serves and what "conventions":
# null must do there. On the two serving routes null is "no selector": the
# answer is the answer to the same body with the key omitted, byte for byte.
# On every other route the key is refused whatever its value, null included.
_NULL_IS_NO_SELECTOR = "null means no selector"
_NULL_IS_REFUSED = "null is a 422"
_POST_ROUTE_BODIES = {
    "/v1/chart": (SAMPLE_A, _NULL_IS_NO_SELECTOR),
    "/v1/dashas": ({**SAMPLE_A, "from_date": "2026-01-01", "to_date": "2030-01-01"},
                   _NULL_IS_NO_SELECTOR),
    "/v1/strength": (SAMPLE_A, _NULL_IS_REFUSED),
    "/v1/yogas": (SAMPLE_A, _NULL_IS_REFUSED),
    "/v1/special-points": (SAMPLE_A, _NULL_IS_REFUSED),
    "/v1/profile": (SAMPLE_A, _NULL_IS_REFUSED),
    "/v1/transits": ({**SAMPLE_A, "at_date": "2026-01-01"}, _NULL_IS_REFUSED),
    **{path: (body, _NULL_IS_REFUSED)
       for path, (body, _) in _ELECTIONAL_AND_COMPAT_ROUTES.items()},
}


def test_the_null_table_covers_every_post_route() -> None:
    """The table the null test walks is checked against the POST routes DERIVED
    from the application: a route added without an entry reds here, so null's
    outcome is pinned on every route the application serves, not on the ones
    someone remembered."""
    assert set(_POST_ROUTE_BODIES) == set(_request_models_reachable_from_every_post_route())
    serving = {p for p, (_, outcome) in _POST_ROUTE_BODIES.items()
               if outcome == _NULL_IS_NO_SELECTOR}
    assert serving == set(_SERVING_ROUTES)


@pytest.mark.parametrize("path", sorted(_POST_ROUTE_BODIES))
def test_a_null_selector_has_the_documented_outcome_on_every_post_route(path) -> None:
    """README: '"conventions": null' is "no selector" on /v1/chart and
    /v1/dashas, and a 422 on every other POST route, because there the key
    itself is refused."""
    body, outcome = _POST_ROUTE_BODIES[path]
    with_null = _post({**body, "conventions": None}, path)
    if outcome == _NULL_IS_REFUSED:
        assert with_null.status_code == 422, (path, with_null.status_code, with_null.text[:300])
        assert _SERVED_BY in with_null.text, with_null.text[:300]
        return
    without = _post(body, path)
    assert with_null.status_code == without.status_code == 200, (path, with_null.text[:300])
    assert with_null.content == without.content, path
    # And the answer is the unselected SHAPE: no echo anywhere in it.
    answer = with_null.json()
    if isinstance(answer, dict):
        assert "conventions" not in answer, path
    else:
        assert isinstance(answer, list) and answer, path


def _request_models_reachable_from_every_post_route() -> dict[str, set]:
    """Every request model a POST route validates, and every model nested in one,
    DERIVED from the application's own routes rather than listed by hand."""
    import typing

    from fastapi.routing import APIRoute
    from pydantic import BaseModel

    def nested(model, seen):
        if model in seen:
            return
        seen.add(model)
        for field in model.model_fields.values():
            stack = [field.annotation]
            while stack:
                tp = stack.pop()
                if isinstance(tp, type) and issubclass(tp, BaseModel):
                    nested(tp, seen)
                stack.extend(typing.get_args(tp))

    by_route: dict[str, set] = {}
    for route in app.routes:
        if not isinstance(route, APIRoute) or "POST" not in route.methods:
            continue
        roots = [p.field_info.annotation if hasattr(p, "field_info") else p.type_
                 for p in route.dependant.body_params]
        models: set = set()
        for root in roots:
            for tp in [root, *typing.get_args(root)]:
                if isinstance(tp, type) and issubclass(tp, BaseModel):
                    nested(tp, models)
        by_route[route.path] = models
    return by_route


def test_every_request_model_outside_the_serving_routes_refuses_the_selector() -> None:
    """The audit, as a test: walk every POST route's body model and every model
    nested in it. Exactly the two serving routes' own request models DECLARE
    ``conventions`` (ChartRequest, DashaRequest) -- plus the selector's own
    model, which refuses it as an unknown key -- and every other model refuses
    the key before anything else is validated. A new route or request model that
    would drop the key silently reds here the day it lands, and so does a third
    route starting to accept it without this audit being told."""
    by_route = _request_models_reachable_from_every_post_route()
    assert len(by_route) >= 13, sorted(by_route)
    models = set().union(*by_route.values())
    names = {m.__name__ for m in models}
    assert {"ChartRequest", "PersonalDataIn", "DashaRequest", "TransitRequest",
            "MuhurtRequest", "LagnaShuddhiRequest", "FamilyLagnaShuddhiRequest",
            "FamilyMember", "CompatRequest", "PositionConventionsIn"} <= names, names

    # Route by route: the ROOT body model accepts the selector exactly on the
    # serving routes and refuses it on every other one.
    for path, route_models in by_route.items():
        accepting = {m.__name__ for m in route_models if "conventions" in m.model_fields}
        expected = {_SERVING_ROUTES[path]} if path in _SERVING_ROUTES else set()
        assert accepting == expected, (path, accepting)
    for path, model_name in _SERVING_ROUTES.items():
        assert path in by_route, path
        model = getattr(schemas, model_name)
        assert model.model_fields["conventions"].annotation == (
            schemas.PositionConventionsIn | None), model_name

    refusing = set()
    for model in models:
        if model.__name__ in _SERVING_ROUTES.values():
            assert "conventions" in model.model_fields
            continue
        with pytest.raises(Exception) as caught:
            model.model_validate({"conventions": {"node_model": "mean"}})
        if model is schemas.PositionConventionsIn:
            assert "extra" in str(caught.value).lower(), caught.value
            continue
        assert _SERVED_BY in str(caught.value), (model.__name__, caught.value)
        refusing.add(model.__name__)
    assert refusing == names - {*_SERVING_ROUTES.values(), "PositionConventionsIn"}


def test_the_wire_enums_are_the_engines_enums() -> None:
    """One vocabulary: the request schema admits exactly what the engine computes."""
    fields = schemas.PositionConventionsIn.model_fields
    assert set(fields) == {"node_model", "position_type"}
    assert fields["node_model"].default == utils.LUNAR_NODE_MODEL
    assert fields["position_type"].default == utils.DECLARED_CONVENTIONS.position_type
    from typing import get_args
    assert set(get_args(fields["node_model"].annotation)) == set(utils.NODE_MODELS)
    assert set(get_args(fields["position_type"].annotation)) == set(utils.POSITION_TYPES)


def test_the_engine_refuses_an_unknown_convention_too() -> None:
    with pytest.raises(ValueError):
        utils.PositionConventions(node_model="osculating")
    with pytest.raises(ValueError):
        utils.PositionConventions(position_type="astrometric")


# ---------------------------------------------------------------------------
# 3. The echo
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("selector,flags", [
    ({"node_model": "mean"}, 65810),
    ({"position_type": "apparent"}, 65794),
    ({"node_model": "mean", "position_type": "apparent"}, 65794),
])
def test_the_effective_conventions_are_echoed(selector, flags) -> None:
    echo = _post(_with(SAMPLE_A, selector)).json()["conventions"]
    effective = {"node_model": "true", "position_type": "geometric", **selector}
    assert echo == {**effective, "position_flags": flags}


def test_the_declared_conventions_are_the_module_declarations() -> None:
    declared = utils.DECLARED_CONVENTIONS
    assert declared.node_model == utils.LUNAR_NODE_MODEL == "true"
    assert declared.position_type == "geometric"
    assert declared.flags == utils.POSITION_FLAGS == 65810
    assert declared.node_body == utils.LUNAR_NODE_BODY == swe.TRUE_NODE


def test_the_flag_words_are_what_this_module_says_they_are() -> None:
    apparent = utils.PositionConventions(position_type="apparent")
    assert apparent.flags == utils.POSITION_FLAGS & ~swe.FLG_TRUEPOS == 65794
    assert utils.describe_position_flags(65810) == (
        "65810 = FLG_SWIEPH|FLG_TRUEPOS|FLG_SPEED|FLG_SIDEREAL")
    assert utils.describe_position_flags(65794) == (
        "65794 = FLG_SWIEPH|FLG_SPEED|FLG_SIDEREAL")
    assert utils.PositionConventions(node_model="mean").node_body == swe.MEAN_NODE


def test_swisseph_applies_no_nutation_to_either_position_type() -> None:
    jd = swe.julday(2000, 1, 1, 12.0)
    with utils.EPHEMERIS_LOCK:
        utils._ensure_thread_ephemeris_state()
        _, geometric_ret = swe.calc_ut(jd, swe.SUN, 65810)
        _, apparent_ret = swe.calc_ut(jd, swe.SUN, 65794)
    for ret in (geometric_ret, apparent_ret):
        assert ret & swe.FLG_NONUT, utils.describe_position_flags(ret)
    # ...and only the geometric word suppresses aberration and deflection.
    assert geometric_ret & swe.FLG_NOABERR and geometric_ret & swe.FLG_NOGDEFL
    assert not apparent_ret & swe.FLG_NOABERR and not apparent_ret & swe.FLG_NOGDEFL


# ---------------------------------------------------------------------------
# 4. The numbers -- against swisseph directly, and against known values
# ---------------------------------------------------------------------------

_GRAHA_BODIES = {
    "Sun": swe.SUN, "Moon": swe.MOON, "Mars": swe.MARS, "Mercury": swe.MERCURY,
    "Jupiter": swe.JUPITER, "Venus": swe.VENUS, "Saturn": swe.SATURN,
}


@pytest.mark.parametrize("body", [SAMPLE_A, _SOUTH_WEST, NODE_FLIP, PADA_FLIP],
                         ids=lambda b: b["name"])
@pytest.mark.parametrize("selector", _ALTERNATIVES, ids=lambda s: "-".join(s.values()))
def test_every_served_longitude_is_swissephs_answer_under_the_selected_convention(
        body, selector) -> None:
    conventions = utils.PositionConventions(**selector)
    rasi = Chart(_person(body), conventions).snapshot().rasi_chart
    jd_utc = _jd_utc(body)
    for graha, swe_body in _GRAHA_BODIES.items():
        expected, _ = _direct(jd_utc, swe_body, conventions.flags)
        assert abs(_arcsec(rasi[graha].longitude_abs, expected)) < 1e-6, graha
    node, _ = _direct(jd_utc, conventions.node_body, conventions.flags)
    assert abs(_arcsec(rasi["Rahu"].longitude_abs, node)) < 1e-6
    assert abs(_arcsec(rasi["Ketu"].longitude_abs, (node + 180.0) % 360.0)) < 1e-6


def test_the_mean_node_at_j2000_is_the_known_value() -> None:
    """Rahu at 2000-01-01 12:00 UT. The mean node is an analytical element, so it
    is the same under both ephemeris runtimes (measured to 3e-7 deg); the true
    node carries the runtime's own error (up to 0.018 deg), hence the width of
    the separation window. Values: this repository's recorded measurement of the
    two node bodies at this instant (101.187424 deg mean, 3911.8 arcsec from the
    true node), re-derived here from swisseph."""
    noon_utc = {"name": "j2000", "birth_date": "2000-01-01", "birth_time": "12:00:00",
                "birth_place": "Sample City", "latitude": 0.0, "longitude": 0.0,
                "timezone_offset_hours": 0.0}
    mean = Chart(_person(noon_utc), utils.PositionConventions(node_model="mean")).snapshot()
    true = Chart(_person(noon_utc)).snapshot()
    assert abs(mean.rasi_chart["Rahu"].longitude_abs - 101.187424) < 1e-5
    separation = _arcsec(true.rasi_chart["Rahu"].longitude_abs,
                         mean.rasi_chart["Rahu"].longitude_abs)
    assert -3930.0 < separation < -3900.0, separation


@pytest.mark.parametrize("year", [1805, 1905, 1952, 2000, 2100, 2390])
def test_true_and_mean_node_stay_within_the_measured_envelope(year) -> None:
    """The two node models never separate by more than 1.981465100 deg over the
    served span (this repository's one-day scan, 1800-2400). Each served pair is
    checked against that envelope, and the mean node against swisseph directly."""
    body = {**SAMPLE_A, "birth_date": f"{year}-06-15"}
    jd_utc = _jd_utc(body)
    true = Chart(_person(body)).snapshot().rasi_chart["Rahu"].longitude_abs
    mean = Chart(_person(body), utils.PositionConventions(node_model="mean")
                 ).snapshot().rasi_chart["Rahu"].longitude_abs
    expected_mean, _ = _direct(jd_utc, swe.MEAN_NODE, 65810)
    assert abs(_arcsec(mean, expected_mean)) < 1e-6
    assert 0.0 < abs(_arcsec(true, mean)) <= 1.981465100 * 3600.0


@pytest.mark.parametrize("date", ["1810-03-21", "1890-07-04", "1952-10-01", "2000-01-01",
                                  "2026-12-10", "2150-09-23", "2399-06-30"])
def test_the_apparent_sun_lags_the_geometric_sun_by_the_aberration_constant(date) -> None:
    """For the Sun, apparent minus geometric longitude is the aberration of the
    Sun, -20.4898 arcsec / R with R the Earth-Sun distance in AU (Meeus,
    Astronomical Algorithms, ch. 25) -- 20.15 to 20.84 arcsec over the year. The
    measured residual against that expression is under 0.01 arcsec in both
    ephemeris runtimes."""
    body = {**SAMPLE_A, "birth_date": date}
    geometric = Chart(_person(body)).snapshot().rasi_chart["Sun"].longitude_abs
    apparent = Chart(_person(body), utils.PositionConventions(position_type="apparent")
                     ).snapshot().rasi_chart["Sun"].longitude_abs
    _, distance = _direct(_jd_utc(body), swe.SUN, 65810)
    shift = _arcsec(apparent, geometric)
    assert abs(shift - (-20.4898 / distance)) < 0.02, (shift, distance)
    assert 20.1 < -shift < 20.9


# |65794 - 65810| in arcsec -- the word served as "apparent" against the
# declared word, gravitational deflection INCLUDED -- over 1800-01-01..2400-12-31
# on the real Swiss data files. The planets' figures are the refined maxima: a
# one-day scan, then every conjunction whose daily elongation falls under 2 deg
# re-scanned at 10-minute and then 10-second steps (one-day maxima: Mercury
# 60.6770, Venus 46.6758, Mars 40.0503, Jupiter 32.0680, Saturn 30.3027). The
# Sun, Moon and true node: 10-minute steps around their 40 largest days. A
# sampled maximum is a lower bound on the supremum; the 10-second refinement
# around the peak of each conjunction is what makes it a tight one.
_APPARENT_ENVELOPE = {
    "Mercury": 60.8114, "Venus": 46.6814, "Mars": 40.1083, "Jupiter": 33.5771,
    "Saturn": 31.2282, "Sun": 20.8495, "Moon": 0.7632,
}
# The same scan with FLG_NOGDEFL added to the apparent word, i.e. WITHOUT
# deflection -- the envelope this module first cited, by mistake, for the word
# it serves. Every figure equals the old one-day-step figure to four decimals.
_DEFLECTION_FREE_ENVELOPE = {
    "Mercury": 60.5421, "Venus": 44.7711, "Mars": 38.9693, "Jupiter": 30.0595,
    "Saturn": 27.2519,
}
# Swiss-vs-Moshier at the peak instants below is at most 0.0007 arcsec.
_RUNTIME_MARGIN = 0.01

# Each planet at the refined peak above: a superior conjunction with the graha
# 0.053-0.062 deg from the Sun's centre (behind the disc), where swisseph's
# deflection model peaks. UTC, so the local JD is the UT JD.
_SUPERIOR_CONJUNCTIONS = {
    "Mercury": ("1829-05-08", "00:48:40"), "Venus": ("2113-12-10", "00:33:30"),
    "Mars": ("2203-05-12", "01:02:50"), "Jupiter": ("1949-01-01", "05:32:00"),
    "Saturn": ("2285-01-16", "05:13:10"),
}
_CONJUNCTION_CHARTS = [
    {"name": f"conjunction_{graha.lower()}", "birth_date": day, "birth_time": at,
     "birth_place": "Sample City", "latitude": 0.0, "longitude": 0.0,
     "timezone_offset_hours": 0.0}
    for graha, (day, at) in _SUPERIOR_CONJUNCTIONS.items()
]


@pytest.mark.parametrize(
    "body", [SAMPLE_A, SAMPLE_B, SAMPLE_C, _SOUTH_WEST, PADA_FLIP, *_CONJUNCTION_CHARTS],
    ids=lambda b: b["name"])
def test_apparent_minus_geometric_is_of_the_documented_order(body) -> None:
    """Per graha, the shift stays inside the envelope measured for the word
    actually served (``_APPARENT_ENVELOPE``): tens of arcseconds for the Sun and
    the star grahas, under an arcsecond for the Moon, and none at all for the
    mean node, which has no light-time. The superior-conjunction charts sit at
    each planet's measured peak, so the bound is exercised where it binds."""
    for node_model in utils.NODE_MODELS:
        geo = Chart(_person(body), utils.PositionConventions(node_model=node_model)
                    ).snapshot().rasi_chart
        app = Chart(_person(body), utils.PositionConventions(
            node_model=node_model, position_type="apparent")).snapshot().rasi_chart
        for graha, bound in _APPARENT_ENVELOPE.items():
            shift = abs(_arcsec(app[graha].longitude_abs, geo[graha].longitude_abs))
            assert 0.0 < shift <= bound + _RUNTIME_MARGIN, (graha, shift)
        assert abs(_arcsec(app["Sun"].longitude_abs, geo["Sun"].longitude_abs)) > 20.0
        node_shift = abs(_arcsec(app["Rahu"].longitude_abs, geo["Rahu"].longitude_abs))
        assert node_shift < 0.02, node_shift
        if node_model == "mean":
            assert node_shift == 0.0


@pytest.mark.parametrize("graha", sorted(_SUPERIOR_CONJUNCTIONS))
def test_the_served_apparent_word_deflects_light_at_a_superior_conjunction(graha) -> None:
    """At each planet's peak the served shift reaches its envelope (within
    0.01 arcsec), EXCEEDS the deflection-free envelope -- so a bound built on that
    one would red here on a correct chart -- and owes more than an arcsecond of
    it to deflection alone, measured against the same word with FLG_NOGDEFL."""
    body = next(c for c in _CONJUNCTION_CHARTS if c["name"] == f"conjunction_{graha.lower()}")
    geo = Chart(_person(body)).snapshot().rasi_chart[graha].longitude_abs
    app = Chart(_person(body), utils.PositionConventions(position_type="apparent")
                ).snapshot().rasi_chart[graha].longitude_abs
    shift = abs(_arcsec(app, geo))
    assert shift > _DEFLECTION_FREE_ENVELOPE[graha], (shift, _DEFLECTION_FREE_ENVELOPE[graha])
    assert abs(shift - _APPARENT_ENVELOPE[graha]) < _RUNTIME_MARGIN, shift
    undeflected, _ = _direct(_jd_utc(body), _GRAHA_BODIES[graha],
                             utils.PositionConventions(position_type="apparent").flags
                             | swe.FLG_NOGDEFL)
    assert abs(_arcsec(app, undeflected)) > 1.0
    sun, _ = _direct(_jd_utc(body), swe.SUN, 65810)
    assert abs(_arcsec(geo, sun)) / 3600.0 < 0.07   # behind the solar disc


# ---------------------------------------------------------------------------
# 5. One convention per response, applied to everything derived from it
# ---------------------------------------------------------------------------

_UNMOVED = ("lagna", "lagna_lord", "yoga_karaka", "ayanamsa_value", "house_system",
            "bhava_chalit_cusps")
_VARGAS = {field: (function, method) for field, function, method in chart_mod._VARGA_METHODS}
_RESPONSE_VARGA = {
    "hora_chart": "hora", "drekkana_chart": "drekkana", "saptamsa_chart": "saptamsa",
    "navamsa_chart": "navamsa", "decamsa_chart": "decamsa",
    "dwadasamsa_chart": "dwadasamsa", "shodasamsa_chart": "shodasamsa",
    "chaturvimsa_chart": "chaturvimsa", "trimshamsa_chart": "trimshamsa",
    "shashtyamsa_chart": "shashtyamsa",
}


@pytest.mark.parametrize("body", [SAMPLE_A, _SOUTH_WEST, _POLAR, NODE_FLIP, PADA_FLIP],
                         ids=lambda b: b["name"])
@pytest.mark.parametrize("selector", _ALTERNATIVES, ids=lambda s: "-".join(s.values()))
def test_every_derived_output_follows_the_served_longitudes(body, selector) -> None:
    """Re-derive the whole response from the longitudes it serves.

    Nothing that reads a graha longitude may come from another convention: the
    rasi sign, degree, nakshatra, pada lord, whole-sign house, Bhava-Chalit house
    and every divisional chart are recomputed here from the served longitudes
    with the engine's own pure helpers, and must match. What does NOT read a
    graha longitude -- the lagna, its lord, the yoga karaka, the ayanamsa, the
    house system and the Bhava-Chalit cusps -- must equal the default chart.
    """
    default = _post(body).json()
    served = _post(_with(body, selector)).json()
    for key in _UNMOVED:
        assert served[key] == default[key], key
    assert served["rashi_drishti"]["sign_table"] == default["rashi_drishti"]["sign_table"]

    snapshot = Chart(_person(body), utils.PositionConventions(**selector)).snapshot()
    lagna_idx = utils.SIGNS.index(served["lagna"])
    cusps = snapshot.chalit_cusps
    asc = _ascendant(snapshot)
    assert int(asc // 30) == lagna_idx
    rasi_positions: list = [[jhora_const._ascendant_symbol, (lagna_idx, asc % 30)]]
    by_planet = {p["planet"]: p for p in served["rasi"]}
    for name, pd in snapshot.rasi_chart.items():
        lon = pd.longitude_abs
        sign_idx = int(lon // 30)
        wire = by_planet[name]
        assert wire["sign"] == utils.SIGNS[sign_idx], name
        assert wire["degrees"] == round(lon - sign_idx * 30, 4), name
        assert wire["nakshatra"] == utils.longitude_to_nakshatra(lon), name
        assert wire["pada_lord"] == utils.nakshatra_pada_lord(
            (sign_idx * 30 + wire["degrees"]) % 360), name
        assert wire["house"] == (sign_idx - lagna_idx) % 12 + 1, name
        assert wire["chalit_house"] == chart_mod._compute_house(lon, cusps), name
        rasi_positions.append([utils.PLANETS.index(name), (sign_idx, lon - sign_idx * 30)])

    # The vargas, from the SERVED rasi longitudes and the (unmoved) ascendant.
    for field, (function, method) in _VARGAS.items():
        expected = getattr(charts, function)(rasi_positions, chart_method=method)
        varga_lagna = expected[0][1][0]
        wire = {p["planet"]: p for p in served[_RESPONSE_VARGA[field]]}
        for pid, (sign_idx, deg) in expected[1:]:
            name = utils.PLANETS[pid]
            assert wire[name]["sign"] == utils.SIGNS[sign_idx], (field, name)
            assert wire[name]["degrees"] == round(deg, 4), (field, name)
            assert wire[name]["nakshatra"] == utils.longitude_to_nakshatra(
                sign_idx * 30 + deg), (field, name)
            assert wire[name]["house"] == (sign_idx - varga_lagna) % 12 + 1, (field, name)


def _ascendant(snapshot) -> float:
    """The sidereal ascendant the chart was built on, from its own house call."""
    cusps, ascmc = utils.sidereal_houses(
        snapshot.jd, snapshot.person.latitude, snapshot.person.longitude,
        b"P" if snapshot.house_system == "placidus" else b"E")
    return ascmc[0]


def test_the_node_model_moves_rahu_and_ketu_across_a_sign() -> None:
    default = {p["planet"]: p for p in _post(NODE_FLIP).json()["rasi"]}
    mean = {p["planet"]: p for p in _post(_with(NODE_FLIP, {"node_model": "mean"})).json()["rasi"]}
    assert (default["Rahu"]["sign"], mean["Rahu"]["sign"]) == ("Capricorn", "Aquarius")
    assert (default["Ketu"]["sign"], mean["Ketu"]["sign"]) == ("Cancer", "Leo")
    for graha in ("Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn"):
        assert mean[graha]["degrees"] == default[graha]["degrees"], graha


def test_the_position_type_moves_mercury_across_a_pada() -> None:
    default = {p["planet"]: p for p in _post(PADA_FLIP).json()["rasi"]}
    apparent = {p["planet"]: p for p in
                _post(_with(PADA_FLIP, {"position_type": "apparent"})).json()["rasi"]}
    assert default["Mercury"]["sign"] == apparent["Mercury"]["sign"] == "Virgo"
    assert default["Mercury"]["degrees"] > 20.0 > apparent["Mercury"]["degrees"]
    assert default["Mercury"]["pada_lord"] != apparent["Mercury"]["pada_lord"]


def test_the_per_call_path_reproduces_the_library_path_bit_for_bit() -> None:
    """Given the DECLARED conventions, the per-call path returns exactly what the
    pinned library path returns -- same positions to the last bit, same
    retrograde set -- so the two paths differ by the convention and nothing
    else. Swept over the served span and both hemispheres' timezones."""
    rng = random.Random(20261210)
    compared = 0
    for _ in range(60):
        day = datetime.date(1800, 1, 2) + datetime.timedelta(days=rng.randrange(219000))
        tz = rng.choice([-12.0, -5.0, -3.0, 0.0, 5.5, 9.0, 14.0])
        hour = rng.uniform(0, 23.99)
        jd_local = swe.julday(day.year, day.month, day.day, hour)
        place = utils.make_place("x", 10.0, 20.0, tz)
        jd_utc = jd_local - tz / 24.0
        with utils.EPHEMERIS_LOCK:
            utils._ensure_thread_ephemeris_state()
            library = drik.dhasavarga(jd_local, place, divisional_chart_factor=1)
            library_retro = drik.planets_in_retrograde(jd_local, place)
        positions, retro = utils.natal_positions(jd_utc, utils.DECLARED_CONVENTIONS)
        assert [[pid, tuple(pos)] for pid, pos in positions] == \
               [[pid, tuple(pos)] for pid, pos in library], day
        assert sorted(retro) == sorted(library_retro), day
        compared += 1
    assert compared == 60


# ---------------------------------------------------------------------------
# 6. No leak between concurrent requests, and no declaration moves
# ---------------------------------------------------------------------------


def _pins() -> dict:
    return {
        "LUNAR_NODE_MODEL": utils.LUNAR_NODE_MODEL,
        "LUNAR_NODE_BODY": utils.LUNAR_NODE_BODY,
        "POSITION_FLAGS": utils.POSITION_FLAGS,
        "drik.PLANET_FLAGS": drik.PLANET_FLAGS,
        "drik.planet_list": dict(drik.planet_list),
        "const._RAHU": utils.jhora_const._RAHU,
        "const._use_true_nodes_for_rahu_ketu": utils.jhora_const._use_true_nodes_for_rahu_ketu,
        "DECLARED_CONVENTIONS": utils.DECLARED_CONVENTIONS,
    }


def _answer(body: dict, selector) -> str:
    request = schemas.ChartRequest(**(body if selector is None else _with(body, selector)))
    return json.dumps(jsonable_encoder(app_main.chart_endpoint(request)), sort_keys=True)


def _dasha_answer(body: dict, selector) -> str:
    """The /v1/dashas answer for *body*: a century of both dasha systems."""
    year = int(body["birth_date"][:4])
    timeline = {**body, "from_date": body["birth_date"], "to_date": f"{year + 100}-01-01",
                "systems": ["vimshottari", "yogini"]}
    request = schemas.DashaRequest(**(timeline if selector is None else _with(timeline, selector)))
    return json.dumps(jsonable_encoder(app_main.dashas_endpoint(request)), sort_keys=True)


_ANSWERERS = {"chart": _answer, "dashas": _dasha_answer}


def test_concurrent_default_and_alternative_requests_do_not_cross_contaminate() -> None:
    """Chart AND dasha requests, under every convention, interleaved on threads
    in shuffled waves: each answer must equal the same request answered alone,
    and no declaration or library global may move."""
    selectors = [None, *_ALTERNATIVES]
    bodies = [NODE_FLIP, PADA_FLIP, _SOUTH_WEST]
    jobs = [(route, b["name"], i, b, s)
            for route in _ANSWERERS for b in bodies for i, s in enumerate(selectors)]
    pins_before = _pins()
    reference = {(route, name, i): _ANSWERERS[route](body, s)
                 for route, name, i, body, s in jobs}
    # Non-vacuous: every convention answers each chart differently; for the
    # dasha timeline the position type does (the node model moves no Moon, so
    # it moves no boundary -- only the echo, which differs too).
    for route in _ANSWERERS:
        for name in {b["name"] for b in bodies}:
            answers = {reference[(route, name, i)] for i in range(len(selectors))}
            assert len(answers) == len(selectors), (route, name)
    for name in {b["name"] for b in bodies}:
        geometric = json.loads(reference[("dashas", name, 0)])
        apparent = json.loads(reference[("dashas", name, 2)])["periods"]
        assert geometric != apparent, name

    mismatches: list[str] = []
    errors: list[str] = []
    ran = 0
    lock = threading.Lock()

    def run(wave: int, route: str, name: str, i: int, body: dict, selector) -> None:
        nonlocal ran
        try:
            got = _ANSWERERS[route](body, selector)
        except BaseException as exc:  # recorded, then asserted below
            with lock:
                errors.append(f"wave {wave} {route} {name}/{i}: {type(exc).__name__}: {exc}")
            return
        with lock:
            ran += 1
            if got != reference[(route, name, i)]:
                mismatches.append(f"wave {wave} {route} {name}/{i}")

    rng = random.Random(7)
    waves = 12
    for wave in range(waves):
        order = jobs[:]
        rng.shuffle(order)
        threads = [threading.Thread(target=run, args=(wave, *job)) for job in order]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    assert errors == [], errors[:5]
    assert mismatches == [], (
        f"{len(mismatches)} of {ran} concurrent answers differ from the same request "
        f"answered alone (first: {mismatches[:5]}): a convention leaked between requests"
    )
    assert ran == waves * len(jobs)
    assert _pins() == pins_before, "a module-level declaration or library global moved"


def test_an_alternative_request_moves_no_declaration_or_library_global() -> None:
    before = _pins()
    for selector in _ALTERNATIVES:
        assert _post(_with(SAMPLE_B, selector)).status_code == 200
        assert _pins() == before, selector
    # And the next default request is still the default.
    plain = _post(SAMPLE_B).json()
    assert "conventions" not in plain
    explicit = _post(_with(SAMPLE_B, {})).json()
    explicit.pop("conventions")
    assert plain == explicit


def test_the_per_call_entry_point_holds_the_ephemeris_lock() -> None:
    assert getattr(utils.natal_positions, "_holds_ephemeris_lock", False)


# Instants with classical grahas retrograde and direct, all far from a station
# (the slowest graha here moves at least 0.02 deg/day), so the sign of the speed
# is the same under both position types and both ephemeris runtimes.
_RETROGRADE_CHARTS = [
    {**SAMPLE_A, "name": f"retro_{d}", "birth_date": d}
    for d in ("1963-01-15", "1976-01-15", "1978-01-15", "1990-01-15", "2014-01-15")
]


@pytest.mark.parametrize("selector", _ALTERNATIVES, ids=lambda s: "-".join(s.values()))
def test_retrogression_under_an_alternative_is_the_sign_of_that_conventions_speed(selector) -> None:
    """Directly, not only through the declared-conventions bit-for-bit check: each
    classical graha's served flag is the sign of the speed swisseph returns for
    the SELECTED flag word; the nodes stay retrograde by declaration."""
    conventions = utils.PositionConventions(**selector)
    seen = {True: 0, False: 0}
    for body in _RETROGRADE_CHARTS:
        rasi = Chart(_person(body), conventions).snapshot().rasi_chart
        jd_utc = _jd_utc(body)
        for graha in ("Mars", "Mercury", "Jupiter", "Venus", "Saturn"):
            with utils.EPHEMERIS_LOCK:
                utils._ensure_thread_ephemeris_state()
                values, _ = swe.calc_ut(jd_utc, _GRAHA_BODIES[graha], conventions.flags)
            assert abs(values[3]) > 0.02, (body["name"], graha, values[3])
            expected = values[3] < 0
            assert rasi[graha].is_retrograde is expected, (body["name"], graha)
            seen[expected] += 1
        assert rasi["Rahu"].is_retrograde and rasi["Ketu"].is_retrograde
    assert seen[True] >= 3 and seen[False] >= 3, seen
