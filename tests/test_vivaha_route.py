"""POST /v1/muhurat/vivaha: the wedding muhurta scan over HTTP.

One venue (coordinates and IANA zone), a range of the venue's civil dates and
both partners by birth star and natal Moon sign. Validation answers 422 before
any computation; a day frame the engine cannot build (a polar day) is the
structured muhurat_limb_error 422. Synthetic couple, no personal data.
"""
import pytest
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
    """An hour is the longest: a longer one would sample a day too thinly to be
    worth its answer."""
    assert post(step_seconds=3660).status_code == 422
    assert post(step_seconds=86400).status_code == 422
    assert post(step_seconds=90).status_code == 422


@pytest.mark.parametrize("step_seconds", [60, 1800, 2400, 3600])
def test_a_step_longer_than_the_allowed_hours_still_answers(step_seconds):
    """12:10 to 12:50 holds no multiple of an hour: nothing was sampled and the
    request was answered 200 with no windows."""
    r = post(step_seconds=step_seconds,
             variants={"allowed_hours": {"start": "12:10", "end": "12:50"}})
    assert r.status_code == 200, r.text
    [w] = r.json()["windows"]
    assert (w["start"], w["end"], w["band"]) == ("12:10", "12:50", "Good")


# The guard band of a date's first or last minute reaches the far side of a sunrise
# that falls within minutes of midnight, into the vaara of the next date or of the
# one before the last.
ANADYR = "Asia/Anadyr"


def _near_midnight(lat, lon, zone, day, star, sign, **variants):
    return post(venue_latitude=lat, venue_longitude=lon, venue_timezone=zone,
                start_date=day, end_date=day, profile="north", variants=variants,
                partners=[{"role": role, "birth_nakshatra": star, "moon_sign": sign}
                          for role in ("bride", "groom")])


def test_a_sunrise_within_the_guard_of_midnight_is_answered():
    """Each was a 500: the scan had not computed the day its guard reads."""
    # Chukotka: sunrise 00:05 on the 20th, and a guard of ten minutes.
    r = _near_midnight(66.16, -169.83, ANADYR, "2026-06-19", "Ashwini", "Aries",
                       guard_minutes=10)
    assert r.status_code == 200, r.text
    # Dhaka on UTC, six hours behind its Sun: sunrise 00:02 on the 24th.
    r = _near_midnight(23.81, 90.41, "UTC", "2030-03-23", "Mrigashira", "Taurus",
                       solar_months="tamil")
    assert r.status_code == 200, r.text
    [w] = r.json()["windows"]
    assert (w["date"], w["start"], w["end"]) == ("2030-03-23", "20:45", "20:52")


@pytest.mark.parametrize("args, odd_date", [
    # Sunrise 00:01 on the 18th: its vaara ends on the 19th, which holds two sunrises.
    ((66.30, -170.30, ANADYR, "2038-06-17", "Ashwini", "Aries"), "2038-06-19"),
    # Sunrise 23:58 on the 26th: before it lies the vaara of the 25th's second sunrise.
    ((23.81, 90.41, "UTC", "2028-03-27", "Rohini", "Taurus"), "2028-03-25"),
])
def test_a_guard_that_reaches_a_date_without_a_vaara_names_that_date(args, odd_date):
    """The guard cannot be read there, and an unread veto is never a pass. The
    first was a 500; the second blamed the panchaka of a date that has one."""
    r = _near_midnight(*args, solar_months="tamil")
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert (detail["code"], detail["limb"], detail["target_date"]) == (
        "muhurat_limb_error", "sunrise", odd_date)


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

