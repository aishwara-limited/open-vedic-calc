"""HTTP contract of ``POST /v1/compat/porutham`` (Tamil ten) and
``POST /v1/compat/porondam`` (Sinhala twenty).

The engine's rules are pinned in tests/test_porondam_golden.py and
tests/test_porondam_rules.py; this module pins what the wire adds: explicit
bride and groom roles, the two ways a person is given (a birth, or a star and
pada read from a family record), the closed variant enums, the refusals, and the
response shape -- which carries grades and counts and never a verdict.
"""
from __future__ import annotations

from datetime import datetime, time

import pytest
from fastapi.testclient import TestClient

from app.main import app
from bphs_core import porondam as pd
from bphs_core import utils
from bphs_core.chart import Chart, PersonalData
from tests.conftest import SAMPLE_A, SAMPLE_B

TAMIL = "/v1/compat/porutham"
SINHALA = "/v1/compat/porondam"


@pytest.fixture(scope="module")
def client():
    with TestClient(app, headers={"X-Calc-Service-Token": "test"}) as c:
        yield c


def star(name: str, pada: int, weekday: str | None = None) -> dict:
    body = {"star": {"nakshatra": name, "pada": pada}}
    if weekday is not None:
        body["star"]["birth_weekday"] = weekday
    return body


def birth(sample: dict) -> dict:
    return {"birth": sample}


def _post(client, path, bride, groom, variants=None):
    body = {"bride": bride, "groom": groom}
    if variants is not None:
        body["variants"] = variants
    return client.post(path, json=body)


GRADE = {"U": "uttama", "M": "madhyama", "x": "adhama", None: "not_assessed"}


def test_tamil_route_serves_a_golden_couple(client):
    # R13: Hasta 3 (Virgo) -> Purva Bhadrapada 4 (Pisces).
    r = _post(client, TAMIL, star("Hasta", 3), star("Purva Bhadrapada", 4))
    assert r.status_code == 200, r.text
    body = r.json()
    assert [m["key"] for m in body["matches"]] == [
        "dinam", "ganam", "mahendram", "stree_deergham", "yoni", "rasi",
        "rasi_athipathi", "vasiyam", "rajju", "vedhai"]
    assert [m["number"] for m in body["matches"]] == list(range(1, 11))
    assert [m["grade"] for m in body["matches"]] == [
        GRADE[g] for g in "U M U M M U x U U U".split()]
    assert [m["present"] for m in body["matches"]] == [
        True, True, True, True, True, True, False, True, True, True]
    assert body["counts"] == {"assessed": 10, "not_assessed": 0, "uttama": 6,
                              "madhyama": 3, "adhama": 1, "present": 9}
    assert (body["star_count"], body["reverse_star_count"], body["sign_count"]) == (13, 16, 7)
    assert body["bride"] == {"nakshatra": "Hasta", "nakshatra_number": 13, "pada": 3,
                             "sign": "Virgo", "near_boundary": False, "birth_weekday": None}
    assert body["groom"]["sign"] == "Pisces"
    assert body["variants"] == []
    assert body["nadi"]["grade"] == "adhama"
    assert body["principal_absent"] == []
    assert [e["id"] for e in body["exceptions"]] == [
        "T-X2", "T-X3", "T-X4", "T-X5", "T-X6", "T-X7", "T-X8"]
    tx8 = body["exceptions"][-1]
    assert tx8 == {"id": "T-X8", "applies_to": ["dinam", "rasi_athipathi"], "fault_present": True,
                   "conditions": [{"condition": "Mahendram present.", "holds": True}]}


def test_sinhala_route_serves_twenty_points_and_leaves_two_unassessed(client):
    r = _post(client, SINHALA, star("Hasta", 3), star("Purva Bhadrapada", 4))
    assert r.status_code == 200, r.text
    body = r.json()
    assert [m["number"] for m in body["matches"]] == list(range(1, 21))
    assert [m["key"] for m in body["matches"]][-2:] == ["dina", "graha"]
    assert body["matches"][-1]["grade"] == "not_assessed"
    assert body["matches"][-1]["present"] is None
    assert body["counts"]["assessed"] == 18
    assert body["counts"]["not_assessed"] == 2
    assert (body["star_count_28"], body["ayusha_difference"]) == (14, 2)
    assert "nadi" not in body and "principal_absent" not in body
    assert [e["id"] for e in body["exceptions"]][0] == "S-X1"
    holds = {c["holds"] for e in body["exceptions"] for c in e["conditions"]}
    assert None in holds   # conditions not computable from two stars are served as null


def test_the_response_carries_no_verdict(client):
    for path in (TAMIL, SINHALA):
        body = _post(client, path, star("Ashwini", 1), star("Bharani", 1)).json()
        assert not {"verdict", "score", "total_score", "recommendation"} & set(body), path


def test_dina_is_assessed_when_both_weekdays_are_given(client):
    r = _post(client, SINHALA, star("Ashwini", 1, "Wednesday"), star("Bharani", 1, "Monday"))
    body = r.json()
    dina = next(m for m in body["matches"] if m["key"] == "dina")
    assert dina["grade"] == "adhama"      # Monday is the 6th day from Wednesday
    assert body["counts"]["assessed"] == 19
    assert body["bride"]["birth_weekday"] == "Wednesday"


def test_variants_are_applied_and_echoed_sorted(client):
    r = _post(client, TAMIL, star("Ashwini", 1), star("Mrigashira", 3), ["V-RASI-B", "V-DIR"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["variants"] == ["V-DIR", "V-RASI-B"]
    default = _post(client, TAMIL, star("Ashwini", 1), star("Mrigashira", 3)).json()
    assert body["star_count"] != default["star_count"]


@pytest.mark.parametrize("path", [TAMIL, SINHALA])
def test_yoni_sex_variant_is_accepted_on_both_routes(client, path):
    default = _post(client, path, star("Ashwini", 1), star("Ashwini", 2)).json()
    gendered = _post(client, path, star("Ashwini", 1), star("Ashwini", 2), ["V-YONI-SEX"]).json()
    y_def = next(m for m in default["matches"] if m["key"] == "yoni")
    y_sex = next(m for m in gendered["matches"] if m["key"] == "yoni")
    assert y_def["grade"] == "uttama" and y_def["contested_cell"] is True
    assert y_sex["grade"] == "adhama" and y_sex["contested_cell"] is True


@pytest.mark.parametrize("path,variants,fragment", [
    (TAMIL, ["V-GOTRA-CYCLIC"], "V-GOTRA-CYCLIC"),          # a Sinhala variant
    (SINHALA, ["V-RASI-R"], "V-RASI-R"),                    # a Tamil variant
    (TAMIL, ["V-NOT-A-VARIANT"], "V-NOT-A-VARIANT"),
    (TAMIL, ["V-RASI-R", "V-RASI-B"], "cannot be combined"),
    (TAMIL, ["V-YONI-BINARY", "V-YONI-SEX"], "cannot be combined"),
    (SINHALA, ["V-YONI-BINARY", "V-YONI-SEX"], "cannot be combined"),
    (SINHALA, ["V-NAKATH-SAMESTAR-B", "V-NAKATH-SAMESTAR-CLASS"], "cannot be combined"),
])
def test_a_variant_outside_the_system_or_in_conflict_is_a_422(client, path, variants, fragment):
    r = _post(client, path, star("Ashwini", 1), star("Bharani", 1), variants)
    assert r.status_code == 422, r.text
    assert fragment in r.text


@pytest.mark.parametrize("path", [TAMIL, SINHALA])
def test_roles_must_be_named(client, path):
    r = client.post(path, json={"person_a": star("Ashwini", 1), "person_b": star("Bharani", 1)})
    assert r.status_code == 422
    r = client.post(path, json={"bride": star("Ashwini", 1)})
    assert r.status_code == 422


@pytest.mark.parametrize("person", [
    {},                                                        # neither form
    {**star("Ashwini", 1), **birth(SAMPLE_A)},                 # both forms
    {"star": {"nakshatra": "Ashwini", "pada": 5}},
    {"star": {"nakshatra": "Ashwini", "pada": 0}},
    {"star": {"nakshatra": "Ashwini", "pada": True}},
    {"star": {"nakshatra": "Ashwini", "pada": 1.5}},
    {"star": {"nakshatra": "Abhijit", "pada": 1}},
    {"star": {"nakshatra": "ashwini", "pada": 1}},
    {"star": {"nakshatra": "Ashwini", "pada": 1, "birth_weekday": "Mon"}},
    {"star": {"nakshatra": "Ashwini", "pada": 1, "sign": "Aries"}},   # unknown key
    {"star": {"nakshatra": "Ashwini", "pada": 1}, "conventions": {}},
])
def test_a_malformed_person_is_a_422(client, person):
    r = _post(client, TAMIL, person, star("Bharani", 1))
    assert r.status_code == 422, r.text


def test_an_unknown_top_level_key_is_a_422(client):
    r = client.post(TAMIL, json={"bride": star("Ashwini", 1), "groom": star("Bharani", 1),
                                 "variant": ["V-DIR"]})
    assert r.status_code == 422


@pytest.mark.parametrize("path", [TAMIL, SINHALA])
@pytest.mark.parametrize("role", ["bride", "groom"])
def test_an_unknown_key_beside_a_person_is_a_422(client, path, role):
    # A key on the person itself, next to ``star`` -- not inside it, and not at
    # the top level: a misspelt form name must not be dropped silently.
    people = {"bride": star("Ashwini", 1), "groom": star("Bharani", 1)}
    people[role] = {**people[role], "nickname": "a"}
    r = client.post(path, json=people)
    assert r.status_code == 422, r.text
    assert "nickname" in r.text


def test_the_tamil_route_serves_the_absent_principal_matches(client):
    # R05: Dinam and Rasi absent.
    r = _post(client, TAMIL, star("Purva Bhadrapada", 1), star("Purva Bhadrapada", 4))
    assert r.status_code == 200, r.text
    assert r.json()["principal_absent"] == ["dinam", "rasi"]


def test_a_birth_is_placed_by_the_charts_own_moon(client):
    for sample in (SAMPLE_A, SAMPLE_B):
        chart = client.post("/v1/chart", json=sample).json()
        moon = next(p for p in chart["rasi"] if p["planet"] == "Moon")
        body = _post(client, SINHALA, birth(sample), star("Ashwini", 1)).json()
        assert body["bride"]["nakshatra"] == moon["nakshatra"]
        assert body["bride"]["sign"] == moon["sign"]
        lon = utils.SIGNS.index(moon["sign"]) * 30.0 + moon["degrees"]
        assert body["bride"]["pada"] == pd.position_from_longitude(lon).pada


def test_a_birth_is_placed_by_the_unrounded_moon_a_hair_before_a_boundary(client):
    """The served /v1/chart degrees are rounded; the star match must not be.

    At this birth the Moon is about 0.03 deg short of 40 deg, the end of
    Krittika: rounded to a tenth of a degree it would land on Rohini 1.  The
    expected position comes from the chart engine's own unrounded longitude,
    read here independently of the route.
    """
    sample = {**SAMPLE_A, "birth_date": "1950-07-11", "birth_time": "10:50:13"}
    person = PersonalData(
        name=sample["name"], birth_date=datetime(1950, 7, 11), birth_time=time(10, 50, 13),
        birth_place=sample["birth_place"], latitude=sample["latitude"],
        longitude=sample["longitude"], timezone_offset_hours=sample["timezone_offset_hours"])
    lon = Chart(person).snapshot().rasi_chart["Moon"].longitude_abs
    # The case must actually separate the two readings, under either ephemeris.
    assert 39.95 < lon < 39.99, lon
    unrounded, rounded = pd.position_from_longitude(lon), pd.position_from_longitude(round(lon, 1))
    assert (unrounded.star, unrounded.pada) == (3, 4)     # Krittika 4, Taurus
    assert (rounded.star, rounded.pada) == (4, 1)         # Rohini 1
    for path in (TAMIL, SINHALA):
        body = _post(client, path, birth(sample), star("Ashwini", 1)).json()
        assert (body["bride"]["nakshatra"], body["bride"]["pada"], body["bride"]["sign"]) == (
            "Krittika", 4, "Taurus"), path


def test_a_birth_carries_its_weekday_from_sunrise(client):
    # 1950-06-15 was a Thursday.  At 04:00 local in Sri Lanka the Sun has not
    # risen, so the vaara is still Wednesday's; at 12:30 it is Thursday's.
    early = {**SAMPLE_A, "birth_time": "04:00:00"}
    noon = {**SAMPLE_A, "birth_time": "12:30:00"}
    body = _post(client, SINHALA, birth(early), birth(noon)).json()
    assert body["bride"]["birth_weekday"] == "Wednesday"
    assert body["groom"]["birth_weekday"] == "Thursday"
    dina = next(m for m in body["matches"] if m["key"] == "dina")
    assert dina["grade"] == "uttama"   # the 2nd day counted from the bride's
    # The Tamil ten reads no weekday, but the position echo still carries it.
    tamil = _post(client, TAMIL, birth(early), birth(noon)).json()
    assert tamil["bride"]["birth_weekday"] == "Wednesday"


def test_a_polar_birth_leaves_dina_unassessed(client):
    polar = {**SAMPLE_A, "birth_date": "1990-12-21", "latitude": 80.0, "longitude": 15.0,
             "timezone_offset_hours": 1.0}
    body = _post(client, SINHALA, birth(polar), star("Ashwini", 1, "Monday")).json()
    assert body["bride"]["birth_weekday"] is None
    dina = next(m for m in body["matches"] if m["key"] == "dina")
    assert dina["grade"] == "not_assessed"
