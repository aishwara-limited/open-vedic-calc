"""Tables, rules, variants and edge cases of the porutham / porondam engine.

Every table here is typed in from the reconciled rule set, independently of
``bphs_core.porondam``. tests/test_porondam_golden.py holds the couples; this
module holds the rules those couples cannot reach (the golden set has no
couple with a sign count of 3, 4, 5, 8 or 12, no Nakath madhyama, no
friend-with-neutral lords, and so on), every selectable variant, and the edge
cases: the same star, padas, two-sign stars and boundary degrees.
"""
from __future__ import annotations

import threading
from collections import Counter
from datetime import date, time

import pytest

from bphs_core import compat, utils
from bphs_core import porondam as pd

V = pd.Variant
NAK = utils.NAKSHATRAS
SIGNS = utils.SIGNS


def star(name: str) -> int:
    return NAK.index(name) + 1


def pos(name: str, pada: int = 1, weekday: int | None = None) -> pd.MoonPosition:
    return pd.MoonPosition(star=star(name), pada=pada, weekday=weekday)


def first_pada_in(sign: str) -> pd.MoonPosition:
    """The first star-and-pada whose sign is *sign*."""
    for n in range(1, 28):
        for p in range(1, 5):
            position = pd.MoonPosition(star=n, pada=p)
            if position.sign_name == sign:
                return position
    raise AssertionError(sign)


# ---------------------------------------------------------------------------
# Master star table -- the shape assertions the rule set requires
# ---------------------------------------------------------------------------

def test_master_table_has_27_rows_in_order():
    assert [row.name for row in pd.STARS] == NAK


def _groups(attr: str) -> Counter:
    return Counter(getattr(row, attr) for row in pd.STARS)


def test_nine_stars_in_each_gana():
    assert _groups("gana") == {"deva": 9, "manushya": 9, "rakshasa": 9}


def test_rajju_groups_of_six_six_six_six_three():
    assert sorted(_groups("rajju").values()) == [3, 6, 6, 6, 6]
    assert _groups("rajju")["siro"] == 3


def test_nine_stars_in_each_nadi():
    assert _groups("nadi") == {"adi": 9, "madhya": 9, "antya": 9}


def test_linga_thirteen_male_eleven_female_three_neuter():
    assert _groups("linga") == {"male": 13, "female": 11, "neuter": 3}
    assert sorted(star_n for star_n, row in enumerate(pd.STARS, 1) if row.linga == "male") == [
        1, 2, 4, 6, 7, 8, 10, 14, 15, 18, 22, 25, 26]
    assert sorted(star_n for star_n, row in enumerate(pd.STARS, 1) if row.linga == "neuter") == [5, 19, 24]


def test_block_gotra_groups_of_four_with_pulaha_three():
    groups = _groups("gotra_block")
    assert groups.pop("Pulaha") == 3
    assert set(groups.values()) == {4}
    assert [pd.STARS[n - 1].gotra_block for n in (1, 4, 5, 8, 9, 12, 13, 16, 17, 20, 21, 23, 24, 27)] == [
        "Marichi", "Marichi", "Atri", "Atri", "Vasishtha", "Vasishtha", "Angiras", "Angiras",
        "Pulastya", "Pulastya", "Pulaha", "Pulaha", "Kratu", "Kratu"]


def test_cyclic_gotra_groups_of_four_with_marichi_three():
    groups = _groups("gotra_cyclic")
    assert groups.pop("Marichi") == 3
    assert set(groups.values()) == {4}
    # Abhijit takes a place on the 28-star circle: Shravana follows it.
    assert pd.STARS[star("Uttara Ashadha") - 1].gotra_cyclic == "Kratu"
    assert pd.STARS[star("Shravana") - 1].gotra_cyclic == "Vasishtha"


def test_varna_classes_five_five_five_four_four_four():
    groups = _groups("varna")
    assert [groups[v] for v in pd.VARNA_ORDER] == [5, 5, 5, 4, 4, 4]
    assert pd.VARNA_ORDER == ("Brahmana", "Kshatriya", "Vaishya", "Shudra", "Panchama", "Sankara")


def test_bird_and_element_groups_of_five_six_five_six_five():
    assert [_groups("bird")[b] for b in pd.BIRDS] == [5, 6, 5, 6, 5]
    assert [_groups("element")[e] for e in pd.ELEMENTS] == [5, 6, 5, 6, 5]


def test_eleven_kiri_stars_including_revati():
    kiri = [n for n, row in enumerate(pd.STARS, 1) if row.tree == "kiri"]
    assert kiri == [8, 9, 10, 11, 12, 18, 19, 21, 22, 25, 27]


def test_same_star_classes_eight_eleven_eight():
    assert _groups("same_star_class") == {"approved": 8, "ordinary": 11, "rejected": 8}
    approved = {row.name for row in pd.STARS if row.same_star_class == "approved"}
    assert approved == {"Rohini", "Ardra", "Magha", "Hasta", "Vishakha", "Shravana",
                        "Uttara Bhadrapada", "Revati"}
    rejected = {row.name for row in pd.STARS if row.same_star_class == "rejected"}
    assert rejected == {"Bharani", "Ashlesha", "Swati", "Jyeshtha", "Mula", "Dhanishta",
                        "Shatabhisha", "Purva Bhadrapada"}


@pytest.mark.parametrize("name", NAK)
def test_gana_yoni_and_nadi_agree_with_the_ashtakoota_tables(name):
    row = pd.STARS[NAK.index(name)]
    assert row.gana == compat.NAKSHATRA_GANA[name]
    assert row.yoni == compat.NAKSHATRA_YONI[name][0]
    assert row.yoni_sex == compat.NAKSHATRA_YONI[name][1]
    assert row.nadi == compat._nakshatra_nadi(name).lower().replace("aadi", "adi")


def test_rajju_by_star():
    expected = {
        "pada": [1, 9, 10, 18, 19, 27], "kati": [2, 8, 11, 17, 20, 26],
        "nabhi": [3, 7, 12, 16, 21, 25], "kantha": [4, 6, 13, 15, 22, 24], "siro": [5, 14, 23],
    }
    for group, stars in expected.items():
        assert [n for n, row in enumerate(pd.STARS, 1) if row.rajju == group] == stars


# ---------------------------------------------------------------------------
# Positions: star, pada and sign from a longitude; half-open boundaries
# ---------------------------------------------------------------------------

def test_sign_from_star_and_pada_follows_the_formula():
    for n in range(1, 28):
        for p in range(1, 5):
            assert pd.MoonPosition(star=n, pada=p).sign == ((n - 1) * 4 + (p - 1)) // 9 + 1


@pytest.mark.parametrize("lon,star_n,pada,sign", [
    (0.0, 1, 1, 1),
    (3.0 + 1 / 3, 1, 2, 1),           # exactly on a pada boundary: the later pada
    (13.0 + 1 / 3, 2, 1, 1),          # exactly on a star boundary: the later star
    (30.0, 3, 2, 2),                  # exactly on a sign boundary: the later sign
    (29.999999, 3, 1, 1),
    (359.999999, 27, 4, 12),
    (360.0, 1, 1, 1),
    (-0.000001, 27, 4, 12),
])
def test_boundaries_are_half_open(lon, star_n, pada, sign):
    position = pd.position_from_longitude(lon)
    assert (position.star, position.pada, position.sign) == (star_n, pada, sign)


@pytest.mark.parametrize("lon,near", [
    (0.0, True), (1 / 60 - 1e-9, True), (1 / 60, False), (1.5, False),
    (3.0 + 1 / 3 - 0.5 / 60, True), (30.0 + 0.9 / 60, True), (101.5, False), (100.0, True),
    (360.0 - 0.5 / 60, True),
])
def test_near_boundary_flags_a_moon_within_one_arcminute(lon, near):
    assert pd.position_from_longitude(lon).near_boundary is near


@pytest.mark.parametrize("bad", [{"star": 0, "pada": 1}, {"star": 28, "pada": 1},
                                 {"star": 1, "pada": 0}, {"star": 1, "pada": 5},
                                 {"star": 1, "pada": 1, "weekday": 7},
                                 {"star": 1, "pada": 1, "weekday": -1},
                                 {"star": True, "pada": 1}])
def test_a_position_outside_its_range_is_refused(bad):
    with pytest.raises(ValueError):
        pd.MoonPosition(**bad)


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_a_non_finite_longitude_is_refused(bad):
    with pytest.raises(ValueError):
        pd.position_from_longitude(bad)


def test_a_longitude_that_wraps_onto_360_stays_in_the_last_pada():
    # A tiny negative longitude wraps to exactly 360.0 under Python's float
    # modulo, so the pada index reaches 108 -- one past the last pada.  It is
    # the last pada of Revati, never a 28th star.
    assert (-1e-20) % 360.0 == 360.0   # the clamp is reachable, not dead code
    position = pd.position_from_longitude(-1e-20)
    assert (position.star, position.pada, position.sign) == (27, 4, 12)


TWO_SIGN_STARS = ("Krittika", "Mrigashira", "Punarvasu", "Uttara Phalguni", "Chitra",
                  "Vishakha", "Uttara Ashadha", "Dhanishta", "Purva Bhadrapada")


def test_exactly_nine_stars_lie_in_two_signs():
    two = [name for name in NAK
           if len({pd.MoonPosition(star=star(name), pada=p).sign for p in range(1, 5)}) == 2]
    assert tuple(two) == TWO_SIGN_STARS


@pytest.mark.parametrize("name", TWO_SIGN_STARS)
def test_the_pada_fixes_the_sign_of_a_two_sign_star(name):
    signs = [pd.MoonPosition(star=star(name), pada=p).sign for p in range(1, 5)]
    split = next(i for i in range(1, 4) if signs[i] != signs[i - 1])
    before = pd.MoonPosition(star=star(name), pada=split)
    after = pd.MoonPosition(star=star(name), pada=split + 1)
    other = pos("Hasta", 2)   # a Virgo partner, away from every split
    # Both sides of the split are graded on their own sign, so Rasi, Rasi
    # Athipathi and Vasiyam can move with the pada alone.
    r_before = pd.match_tamil(before, other)
    r_after = pd.match_tamil(after, other)
    assert r_after.sign_count == r_before.sign_count - 1 or (r_before.sign_count == 1 and r_after.sign_count == 12)
    assert r_before.star_count == r_after.star_count


# ---------------------------------------------------------------------------
# The count table (section 2.7) and the sign-count table (section 2.8)
# ---------------------------------------------------------------------------

# c: Tamil Dinam, Sinhala Nakath, Mahendram, Tamil Stree Deergham, Sinhala Stree Deergha
COUNT_TABLE = {
    2: "U U x x x", 3: "x M x x x", 4: "U U U x x", 5: "x M x x x", 6: "U U x x x",
    7: "x M U x x", 8: "U U x M x", 9: "U U x M x", 10: "x x U M M", 11: "U U x M M",
    12: "x M x M M", 13: "U U U M M", 14: "x M x U U", 15: "U U x U U", 16: "x M U U U",
    17: "x U x U U", 18: "U U x U U", 19: "x x U U U", 20: "U U x U U", 21: "x M x U U",
    22: "x U U U U", 23: "x M x U U", 24: "U U x U U", 25: "x M U U U", 26: "U U x U U",
    27: "x U x U U",  # Dinam: Ashwini to Revati lie in different signs
}


@pytest.mark.parametrize("c", sorted(COUNT_TABLE))
def test_count_table(c):
    bride = pos("Ashwini", 1)
    groom = pd.MoonPosition(star=c, pada=1)
    tamil = pd.match_tamil(bride, groom)
    sinhala = pd.match_sinhala(bride, groom)
    assert tamil.star_count == c
    di, nk, ma, tsd, ssd = COUNT_TABLE[c].split()
    assert tamil.grade("dinam") == di
    assert sinhala.grade("nakath") == nk
    assert tamil.grade("mahendram") == ma
    assert sinhala.grade("mahendra") == ma
    assert tamil.grade("stree_deergham") == tsd
    assert sinhala.grade("stree_deergha") == ssd


def test_the_27th_star_passes_dinam_only_in_the_same_sign():
    # Pushya 1 and Punarvasu 4 share Cancer; Ashwini and Revati do not.
    assert pd.match_tamil(pos("Pushya", 1), pos("Punarvasu", 4)).grade("dinam") == "U"
    assert pd.match_tamil(pos("Ashwini", 1), pos("Revati", 4)).grade("dinam") == "x"


# Ayusha by c28 (difference in brackets in the rule set).
AYUSHA = {1: "U", 2: "x", 3: "x", 4: "x", 5: "x", 6: "M", 7: "M", 8: "M", 9: "M", 10: "M",
          11: "U", 12: "U", 13: "U", 14: "U", 15: "U", 16: "U", 17: "U", 18: "U", 19: "U",
          20: "M", 21: "M", 22: "M", 23: "M", 24: "M", 25: "x", 26: "x", 27: "x", 28: "x"}


@pytest.mark.parametrize("c28", sorted(AYUSHA))
def test_ayusha_bands(c28):
    diff = pd.ayusha_difference(c28)
    assert diff == (0 if c28 in (1, 15) else abs(30 - 2 * c28))
    assert pd.ayusha_grade(diff) == AYUSHA[c28]


def test_the_28_star_count_steps_over_abhijit():
    # Uttara Ashadha (21) to Shravana (22) crosses Abhijit: c 2, c28 3.
    report = pd.match_sinhala(pos("Uttara Ashadha"), pos("Shravana"))
    assert (report.star_count, report.star_count_28) == (2, 3)
    # Ashwini to Uttara Ashadha does not.
    report = pd.match_sinhala(pos("Ashwini"), pos("Uttara Ashadha"))
    assert (report.star_count, report.star_count_28) == (21, 21)
    # Shravana to Ashwini wraps and crosses nothing: 22 -> 27 -> 1.
    report = pd.match_sinhala(pos("Shravana"), pos("Ashwini"))
    assert (report.star_count, report.star_count_28) == (7, 7)


# r: Tamil Rasi (reconciled), Sinhala Rashi (different stars, r != 1)
SIGN_COUNT_TABLE = {2: "x x", 3: "M M", 4: "M M", 5: "M x", 6: "x x", 7: "U U",
                    8: "x M", 9: "U U", 10: "U U", 11: "U U", 12: "x M"}


@pytest.mark.parametrize("r", sorted(SIGN_COUNT_TABLE))
def test_sign_count_table(r):
    bride = first_pada_in("Gemini")
    groom = first_pada_in(SIGNS[(2 + r - 1) % 12])
    tamil = pd.match_tamil(bride, groom)
    assert tamil.sign_count == r
    ra, rs = SIGN_COUNT_TABLE[r].split()
    assert tamil.grade("rasi") == ra
    assert pd.match_sinhala(bride, groom).grade("rashi") == rs


@pytest.mark.parametrize("b,g", [("Cancer", "Capricorn"), ("Capricorn", "Cancer"),
                                 ("Leo", "Aquarius"), ("Aquarius", "Leo")])
def test_two_seventh_pairs_fail_tamil_rasi_in_either_direction(b, g):
    report = pd.match_tamil(first_pada_in(b), first_pada_in(g))
    assert report.sign_count == 7
    assert report.grade("rasi") == "x"
    # The Sinhala Rashi has no such exception.
    assert pd.match_sinhala(first_pada_in(b), first_pada_in(g)).grade("rashi") == "U"


def test_rasi_same_sign_passes_and_flags_stree_purva_when_the_bride_is_first():
    report = pd.match_tamil(pos("Ashwini"), pos("Bharani"))
    assert report.grade("rasi") == "U"
    assert "stree_purva" in report.flags
    report = pd.match_tamil(pos("Bharani"), pos("Ashwini"))
    assert "stree_purva" not in report.flags


@pytest.mark.parametrize("bride,groom,grade", [
    (("Bharani", 1), ("Ashwini", 1), "U"),   # groom's star earlier
    (("Ashwini", 1), ("Bharani", 1), "M"),   # bride's star earlier
    (("Rohini", 2), ("Rohini", 1), "U"),     # same star, groom's pada earlier
    (("Rohini", 1), ("Rohini", 2), "M"),     # same star, bride's pada earlier
    (("Rohini", 1), ("Rohini", 1), "M"),     # same star, same pada
])
def test_sinhala_rashi_same_sign(bride, groom, grade):
    assert pd.match_sinhala(pos(*bride), pos(*groom)).grade("rashi") == grade


# ---------------------------------------------------------------------------
# Sign lords, Vasya
# ---------------------------------------------------------------------------

LORD_SIGN = {"Sun": "Leo", "Moon": "Cancer", "Mars": "Aries", "Mercury": "Gemini",
             "Jupiter": "Sagittarius", "Venus": "Taurus", "Saturn": "Capricorn"}
LORDS = ("Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn")
# Rows: the bride's lord; columns: the groom's lord, in LORDS order.
LORD_MATRIX = {
    "Sun":     "U U U M U x x",
    "Moon":    "U U M x M x x",
    "Mars":    "U M U x U M x",
    "Mercury": "M x x U x U M",
    "Jupiter": "U M U x U x M",
    "Venus":   "x x M U x U U",
    "Saturn":  "x x x M M U U",
}
LORD_MATRIX_B = {  # specification B's grading: friend + neutral U, friend + enemy M
    "Sun":     "U U U U U x x",
    "Moon":    "U U U M U x x",
    "Mars":    "U U U x U M x",
    "Mercury": "U M x U x U U",
    "Jupiter": "U U U x U x M",
    "Venus":   "x x M U x U U",
    "Saturn":  "x x x U M U U",
}


@pytest.mark.parametrize("bride_lord", LORDS)
def test_rasi_athipathi_matrix(bride_lord):
    for groom_lord, cell, cell_b in zip(LORDS, LORD_MATRIX[bride_lord].split(),
                                        LORD_MATRIX_B[bride_lord].split()):
        bride = first_pada_in(LORD_SIGN[bride_lord])
        groom = first_pada_in(LORD_SIGN[groom_lord])
        assert pd.match_tamil(bride, groom).grade("rasi_athipathi") == cell, (bride_lord, groom_lord)
        assert pd.match_sinhala(bride, groom).grade("rashyadhipathi") == cell
        assert pd.match_tamil(bride, groom, [V.LORD_B]).grade("rasi_athipathi") == cell_b
        assert pd.match_sinhala(bride, groom, [V.LORD_B]).grade("rashyadhipathi") == cell_b


def test_the_lord_friendship_table_is_the_one_the_engine_already_serves():
    friends = {"Sun": {"Moon", "Mars", "Jupiter"}, "Moon": {"Sun", "Mercury"},
               "Mars": {"Sun", "Moon", "Jupiter"}, "Mercury": {"Sun", "Venus"},
               "Jupiter": {"Sun", "Moon", "Mars"}, "Venus": {"Mercury", "Saturn"},
               "Saturn": {"Mercury", "Venus"}}
    enemies = {"Sun": {"Venus", "Saturn"}, "Moon": set(), "Mars": {"Mercury"},
               "Mercury": {"Moon"}, "Jupiter": {"Mercury", "Venus"},
               "Venus": {"Sun", "Moon"}, "Saturn": {"Sun", "Moon", "Mars"}}
    for planet in LORDS:
        assert set(utils._FRIENDLY[planet]) == friends[planet]
        assert set(utils._ENEMY[planet]) == enemies[planet]


@pytest.mark.parametrize("bride_lord", LORDS)
def test_rasi_athipathi_directional_variant(bride_lord):
    for groom_lord in LORDS:
        bride = first_pada_in(LORD_SIGN[bride_lord])
        groom = first_pada_in(LORD_SIGN[groom_lord])
        if bride_lord == groom_lord or groom_lord in utils._FRIENDLY[bride_lord]:
            want = "U"
        elif groom_lord in utils._ENEMY[bride_lord]:
            want = "x"
        else:
            want = "M"
        assert pd.match_tamil(bride, groom, [V.LORD_DIRECTIONAL]).grade("rasi_athipathi") == want


VASYA = {
    "Aries": {"Leo", "Scorpio"}, "Taurus": {"Cancer", "Libra"}, "Gemini": {"Virgo"},
    "Cancer": {"Scorpio", "Sagittarius"}, "Leo": {"Libra"}, "Virgo": {"Gemini", "Pisces"},
    "Libra": {"Virgo", "Capricorn"}, "Scorpio": {"Cancer"}, "Sagittarius": {"Pisces"},
    "Capricorn": {"Aries", "Aquarius"}, "Aquarius": {"Aries"}, "Pisces": {"Capricorn"},
}
VASYA_PK = {**VASYA, "Libra": {"Capricorn"}, "Scorpio": {"Cancer", "Virgo"}}


@pytest.mark.parametrize("variants,table", [((), VASYA), ((V.VASYA_PK,), VASYA_PK)])
def test_vasiyam_every_ordered_sign_pair(variants, table):
    for b in SIGNS:
        for g in SIGNS:
            if b == g:
                want = "x"
            elif g in table[b]:
                want = "U"
            elif b in table[g]:
                want = "M"
            else:
                want = "x"
            bride, groom = first_pada_in(b), first_pada_in(g)
            assert pd.match_tamil(bride, groom, variants).grade("vasiyam") == want, (b, g)
            assert pd.match_sinhala(bride, groom, variants).grade("vashya") == want, (b, g)


def test_no_sign_is_vasya_to_itself():
    for sign, vasya in pd.VASYA.items():
        assert sign not in vasya


def test_vasiyam_one_way_variant_drops_the_reverse_only_medium():
    bride, groom = first_pada_in("Pisces"), first_pada_in("Virgo")   # only the bride's is vasya
    assert pd.match_tamil(bride, groom).grade("vasiyam") == "M"
    assert pd.match_tamil(bride, groom, [V.VASYA_ONEWAY]).grade("vasiyam") == "x"
    bride, groom = first_pada_in("Virgo"), first_pada_in("Pisces")
    assert pd.match_tamil(bride, groom, [V.VASYA_ONEWAY]).grade("vasiyam") == "U"


# ---------------------------------------------------------------------------
# Yoni, Rajju, Vedha, Gana
# ---------------------------------------------------------------------------

HOSTILE = [("cow", "tiger"), ("elephant", "lion"), ("horse", "buffalo"), ("dog", "deer"),
           ("serpent", "mongoose"), ("monkey", "goat"), ("cat", "rat")]


def _star_with_yoni(animal: str) -> pd.MoonPosition:
    return pd.MoonPosition(star=next(n for n, row in enumerate(pd.STARS, 1) if row.yoni == animal), pada=1)


@pytest.mark.parametrize("a,b", HOSTILE)
def test_the_seven_hostile_yoni_pairs_fail_in_both_directions(a, b):
    for x, y in ((a, b), (b, a)):
        assert pd.match_tamil(_star_with_yoni(x), _star_with_yoni(y)).grade("yoni") == "x"
        assert pd.match_tamil(_star_with_yoni(x), _star_with_yoni(y), [V.YONI_BINARY]).grade("yoni") == "x"


def test_yoni_grades_same_animal_full_and_other_pairs_medium():
    assert pd.match_tamil(pos("Ashwini"), pos("Shatabhisha")).grade("yoni") == "U"   # horse, horse
    assert pd.match_tamil(pos("Ashwini"), pos("Bharani")).grade("yoni") == "M"       # horse, elephant
    assert pd.match_sinhala(pos("Ashwini"), pos("Bharani")).grade("yoni") == "M"


def test_yoni_serpent_rat_variant():
    serpent, rat = _star_with_yoni("serpent"), _star_with_yoni("rat")
    assert pd.match_tamil(serpent, rat).grade("yoni") == "M"
    assert pd.match_tamil(serpent, rat, [V.YONI_RAT]).grade("yoni") == "x"
    assert pd.match_sinhala(rat, serpent, [V.YONI_RAT]).grade("yoni") == "x"


def test_yoni_vendor_animals_variant_swaps_the_two_phalgunis():
    # Purva Phalguni becomes the cow and Uttara Phalguni the rat.
    tiger = _star_with_yoni("tiger")
    assert pd.match_tamil(pos("Purva Phalguni"), tiger).grade("yoni") == "M"
    assert pd.match_tamil(pos("Purva Phalguni"), tiger, [V.YONI_PK_ANIMALS]).grade("yoni") == "x"
    assert pd.match_tamil(pos("Uttara Phalguni"), tiger).grade("yoni") == "x"
    assert pd.match_tamil(pos("Uttara Phalguni"), tiger, [V.YONI_PK_ANIMALS]).grade("yoni") == "M"
    cat = _star_with_yoni("cat")
    assert pd.match_tamil(pos("Uttara Phalguni"), cat, [V.YONI_PK_ANIMALS]).grade("yoni") == "x"


def test_yoni_sex_variant_and_contested_cells():
    """Default Yoni grades stay animal-only; V-YONI-SEX applies animal sex
    (B. V. Raman, Muhurtha, Ch. XI), and contested_cell marks every pair where
    the two readings disagree."""
    hostile_pairs = {frozenset(p) for p in HOSTILE}
    for b in range(1, 28):
        for g in range(1, 28):
            bride, groom = pd.MoonPosition(star=b, pada=1), pd.MoonPosition(star=g, pada=1)
            ba, bs = compat.NAKSHATRA_YONI[NAK[b - 1]]
            ga, gs = compat.NAKSHATRA_YONI[NAK[g - 1]]
            is_hostile = ba != ga and frozenset((ba, ga)) in hostile_pairs
            want_default = "x" if is_hostile else ("U" if ba == ga else "M")
            if is_hostile:
                want_sex = "x"
            elif bs == "female" and gs == "male":
                want_sex = "U"
            elif bs == "female" and gs == "female":
                want_sex = "M"
            else:
                want_sex = "x"
            want_contested = want_default != want_sex

            for match in (pd.match_tamil, pd.match_sinhala):
                default_res = match(bride, groom).match("yoni")
                sex_res = match(bride, groom, [V.YONI_SEX]).match("yoni")
                assert default_res.grade == want_default, (b, g)
                assert sex_res.grade == want_sex, (b, g)
                assert default_res.contested_cell is want_contested, (b, g)
                assert sex_res.contested_cell is want_contested, (b, g)

    # Named examples: male-male, reversed-sex same animal, proper-sex same/different,
    # female-female different animal, hostile.
    assert pd.match_tamil(pos("Ashwini"), pos("Ashwini")).match("yoni").contested_cell is True
    assert pd.match_tamil(pos("Ashwini"), pos("Ashwini"), [V.YONI_SEX]).grade("yoni") == "x"
    assert pd.match_tamil(pos("Ashwini"), pos("Shatabhisha"), [V.YONI_SEX]).grade("yoni") == "x"
    assert pd.match_tamil(pos("Shatabhisha"), pos("Ashwini")).match("yoni").contested_cell is False
    assert pd.match_tamil(pos("Shatabhisha"), pos("Ashwini"), [V.YONI_SEX]).grade("yoni") == "U"
    assert pd.match_tamil(pos("Krittika"), pos("Ashwini"), [V.YONI_SEX]).grade("yoni") == "U"
    assert pd.match_tamil(pos("Krittika"), pos("Anuradha")).match("yoni").contested_cell is False
    # Composes with V-YONI-RAT: female serpent (Mrigashira) + male rat (Magha) fails under both.
    assert pd.match_tamil(pos("Mrigashira"), pos("Magha"), [V.YONI_SEX]).grade("yoni") == "U"
    assert pd.match_tamil(pos("Mrigashira"), pos("Magha"), [V.YONI_SEX, V.YONI_RAT]).grade("yoni") == "x"
    # Mutually exclusive with V-YONI-BINARY in both systems.
    for match in (pd.match_tamil, pd.match_sinhala):
        with pytest.raises(ValueError, match="cannot be combined"):
            match(pos("Ashwini"), pos("Bharani"), [V.YONI_BINARY, V.YONI_SEX])


def test_rajju_same_group_fails_and_the_aroha_variant_waives_a_rising_falling_pair():
    # Ashwini (1st of its run, ascending) and Ashlesha (9th, descending), both foot.
    assert pd.match_tamil(pos("Ashwini"), pos("Ashlesha")).grade("rajju") == "x"
    assert pd.match_tamil(pos("Ashwini"), pos("Ashlesha"), [V.RAJJU_ARO]).grade("rajju") == "U"
    assert pd.match_sinhala(pos("Ashwini"), pos("Ashlesha"), [V.RAJJU_ARO]).grade("rajju") == "U"
    # Ashwini and Magha (1st of the next run) both ascend: not waived.
    assert pd.match_tamil(pos("Ashwini"), pos("Magha"), [V.RAJJU_ARO]).grade("rajju") == "x"
    # Head stars are never waived.
    assert pd.match_tamil(pos("Mrigashira"), pos("Chitra"), [V.RAJJU_ARO]).grade("rajju") == "x"
    assert pd.match_tamil(pos("Ashwini"), pos("Bharani")).grade("rajju") == "U"


VEDHA = [("Ashwini", "Jyeshtha"), ("Bharani", "Anuradha"), ("Krittika", "Vishakha"),
         ("Rohini", "Swati"), ("Ardra", "Shravana"), ("Punarvasu", "Uttara Ashadha"),
         ("Pushya", "Purva Ashadha"), ("Ashlesha", "Mula"), ("Magha", "Revati"),
         ("Purva Phalguni", "Uttara Bhadrapada"), ("Uttara Phalguni", "Purva Bhadrapada"),
         ("Hasta", "Shatabhisha"), ("Mrigashira", "Chitra"), ("Mrigashira", "Dhanishta"),
         ("Chitra", "Dhanishta")]


def test_exactly_the_fifteen_vedha_pairs_fail():
    pairs = {frozenset((star(a), star(b))) for a, b in VEDHA}
    assert len(pairs) == 15
    for b in range(1, 28):
        for g in range(1, 28):
            want = "x" if frozenset((b, g)) in pairs else "U"
            bride, groom = pd.MoonPosition(star=b, pada=1), pd.MoonPosition(star=g, pada=1)
            assert pd.match_tamil(bride, groom).grade("vedhai") == want
            assert pd.match_sinhala(bride, groom).grade("vedha") == want


def test_rajju_direction_by_place_in_the_run_of_nine():
    expected = ["ascending"] * 4 + ["head"] + ["descending"] * 4
    for start in (1, 10, 19):
        assert [pd.rajju_direction(n) for n in range(start, start + 9)] == expected
    # Every head star is a siro star, so no head star is ever waived.
    assert {row.rajju for n, row in enumerate(pd.STARS, 1) if pd.rajju_direction(n) == "head"} == {"siro"}


def test_vedha_kerala_variant_omits_two_triad_pairs():
    for a, b in (("Mrigashira", "Chitra"), ("Chitra", "Dhanishta")):
        assert pd.match_tamil(pos(a), pos(b), [V.VEDHA_KERALA]).grade("vedhai") == "U"
    assert pd.match_tamil(pos("Mrigashira"), pos("Dhanishta"), [V.VEDHA_KERALA]).grade("vedhai") == "x"


GANA_STAR = {"deva": "Ashwini", "manushya": "Bharani", "rakshasa": "Krittika"}
TAMIL_GANA = {("deva", "deva"): "U", ("manushya", "manushya"): "U", ("rakshasa", "rakshasa"): "U",
              ("deva", "manushya"): "M", ("manushya", "deva"): "M",
              ("deva", "rakshasa"): "M", ("manushya", "rakshasa"): "M",
              ("rakshasa", "deva"): "x", ("rakshasa", "manushya"): "x"}
STRICT_GANA = {**TAMIL_GANA, ("deva", "rakshasa"): "x", ("manushya", "rakshasa"): "x"}


@pytest.mark.parametrize("pair", sorted(TAMIL_GANA))
def test_gana(pair):
    bride, groom = pos(GANA_STAR[pair[0]]), pos(GANA_STAR[pair[1]])
    assert pd.match_tamil(bride, groom).grade("ganam") == TAMIL_GANA[pair]
    assert pd.match_tamil(bride, groom, [V.GANA_STRICT]).grade("ganam") == STRICT_GANA[pair]
    assert pd.match_sinhala(bride, groom).grade("gana") == STRICT_GANA[pair]


def test_two_rakshasa_stars_carry_the_caution_note():
    report = pd.match_tamil(pos("Krittika"), pos("Ashlesha"))
    assert report.grade("ganam") == "U"
    assert any("not recommended" in note for note in report.match("ganam").notes)


# ---------------------------------------------------------------------------
# Tamil variants on Dinam and Stree Deergham
# ---------------------------------------------------------------------------

def test_dinam_remainder_variant_adds_17_22_and_27_in_any_sign():
    bride = pos("Ashwini")
    for c in (17, 22, 27):
        groom = pd.MoonPosition(star=c, pada=1)
        assert pd.match_tamil(bride, groom).grade("dinam") == "x"
        assert pd.match_tamil(bride, groom, [V.DINA_R]).grade("dinam") == "U"
    # It changes nothing for the counts it does not name.
    for c in (3, 5, 7, 10, 12, 14, 16, 19, 21, 23, 25):
        groom = pd.MoonPosition(star=c, pada=1)
        assert pd.match_tamil(bride, groom, [V.DINA_R]).grade("dinam") == "x"


def test_dinam_27th_always_fails_under_its_variant():
    assert pd.match_tamil(pos("Pushya", 1), pos("Punarvasu", 4), [V.DINA_27X]).grade("dinam") == "x"


@pytest.mark.parametrize("name,klass", [("Rohini", "U"), ("Ashwini", "M"), ("Bharani", "x")])
def test_dinam_same_star_by_class(name, klass):
    assert pd.match_tamil(pos(name, 2), pos(name, 1)).grade("dinam") == klass
    # The same pada always fails by default, and follows the class under its variant.
    assert pd.match_tamil(pos(name, 2), pos(name, 2)).grade("dinam") == "x"
    assert pd.match_tamil(pos(name, 2), pos(name, 2), [V.DINA_SAMEPADA_CLASS]).grade("dinam") == klass


@pytest.mark.parametrize("name,default,vendor", [
    ("Pushya", "M", "U"), ("Vishakha", "U", "M"), ("Uttara Bhadrapada", "U", "M"),
    ("Revati", "U", "M"), ("Rohini", "U", "U"), ("Bharani", "x", "x"),
])
def test_same_star_vendor_class_variant(name, default, vendor):
    bride, groom = pos(name, 4), pos(name, 3)
    if bride.sign != groom.sign:
        bride, groom = pos(name, 2), pos(name, 1)
    assert pd.match_tamil(bride, groom).grade("dinam") == default
    assert pd.match_tamil(bride, groom, [V.SAMESTAR_PK]).grade("dinam") == vendor


def test_same_star_in_two_signs_is_graded_by_class_and_flagged():
    report = pd.match_tamil(pos("Krittika", 1), pos("Krittika", 3))
    assert report.grade("dinam") == "M"   # ordinary star, different padas
    assert "same_star_two_signs" in report.flags
    assert "same_star_two_signs" not in pd.match_tamil(pos("Krittika", 2), pos("Krittika", 3)).flags


def test_sinhala_flags_the_same_star_in_two_signs():
    # Krittika 1 is in Aries, Krittika 2 in Taurus.
    report = pd.match_sinhala(pos("Krittika", 1), pos("Krittika", 2))
    assert report.flags == ("same_star", "same_star_two_signs")
    assert pd.match_sinhala(pos("Krittika", 2), pos("Krittika", 3)).flags == ("same_star",)


@pytest.mark.parametrize("variant,expected", [
    (None, {7: "x", 8: "M", 9: "M", 10: "M", 13: "M", 14: "U", 15: "U", 16: "U"}),
    (V.SD_9, {7: "x", 8: "x", 9: "x", 10: "M", 13: "M", 14: "U", 15: "U", 16: "U"}),
    (V.SD_13, {7: "x", 8: "x", 9: "x", 10: "x", 13: "x", 14: "U", 15: "U", 16: "U"}),
    (V.SD_15, {7: "x", 8: "x", 9: "x", 10: "x", 13: "x", 14: "x", 15: "x", 16: "U"}),
])
def test_stree_deergham_variants(variant, expected):
    variants = [variant] if variant else []
    for c, grade in expected.items():
        groom = pd.MoonPosition(star=c, pada=1)
        assert pd.match_tamil(pos("Ashwini"), groom, variants).grade("stree_deergham") == grade, c


# ---------------------------------------------------------------------------
# Tamil Rasi variants
# ---------------------------------------------------------------------------

def _rasi(b: str, g: str, variants=(), bride=None, groom=None) -> str:
    bride = bride or first_pada_in(b)
    groom = groom or first_pada_in(g)
    return pd.match_tamil(bride, groom, variants).grade("rasi")


def test_rasi_raman_variant():
    for r in range(1, 13):
        g = SIGNS[(r - 1) % 12]
        want = "U" if r == 1 or r >= 7 else "x"
        assert _rasi("Aries", g, [V.RASI_R]) == want, r
    assert _rasi("Cancer", "Capricorn", [V.RASI_R]) == "U"


def test_rasi_calculator_variant():
    assert _rasi("Aries", "Gemini", [V.RASI_B]) == "U"        # 3rd
    assert _rasi("Aries", "Taurus", [V.RASI_B]) == "x"        # 2nd
    assert _rasi("Aries", "Virgo", [V.RASI_B]) == "U"         # exempt 6th
    assert _rasi("Taurus", "Libra", [V.RASI_B]) == "U"        # exempt 6th, same lord
    assert _rasi("Scorpio", "Aries", [V.RASI_B]) == "U"       # exempt 6th, same lord
    assert _rasi("Leo", "Capricorn", [V.RASI_B]) == "x"       # 6th, not on B's list
    assert _rasi("Aries", "Scorpio", [V.RASI_B]) == "U"       # exempt 8th
    assert _rasi("Libra", "Taurus", [V.RASI_B]) == "U"        # exempt 8th
    assert _rasi("Taurus", "Sagittarius", [V.RASI_B]) == "x"  # 8th
    assert _rasi("Aries", "Pisces", [V.RASI_B]) == "x"        # 12th
    assert _rasi("Cancer", "Capricorn", [V.RASI_B]) == "x"
    assert _rasi("Aries", "Libra", [V.RASI_B]) == "U"
    # Same sign: fails when the bride's star is first, passes otherwise.
    assert _rasi("", "", [V.RASI_B], pos("Ashwini"), pos("Bharani")) == "x"
    assert _rasi("", "", [V.RASI_B], pos("Bharani"), pos("Ashwini")) == "U"
    assert _rasi("", "", [V.RASI_B], pos("Bharani", 1), pos("Bharani", 2)) == "U"


def test_rasi_favourable_six_eight_variant():
    # Classical Subha Shashtashtaka (even sign -> 6th): the six 6th-house pairs
    # whose sign lords are the same planet or friends (Muhurta Chintamani vv. 46-47;
    # B. V. Raman, Muhurtha, Ch. XI Rasi Kuta).
    subha_sixth = {
        ("Taurus", "Libra"), ("Cancer", "Sagittarius"), ("Virgo", "Aquarius"),
        ("Scorpio", "Aries"), ("Capricorn", "Gemini"), ("Pisces", "Leo"),
    }
    ashubha_sixth = {
        ("Aries", "Virgo"), ("Gemini", "Scorpio"), ("Leo", "Capricorn"),
        ("Libra", "Pisces"), ("Sagittarius", "Taurus"), ("Aquarius", "Cancer"),
    }
    for b, g in subha_sixth:
        assert _rasi(b, g) == "x"
        assert _rasi(b, g, [V.RASI_68X]) == "U", (b, g)
        lb, lg = utils.SIGN_LORDS[b], utils.SIGN_LORDS[g]
        assert lb == lg or lg in utils._FRIENDLY[lb] or lb in utils._FRIENDLY[lg], (b, g)
    for b, g in ashubha_sixth:
        assert _rasi(b, g, [V.RASI_68X]) == "x", (b, g)
        lb, lg = utils.SIGN_LORDS[b], utils.SIGN_LORDS[g]
        assert lg in utils._ENEMY[lb] or lb in utils._ENEMY[lg], (b, g)
    assert _rasi("Aries", "Gemini", [V.RASI_68X]) == "M"


def test_rasi_68x_with_direction_variant_counts_from_groom():
    # With V-DIR, sign count and the 6th-house exemption both run from groom to bride.
    hits = [
        (b, g)
        for b in SIGNS for g in SIGNS
        if _rasi(b, g, [V.DIR]) == "x" and _rasi(b, g, [V.DIR, V.RASI_68X]) == "U"
    ]
    assert set(hits) == {
        ("Libra", "Taurus"), ("Sagittarius", "Cancer"), ("Aquarius", "Virgo"),
        ("Aries", "Scorpio"), ("Gemini", "Capricorn"), ("Leo", "Pisces"),
    }


# ---------------------------------------------------------------------------
# The direction variant
# ---------------------------------------------------------------------------

def test_count_direction_variant_counts_from_the_groom():
    bride, groom = pos("Ashwini"), pos("Krittika")
    default = pd.match_tamil(bride, groom)
    flipped = pd.match_tamil(bride, groom, [V.DIR])
    assert (default.star_count, default.reverse_star_count) == (3, 26)
    assert (flipped.star_count, flipped.reverse_star_count) == (26, 3)
    assert default.grade("mahendram") == "x"
    assert flipped.grade("stree_deergham") == "U"
    assert default.grade("stree_deergham") == "x"
    sinhala = pd.match_sinhala(first_pada_in("Aries"), first_pada_in("Gemini"), [V.DIR])
    assert sinhala.sign_count == 11
    assert sinhala.star_count_28 == pd.match_sinhala(first_pada_in("Gemini"), first_pada_in("Aries")).star_count_28


# ---------------------------------------------------------------------------
# Sinhala points and their variants
# ---------------------------------------------------------------------------

def test_nakath_reverse_count_medium_and_binary_variant():
    bride = pos("Ashwini")
    for c in (3, 5, 7, 12, 14, 16, 21, 23, 25):
        groom = pd.MoonPosition(star=c, pada=1)
        assert pd.match_sinhala(bride, groom).grade("nakath") == "M"
        assert pd.match_sinhala(bride, groom, [V.NAKATH_BINARY]).grade("nakath") == "x"
    for c in (10, 19):
        assert pd.match_sinhala(bride, pd.MoonPosition(star=c, pada=1)).grade("nakath") == "x"


@pytest.mark.parametrize("bride,groom,default,b_variant,class_variant", [
    (("Rohini", 2), ("Rohini", 1), "U", "U", "U"),
    (("Rohini", 1), ("Rohini", 2), "M", "x", "U"),
    (("Rohini", 1), ("Rohini", 1), "x", "x", "x"),
    (("Krittika", 1), ("Krittika", 2), "x", "x", "M"),   # Aries and Taurus
    (("Bharani", 3), ("Bharani", 1), "U", "U", "x"),
])
def test_nakath_same_star(bride, groom, default, b_variant, class_variant):
    b, g = pos(*bride), pos(*groom)
    report = pd.match_sinhala(b, g)
    assert report.grade("nakath") == default
    assert any("same-star class" in note for note in report.match("nakath").notes)
    assert pd.match_sinhala(b, g, [V.NAKATH_SAMESTAR_B]).grade("nakath") == b_variant
    assert pd.match_sinhala(b, g, [V.NAKATH_SAMESTAR_CLASS]).grade("nakath") == class_variant
    assert report.match("nakath").contested_cell is (default == "M")


def test_varna_by_star_with_groom_equal_or_higher():
    # Ashwini Brahmana, Bharani Kshatriya.
    assert pd.match_sinhala(pos("Bharani"), pos("Ashwini")).grade("varna") == "U"
    assert pd.match_sinhala(pos("Ashwini"), pos("Bharani")).grade("varna") == "x"
    assert pd.match_sinhala(pos("Ashwini"), pos("Punarvasu")).grade("varna") == "U"
    assert pd.match_sinhala(pos("Bharani"), pos("Ashwini"), [V.VARNA_B]).grade("varna") == "M"
    assert pd.match_sinhala(pos("Ashwini"), pos("Punarvasu"), [V.VARNA_B]).grade("varna") == "U"
    # By Moon sign: Cancer is the highest class, Gemini the lowest.
    cancer, gemini = first_pada_in("Cancer"), first_pada_in("Gemini")
    assert pd.match_sinhala(gemini, cancer, [V.VARNA_SIGN]).grade("varna") == "U"
    assert pd.match_sinhala(cancer, gemini, [V.VARNA_SIGN]).grade("varna") == "x"
    assert pd.match_sinhala(gemini, cancer, [V.VARNA_SIGN, V.VARNA_B]).grade("varna") == "M"


LINGA = {("female", "male"): ("U", "U", False), ("female", "female"): ("U", "U", False),
         ("male", "male"): ("x", "x", False), ("neuter", "neuter"): ("x", "x", False),
         ("female", "neuter"): ("M", "M", False), ("male", "female"): ("x", "M", True),
         ("male", "neuter"): ("x", "M", True), ("neuter", "male"): ("x", "M", True),
         ("neuter", "female"): ("x", "M", True)}
LINGA_STAR = {"male": "Ashwini", "female": "Krittika", "neuter": "Mrigashira"}


@pytest.mark.parametrize("pair", sorted(LINGA))
def test_linga(pair):
    default, a_variant, contested = LINGA[pair]
    bride, groom = pos(LINGA_STAR[pair[0]]), pos(LINGA_STAR[pair[1]])
    if pair[0] == pair[1]:
        groom = pos({"male": "Bharani", "female": "Purva Phalguni", "neuter": "Mula"}[pair[0]])
    report = pd.match_sinhala(bride, groom)
    assert report.grade("linga") == default
    assert report.match("linga").contested_cell is contested
    assert pd.match_sinhala(bride, groom, [V.LINGA_A]).grade("linga") == a_variant


@pytest.mark.parametrize("bride,groom,default,ten_kiri,proposal", [
    ("Pushya", "Magha", "U", "U", "U"),          # kiri, kiri
    ("Pushya", "Ashwini", "U", "U", "M"),        # kiri, hara
    ("Ashwini", "Pushya", "M", "M", "M"),        # hara, kiri
    ("Ashwini", "Bharani", "x", "x", "x"),       # hara, hara
    ("Revati", "Ashwini", "U", "x", "x"),        # Revati: the eleventh kiri star
    ("Ashwini", "Revati", "M", "x", "x"),
])
def test_vruksha(bride, groom, default, ten_kiri, proposal):
    b, g = pos(bride), pos(groom)
    assert pd.match_sinhala(b, g).grade("vruksha") == default
    assert pd.match_sinhala(b, g, [V.VRUKSHA_TEN_KIRI]).grade("vruksha") == ten_kiri
    assert pd.match_sinhala(b, g, [V.VRUKSHA_TEN_KIRI, V.VRUKSHA_A]).grade("vruksha") == proposal
    mixed = (pd.STARS[b.star - 1].tree != pd.STARS[g.star - 1].tree)
    revati = "Revati" in (bride, groom)
    assert pd.match_sinhala(b, g).match("vruksha").contested_cell is (mixed or revati)


BIRD_STAR = {"Bherunda": "Ashwini", "Pingala": "Ardra", "Kaka": "Uttara Phalguni",
             "Kukkuta": "Anuradha", "Mayura": "Dhanishta"}
PAKSHI = {
    "Bherunda": "U x M x x", "Pingala": "x U x x x", "Kaka": "M x U U M",
    "Kukkuta": "x x U U M", "Mayura": "x x M M U",
}
ELEMENT_STAR = {"Earth": "Ashwini", "Water": "Ardra", "Fire": "Uttara Phalguni",
                "Air": "Anuradha", "Space": "Dhanishta"}
BHUTA = {
    "Earth": "U U M U M", "Water": "U U x M M", "Fire": "M x U U U",
    "Air": "U M U U U", "Space": "M M U U U",
}


@pytest.mark.parametrize("a", pd.BIRDS)
def test_pakshi_matrix(a):
    for b, cell in zip(pd.BIRDS, PAKSHI[a].split()):
        bride, groom = pos(BIRD_STAR[a]), pos(BIRD_STAR[b])
        assert pd.match_sinhala(bride, groom).grade("pakshi") == cell, (a, b)


def test_pakshi_variants():
    bherunda, kaka, pingala = pos("Ashwini"), pos("Uttara Phalguni"), pos("Ardra")
    assert pd.match_sinhala(bherunda, kaka, [V.PAKSHI_BK_ENEMY]).grade("pakshi") == "x"
    assert pd.match_sinhala(kaka, bherunda, [V.PAKSHI_BK_ENEMY]).grade("pakshi") == "x"
    assert pd.match_sinhala(pingala, kaka, [V.PAKSHI_PK_FRIEND]).grade("pakshi") == "U"
    assert pd.match_sinhala(kaka, pingala, [V.PAKSHI_PK_FRIEND]).grade("pakshi") == "U"


@pytest.mark.parametrize("a", pd.ELEMENTS)
def test_bhuta_matrix(a):
    for b, cell in zip(pd.ELEMENTS, BHUTA[a].split()):
        bride, groom = pos(ELEMENT_STAR[a]), pos(ELEMENT_STAR[b])
        assert pd.match_sinhala(bride, groom).grade("bhuta") == cell, (a, b)


def test_gotra_block_default_and_cyclic_variant():
    # Ashwini and Rohini: one block (Marichi); cyclic Marichi and Atri.
    assert pd.match_sinhala(pos("Ashwini"), pos("Rohini")).grade("gotra") == "x"
    assert pd.match_sinhala(pos("Ashwini"), pos("Rohini"), [V.GOTRA_CYCLIC]).grade("gotra") == "U"


def test_nadi_same_fails():
    assert pd.match_sinhala(pos("Ashwini"), pos("Ardra")).grade("nadi") == "x"
    assert pd.match_sinhala(pos("Ashwini"), pos("Bharani")).grade("nadi") == "U"


def test_tamil_reports_nadi_as_an_extra_line_that_is_never_counted():
    report = pd.match_tamil(pos("Ashwini"), pos("Ardra"))
    assert report.nadi_line.grade == "x"
    assert "nadi" not in [m.key for m in report.matches]
    assert report.counts.assessed == 10
    assert pd.match_sinhala(pos("Ashwini"), pos("Ardra")).nadi_line is None


# ---------------------------------------------------------------------------
# Dina and Graha
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("w,grade", [(0, "U"), (1, "U"), (2, "U"), (3, "U"), (4, "U"),
                                     (5, "x"), (6, "x")])
def test_dina_counts_weekdays_from_the_bride(w, grade):
    bride = pos("Ashwini", weekday=3)
    groom = pos("Bharani", weekday=(3 + w) % 7)
    report = pd.match_sinhala(bride, groom)
    assert report.grade("dina") == grade
    assert report.counts.assessed == 19


def test_dina_is_not_assessed_without_both_weekdays():
    report = pd.match_sinhala(pos("Ashwini", weekday=1), pos("Bharani"))
    assert report.grade("dina") is None
    assert report.match("dina").present is None
    assert report.counts.not_assessed == 2


def test_graha_is_never_assessed():
    report = pd.match_sinhala(pos("Ashwini", weekday=1), pos("Bharani", weekday=2))
    assert report.grade("graha") is None
    assert report.counts.assessed == 19
    assert report.counts.not_assessed == 1


@pytest.mark.parametrize("hour,minute,expected", [
    (12, 0, 1),    # Monday 2026-12-21, noon: Monday
    (3, 0, 0),     # before sunrise: still Sunday's vaara
])
def test_birth_weekday_runs_from_sunrise(hour, minute, expected):
    got = pd.birth_weekday(date(2026, 12, 21), time(hour, minute), 6.9, 79.86, 5.5)
    assert got == expected


def test_birth_weekday_is_unknown_where_the_sun_does_not_rise():
    assert pd.birth_weekday(date(2026, 12, 21), time(12, 0), 80.0, 15.0, 1.0) is None


def test_birth_weekday_waits_for_the_ephemeris_lock():
    """The sunrise read enters the Swiss Ephemeris through pyjhora, so it must
    run under the process-wide ephemeris lock: while another thread holds the
    lock, a birth_weekday call on a second thread must not complete."""
    pd.birth_weekday(date(2026, 12, 21), time(12, 0), 6.9, 79.86, 5.5)   # warm-up
    entered, finished = threading.Event(), threading.Event()
    got: list[int | None] = []

    def _in_thread() -> None:
        entered.set()
        got.append(pd.birth_weekday(date(2026, 12, 21), time(12, 0), 6.9, 79.86, 5.5))
        finished.set()

    with utils.EPHEMERIS_LOCK:
        worker = threading.Thread(target=_in_thread, daemon=True)
        worker.start()
        assert entered.wait(5)
        # A warm call takes milliseconds; finishing while the lock is held
        # means it never asked for the lock.
        assert not finished.wait(1.0), "birth_weekday ran while another thread held EPHEMERIS_LOCK"
    assert finished.wait(30), "birth_weekday never completed after the lock was released"
    worker.join(timeout=30)
    assert got == [1]


# ---------------------------------------------------------------------------
# Same star, notes, exceptions, principal matches
# ---------------------------------------------------------------------------

def test_same_star_failures_carry_the_always_so_note():
    report = pd.match_sinhala(pos("Rohini", 2), pos("Rohini", 1))
    for key in ("rajju", "nadi", "gotra"):
        assert report.grade(key) == "x"
        assert any("same star" in note for note in report.match(key).notes), key
    assert "same_star" in report.flags
    tamil = pd.match_tamil(pos("Rohini", 2), pos("Rohini", 1))
    assert any("same star" in note for note in tamil.match("rajju").notes)


def test_tamil_flags_absent_principal_matches():
    # R05: Dinam and Rasi absent.
    report = pd.match_tamil(pos("Purva Bhadrapada", 1), pos("Purva Bhadrapada", 4))
    assert report.principal_absent == ("dinam", "rasi")


def _exception(report, xid):
    return next(e for e in report.exceptions if e.id == xid)


def test_tamil_exception_catalogue_is_reported_and_never_applied():
    report = pd.match_tamil(pos("Ashwini"), pos("Krittika"))
    assert [e.id for e in report.exceptions] == ["T-X2", "T-X3", "T-X4", "T-X5", "T-X6", "T-X7", "T-X8"]
    # Ganam fails (Deva bride? no: Deva bride with Rakshasa groom is M); use a failing couple.
    report = pd.match_tamil(pos("Krittika"), pos("Ashwini"))
    assert report.grade("ganam") == "x"
    tx2 = _exception(report, "T-X2")
    assert tx2.applies_to == ("ganam",)
    assert tx2.fault_present is True
    # Krittika is the 3rd from Ashwini, not beyond the 14th.
    assert [c.holds for c in tx2.conditions] == [False]
    report = pd.match_tamil(pos("Mula"), pos("Ashwini"))   # Mula is the 19th from Ashwini
    assert [c.holds for c in _exception(report, "T-X2").conditions] == [True]
    assert report.grade("ganam") == "x"   # reported, never applied


def test_tamil_exception_conditions():
    # R13: Hasta 3 (Virgo) -> Purva Bhadrapada 4 (Pisces).
    report = pd.match_tamil(pos("Hasta", 3), pos("Purva Bhadrapada", 4))
    assert _exception(report, "T-X3").conditions[0].holds is False   # Rasi Athipathi absent
    assert _exception(report, "T-X4").conditions[0].holds is False   # Mercury, Jupiter
    assert _exception(report, "T-X6").conditions[0].holds is False
    assert _exception(report, "T-X7").conditions[0].holds is False
    assert _exception(report, "T-X8").conditions[0].holds is True    # Mahendram present
    assert _exception(report, "T-X8").applies_to == ("dinam", "rasi_athipathi")
    # Navamsa lords from the pada: Hasta 3 is Gemini (Mercury), Purva Bhadrapada 4 is Cancer (Moon).
    assert _exception(report, "T-X5").conditions[0].holds is False
    # Same sign, groom's star earlier: T-X7 holds.
    report = pd.match_tamil(pos("Bharani"), pos("Ashwini"))
    assert _exception(report, "T-X7").conditions[0].holds is True
    assert _exception(report, "T-X7").applies_to == ("all",)
    # Same lord (Taurus -> Libra, 6th): T-X4 holds over a failing Rasi.
    report = pd.match_tamil(first_pada_in("Taurus"), first_pada_in("Libra"))
    assert report.grade("rasi") == "x"
    assert _exception(report, "T-X4").conditions[0].holds is True
    assert _exception(report, "T-X4").fault_present is True


# Each test below pins one exception condition on the couple that separates the
# condition as stated from its nearest misreading: a bound read as inclusive, a
# clause dropped, "and" read as "or", "uttama" read as "present".  Each couple
# was chosen so that the misreading flips the served ``holds``.

def _holds(report, xid):
    return [c.holds for c in _exception(report, xid).conditions]


def test_tamil_x2_needs_a_rakshasa_bride_strictly_beyond_the_14th():
    # Krittika (Rakshasa) bride, Anuradha groom: Krittika is exactly the 14th
    # from Anuradha -- not beyond it.
    report = pd.match_tamil(pos("Krittika"), pos("Anuradha"))
    assert (pd.STARS[star("Krittika") - 1].gana, (star("Krittika") - star("Anuradha")) % 27 + 1) == (
        "rakshasa", 14)
    assert report.grade("ganam") == "x"
    assert _holds(report, "T-X2") == [False]
    # Vishakha groom: Krittika is the 15th, beyond the 14th -- it holds.
    assert _holds(pd.match_tamil(pos("Krittika"), pos("Vishakha")), "T-X2") == [True]
    # A Deva bride far beyond the 14th (Ashwini is the 27th from Bharani): the
    # count alone is not enough, the bride must be Rakshasa.
    assert pd.STARS[star("Ashwini") - 1].gana == "deva"
    assert _holds(pd.match_tamil(pos("Ashwini"), pos("Bharani")), "T-X2") == [False]


def test_tamil_x4_holds_for_mutual_friends_as_well_as_the_same_lord():
    # Aries (Mars) and Leo (Sun): different lords, each the other's friend.
    report = pd.match_tamil(pos("Ashwini"), pos("Magha"))
    assert (pd._lord(report.bride.sign), pd._lord(report.groom.sign)) == ("Mars", "Sun")
    assert _holds(report, "T-X4") == [True]
    # Aries (Mars) and Gemini (Mercury): Mars is Mercury's enemy -- it does not hold.
    assert _holds(pd.match_tamil(pos("Ashwini"), pos("Ardra")), "T-X4") == [False]


def test_tamil_x6_needs_mahendram_as_well_as_the_other_three():
    # Ashwini 1 -> Ashwini 2: Rasi Athipathi, Rasi and Dinam present, Mahendram
    # absent, over a failing Rajju.
    report = pd.match_tamil(pos("Ashwini", 1), pos("Ashwini", 2))
    assert [report.grade(k) for k in ("rasi_athipathi", "rasi", "dinam", "mahendram", "rajju")] == [
        "U", "U", "M", "x", "x"]
    assert _exception(report, "T-X6").fault_present is True
    assert _holds(report, "T-X6") == [False]


def test_tamil_x7_needs_the_grooms_star_strictly_earlier():
    # The same star in the same sign: the groom's star is not earlier.
    report = pd.match_tamil(pos("Rohini", 1), pos("Rohini", 2))
    assert report.bride.sign == report.groom.sign
    assert _holds(report, "T-X7") == [False]


def test_each_pada_is_one_navamsa_from_aries():
    signs = [pd.MoonPosition(star=n, pada=p).navamsa_sign for n in range(1, 28) for p in range(1, 5)]
    assert signs == [k % 12 + 1 for k in range(108)]
    # Hasta 3 is Virgo 16 deg 40 min to 20 deg: the Gemini navamsa.
    assert SIGNS[pos("Hasta", 3).navamsa_sign - 1] == "Gemini"


def test_navamsa_lords_from_the_pada():
    # Ashwini 1 is Aries navamsa (Mars); Bharani 1 is Leo navamsa (Sun): friends.
    report = pd.match_tamil(pos("Ashwini", 1), pos("Bharani", 1))
    assert _exception(report, "T-X5").conditions[0].holds is True
    # Hasta 3 (Virgo, Gemini navamsa) and Ashwini 2 (Aries, Taurus navamsa): the
    # sign lords Mercury and Mars are not friends, the navamsa lords Mercury and
    # Venus are -- so the condition reads the navamsa, not the sign.
    report = pd.match_tamil(pos("Hasta", 3), pos("Ashwini", 2))
    assert _exception(report, "T-X4").conditions[0].holds is False
    assert _exception(report, "T-X5").conditions[0].holds is True


def test_sinhala_exception_catalogue():
    report = pd.match_sinhala(pos("Ashwini"), pos("Ardra"))
    assert [e.id for e in report.exceptions] == [
        "S-X1", "S-X2", "S-X3", "S-X4", "S-X5", "S-X6", "S-X7", "S-X8"]
    sx1 = _exception(report, "S-X1")
    assert sx1.fault_present is True     # same Nadi
    # Aries and Gemini; lords Ketu and Rahu; Rashi x and Rajju U.
    assert [c.holds for c in sx1.conditions] == [False, False, False]
    # Nothing computable from stars: Graha, chart strength, position.
    assert [c.holds for c in _exception(report, "S-X3").conditions] == [None, None]
    assert [c.holds for c in _exception(report, "S-X6").conditions] == [None]
    # Same star: same lord and same sign; the gotra clause about differing stars fails.
    report = pd.match_sinhala(pos("Rohini", 2), pos("Rohini", 1))
    assert [c.holds for c in _exception(report, "S-X1").conditions][:2] == [True, True]
    sx8 = _exception(report, "S-X8")
    assert [c.holds for c in sx8.conditions] == [True, None, True]   # padas differ
    report = pd.match_sinhala(pos("Rohini", 1), pos("Rohini", 1))
    assert [c.holds for c in _exception(report, "S-X8").conditions] == [True, None, False]


def test_sinhala_exception_conditions_use_present_for_favourable():
    # R13: Rashi U, Nadi x, Rajju U, Rashyadhipathi x, Vashya U, Mahendra U, Nakath U.
    report = pd.match_sinhala(pos("Hasta", 3), pos("Purva Bhadrapada", 4))
    assert [c.holds for c in _exception(report, "S-X2").conditions] == [False, True, False]
    assert [c.holds for c in _exception(report, "S-X4").conditions] == [False, True]
    assert [c.holds for c in _exception(report, "S-X5").conditions] == [False, None]
    assert [c.holds for c in _exception(report, "S-X7").conditions] == [True, None]


def test_sinhala_x2_reads_the_lords_as_friendly_only_when_rashyadhipathi_is_uttama():
    # Aries (Mars) -> Taurus (Venus): Rashyadhipathi madhyama -- present, not uttama.
    report = pd.match_sinhala(pos("Ashwini"), pos("Krittika", 2))
    assert [report.grade(k) for k in ("gana", "rashi", "nadi", "rashyadhipathi")] == ["x", "x", "U", "M"]
    assert _holds(report, "S-X2") == [False, True, False]


def test_sinhala_x4_needs_both_rashi_and_vashya():
    # Rashi madhyama, Vashya adhama: one of the two is not enough.
    report = pd.match_sinhala(pos("Ashwini", 1), pos("Ashwini", 2))
    assert (report.grade("rashi"), report.grade("vashya")) == ("M", "x")
    assert _holds(report, "S-X4") == [False, False]


def test_sinhala_x5_needs_mahendra_uttama_as_well():
    # Aries -> Sagittarius: Rashi and Rashyadhipathi uttama, Mahendra adhama.
    report = pd.match_sinhala(pos("Ashwini"), pos("Purva Ashadha"))
    assert [report.grade(k) for k in ("rashi", "rashyadhipathi", "mahendra")] == ["U", "U", "x"]
    assert _holds(report, "S-X5") == [False, None]


def test_sinhala_x7_needs_both_nakath_and_rashi():
    # Nakath madhyama, Rashi adhama, over a Rashyadhipathi that is not uttama.
    report = pd.match_sinhala(pos("Ashwini"), pos("Krittika", 2))
    assert [report.grade(k) for k in ("nakath", "rashi", "rashyadhipathi")] == ["M", "x", "M"]
    assert _holds(report, "S-X7") == [False, None]


# ---------------------------------------------------------------------------
# Variant validation -- fail closed
# ---------------------------------------------------------------------------

def test_every_variant_is_documented_and_assigned_a_system():
    for variant in V:
        assert variant.value.startswith("V-")
        assert pd.VARIANT_SYSTEMS[variant] <= {"tamil", "sinhala"}
        assert pd.VARIANT_SYSTEMS[variant]
        assert pd.VARIANT_DESCRIPTIONS[variant]


def test_a_variant_of_the_other_system_is_refused():
    with pytest.raises(ValueError, match="does not apply"):
        pd.match_tamil(pos("Ashwini"), pos("Bharani"), [V.GOTRA_CYCLIC])
    with pytest.raises(ValueError, match="does not apply"):
        pd.match_sinhala(pos("Ashwini"), pos("Bharani"), [V.RASI_R])


@pytest.mark.parametrize("pair", [(V.RASI_R, V.RASI_B), (V.SD_9, V.SD_15), (V.LORD_B, V.LORD_DIRECTIONAL),
                                  (V.DINA_R, V.DINA_27X)])
def test_conflicting_tamil_variants_are_refused(pair):
    with pytest.raises(ValueError, match="cannot be combined"):
        pd.match_tamil(pos("Ashwini"), pos("Bharani"), pair)


def test_conflicting_sinhala_variants_are_refused():
    with pytest.raises(ValueError, match="cannot be combined"):
        pd.match_sinhala(pos("Ashwini"), pos("Bharani"),
                         [V.NAKATH_SAMESTAR_B, V.NAKATH_SAMESTAR_CLASS])


def test_an_unknown_variant_name_is_refused():
    with pytest.raises(ValueError):
        pd.match_tamil(pos("Ashwini"), pos("Bharani"), ["V-NOT-A-VARIANT"])


def test_variant_names_are_accepted_as_strings_and_echoed_sorted():
    report = pd.match_tamil(pos("Ashwini"), pos("Bharani"), ["V-YONI-BINARY", "V-DIR"])
    assert report.variants == ("V-DIR", "V-YONI-BINARY")


def test_the_report_never_carries_a_verdict():
    for report in (pd.match_tamil(pos("Ashwini"), pos("Bharani")),
                   pd.match_sinhala(pos("Ashwini"), pos("Bharani"))):
        assert not hasattr(report, "verdict")
        assert "verdict" not in repr(report).lower()
