"""Wedding (vivaha) muhurta: what each tradition's profile vetoes, scores and leaves
open, rule by rule, each pinned at a real instant.

The sources are named in ``bphs_core/vivaha.py`` beside its rule tables. Every
instant lies well inside the stretch where its rule holds, so each pin holds under
both ephemeris runtimes. Synthetic couple: bride Rohini / Moon in Taurus, groom
Anuradha / Moon in Scorpio.
"""
from datetime import date

import pytest

from bphs_core import vivaha as vv

DELHI = vv.Venue(28.6139, 77.2090, 5.5, "Asia/Kolkata")
COUPLE = (vv.Partner("bride", "Rohini", "Taurus"),
          vv.Partner("groom", "Anuradha", "Scorpio"))
PROFILES = ("sinhala", "tamil", "tamil_jaffna", "north")


def at(when, partners=COUPLE, **opts):
    day, time = when.split()
    return vv.evaluate_instant(DELHI, partners, day, time,
                               vv.VivahaOptions(**{"profile": "north", **opts}))


def vetoes(v, rule):
    return [x["detail"] for x in v["vetoes"] if x["rule"] == rule]


def adjusted(v, rule):
    return [x["delta"] for x in v["adjustments"] if x["rule"] == rule]


def outcome(v, rule):
    """How a rule came out at an instant: "veto", its deltas, or None."""
    if vetoes(v, rule):
        assert not adjusted(v, rule) or rule in ("tara_bala", "chandra_bala", "malefic_in_8")
        return "veto"
    return adjusted(v, rule) or None


# ---------------------------------------------------------------------------
# Weekday, tithi and the day's windows
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("rule, when, selector", [
    ("tuesday", "2027-01-19 09:00", "tuesday"),
    ("rikta_tithi", "2027-02-10 09:00", "rikta"),
    ("dagdha_tithi", "2025-01-16 05:21", "weekday_tithi"),
    ("hutashana", "2025-01-20 08:39", "weekday_tithi"),
    ("rahu_kalam", "2027-02-11 14:40", "day_windows"),
    ("yamagandam", "2027-02-11 07:40", "day_windows"),
    ("gulika_kalam", "2027-02-11 10:20", "day_windows"),
    ("durmuhurtam", "2027-02-11 11:00", "day_windows"),
])
def test_the_north_scores_what_the_south_vetoes(rule, when, selector):
    assert outcome(at(when), rule) == [-10]
    for profile in ("sinhala", "tamil"):
        assert outcome(at(when, profile=profile), rule) == "veto", profile
    assert outcome(at(when, **{selector: "veto"}), rule) == "veto"
    assert outcome(at(when, profile="tamil", **{selector: "penalty"}), rule) == [-10]


def test_varjyam_follows_the_other_windows():
    v = at("2027-01-15 12:30")
    assert outcome(v, "varjyam") == [-10]
    assert outcome(at("2027-01-15 12:30", profile="tamil_jaffna"), "varjyam") == "veto"


def test_the_jaffna_almanac_scores_gulika_alone():
    assert outcome(at("2027-02-11 10:20", profile="tamil_jaffna"), "gulika_kalam") == [-10]
    assert outcome(at("2027-02-11 14:40", profile="tamil_jaffna"), "rahu_kalam") == "veto"
    assert outcome(at("2027-02-11 07:40", profile="tamil_jaffna"), "yamagandam") == "veto"


def test_a_benefic_in_an_angle_or_trine_cancels_a_weekday_tithi_dosha_as_a_variant():
    good, bare = "2025-01-16 05:21", "2025-03-20 21:28"
    reading = {"weekday_tithi": "veto_unless_benefic"}
    assert outcome(at(good, **reading), "dagdha_tithi") == [-10]
    assert outcome(at(bare, **reading), "dagdha_tithi") == "veto"
    houses = at(bare)["limbs"]["houses"]
    assert not {houses[g] for g in ("Jupiter", "Venus", "Mercury")} & {1, 4, 5, 7, 9, 10}


@pytest.mark.parametrize("profile, delta", [
    ("sinhala", [-5]), ("tamil", [-5]), ("tamil_jaffna", []), ("north", [-5])])
def test_saturday_costs_nothing_in_the_jaffna_almanac(profile, delta):
    v = at("2027-01-09 10:00", profile=profile)
    assert v["limbs"]["vara"] == "Saturday" and adjusted(v, "vara") == delta


# ---------------------------------------------------------------------------
# Months
# ---------------------------------------------------------------------------

def test_libra_is_closed_by_the_published_rule_and_open_as_a_variant():
    # 13 November 2025: the yearly list offers it, the rules page excludes Libra.
    libra = "2025-11-13 12:00"
    assert vetoes(at(libra), "solar_month") == ["Sun in Libra (north table)"]
    assert vetoes(at(libra, solar_months="north_open_libra"), "solar_month") == []
    for when in ("2027-07-31 09:00", "2027-08-31 09:00", "2027-09-30 09:00", "2027-12-31 09:00",
                 "2027-03-30 09:00"):
        assert vetoes(at(when, solar_months="north_open_libra"), "solar_month"), when


@pytest.mark.parametrize("when, sign, kona, open_gemini, tamil", [
    ("2027-06-30 09:00", "Gemini", True, False, False),
    ("2027-07-31 09:00", "Cancer", False, False, True),
    ("2027-09-30 09:00", "Virgo", True, True, True),
    ("2027-12-31 09:00", "Sagittarius", True, True, True),
    ("2027-03-30 09:00", "Pisces", True, True, False),
    ("2027-01-30 09:00", "Capricorn", False, False, False),
])
def test_the_sinhala_closed_months_are_the_kona_months(when, sign, kona, open_gemini, tamil):
    default = at(when, profile="sinhala")
    assert default["limbs"]["sun_sign"] == sign
    for reading, closed in ((None, kona), ("kona", kona), ("kona_open_gemini", open_gemini),
                            ("tamil", tamil)):
        v = at(when, profile="sinhala", **({"solar_months": reading} if reading else {}))
        assert bool(vetoes(v, "solar_month")) is closed, reading


@pytest.mark.parametrize("when, middling", [
    ("2027-06-30 09:00", True), ("2027-08-31 09:00", True), ("2027-03-30 09:00", True),
    ("2027-01-30 09:00", False), ("2027-07-31 09:00", False)])
def test_the_jaffna_almanac_marks_three_months_middling(when, middling):
    assert adjusted(at(when, profile="tamil_jaffna"), "middling_month") == (
        [-5] if middling else [])
    assert adjusted(at(when, profile="tamil"), "middling_month") == []


@pytest.mark.parametrize("profile", PROFILES)
def test_the_extra_month_is_a_veto_everywhere_and_a_variant(profile):
    assert outcome(at("2026-06-05 09:00", profile=profile), "adhika_masa") == "veto"
    assert outcome(at("2026-06-05 09:00", profile=profile, adhika_masa="penalty"),
                   "adhika_masa") == [-10]


def test_the_sankranti_is_looked_for_wherever_it_can_be_found():
    """The search is skipped where the Sun stands well inside its sign; it never moves
    fast enough for that to hide an ingress."""
    from bphs_core import utils
    fastest = max(
        (utils.graha_sidereal_longitude(jd + 0.5, "Sun")
         - utils.graha_sidereal_longitude(jd - 0.5, "Sun")) % 360.0
        for jd in range(2461041, 2461041 + 366))
    assert fastest / 2 < 0.52
    # Ten hours either side of the ingress into Capricorn, about 21:09 on 14 January 2027.
    for when, near in (("2027-01-14 11:30", True), ("2027-01-15 07:00", True),
                       ("2027-01-14 08:00", False), ("2027-01-15 10:30", False)):
        assert bool(vetoes(at(when), "sankranti")) is near, when


# ---------------------------------------------------------------------------
# Star, panchaka, combustion
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("star, when", [
    ("Punarvasu", "2025-01-13 22:28"), ("Pushya", "2025-01-14 22:23"),
    ("Shatabhisha", "2025-01-04 09:53")])
def test_the_seven_calendar_stars_are_one_variant(star, when):
    v = at(when, profile="tamil")
    assert v["limbs"]["nakshatra"] == star
    assert [x["disagreement"] for x in v["vetoes"] if x["rule"] == "nakshatra"] == ["D7"]
    assert vetoes(at(when, profile="tamil", moderate_nakshatras="allow"), "nakshatra")
    assert not vetoes(at(when, profile="tamil", moderate_nakshatras="allow_seven"), "nakshatra")


@pytest.mark.parametrize("when, gone, barred", [
    ("2025-01-14 12:00", 0, False), ("2025-01-15 12:00", 1, True),
    ("2025-01-16 12:00", 2, False), ("2025-01-24 12:00", 10, True),
    ("2025-01-04 11:07", 19, True), ("2025-01-12 12:20", 28, True)])
def test_the_northern_panchaka_bars_mrityu_by_the_sun_s_degree(when, gone, barred):
    # (whole degrees gone + 4) leaves five when divided by nine.
    v = at(when)
    assert v["limbs"]["panchaka"] == ("Mrityu" if barred else "Shubha")
    assert vetoes(v, "panchaka") == ([f"Mrityu panchaka (Sun {gone} deg into its sign)"]
                                     if barred else [])
    assert adjusted(v, "panchaka") == []


def test_the_northern_panchaka_replaces_the_lagna_one():
    # 10 February 2027, 11:30 at Colombo is Roga by the lagna reckoning, free
    # under the northern solar reckoning.
    colombo = vv.Venue(6.9271, 79.8612, 5.5, "Asia/Colombo")
    lagna = vv.evaluate_instant(colombo, COUPLE, "2027-02-10", "11:30",
                                vv.VivahaOptions(profile="north", panchaka="veto_mrityu_roga"))
    assert lagna["limbs"]["panchaka"] == "Roga"
    assert vetoes(lagna, "panchaka") == ["Roga panchaka"]

    v = vv.evaluate_instant(colombo, COUPLE, "2027-02-10", "11:30",
                            vv.VivahaOptions(profile="north"))
    assert v["limbs"]["panchaka"] == "Shubha"
    assert vetoes(v, "panchaka") == [] and adjusted(v, "panchaka") == []

    # Delhi 2027-02-02 20:00: Shubha by 4-limb Panchaka-Rahita, Mrityu (Sun 19 deg)
    # under the northern solar reckoning; limbs['panchaka'] must match the veto.
    lagna_clear = at("2027-02-02 20:00", panchaka="veto_mrityu_roga")
    assert lagna_clear["limbs"]["panchaka"] == "Shubha"
    assert vetoes(lagna_clear, "panchaka") == []

    solar_veto = at("2027-02-02 20:00")
    assert solar_veto["limbs"]["panchaka"] == "Mrityu"
    assert vetoes(solar_veto, "panchaka") == ["Mrityu panchaka (Sun 19 deg into its sign)"]


def test_combustion_is_a_score_in_the_jaffna_almanac():
    when = "2027-07-30 09:00"
    assert vetoes(at(when, profile="tamil"), "combust")
    v = at(when, profile="tamil_jaffna")
    assert vetoes(v, "combust") == [] and adjusted(v, "combust") == [-10]
    near = at("2027-07-04 08:14", profile="tamil_jaffna", combustion_buffer_days=5)
    assert adjusted(near, "combust_buffer") == [-5] and not vetoes(near, "combust_buffer")


# ---------------------------------------------------------------------------
# The couple
# ---------------------------------------------------------------------------

def test_the_north_asks_for_one_of_star_and_moon():
    star_only, moon_only, both = "2025-01-06 07:42", "2025-01-01 03:01", "2025-01-08 05:10"
    v = at(star_only)
    assert not vetoes(v, "tara_bala") and -5 in adjusted(v, "tara_bala")
    v = at(moon_only)
    assert not vetoes(v, "chandra_bala") and -5 in adjusted(v, "chandra_bala")
    v = at(both)
    assert vetoes(v, "tara_bala")[0].startswith("bride")
    assert vetoes(v, "chandra_bala") == ["bride: Moon in the 12th from the natal Moon"]
    for when, rule in ((star_only, "tara_bala"), (moon_only, "chandra_bala")):
        assert vetoes(at(when, partner_bala="both"), rule)


@pytest.mark.parametrize("when, house, tamil", [
    ("2025-01-17 16:23", 4, -5), ("2025-01-01 03:01", 8, None), ("2025-01-08 19:19", 12, -5)])
def test_only_the_8th_moon_bars_a_tamil_wedding(when, house, tamil):
    detail = f"bride: Moon in the {house}th from the natal Moon"
    assert detail in vetoes(at(when, profile="sinhala"), "chandra_bala")
    for profile in ("tamil", "tamil_jaffna"):
        v = at(when, profile=profile)
        assert v["limbs"]["bride_chandra_house"] == house
        assert (detail in vetoes(v, "chandra_bala")) is (tamil is None)
        assert [(x["delta"], x["disagreement"]) for x in v["adjustments"]
                if x["detail"] == detail] == ([] if tamil is None else [(tamil, "D26")])


@pytest.mark.parametrize("when, tara, repeated", [
    ("2025-01-12 23:02", "Vipat", False), ("2025-01-22 13:06", "Vipat", True),
    ("2025-01-08 05:10", "Naidhana", True)])
def test_the_jaffna_almanac_bars_the_bad_stars_in_the_first_cycle_only(when, tara, repeated):
    everywhere = at(when, profile="tamil")
    assert everywhere["limbs"]["bride_tara"] == tara
    assert f"bride: {tara}" in vetoes(everywhere, "tara_bala")
    v = at(when, profile="tamil_jaffna")
    assert (f"bride: {tara}" in vetoes(v, "tara_bala")) is not repeated
    assert [x["delta"] for x in v["adjustments"] if x["detail"] == f"bride: {tara}, repeated"] == (
        [-10] if repeated else [])


@pytest.mark.parametrize("when, who, barred", [
    ("2025-01-24 18:08", "groom", True),           # his own star
    ("2025-01-06 07:42", "groom", False),          # the 10th, his exception
    ("2025-01-14 22:23", "groom", True),           # the 19th
    ("2025-01-11 01:08", "bride", False)])
def test_the_own_star_bars_the_groom_in_the_jaffna_almanac(when, who, barred):
    v = at(when, profile="tamil_jaffna")
    assert v["limbs"][f"{who}_tara"] == "Janma"
    assert (f"{who}: Janma" in vetoes(v, "tara_bala")) is barred
    assert (f"{who}: Janma" in [x["detail"] for x in v["adjustments"]
                                if x["rule"] == "janma_tara"]) is not barred
    assert f"{who}: Janma" not in vetoes(at(when, profile="tamil"), "tara_bala")
    assert f"{who}: Janma" in vetoes(at(when, profile="tamil", janma_tara="veto"), "tara_bala")


# ---------------------------------------------------------------------------
# The rising sign
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("graha, when, north, mars_rahu, mars_only", [
    ("Sun", "2025-01-14 16:33", None, None, None),
    ("Saturn", "2025-01-01 19:41", None, None, None),
    ("Rahu", "2025-01-01 22:00", [-10], "veto", None),
    ("Ketu", "2026-11-26 09:33", [-10], None, None),
    ("Mars", "2026-05-15 15:31", "veto", "veto", "veto"),
])
def test_the_malefics_of_the_8th_by_reading(graha, when, north, mars_rahu, mars_only):
    v = at(when)
    assert v["limbs"]["houses"][graha] == 8
    assert outcome(v, "malefic_in_8") == north
    assert outcome(at(when, malefics_in_8="mars_rahu"), "malefic_in_8") == mars_rahu
    assert outcome(at(when, malefics_in_8="mars_only"), "malefic_in_8") == mars_only
    for profile in ("sinhala", "tamil", "tamil_jaffna"):
        assert outcome(at(when, profile=profile), "malefic_in_8") == "veto", profile


@pytest.mark.parametrize("rule, when, why", [
    ("malefic_in_8", "2025-01-01 07:09", "debilitated"),
    ("malefic_in_8", "2025-01-22 03:35", "in an enemy's sign"),
    ("malefic_in_8", "2026-02-13 14:36", "combust"),
    ("venus_in_6", "2025-10-12 18:53", "debilitated"),
    ("venus_in_6", "2025-08-21 19:21", "in an enemy's sign"),
    ("moon_in_dusthana", "2025-01-24 15:53", "debilitated"),
    ("moon_in_dusthana", "2025-01-24 12:03", "debilitated"),
    ("moon_in_dusthana", "2025-01-24 05:39", "debilitated"),
])
def test_a_weakened_planet_does_not_break_the_lagna(rule, when, why):
    v = at(when)
    [found] = [x for x in v["adjustments"] if x["rule"] == rule and x["disagreement"] == "D31"]
    assert found["delta"] == -5 and found["detail"].endswith(why) and not vetoes(v, rule)
    assert vetoes(at(when, fault_exceptions="off"), rule)
    assert vetoes(at(when, profile="tamil"), rule)


@pytest.mark.parametrize("rule, when", [
    ("malefic_in_8", "2026-05-15 15:31"), ("venus_in_6", "2025-01-02 00:17"),
    ("moon_in_dusthana", "2025-01-01 17:24")])
def test_a_planet_in_strength_still_does(rule, when):
    assert vetoes(at(when), rule)


@pytest.mark.parametrize("rule, when", [
    ("saturn_in_12", "2027-06-09 04:56"), ("mars_in_10", "2025-01-01 02:39"),
    ("venus_in_3", "2025-01-01 07:09"), ("lagna_lord_in_6", "2025-01-01 17:24"),
    ("lagna_lord_in_8", "2025-01-03 19:33"), ("moon_in_lagna", "2025-01-12 16:40")])
def test_the_lagna_faults_of_the_northern_text(rule, when):
    assert vetoes(at(when), rule)
    assert all(x["lagna"] for x in at(when)["vetoes"] if x["rule"] == rule)
    standard = at(when, lagna_faults="standard")
    assert not vetoes(standard, rule)
    assert adjusted(standard, rule) == ([-5] if rule == "moon_in_lagna" else [])
    assert not vetoes(at(when, profile="tamil"), rule)


@pytest.mark.parametrize("profile, seventh, eighth", [
    ("sinhala", [-10], [-10]), ("tamil", [-10], "veto"), ("tamil_jaffna", [-10], "veto"),
    ("north", "veto", "veto")])
def test_which_houses_must_be_empty_of_benefics(profile, seventh, eighth):
    v = at("2027-01-02 15:00", profile=profile)
    houses = v["limbs"]["houses"]
    assert houses["Venus"] == 7 and houses["Mercury"] == 8
    assert (outcome(v, "benefic_in_7"), outcome(v, "benefic_in_8")) == (seventh, eighth)
    relaxed = at("2027-01-02 15:00", profile=profile, house_rule="relaxed")
    assert (outcome(relaxed, "benefic_in_7"), outcome(relaxed, "benefic_in_8")) == ([-10], [-10])


def test_kartari_by_reading():
    # The Sun in the 12th moves forward and Ketu in the 2nd backward: they close in on
    # the lagna, and no benefic stands in an angle or trine.
    closing = "2027-05-16 08:35"
    # The same with a benefic there, and malefics that do not close in.
    benefic, parting = "2025-04-03 15:58", "2025-07-29 08:18"
    assert outcome(at(closing), "papa_kartari") == "veto"
    assert outcome(at(benefic), "papa_kartari") == [-10]
    assert outcome(at(parting), "papa_kartari") == [-10]
    for when in (closing, benefic, parting):
        assert outcome(at(when, profile="tamil"), "papa_kartari") == "veto"
        assert outcome(at(when, profile="tamil_jaffna"), "papa_kartari") == [-10]
    assert outcome(at(benefic, kartari="any_unless_benefic"), "papa_kartari") == [-10]
    assert outcome(at(parting, kartari="any_unless_benefic"), "papa_kartari") == "veto"


def test_a_retrograde_malefic_in_the_12th_does_not_close_in():
    """Delhi, 16 January 2030, 13:31: Saturn in the 12th moves backward and Ketu stands in
    the 2nd, with no benefic in an angle or trine to cancel them. Were the motion of the one
    in the 12th ignored, the pair would bar the minute."""
    v = at("2030-01-16 13:31")
    houses = v["limbs"]["houses"]
    assert houses["Saturn"] == 12 and houses["Ketu"] == 2
    assert not {houses[g] for g in ("Jupiter", "Venus", "Mercury")} & {1, 4, 5, 7, 9, 10}
    assert outcome(v, "papa_kartari") == [-10]
    assert outcome(at("2030-01-16 13:31", kartari="any"), "papa_kartari") == "veto"


def test_kartari_of_two_weakened_malefics_does_not_close(monkeypatch):
    monkeypatch.setattr(vv, "_weakened", lambda jd, graha, sign: "combust")
    assert outcome(at("2027-05-16 08:35"), "papa_kartari") == [-10]
    # One of them in strength is enough to close it.
    monkeypatch.setattr(vv, "_weakened",
                        lambda jd, graha, sign: None if graha == "Ketu" else "combust")
    assert outcome(at("2027-05-16 08:35"), "papa_kartari") == "veto"


def test_the_northern_verse_reads_kartari_of_the_lagna_alone():
    # A malefic moves forward in the 6th and one backward in the 8th, in strength, and no
    # benefic cancels: the pair that would close in, were it on the lagna.
    when = "2025-12-30 19:50"
    assert outcome(at(when), "papa_kartari_7th") == [-10]
    assert outcome(at(when, profile="sinhala"), "papa_kartari_7th") == "veto"


def test_an_ashtama_lagna_of_friendly_lords_is_no_fault_in_the_north():
    # Gemini is 8th from Scorpio (Mercury, Mars): still a fault. Taurus is 8th from
    # Libra, and Venus rules both: one of the six exempt signs.
    fault = at("2027-01-03 17:40")
    assert fault["limbs"]["lagna"] == "Gemini"
    assert vetoes(fault, "ashtama_lagna") == ["groom: 8th from natal Scorpio"]
    libra = (vv.Partner("bride", "Rohini", "Taurus", lagna_sign="Libra"), COUPLE[1])
    exempt = at("2027-02-11 13:20", partners=libra)
    assert exempt["limbs"]["lagna"] == "Taurus"
    assert outcome(exempt, "ashtama_lagna") == [-5]
    assert vetoes(at("2027-02-11 13:20", partners=libra, profile="tamil"), "ashtama_lagna")


def test_the_six_exempt_signs_are_those_whose_lords_are_one_or_friends():
    from bphs_core import utils
    friendly = set()
    for i, natal in enumerate(utils.SIGNS):
        eighth = utils.SIGNS[(i + 7) % 12]
        a, b = utils.SIGN_LORDS[natal], utils.SIGN_LORDS[eighth]
        if a == b or b in utils._FRIENDLY[a] or a in utils._FRIENDLY[b]:
            friendly.add(eighth)
    assert friendly == vv._ASHTAMA_EXEMPT_SIGNS


def test_the_lagna_sign_is_a_preference_in_the_north():
    when = "2025-01-06 05:17"
    v = at(when)
    assert v["limbs"]["lagna_class"] == v["limbs"]["navamsa_class"] == "avoid"
    assert outcome(v, "lagna_class") == [-10]
    assert outcome(at(when, lagna_sign="veto"), "lagna_class") == "veto"
    assert outcome(at(when, profile="tamil"), "lagna_class") == "veto"


def test_the_verse_admits_five_navamsas_and_no_other():
    """Every navamsa in turn, over one day at Delhi."""
    day = date(2025, 1, 8)
    ctx = vv._Context(DELHI, COUPLE, vv.VivahaOptions(profile="north", navamsa_rule="verse_84"),
                      day, day, exhaustive=True)
    admitted, refused = set(), set()
    for m in range(0, 1440, 6):
        v = ctx.base(day, m)
        nav = v.limbs["navamsa"]
        (refused if "navamsa" in {x["rule"] for x in v.vetoes} else admitted).add(nav)
    assert admitted == {"Gemini", "Virgo", "Libra", "Sagittarius", "Pisces"}
    assert len(admitted | refused) == 12


def test_the_navamsas_of_the_verse_are_a_variant():
    when = "2025-01-08 15:15"
    v = at(when)
    assert (v["limbs"]["lagna"], v["limbs"]["navamsa"]) == ("Taurus", "Cancer")
    assert not vetoes(v, "navamsa")
    assert vetoes(at(when, navamsa_rule="verse_84"), "navamsa") == ["Cancer navamsa"]
    gemini = at("2025-01-08 15:03", navamsa_rule="verse_84")
    assert gemini["limbs"]["navamsa"] == "Gemini" and not vetoes(gemini, "navamsa")


@pytest.mark.parametrize("profile", PROFILES)
def test_a_malefic_rising_is_a_veto_everywhere_and_a_variant(profile):
    when = "2027-01-07 08:30"
    assert outcome(at(when, profile=profile), "malefic_in_lagna") == "veto"
    assert outcome(at(when, profile=profile, malefic_in_lagna="penalty"),
                   "malefic_in_lagna") == [-10]


# ---------------------------------------------------------------------------
# The selectors and the disputes, as served
# ---------------------------------------------------------------------------

def test_every_profile_default_is_a_selectable_reading():
    choices = vv._choices()
    for profile, defaults in vv._PROFILE_DEFAULTS.items():
        now = vv.VivahaOptions(profile=profile).in_force()
        assert "profile" not in now.selectors().values()
        for name, value in defaults.items():
            assert getattr(now, name) == value
            assert name == "combustion_buffer_days" or value in choices[name], (profile, name)
        # Asking for the readings by name is asking for the profile.
        assert vv.VivahaOptions(profile=profile, **defaults).in_force() == now


def test_a_named_reading_wins_over_the_profile():
    o = vv.VivahaOptions(profile="north", tuesday="veto", combustion_buffer_days=0)
    assert (o.selectors()["D5"], o.selectors()["D8"], o.selectors()["D2"]) == (
        "veto", 0, "penalty")


@pytest.mark.parametrize("profile", PROFILES)
def test_the_open_questions_name_the_reading_in_force_and_its_alternatives(profile):
    o = vv.VivahaOptions(profile=profile)
    served = o.disputed()
    assert len({(x["rule"], x["disagreement"]) for x in served}) == len(served) > 10
    for x in served:
        assert x["reason"]
        if x["disagreement"] is None:                       # a rule no variant moves
            assert x["selector"] is None and x["alternatives"] == [] and x["in_force"] == "veto"
            continue
        assert vv.DISAGREEMENT_SELECTORS[x["disagreement"]] == x["selector"]
        assert x["in_force"] == o.selectors()[x["disagreement"]]
        assert x["in_force"] not in x["alternatives"] and "profile" not in x["alternatives"]
        assert x["alternatives"] or x["selector"] == "allowed_hours"
        for value in x["alternatives"]:
            vv.VivahaOptions(profile=profile, **{x["selector"]: value})


def test_the_open_questions_follow_the_request():
    o = vv.VivahaOptions(profile="sinhala", solar_months="kona_open_gemini")
    [months] = [x for x in o.disputed() if x["selector"] == "solar_months"]
    assert months["in_force"] == "kona_open_gemini" and "kona" in months["alternatives"]


@pytest.mark.parametrize("bad", [
    {"tuesday": "ban"}, {"solar_months": "sinhala"}, {"kartari": "both"}, {"profile": "jaffna"},
    {"combustion_buffer_days": -1}])
def test_an_unknown_reading_is_refused(bad):
    with pytest.raises(ValueError):
        vv.VivahaOptions(**bad)
