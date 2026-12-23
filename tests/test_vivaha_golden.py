"""Golden wedding (vivaha) muhurta checks: the fifteen worked examples of the
wedding-rules specification, pinned from the engine itself.

Each example names a venue, a civil instant (or day) and a verdict. The
verdicts and the boundary minutes come from the specification's own worked
examples, which were measured independently of this engine (a separate
script on the Moshier ephemeris) and cross-checked against published
panchanga cut-offs to within 2-3 minutes. Boundaries are therefore asserted
with a +/-3 minute tolerance, which holds under BOTH ephemeris runtimes this
repository tests (the Swiss data files and the Moshier fallback).

The couple is synthetic: a bride born under Rohini (Moon in Taurus) and a
groom born under Anuradha (Moon in Scorpio). No personal data.
"""
import pytest

from bphs_core import vivaha as vv

COLOMBO = vv.Venue(6.9271, 79.8612, 5.5, "Asia/Colombo")
LONDON = vv.Venue(51.5074, -0.1278, 0.0, "Europe/London")
CHENNAI = vv.Venue(13.0827, 80.2707, 5.5, "Asia/Kolkata")
COUPLE = (vv.Partner("bride", "Rohini", "Taurus"),
          vv.Partner("groom", "Anuradha", "Scorpio"))


def at(date_str, hhmm, venue=COLOMBO, **opts):
    return vv.evaluate_instant(venue, COUPLE, date_str, hhmm, vv.VivahaOptions(**opts))


def rules(verdict):
    return {v["rule"] for v in verdict["vetoes"]}


def details(verdict, rule):
    return [v["detail"] for v in verdict["vetoes"] if v["rule"] == rule]


def mins(hhmm):
    return int(hhmm[:2]) * 60 + int(hhmm[3:5])


def near(hhmm, expected, tol=3):
    return abs(mins(hhmm) - mins(expected)) <= tol


def first_minute(date_str, start, end, predicate, venue=COLOMBO, **opts):
    """The first minute in [start, end) at which predicate(verdict) holds. The
    specification's boundary minutes are the RULES' own edges, so they are read
    with no guard band."""
    for m in range(mins(start), mins(end)):
        v = at(date_str, f"{m // 60:02d}:{m % 60:02d}", venue, guard_minutes=0, **opts)
        if predicate(v):
            return f"{m // 60:02d}:{m % 60:02d}"
    raise AssertionError(f"predicate never held on {date_str} {start}-{end}")


@pytest.fixture(scope="module")
def ex1_scan():
    return vv.scan_vivaha(COLOMBO, COUPLE, "2027-02-11", "2027-02-11")


# 1 ------------------------------------------------------------------------
def test_ex1_only_the_taurus_lagna_survives_and_is_good(ex1_scan):
    wins = ex1_scan["windows"]
    assert wins, ex1_scan
    assert {w["lagna"] for w in wins} == {"Taurus"}
    best = wins[0]
    assert best["navamsa"] == "Gemini"
    assert best["band"] == "Good"
    assert near(best["core_start"], "13:12") and near(best["core_end"], "13:28")
    assert near(best["start"], "12:08") and near(best["end"], "13:52")
    assert any(a["rule"] == "benefic_in_8" and a["delta"] == -10
               for a in best["adjustments"])


def test_ex1_every_other_lagna_fails_on_its_house_rule():
    # Kumbha: Mars in the 7th; Meena: Saturn in the lagna; Mesha: Moon in the
    # 12th; Mithuna: Sun and Rahu in the 8th; Karka: Sun and Rahu in the 7th.
    cases = {"Aquarius": "malefic_in_7", "Pisces": "malefic_in_lagna",
             "Aries": "moon_in_dusthana", "Gemini": "malefic_in_8",
             "Cancer": "malefic_in_7"}
    seen = {}
    for m in range(mins("06:00"), mins("19:00"), 10):
        v = at("2027-02-11", f"{m // 60:02d}:{m % 60:02d}")
        lagna = v["limbs"]["lagna"]
        if lagna in cases and lagna not in seen:
            seen[lagna] = rules(v)
    for lagna, rule in cases.items():
        assert rule in seen[lagna], (lagna, seen.get(lagna))


# 2 ------------------------------------------------------------------------
def test_ex2_rahu_kalam_and_the_8th_house():
    v = at("2027-02-11", "14:30")
    assert v["limbs"]["lagna"] == "Gemini"
    assert {"rahu_kalam", "malefic_in_8"} <= rules(v)


# 3 ------------------------------------------------------------------------
def test_ex3_rikta_chaturthi_and_bride_pratyak():
    v = at("2027-02-10", "09:00")
    assert v["limbs"]["tithi_index"] == 4
    assert "rikta_tithi" in rules(v)
    assert "bride: Pratyak" in details(v, "tara_bala")


# 4 ------------------------------------------------------------------------
def test_ex4_tuesday_with_bride_janma():
    v = at("2027-01-19", "09:00")
    assert v["limbs"]["vara"] == "Tuesday"
    assert "tuesday" in rules(v)
    assert any(a["rule"] == "janma_tara" and a["delta"] == -10 for a in v["adjustments"])


# 5 ------------------------------------------------------------------------
def test_ex5_margazhi_in_every_profile():
    for profile in ("sinhala", "tamil", "north"):
        v = at("2027-01-09", "09:00", profile=profile)
        assert v["limbs"]["sun_sign"] == "Sagittarius"
        assert "solar_month" in rules(v), profile
    assert "groom: Pratyak" in details(at("2027-01-09", "09:00"), "tara_bala")


# 6 ------------------------------------------------------------------------
def test_ex6_pushya_is_not_a_wedding_star():
    v = at("2027-02-19", "09:00")
    assert v["limbs"]["nakshatra"] == "Pushya"
    assert "nakshatra" in rules(v)


# 7 ------------------------------------------------------------------------
def test_ex7_magha_pada_1_gandanta_then_the_couple_gate():
    early = at("2027-01-24", "10:10")
    assert (early["limbs"]["nakshatra"], early["limbs"]["pada"]) == ("Magha", 1)
    assert "gandanta_pada" in rules(early)
    late = at("2027-01-24", "10:30")
    assert "gandanta_pada" not in rules(late)
    assert {"bride: Naidhana", "groom: Vipat"} <= set(details(late, "tara_bala"))
    edge = first_minute("2027-01-24", "10:00", "10:40",
                        lambda v: "gandanta_pada" not in rules(v))
    assert near(edge, "10:18"), edge


# 8 ------------------------------------------------------------------------
def test_ex8_vishti_from_about_0744():
    assert "vishti" in rules(at("2027-05-23", "07:50"))
    before = at("2027-05-23", "07:30")
    assert "vishti" not in rules(before)
    assert {"bride: Naidhana", "groom: Vipat"} <= set(details(before, "tara_bala"))
    edge = first_minute("2027-05-23", "07:20", "08:10", lambda v: "vishti" in rules(v))
    assert near(edge, "07:44"), edge


# 9 ------------------------------------------------------------------------
def test_ex9_vyatipata_until_about_0906():
    assert "vyatipata_vaidhriti" in rules(at("2027-06-13", "09:00"))
    after = at("2027-06-13", "09:15")
    assert "vyatipata_vaidhriti" not in rules(after)
    assert any(a["rule"] == "janma_tara" for a in after["adjustments"])
    edge = first_minute("2027-06-13", "08:50", "09:30",
                        lambda v: "vyatipata_vaidhriti" not in rules(v))
    assert near(edge, "09:06"), edge


# 10 -----------------------------------------------------------------------
def test_ex10_panguni_splits_the_profiles():
    assert "solar_month" in rules(at("2027-03-15", "09:00", profile="north"))
    # Pisces is one of the four Sinhala kona months; Tamil practice leaves it open.
    assert "solar_month" in rules(at("2027-03-15", "09:00", profile="sinhala"))
    for profile in ("tamil", "tamil_jaffna"):
        assert "solar_month" not in rules(at("2027-03-15", "09:00", profile=profile))


# 11 -----------------------------------------------------------------------
def test_ex11_aadi_and_venus_combust():
    v = at("2027-07-30", "09:00", profile="tamil")
    assert {"solar_month", "combust"} <= rules(v)
    # Aadi is a Tamil closed month; no Sinhala source closes Cancer.
    assert "solar_month" not in rules(at("2027-07-30", "09:00"))
    assert any(d.startswith("Venus") for d in details(v, "combust"))


# 12 -----------------------------------------------------------------------
def test_ex12_adhika_jyeshtha_and_shravana():
    v = at("2026-06-05", "09:00")
    assert {"adhika_masa", "nakshatra"} <= rules(v)
    assert v["limbs"]["nakshatra"] == "Shravana"


# 13 -----------------------------------------------------------------------
_PANCHANGA_RULES = {"solar_month", "adhika_masa", "rikta_tithi", "amavasya",
                    "nakshatra", "gandanta_pada", "vyatipata_vaidhriti",
                    "prohibited_yoga", "vishti", "fixed_karana", "tuesday",
                    "dagdha_tithi", "hutashana", "combust"}


def test_ex13_a_clean_day_is_not_clean_for_this_couple():
    v = at("2027-06-21", "09:00", solar_months="tamil")
    assert not rules(v) & _PANCHANGA_RULES, rules(v)
    assert rules(at("2027-06-21", "09:00")) & _PANCHANGA_RULES == {"solar_month"}
    assert "bride: Moon in the 8th from the natal Moon" in details(v, "chandra_bala")
    assert "groom: Pratyak" in details(v, "tara_bala")
    assert vv.scan_vivaha(COLOMBO, COUPLE, "2027-06-21", "2027-06-21")["windows"] == []


# 14 -----------------------------------------------------------------------
def test_ex14_london_is_rikta_all_day_while_colombo_starts_on_tritiya():
    for hhmm in ("05:30", "09:00", "14:00", "18:30"):
        v = at("2027-05-09", hhmm, LONDON, profile="tamil")
        assert v["limbs"]["tithi_index"] == 4
        assert "rikta_tithi" in rules(v), hhmm
    assert at("2027-05-09", "06:30")["limbs"]["tithi_index"] == 3
    london = vv.scan_vivaha(LONDON, COUPLE, "2027-05-09", "2027-05-09",
                            vv.VivahaOptions(profile="tamil"))
    assert london["windows"] == []


# 15 -----------------------------------------------------------------------
def test_ex15_chennai_has_no_clean_morning_lagna_and_falls_back():
    morning = vv.VivahaOptions(profile="tamil", allowed_hours=(270, 720))
    out = vv.scan_vivaha(CHENNAI, COUPLE, "2027-12-09", "2027-12-09", morning)
    assert out["windows"] == []
    [fallback] = out["lagna_not_clean_dates"]
    assert fallback["date"] == "2027-12-09"
    assert fallback["status"] == "panchanga_pure_lagna_not_clean"
    assert fallback["band_cap"] == "Fair"
    assert {r["rule"] for r in fallback["reasons"]} & {
        "malefic_in_lagna", "malefic_in_7", "malefic_in_8"}
    v = at("2027-12-09", "08:00", CHENNAI, profile="tamil")
    assert v["limbs"]["lagna"] == "Sagittarius"
    assert "malefic_in_lagna" in rules(v)
    assert v["limbs"]["bride_tara"] == "Sadhana" and v["limbs"]["groom_tara"] == "Sampat"
