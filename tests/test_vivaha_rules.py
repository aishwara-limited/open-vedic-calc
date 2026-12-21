"""Wedding (vivaha) muhurta: every rule, every disagreement selector, and the
window ranking -- each pinned at a real instant the engine computes.

The instants were located by sweeping Colombo over 2027 with the engine and
are asserted here by RULE and by the limb that justifies it (the tithi and
weekday of a weekday-tithi dosha, the house of a house rule), so a rule that
stops firing, or fires for the wrong reason, reds. Every pin holds under both
ephemeris runtimes (none sits within minutes of a limb boundary).

The couple is synthetic: bride Rohini / Moon in Taurus, groom Anuradha / Moon
in Scorpio.
"""
from datetime import date

import pytest

from bphs_core import muhurat
from bphs_core import vivaha as vv

COLOMBO = vv.Venue(6.9271, 79.8612, 5.5, "Asia/Colombo")
CHENNAI = vv.Venue(13.0827, 80.2707, 5.5, "Asia/Kolkata")
COUPLE = (vv.Partner("bride", "Rohini", "Taurus"),
          vv.Partner("groom", "Anuradha", "Scorpio"))


def at(date_str, hhmm, venue=COLOMBO, partners=COUPLE, **opts):
    return vv.evaluate_instant(venue, partners, date_str, hhmm, vv.VivahaOptions(**opts))


def rules(v):
    return {x["rule"] for x in v["vetoes"]}


def adjusted(v, rule):
    return [x["delta"] for x in v["adjustments"] if x["rule"] == rule]


def details(v, rule):
    return [x["detail"] for x in v["vetoes"] if x["rule"] == rule]


# ---------------------------------------------------------------------------
# Tithi and weekday
# ---------------------------------------------------------------------------

def test_amavasya_is_vetoed():
    v = at("2027-01-07", "08:14")
    assert v["limbs"]["tithi_index"] == 30
    assert "amavasya" in rules(v)


def test_dagdha_tithi_sunday_dwadashi():
    v = at("2027-01-03", "17:56")
    assert (v["limbs"]["vara"], v["limbs"]["tithi"]) == ("Sunday", "Krishna Dwadashi")
    assert "dagdha_tithi" in rules(v)


def test_dagdha_tithi_thursday_shashthi_and_not_hutashana():
    v = at("2027-01-14", "11:28")
    assert (v["limbs"]["vara"], v["limbs"]["tithi"]) == ("Thursday", "Shukla Shashthi")
    assert "dagdha_tithi" in rules(v)
    assert "hutashana" not in rules(v)          # Thursday's Hutashana is the 9th


def test_hutashana_friday_dashami_and_not_dagdha():
    v = at("2027-01-01", "14:42")
    assert (v["limbs"]["vara"], v["limbs"]["tithi"]) == ("Friday", "Krishna Dashami")
    assert "hutashana" in rules(v)
    assert "dagdha_tithi" not in rules(v)        # Friday's Dagdha is the 8th


def test_purnima_vetoed_for_sinhala_only_by_default():
    assert "purnima" in rules(at("2027-01-22", "08:14"))
    assert "purnima" not in rules(at("2027-01-22", "08:14", profile="tamil"))


def test_ashtami_penalised_by_default_and_vetoed_for_tamil():
    sinhala = at("2027-01-15", "14:42")
    assert sinhala["limbs"]["tithi"] == "Shukla Ashtami"
    assert "ashtami" not in rules(sinhala) and adjusted(sinhala, "ashtami") == [-10]
    assert "ashtami" in rules(at("2027-01-15", "14:42", profile="tamil"))


def test_pratipada_penalty_and_shukla_bonus_by_profile():
    v = at("2027-01-08", "08:14")
    assert v["limbs"]["tithi_index"] == 1
    assert adjusted(v, "pratipada") == [-5]
    assert adjusted(v, "shukla_paksha") == [5]
    assert adjusted(at("2027-01-08", "08:14", profile="tamil"), "shukla_paksha") == [8]


def test_tithi_gandanta_penalty_in_the_first_ghati_of_ekadashi():
    v = at("2027-01-02", "14:42")
    assert v["limbs"]["tithi"] == "Krishna Ekadashi"
    assert adjusted(v, "tithi_gandanta") == [-10]


def test_weekday_bonus_and_saturday_penalty():
    assert adjusted(at("2027-01-01", "14:42"), "vara") == [5]       # Friday
    assert adjusted(at("2027-01-02", "14:42"), "vara") == [-5]      # Saturday


# ---------------------------------------------------------------------------
# Nakshatra, yoga, karana
# ---------------------------------------------------------------------------

def test_sthira_star_earns_more_than_another_wedding_star():
    sthira = at("2027-01-14", "11:28")          # Uttara Bhadrapada
    other = at("2027-01-06", "13:05")           # Mula pada 2
    assert sthira["limbs"]["nakshatra"] == "Uttara Bhadrapada"
    assert adjusted(sthira, "nakshatra") == [10]
    assert (other["limbs"]["nakshatra"], other["limbs"]["pada"]) == ("Mula", 2)
    assert adjusted(other, "nakshatra") == [5] and "gandanta_pada" not in rules(other)


def test_prohibited_yoga_is_vetoed():
    v = at("2027-01-03", "17:56")
    assert v["limbs"]["yoga"] == "Shula"
    assert "prohibited_yoga" in rules(v)


def test_vaidhriti_family_and_vishti_and_the_fixed_karana():
    v = at("2027-01-12", "06:37")
    assert v["limbs"]["yoga"] == "Vyatipata" and "vyatipata_vaidhriti" in rules(v)
    assert v["limbs"]["karana"] == "Vishti" and "vishti" in rules(v)
    k = at("2027-01-06", "13:05")
    assert k["limbs"]["karana"] == "Shakuni" and "fixed_karana" in rules(k)
    assert "fixed_karana" in rules(at("2027-01-07", "08:14"))       # Chatushpada


def test_parigha_is_a_penalty_not_a_veto():
    v = at("2027-01-14", "11:28")
    assert v["limbs"]["yoga"] == "Parigha"
    assert adjusted(v, "avoided_yoga") == [-10]
    assert not rules(v) & {"vyatipata_vaidhriti", "prohibited_yoga"}


# ---------------------------------------------------------------------------
# Day-frame windows (and the D11 guard band)
# ---------------------------------------------------------------------------

def test_every_day_frame_window_vetoes():
    assert "rahu_kalam" in rules(at("2027-01-06", "13:05"))
    assert "varjyam" in rules(at("2027-01-06", "13:05"))
    assert "yamagandam" in rules(at("2027-01-01", "16:19"))
    assert "gulika_kalam" in rules(at("2027-01-01", "08:14"))
    assert "durmuhurtam" in rules(at("2027-01-01", "13:05"))


def _hhmm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def test_guard_band_vetoes_the_minutes_just_outside_rahu_kalam():
    # The first minute of Rahu kalam on 2027-02-11 at Colombo, with no guard.
    opens = next(m for m in range(13 * 60 + 40, 14 * 60 + 10)
                 if "rahu_kalam" in rules(at("2027-02-11", _hhmm(m), guard_minutes=0)))
    assert abs(opens - (13 * 60 + 54)) <= 3            # the specification's 13:54
    guarded = at("2027-02-11", _hhmm(opens - 2))
    assert [x["disagreement"] for x in guarded["vetoes"]
            if x["rule"] == "rahu_kalam"] == ["D11"]
    assert "rahu_kalam" not in rules(at("2027-02-11", _hhmm(opens - 3)))
    assert [x["disagreement"] for x in at("2027-02-11", _hhmm(opens))["vetoes"]
            if x["rule"] == "rahu_kalam"] == [None]


# ---------------------------------------------------------------------------
# Day flags, sun, combustion
# ---------------------------------------------------------------------------

def test_visible_eclipse_day_is_vetoed_and_its_neighbours_penalised():
    assert "eclipse" in rules(at("2027-02-21", "08:14"))
    near = at("2027-02-18", "08:14")
    assert "eclipse" not in rules(near) and adjusted(near, "eclipse_vedha") == [-10]
    assert "eclipse_vedha" in rules(at("2027-02-18", "08:14", eclipse_vedha="veto"))
    assert adjusted(at("2027-02-18", "08:14", eclipse_vedha="off"), "eclipse_vedha") == []


def test_sankranti_vetoes_within_twelve_hours_of_the_ingress():
    assert "sankranti" in rules(at("2027-01-14", "11:28"))
    assert "sankranti" not in rules(at("2027-01-12", "11:28"))


def test_sankranti_detector_against_the_sun_itself():
    from bphs_core import utils
    jd = vv._Context(COLOMBO, COUPLE, vv.VivahaOptions(), date(2027, 1, 14),
                     date(2027, 1, 14)).jd(date(2027, 1, 14), 11 * 60 + 28)
    signs = {int(utils.graha_sidereal_longitude(jd + k, "Sun") // 30) for k in (-0.5, 0.5)}
    assert len(signs) == 2 and vv.sankranti_within_12h(jd)
    assert not vv.sankranti_within_12h(jd - 2)


def test_venus_combust_and_the_buffer_variant():
    v = at("2027-07-07", "08:14")
    assert any(d.startswith("Venus") for d in details(v, "combust"))
    # Three days earlier Venus is outside its orb; a 5-day buffer (D8) vetoes it.
    early = at("2027-07-04", "08:14")
    assert "combust" not in rules(early) and "combust_buffer" not in rules(early)
    assert "combust_buffer" in rules(at("2027-07-04", "08:14", combustion_buffer_days=5))


def test_combustion_reads_the_separation_and_the_retrograde_orb():
    import swisseph as swe
    jd = swe.julday(2027, 7, 30, 3.5)                   # 09:00 at Colombo
    combust, sep = vv.combustion(jd, "Venus")
    assert combust and sep < 8.0
    assert vv.combustion(jd, "Jupiter")[0] is False


def test_a_retrograde_venus_takes_the_narrower_orb():
    import swisseph as swe

    from bphs_core import utils
    jd = swe.julday(2026, 10, 18, 3.5)                  # 09:00 at Colombo
    ahead = utils.graha_sidereal_longitude(jd + 1 / 48, "Venus")
    behind = utils.graha_sidereal_longitude(jd - 1 / 48, "Venus")
    assert ((ahead - behind + 540) % 360) - 180 < 0     # retrograde
    combust, sep = vv.combustion(jd, "Venus")
    assert 8.0 < sep < 10.0 and combust is False        # inside 10, outside 8
    assert "combust" not in rules(at("2026-10-18", "09:00"))


def test_adhika_masa_is_vetoed():
    assert "adhika_masa" in rules(at("2026-06-05", "09:00"))
    assert "adhika_masa" not in rules(at("2026-07-10", "09:00"))


# ---------------------------------------------------------------------------
# The couple
# ---------------------------------------------------------------------------

def test_tara_of_counts_from_the_birth_star():
    assert vv.tara_of(4, 4) == "Janma"
    assert vv.tara_of(5, 4) == "Sampat"
    assert vv.tara_of(6, 4) == "Vipat"
    assert vv.tara_of(3, 4) == "Paramitra"            # 27th from the birth star
    assert vv.tara_of(13, 4) == "Janma"               # 10th: the second cycle
    assert vv.tara_of(10, 4) == "Naidhana"            # Magha from Rohini
    assert vv.tara_of(10, 17) == "Vipat"              # Magha from Anuradha


def test_favourable_taras_earn_their_bonus():
    best = at("2027-02-11", "13:20")
    assert (best["limbs"]["bride_tara"], best["limbs"]["groom_tara"]) == ("Sadhana", "Sampat")
    assert adjusted(best, "tara_bala") == [5, 5]
    mild = at("2027-01-07", "08:14")
    assert adjusted(mild, "tara_bala") == [3, 3]


def test_chandra_house_counts_from_the_natal_moon():
    assert vv.chandra_house("Sagittarius", "Taurus") == 8
    assert vv.chandra_house("Taurus", "Taurus") == 1
    assert vv.chandra_house("Aries", "Taurus") == 12


def test_both_partners_are_gated_separately():
    v = at("2027-01-06", "13:05")
    assert {"bride: Naidhana", "groom: Vipat"} <= set(details(v, "tara_bala"))
    assert "bride: Moon in the 8th from the natal Moon" in details(v, "chandra_bala")
    swapped = at("2027-01-06", "13:05", partners=(
        vv.Partner("bride", "Rohini", "Taurus"), vv.Partner("groom", "Rohini", "Taurus")))
    assert details(swapped, "tara_bala") == ["bride: Naidhana", "groom: Naidhana"]


# ---------------------------------------------------------------------------
# Lagna
# ---------------------------------------------------------------------------

def test_lagna_class_table():
    o = vv.VivahaOptions()
    assert [vv.lagna_class(s, 10.0, o) for s in ("Gemini", "Virgo", "Libra")] == ["best"] * 3
    assert [vv.lagna_class(s, 10.0, o) for s in (
        "Taurus", "Cancer", "Sagittarius", "Pisces")] == ["good"] * 4
    assert [vv.lagna_class(s, 10.0, o) for s in (
        "Aries", "Leo", "Scorpio", "Capricorn", "Aquarius")] == ["avoid"] * 5


def test_avoided_lagna_and_navamsa_both_veto():
    v = at("2027-01-01", "08:14")
    assert (v["limbs"]["lagna"], v["limbs"]["navamsa"]) == ("Capricorn", "Aries")
    assert "lagna_class" in rules(v)


def test_a_best_navamsa_redeems_an_avoided_lagna():
    v = at("2027-01-07", "08:14")
    assert (v["limbs"]["lagna"], v["limbs"]["navamsa"]) == ("Capricorn", "Gemini")
    assert "lagna_class" not in rules(v) and adjusted(v, "lagna_class") == [15]


def test_vargottama_bonus():
    v = at("2027-01-12", "06:37")
    assert v["limbs"]["lagna"] == v["limbs"]["navamsa"] == "Sagittarius"
    assert adjusted(v, "vargottama") == [8]


def test_lagna_gandanta():
    assert "lagna_gandanta" in rules(at("2027-01-02", "05:00"))      # Scorpio 27 deg
    assert "lagna_gandanta" in rules(at("2027-02-19", "17:56"))      # Leo 0.7 deg


def test_house_rules():
    a = at("2027-01-03", "17:56")
    assert a["limbs"]["houses"]["Venus"] == 6 and "venus_in_6" in rules(a)
    assert "malefic_in_7" in rules(a) and "malefic_in_8" in rules(a)
    assert "moon_in_dusthana" in rules(a)
    b = at("2027-01-07", "08:14")
    assert b["limbs"]["houses"]["Rahu"] == 1 and "malefic_in_lagna" in rules(b)
    c = at("2027-01-01", "09:51")
    assert c["limbs"]["houses"]["Rahu"] == 12 and c["limbs"]["houses"]["Saturn"] == 2
    assert "papa_kartari" in rules(c)
    d = at("2027-02-19", "17:56")
    assert d["limbs"]["houses"]["Rahu"] == 6 and d["limbs"]["houses"]["Saturn"] == 8
    assert "papa_kartari_7th" in rules(d)


def test_benefic_in_7th_or_8th_is_a_penalty_and_strict_makes_it_a_veto():
    v = at("2027-01-02", "14:42")
    assert adjusted(v, "benefic_in_7") == [-10] and adjusted(v, "benefic_in_8") == [-10]
    strict = at("2027-01-02", "14:42", house_rule="strict")
    assert {"benefic_in_7", "benefic_in_8"} <= rules(strict)


def test_moon_in_lagna_penalty_and_benefic_aspect_bonus():
    v = at("2027-01-14", "11:28")
    assert v["limbs"]["houses"]["Moon"] == 1 and adjusted(v, "moon_in_lagna") == [-5]
    w = at("2027-01-01", "14:42")
    assert w["limbs"]["houses"]["Jupiter"] == 5 and adjusted(w, "benefic_on_lagna") == [10]


def test_ashtama_lagna_from_natal_moon_and_from_natal_lagna():
    v = at("2027-01-03", "17:56")                     # Gemini, 8th from Scorpio
    assert "groom: 8th from natal Scorpio" in details(v, "ashtama_lagna")
    with_lagna = at("2027-02-11", "13:20", partners=(
        vv.Partner("bride", "Rohini", "Taurus", lagna_sign="Libra"),
        vv.Partner("groom", "Anuradha", "Scorpio")))
    assert with_lagna["limbs"]["lagna"] == "Taurus"
    assert "bride: 8th from natal Libra" in details(with_lagna, "ashtama_lagna")


def test_panchaka_penalty_for_sinhala_and_mrityu_veto_for_tamil():
    s = at("2027-01-01", "14:42")
    assert s["limbs"]["panchaka"] == "Mrityu"
    assert "panchaka" not in rules(s) and adjusted(s, "panchaka") == [-10]
    assert "panchaka" in rules(at("2027-01-01", "14:42", profile="tamil"))
    assert adjusted(at("2027-01-01", "14:42", panchaka="off"), "panchaka") == []


# ---------------------------------------------------------------------------
# Every disagreement selector reaches its rule
# ---------------------------------------------------------------------------

def test_d1_limbs_at_sunrise():
    assert "vishti" in rules(at("2027-05-23", "07:50"))
    assert "vishti" not in rules(at("2027-05-23", "07:50", limb_reference="sunrise"))


def test_d2_rikta_as_a_penalty():
    v = at("2027-02-10", "09:00", rikta="penalty")
    assert "rikta_tithi" not in rules(v) and adjusted(v, "rikta_tithi") == [-10]


def test_d3_solar_month_table_override():
    assert "solar_month" in rules(at("2027-03-15", "09:00", solar_months="north"))
    assert "solar_month" not in rules(at("2027-03-15", "09:00", profile="north",
                                         solar_months="tamil"))


def test_d4_purnima_override():
    assert "purnima" in rules(at("2027-01-22", "08:14", profile="tamil", purnima="veto"))
    assert "purnima" not in rules(at("2027-01-22", "08:14", purnima="allow"))


def test_d5_tuesday_as_a_penalty():
    v = at("2027-01-19", "09:00", tuesday="penalty")
    assert "tuesday" not in rules(v) and adjusted(v, "tuesday") == [-10]


def test_d6_navami_vetoed_for_tamil_even_when_rikta_is_a_penalty():
    v = at("2027-01-01", "08:14", profile="tamil", rikta="penalty")
    assert v["limbs"]["tithi"] == "Krishna Navami" and "navami" in rules(v)
    assert "ashtami" in rules(at("2027-01-15", "14:42", ashtami_navami="veto"))


def test_d7_moderate_stars():
    v = at("2027-01-01", "14:42")
    assert v["limbs"]["nakshatra"] == "Chitra"
    assert [x["disagreement"] for x in v["vetoes"] if x["rule"] == "nakshatra"] == ["D7"]
    assert "nakshatra" not in rules(at("2027-01-01", "14:42", moderate_nakshatras="allow"))
    # Pushya is not a moderate star: the variant does not admit it.
    assert "nakshatra" in rules(at("2027-02-19", "09:00", moderate_nakshatras="allow"))


def test_d10_vishti_residence():
    libra = at("2027-01-02", "05:00", vishti="residence")
    assert "vishti" not in rules(libra)                       # Moon in Libra: not on earth
    aquarius = at("2027-01-12", "06:37", vishti="residence")
    assert "vishti" in rules(aquarius)                        # Moon in Aquarius: on earth


def test_d16_janma_as_a_veto():
    assert "bride: Janma" in details(at("2027-01-19", "09:00", janma_tara="veto"), "tara_bala")


def test_d17_chandra_2_5_9_in_shukla():
    paksha = at("2027-02-11", "13:20")
    assert "groom: house 5 in Shukla paksha" in [
        x["detail"] for x in paksha["adjustments"] if x["rule"] == "chandra_bala"]
    neutral = at("2027-02-11", "13:20", chandra_259="neutral")
    assert len(adjusted(neutral, "chandra_bala")) == len(adjusted(paksha, "chandra_bala")) - 1


def test_d18_sagittarius_first_half():
    v = at("2027-12-09", "08:30", CHENNAI, profile="tamil")
    assert v["limbs"]["lagna"] == "Sagittarius" and v["limbs"]["lagna_degree"] >= 15.0
    assert v["limbs"]["lagna_class"] == "good"
    w = at("2027-12-09", "08:30", CHENNAI, profile="tamil", dhanu_lagna="first_half")
    assert w["limbs"]["lagna_class"] == "avoid"


def test_d19_alternate_lagna_list():
    o = vv.VivahaOptions(lagna_list="alternate")
    assert vv.lagna_class("Gemini", 5.0, o) == "avoid"
    assert vv.lagna_class("Libra", 5.0, o) == "best"
    assert at("2027-02-11", "14:30", lagna_list="alternate")["limbs"]["lagna_class"] == "avoid"


def test_selectors_name_every_disagreement_but_the_display_only_one():
    sel = vv.VivahaOptions().selectors()
    assert sorted(sel, key=lambda k: int(k[1:])) == [
        f"D{i}" for i in range(1, 20) if i != 14]
    assert sel["D13"] == [270, 1140]
    assert vv.VivahaOptions(profile="north").selectors()["D13"] == [0, 1440]


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------

def test_signs_of_nakshatra():
    assert vv.signs_of_nakshatra("Ashwini") == ("Aries",)
    assert vv.signs_of_nakshatra("Krittika") == ("Aries", "Taurus")
    assert vv.signs_of_nakshatra("Revati") == ("Pisces",)


def test_partner_validation():
    with pytest.raises(ValueError, match="does not lie in"):
        vv.Partner("bride", "Rohini", "Gemini")
    with pytest.raises(ValueError):
        vv.Partner("bride", "Rohinee", "Taurus")
    with pytest.raises(ValueError):
        vv.Partner("spouse", "Rohini", "Taurus")
    with pytest.raises(ValueError):
        vv.Partner("bride", "Rohini", "Taurus", lagna_sign="Ophiuchus")
    vv.Partner("groom", "Krittika", "Aries")


def test_options_validation():
    with pytest.raises(ValueError):
        vv.VivahaOptions(profile="west")
    with pytest.raises(ValueError):
        vv.VivahaOptions(guard_minutes=11)
    with pytest.raises(ValueError):
        vv.VivahaOptions(combustion_buffer_days=16)
    with pytest.raises(ValueError):
        vv.VivahaOptions(allowed_hours=(600, 600))


def test_exactly_two_partners():
    with pytest.raises(ValueError, match="exactly two"):
        vv.scan_vivaha(COLOMBO, COUPLE[:1], "2027-02-11", "2027-02-11")


# ---------------------------------------------------------------------------
# Bands, cores and ranking
# ---------------------------------------------------------------------------

def _verdict(*deltas, vetoed=False):
    v = vv.Verdict("2027-01-01 10:00")
    for d in deltas:
        v.adjust("x", d, "")
    if vetoed:
        v.veto("y", "")
    return v


def test_bands():
    assert _verdict(30).band() == "Excellent"
    assert _verdict(40, -10).band() == "Good"            # a penalty above 5 caps it
    assert _verdict(35, -5).band() == "Excellent"
    assert _verdict(15).band() == "Good"
    assert _verdict(0).band() == "Fair"
    assert _verdict(-1).band() is None
    assert _verdict(30, vetoed=True).band() is None
    assert _verdict(80).score == 100 and _verdict(-80).score == 0


def _sample(m, lagna, nav, nav_cls, score, t=5):
    v = _verdict(score - 50)
    v.limbs.update({"lagna": lagna, "navamsa": nav, "navamsa_class": nav_cls,
                    "tithi_index": t})
    return (m, v)


def test_core_is_the_longest_best_navamsa_run():
    run = [_sample(600 + i, "Taurus", nav, cls, 70) for i, (nav, cls) in enumerate(
        [("Gemini", "best")] * 3 + [("Cancer", "good")] * 10 + [("Libra", "best")] * 5)]
    windows = vv._windows_for_day(run, 1)
    assert len(windows) == 1
    assert (windows[0]["core_start"], windows[0]["core_end"]) == ("10:13", "10:18")
    assert (windows[0]["start"], windows[0]["end"]) == ("10:00", "10:18")


def test_core_falls_back_to_the_best_scoring_navamsa_run():
    run = ([_sample(600 + i, "Aries", "Cancer", "good", 60) for i in range(5)]
           + [_sample(605 + i, "Aries", "Pisces", "good", 72) for i in range(3)])
    [w] = vv._windows_for_day(run, 1)
    assert (w["core_start"], w["navamsa"], w["core_score"]) == ("10:05", "Pisces", 72)


def test_windows_split_on_a_lagna_change_and_on_a_veto():
    run = ([_sample(600 + i, "Aries", "Libra", "best", 70) for i in range(3)]
           + [_sample(603 + i, "Taurus", "Libra", "best", 70) for i in range(3)])
    run[1][1].veto("z", "")
    assert [(w["start"], w["end"]) for w in vv._windows_for_day(run, 1)] == [
        ("10:00", "10:01"), ("10:02", "10:03"), ("10:03", "10:06")]


def _w(day, core_mid, band="Good", score=70, minutes=20, shukla=True):
    return {"date": day, "core_mid": core_mid, "core_start": f"{core_mid // 60:02d}:00",
            "band": band, "core_score": score, "core_minutes": minutes, "shukla": shukla}


def test_select_windows_three_dates_two_each_sixty_minutes_apart():
    ws = [_w("2027-02-01", 600, score=90), _w("2027-02-01", 630, score=89),
          _w("2027-02-01", 700, score=88), _w("2027-02-01", 800, score=87),
          _w("2027-02-02", 600, score=80), _w("2027-02-03", 600, score=79),
          _w("2027-02-04", 600, score=78)]
    out = vv.select_windows(ws, vv.VivahaOptions())
    assert [(w["date"], w["core_mid"]) for w in out] == [
        ("2027-02-01", 600), ("2027-02-01", 700), ("2027-02-02", 600), ("2027-02-03", 600)]


def test_rank_band_then_score_then_core_length_then_paksha_then_date():
    a = _w("2027-02-05", 600, band="Excellent", score=80)
    b = _w("2027-02-01", 600, band="Good", score=95)
    assert vv.select_windows([b, a], vv.VivahaOptions())[0] is a
    short = _w("2027-02-01", 600, minutes=8)
    long_ = _w("2027-02-02", 600, minutes=12)
    assert vv.select_windows([short, long_], vv.VivahaOptions())[0] is long_
    krishna = _w("2027-02-01", 600, shukla=False)
    shukla = _w("2027-02-02", 600, shukla=True)
    assert vv.select_windows([krishna, shukla], vv.VivahaOptions(profile="tamil"))[0] is shukla
    assert vv.select_windows([krishna, shukla], vv.VivahaOptions())[0] is krishna


def test_an_exact_tie_goes_to_the_earlier_date_then_time():
    late = _w("2027-02-09", 600)
    early = _w("2027-02-02", 700)
    earlier_time = _w("2027-02-02", 600)
    out = vv.select_windows([late, early, earlier_time], vv.VivahaOptions())
    assert out[0] is earlier_time and out[-1] is late


# ---------------------------------------------------------------------------
# Boundaries: day, month, polar; determinism
# ---------------------------------------------------------------------------

def test_a_pre_dawn_minute_belongs_to_the_previous_vaara():
    # Wednesday 2027-01-13 at 03:00 is still Tuesday's vaara (sunrise to sunrise).
    v = at("2027-01-13", "03:00", profile="north")
    assert v["limbs"]["vara"] == "Tuesday" and "tuesday" in rules(v)
    assert at("2027-01-13", "09:00", profile="north")["limbs"]["vara"] == "Wednesday"


def test_a_scan_across_a_month_boundary_is_deterministic():
    one = vv.scan_vivaha(COLOMBO, COUPLE, "2027-01-31", "2027-02-01")
    two = vv.scan_vivaha(COLOMBO, COUPLE, "2027-01-31", "2027-02-01")
    assert one == two
    assert all(w["date"] in ("2027-01-31", "2027-02-01") for w in one["windows"])


def test_a_polar_venue_fails_closed():
    oslo_north = vv.Venue(75.0, 20.0, 2.0, "Europe/Oslo")
    with pytest.raises(muhurat.MuhurtaLimbError):
        vv.scan_vivaha(oslo_north, COUPLE, "2027-06-21", "2027-06-21")


def test_every_result_says_what_it_did_not_check():
    out = vv.scan_vivaha(COLOMBO, COUPLE, "2027-02-11", "2027-02-11")
    assert {r["rule"] for r in out["rules_not_applied"]} >= {"kari_naal", "kshaya_masa"}
    assert out["profile"] == "sinhala" and out["selectors"]["D2"] == "veto"


# ---------------------------------------------------------------------------
# Muhurta bonuses and the profiles' time preference
# ---------------------------------------------------------------------------

def test_abhijit_and_the_morning_preference():
    noon = at("2027-02-11", "12:20")
    assert adjusted(noon, "abhijit") == [5] and adjusted(noon, "time_preference") == []
    morning = at("2027-01-07", "08:14")
    assert adjusted(morning, "time_preference") == [5]


def test_the_north_prefers_godhuli_and_the_evening():
    dusk = at("2027-02-11", "18:24", profile="north")      # Godhuli 18:06-18:30, sunset 18:17
    assert adjusted(dusk, "godhuli") == [5] and adjusted(dusk, "time_preference") == [5]
    afternoon = at("2027-02-11", "17:00", profile="north")
    assert adjusted(afternoon, "godhuli") == [] and adjusted(afternoon, "time_preference") == []
    assert adjusted(at("2027-02-11", "18:24"), "godhuli") == []


def test_a_benefic_lagna_lord_well_placed():
    v = at("2027-02-11", "17:00", profile="north")
    assert v["limbs"]["lagna"] == "Cancer" and v["limbs"]["houses"]["Moon"] == 9
    assert adjusted(v, "lagna_lord") == [5]


# ---------------------------------------------------------------------------
# A coarse step never serves a vetoed minute: window edges are exact
# ---------------------------------------------------------------------------
# step_seconds is a sampling step, not a resolution. Every window served at any
# step must be one the minute-by-minute scan serves, edges and core included,
# so a window can never run past a veto that begins between two samples.

def _edges(w):
    return (w["start"], w["end"], w["core_start"], w["core_end"], w["core_minutes"])


def _mins(hhmm):
    return int(hhmm[:2]) * 60 + int(hhmm[3:5])


@pytest.fixture(scope="module")
def feb11_by_minute():
    return vv.scan_vivaha(COLOMBO, COUPLE, "2027-02-11", "2027-02-11", step_seconds=60)


def test_minute_windows_end_exactly_where_a_veto_begins(feb11_by_minute):
    """Each served window's first and last minute are clean, and the minute
    before it and the minute it ends on are vetoed or carry another lagna."""
    assert feb11_by_minute["windows"]
    for w in feb11_by_minute["windows"]:
        first, end = _mins(w["start"]), _mins(w["end"])
        for m in (first, end - 1):
            v = at("2027-02-11", _hhmm(m))
            assert not v["vetoed"] and v["limbs"]["lagna"] == w["lagna"], (w, _hhmm(m))
        for m in (first - 1, end):
            v = at("2027-02-11", _hhmm(m))
            assert v["vetoed"] or v["limbs"]["lagna"] != w["lagna"], (w, _hhmm(m))
    # The Taurus window of 2027-02-11 ends where Rahu kalam's guard band begins.
    [taurus] = [w for w in feb11_by_minute["windows"] if w["lagna"] == "Taurus"]
    assert "rahu_kalam" in rules(at("2027-02-11", taurus["end"]))


@pytest.mark.parametrize("step", [60, 600, 1800, 3600])
def test_a_coarse_step_serves_only_minute_exact_windows(step, feb11_by_minute):
    out = vv.scan_vivaha(COLOMBO, COUPLE, "2027-02-11", "2027-02-11", step_seconds=step)
    assert out["windows"], step
    exact = {_edges(w) for w in feb11_by_minute["windows"]}
    for w in out["windows"]:
        assert _edges(w) in exact, (step, w)


# ---------------------------------------------------------------------------
# The guard band (D11) widens EVERY veto edge, across sunrise too
# ---------------------------------------------------------------------------

def _first_vetoed(date_str, lo, hi, rule, **opts):
    return next(m for m in range(lo, hi)
                if rule in rules(at(date_str, _hhmm(m), guard_minutes=0, **opts)))


def _guarded_by(v, rule):
    return [x["disagreement"] for x in v["vetoes"] if x["rule"] == rule]


def test_the_guard_reaches_back_across_sunrise():
    # Saturday 2027-02-13: Gulika kalam opens at sunrise. The two minutes before
    # it belong to Friday's vaara, whose own day frame has no Gulika there.
    opens = _first_vetoed("2027-02-13", 6 * 60 + 15, 6 * 60 + 45, "gulika_kalam")
    for k in (1, 2):
        v = at("2027-02-13", _hhmm(opens - k))
        assert v["limbs"]["vara"] == "Friday"
        assert _guarded_by(v, "gulika_kalam") == ["D11"], _hhmm(opens - k)
    assert "gulika_kalam" not in rules(at("2027-02-13", _hhmm(opens - 3)))
    assert _guarded_by(at("2027-02-13", _hhmm(opens)), "gulika_kalam") == [None]


def test_the_guard_widens_a_limb_edge():
    # 2027-05-23: Vishti begins in the morning; the guard vetoes the two minutes
    # before its first minute, and no earlier one.
    opens = _first_vetoed("2027-05-23", 7 * 60 + 30, 8 * 60, "vishti")
    for k in (1, 2):
        assert _guarded_by(at("2027-05-23", _hhmm(opens - k)), "vishti") == ["D11"]
    assert "vishti" not in rules(at("2027-05-23", _hhmm(opens - 3)))
    assert "vishti" not in rules(at("2027-05-23", _hhmm(opens - 1), guard_minutes=0))


def test_the_guard_trails_a_window_that_has_closed():
    # Rahu kalam of 2027-02-11 closes mid-afternoon; the two minutes after its
    # last minute are guarded, the third is not.
    last = max(m for m in range(15 * 60, 15 * 60 + 40)
               if "rahu_kalam" in rules(at("2027-02-11", _hhmm(m), guard_minutes=0)))
    for k in (1, 2):
        assert _guarded_by(at("2027-02-11", _hhmm(last + k)), "rahu_kalam") == ["D11"]
    assert "rahu_kalam" not in rules(at("2027-02-11", _hhmm(last + 3)))


def test_a_zero_guard_vetoes_nothing_beyond_the_rule_itself():
    opens = _first_vetoed("2027-02-11", 13 * 60 + 40, 14 * 60 + 10, "rahu_kalam")
    assert "rahu_kalam" not in rules(at("2027-02-11", _hhmm(opens - 1), guard_minutes=0))


# ---------------------------------------------------------------------------
# Every rule-table row has an instant that needs it
# ---------------------------------------------------------------------------

def test_jupiter_is_combust_inside_its_eleven_degree_orb():
    import swisseph as swe
    v = at("2027-08-17", "09:00")
    [jup] = [d for d in details(v, "combust") if d.startswith("Jupiter")]
    sep = float(jup.split("(")[1].split(" deg")[0])
    assert 10.0 < sep < 11.0, jup                     # inside 11, outside 10
    combust, sep = vv.combustion(swe.julday(2027, 8, 16, 3.5), "Jupiter")
    assert combust is False and 11.0 < sep < 12.0     # a day earlier: outside


def test_vaidhriti_is_vetoed():
    v = at("2027-01-21", "09:00")
    assert v["limbs"]["yoga"] == "Vaidhriti" and "vyatipata_vaidhriti" in rules(v)


@pytest.mark.parametrize("date_str, tithi", [
    ("2027-01-01", "Krishna Navami"),
    ("2027-01-06", "Krishna Chaturdashi"),
])
def test_every_rikta_tithi_is_vetoed(date_str, tithi):
    v = at(date_str, "09:00")
    assert v["limbs"]["tithi"] == tithi
    assert "rikta_tithi" in rules(v) and "navami" not in rules(v)


@pytest.mark.parametrize("date_str, detail", [
    ("2027-01-24", "bride: Moon in the 4th from the natal Moon"),
    ("2027-01-01", "groom: Moon in the 12th from the natal Moon"),
])
def test_chandra_bala_vetoes_the_fourth_and_the_twelfth(date_str, detail):
    assert detail in details(at(date_str, "09:00"), "chandra_bala")


@pytest.mark.parametrize("date_str, hhmm, star, pada", [
    ("2027-01-06", "09:00", "Mula", 1),
    ("2027-03-11", "08:00", "Revati", 4),
])
def test_every_gandanta_pada_is_vetoed(date_str, hhmm, star, pada):
    v = at(date_str, hhmm)
    assert (v["limbs"]["nakshatra"], v["limbs"]["pada"]) == (star, pada)
    assert details(v, "gandanta_pada") == [f"{star} pada {pada}"]


def test_naga_karana_is_vetoed():
    v = at("2027-02-06", "09:00")
    assert v["limbs"]["karana"] == "Naga" and details(v, "fixed_karana") == ["Naga"]


def test_swati_is_a_wedding_star():
    v = at("2027-01-02", "09:00")
    assert v["limbs"]["nakshatra"] == "Swati"
    assert "nakshatra" not in rules(v) and adjusted(v, "nakshatra") == [5]


# The forbidden solar months, by hand, per profile.
_FORBIDDEN_BY_HAND = {
    "north": {"Cancer", "Leo", "Virgo", "Libra", "Sagittarius", "Pisces"},
    "tamil": {"Cancer", "Virgo", "Sagittarius"},
    "sinhala": {"Cancer", "Virgo", "Sagittarius"},
}
# One instant per sidereal solar month, each well clear of the sankranti.
_SUN_SIGN_DATES = {
    "Aries": "2027-04-30", "Taurus": "2027-05-30", "Gemini": "2027-06-30",
    "Cancer": "2027-07-31", "Leo": "2027-08-31", "Virgo": "2027-09-30",
    "Libra": "2027-10-31", "Scorpio": "2027-11-30", "Sagittarius": "2027-12-31",
    "Capricorn": "2027-01-30", "Aquarius": "2027-02-28", "Pisces": "2027-03-30",
}


@pytest.mark.parametrize("profile", ["north", "tamil", "sinhala"])
@pytest.mark.parametrize("sign", list(_SUN_SIGN_DATES))
def test_the_solar_month_table_of_every_profile(profile, sign):
    v = at(_SUN_SIGN_DATES[sign], "09:00", profile=profile)
    assert v["limbs"]["sun_sign"] == sign and "sankranti" not in rules(v)
    assert ("solar_month" in rules(v)) == (sign in _FORBIDDEN_BY_HAND[profile])


@pytest.mark.parametrize("date_str, hhmm, vara, tithi, rule", [
    ("2027-04-18", "07:00", "Sunday", "Shukla Dwadashi", "dagdha_tithi"),
    ("2027-01-18", "14:00", "Monday", "Shukla Ekadashi", "dagdha_tithi"),
    ("2027-01-12", "16:30", "Tuesday", "Shukla Panchami", "dagdha_tithi"),
    ("2027-03-24", "14:00", "Wednesday", "Krishna Tritiya", "dagdha_tithi"),
    ("2027-01-14", "09:00", "Thursday", "Shukla Shashthi", "dagdha_tithi"),
    ("2027-01-29", "09:00", "Friday", "Krishna Ashtami", "dagdha_tithi"),
    ("2027-01-16", "16:30", "Saturday", "Shukla Navami", "dagdha_tithi"),
    ("2027-04-18", "07:00", "Sunday", "Shukla Dwadashi", "hutashana"),
    ("2027-04-12", "09:00", "Monday", "Shukla Shashthi", "hutashana"),
    ("2027-04-13", "09:00", "Tuesday", "Shukla Saptami", "hutashana"),
    ("2027-04-14", "09:00", "Wednesday", "Shukla Ashtami", "hutashana"),
    ("2027-04-15", "09:00", "Thursday", "Shukla Navami", "hutashana"),
    ("2027-01-01", "16:30", "Friday", "Krishna Dashami", "hutashana"),
    ("2027-04-17", "09:00", "Saturday", "Shukla Ekadashi", "hutashana"),
])
def test_every_weekday_tithi_dosha_row(date_str, hhmm, vara, tithi, rule):
    v = at(date_str, hhmm)
    assert (v["limbs"]["vara"], v["limbs"]["tithi"]) == (vara, tithi)
    assert details(v, rule) == [f"{tithi} on a {vara}"]


# ---------------------------------------------------------------------------
# A day flag that could not be answered is a veto (fail closed)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("flag, rule", [
    ("is_adhik_maasa", "adhika_masa"),
    ("is_eclipse_day", "eclipse"),
])
def test_an_unanswered_day_flag_vetoes(monkeypatch, flag, rule):
    from bphs_core import lagna_shuddhi
    real = lagna_shuddhi._ScanDays.locate

    def unanswered(self, date_str, minutes):
        view, vmins = real(self, date_str, minutes)
        return {**view, flag: None}, vmins

    assert rule not in rules(at("2027-02-11", "13:20"))
    monkeypatch.setattr(lagna_shuddhi._ScanDays, "locate", unanswered)
    assert rule in rules(at("2027-02-11", "13:20"))


# ---------------------------------------------------------------------------
# The no-window fallback names a lagna failure, and only a lagna failure
# ---------------------------------------------------------------------------

def test_panchanga_pure_tells_a_lagna_veto_from_any_other():
    lagna_only = _verdict(10)
    lagna_only.veto("lagna_class", "", lagna=True)
    other = _verdict(10)
    other.veto("lagna_class", "", lagna=True)
    other.veto("rahu_kalam", "")
    assert lagna_only.panchanga_pure and not other.panchanga_pure
    assert _verdict(10).panchanga_pure


def _lagna_vetoed(m):
    v = _verdict(10)
    v.veto("malefic_in_lagna", "", lagna=True)
    return (m, v)


def test_the_fallback_is_served_when_only_the_lagna_fails():
    samples = [_lagna_vetoed(600 + i) for i in range(5)]
    entry = vv._lagna_not_clean_entry("2027-02-01", samples, [])
    assert entry == {
        "date": "2027-02-01", "status": "panchanga_pure_lagna_not_clean",
        "band_cap": "Fair", "panchanga_pure_minutes": 5,
        "reasons": [{"rule": "malefic_in_lagna", "minutes": 5}],
    }


def test_the_fallback_is_not_served_when_the_lagna_passed_somewhere():
    # A clean minute that bands below Fair: the lagna DID pass, so the date is
    # not a lagna failure, whatever else kept it from a window.
    samples = [_lagna_vetoed(600), _sample(601, "Aries", "Libra", "best", 40)]
    assert vv._lagna_not_clean_entry("2027-02-01", samples, []) is None


def test_the_fallback_is_not_served_for_a_panchanga_veto():
    v = _verdict(10)
    v.veto("rahu_kalam", "")
    assert vv._lagna_not_clean_entry("2027-02-01", [(600, v)], []) is None
    assert vv._lagna_not_clean_entry("2027-02-01", [_lagna_vetoed(600)], [{"x": 1}]) is None


# ---------------------------------------------------------------------------
# Chaturmas (north): Ashadha Shukla Ekadashi to Kartika Shukla Ekadashi
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("date_str, tithi_index, vetoed", [
    ("2027-07-13", 10, False),     # Ashadha Shukla Dashami: not yet
    ("2027-07-14", 11, True),      # Ashadha Shukla Ekadashi (Devshayani)
    ("2027-08-03", 1, True),       # Shravana Pratipada, the day after a new moon
    ("2027-08-20", 18, True),      # Shravana
    ("2027-11-08", 10, True),      # Kartika Shukla Dashami: still inside
    ("2027-11-09", 11, False),     # Kartika Shukla Ekadashi (Prabodhini)
])
def test_chaturmas_is_vetoed_for_the_north(date_str, tithi_index, vetoed):
    v = at(date_str, "09:00", profile="north")
    assert v["limbs"]["tithi_index"] == tithi_index
    assert ("chaturmas" in rules(v)) is vetoed
    assert "chaturmas" not in rules(at(date_str, "09:00"))          # sinhala


def test_rules_not_applied_no_longer_claims_chaturmas():
    out = {r["rule"] for r in vv.RULES_NOT_APPLIED}
    assert not any("chaturmas" in r or "pitru" in r for r in out)
    assert "holashtak" in out


def test_the_lunar_month_follows_the_new_moon_within_one_vaara():
    # Monday 2027-08-02 at Colombo: Ashadha's Amavasya until mid-afternoon, then
    # Shravana Pratipada -- inside one vaara. Evaluated in order on ONE context,
    # the month must change with the lunation, not stay at the vaara's first.
    north = vv._Context(COLOMBO, COUPLE, vv.VivahaOptions(profile="north"),
                        date(2027, 8, 2), date(2027, 8, 2))
    before = vv.evaluate(north, date(2027, 8, 2), 10 * 60)
    after = vv.evaluate(north, date(2027, 8, 2), 20 * 60)
    assert before.limbs["vara"] == after.limbs["vara"] == "Monday"
    assert (before.limbs["tithi_index"], before.limbs["lunar_month"]) == (30, "Ashadha")
    assert (after.limbs["tithi_index"], after.limbs["lunar_month"]) == (1, "Shravana")
    assert "chaturmas" in {x["rule"] for x in after.vetoes}


def test_phalguna_is_month_twelve():
    clock = vv.event_clock.make_clock(5.5, "Asia/Colombo")
    jd = vv.ls._jd_for_local("2027-03-15", 9 * 60, 5.5)
    assert vv.lunar_month_at(jd, COLOMBO, clock, date(2027, 3, 15)) == 12
    assert at("2027-03-15", "09:00", profile="north")["limbs"]["lunar_month"] == "Phalguna"


@pytest.mark.parametrize("answer", [RuntimeError("no new moon found"), [13, False, False]])
def test_an_unanswerable_lunar_month_fails_closed(monkeypatch, answer):
    def broken(jd, place):
        if isinstance(answer, Exception):
            raise answer
        return answer

    from types import SimpleNamespace

    # Only this module's reader is broken: the day frame's own Adhika check
    # (bphs_core.muhurat) keeps the real library.
    monkeypatch.setattr(vv, "drik", SimpleNamespace(lunar_month=broken))
    with pytest.raises(muhurat.MuhurtaLimbError):
        at("2027-08-20", "09:00", profile="north")
    assert "chaturmas" not in rules(at("2027-08-20", "09:00"))      # not read off the north
