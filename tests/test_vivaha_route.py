"""POST /v1/muhurat/vivaha: the wedding muhurta scan over HTTP.

One venue (coordinates and IANA zone), a range of the venue's civil dates and
both partners by birth star and natal Moon sign. Validation answers 422 before
any computation; a day frame the engine cannot build (a polar day) is the
structured muhurat_limb_error 422. Synthetic couple, no personal data.
"""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app, headers={"X-Calc-Service-Token": "test"})
ROUTE = "/v1/muhurat/vivaha"

BASE = {
    "venue_latitude": 6.9271, "venue_longitude": 79.8612,
    "venue_timezone": "Asia/Colombo",
    "start_date": "2027-02-11", "end_date": "2027-02-11",
    "partners": [
        {"role": "bride", "birth_nakshatra": "Rohini", "moon_sign": "Taurus"},
        {"role": "groom", "birth_nakshatra": "Anuradha", "moon_sign": "Scorpio"},
    ],
}


def post(**over):
    return client.post(ROUTE, json={**BASE, **over})


def test_the_worked_example_over_http():
    r = post()
    assert r.status_code == 200, r.text
    body = r.json()
    [w] = body["windows"]
    assert (w["lagna"], w["navamsa"], w["band"]) == ("Taurus", "Gemini", "Good")
    assert body["profile"] == "sinhala"
    assert body["selectors"]["D13"] == [270, 1140]
    assert {x["rule"] for x in body["rules_not_applied"]} >= {"kari_naal"}
    assert body["lagna_not_clean_dates"] == []


def test_variants_reach_the_engine():
    r = post(variants={"house_rule": "strict"})
    assert r.status_code == 200, r.text
    assert r.json()["windows"] == []               # the benefic in the 8th now vetoes
    assert r.json()["selectors"]["D15"] == "strict"


def test_the_end_of_chaturmas_is_a_variant_of_the_wire():
    north = {"profile": "north", "start_date": "2026-11-21", "end_date": "2026-11-21",
             "partners": [
                 {"role": "bride", "birth_nakshatra": "Pushya", "moon_sign": "Cancer"},
                 {"role": "groom", "birth_nakshatra": "Revati", "moon_sign": "Pisces"}]}
    strict = post(**north, variants={"solar_months": "tamil"})
    assert strict.status_code == 200, strict.text
    assert strict.json()["windows"] == []
    assert strict.json()["selectors"]["D20"] == "dwadashi_sunrise"
    loose = post(**north, variants={"solar_months": "tamil", "chaturmas_end": "ekadashi_sunrise"})
    assert [w["lagna"] for w in loose.json()["windows"]] == ["Gemini"]
    assert post(variants={"chaturmas_end": "tulsi"}).status_code == 422


def test_a_window_to_the_end_of_the_date_is_served_as_24_00():
    r = post(start_date="2028-02-27", end_date="2028-02-27", profile="tamil",
             variants={"allowed_hours": {"start": "20:00", "end": "24:00"}},
             partners=[
                 {"role": "bride", "birth_nakshatra": "Pushya", "moon_sign": "Cancer"},
                 {"role": "groom", "birth_nakshatra": "Revati", "moon_sign": "Pisces"}])
    [w] = r.json()["windows"]
    assert (w["end"], w["core_end"]) == ("24:00", "24:00")


def test_allowed_hours_variant():
    r = post(variants={"allowed_hours": {"start": "04:30", "end": "12:00"}})
    assert r.status_code == 200, r.text
    assert r.json()["windows"] == [] and r.json()["selectors"]["D13"] == [270, 720]
    assert post(variants={"allowed_hours": {"start": "12:00", "end": "12:00"}}).status_code == 422
    assert post(variants={"allowed_hours": {"start": "25:00", "end": "26:00"}}).status_code == 422


def test_a_star_outside_its_moon_sign_is_422():
    partners = [dict(BASE["partners"][0], moon_sign="Gemini"), BASE["partners"][1]]
    r = post(partners=partners)
    assert r.status_code == 422 and "does not lie in" in r.text


def test_shape_validation_is_422():
    assert post(partners=BASE["partners"][:1]).status_code == 422
    assert post(partners=[dict(BASE["partners"][0], birth_nakshatra="Rohinee"),
                          BASE["partners"][1]]).status_code == 422
    assert post(venue_timezone="Mars/Olympus").status_code == 422
    assert post(start_date="2027-02-12", end_date="2027-02-11").status_code == 422
    assert post(start_date="2027-01-01", end_date="2028-06-01").status_code == 422
    assert post(profile="west").status_code == 422
    assert post(variants={"guard_minutes": 11}).status_code == 422
    assert post(step_seconds=30).status_code == 422
    raw = '{"venue_latitude": NaN' + __import__("json").dumps(BASE)[len('{"venue_latitude": 6.9271'):]
    assert client.post(ROUTE, content=raw,
                       headers={"Content-Type": "application/json"}).status_code == 422
    assert post(conventions={"node_model": "mean"}).status_code == 422


def test_the_sampling_step_is_whole_minutes_up_to_an_hour():
    """A step longer than the allowed hours sampled one minute of the day, or
    none, and answered 200 with no windows."""
    assert post(step_seconds=3600).status_code == 200
    assert post(step_seconds=3660).status_code == 422
    assert post(step_seconds=86400).status_code == 422
    assert post(step_seconds=90).status_code == 422


def test_the_saturday_durmuhurtam_is_a_variant_of_the_wire():
    r = post(variants={"durmuhurtam_saturday": "third"})
    assert r.status_code == 200, r.text
    assert r.json()["selectors"]["D21"] == "third"
    assert post().json()["selectors"]["D21"] == "both"
    assert post(variants={"durmuhurtam_saturday": "second"}).status_code == 422


def test_a_polar_venue_is_the_structured_limb_error():
    r = post(venue_latitude=75.0, venue_longitude=20.0, venue_timezone="Europe/Oslo",
             start_date="2027-06-21", end_date="2027-06-21")
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["code"] == "muhurat_limb_error"

