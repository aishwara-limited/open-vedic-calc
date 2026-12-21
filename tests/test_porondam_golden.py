"""Golden couples for the Tamil ten (porutham) and the Sinhala twenty (porondam).

Every expected value below is TYPED IN from the reconciled rule set's golden
section, never derived from ``bphs_core.porondam``: a table the engine gets
wrong cannot also be the table it is checked against.

Three kinds of row, kept apart on purpose:

* ``TAMIL_GOLDEN`` and ``SINHALA_GOLDEN`` -- thirty couples for which every one
  of the 24 cells both input specifications grade (the Tamil ten, and Sinhala
  points 1-10 and 15-18) is the same under specification A, specification B and
  the reconciliation. ``P`` in a Yoni cell means "present": the reconciled
  default grades it madhyama and specification B's two-step grading
  (``V-YONI-BINARY``) grades it uttama. These are the regression floor.
* ``SINHALA_11_TO_14`` -- the same couples' Vruksha, Ayusha, Pakshi and Bhuta.
  These are the reconciled DEFAULTS, pinned so the default cannot drift, but
  they are NOT golden: specification A blocked all four points, so no
  three-way agreement exists for them.
* ``CONTESTED`` -- couples whose cells differ between A, B and the
  reconciliation, written ``A/B/reconciled``. The default must serve the
  reconciled value, and the variant bundle that reproduces A's or B's rule must
  serve that specification's value. They are parametrised per variant and are
  not frozen as golden until the item they exercise is confirmed.

Points 19 (Dina, needs both birth weekdays) and 20 (Graha, not assessed) have
no expected value here; tests/test_porondam_rules.py covers them.
"""
from __future__ import annotations

import pytest

from bphs_core import porondam as pd
from bphs_core import utils

V = pd.Variant

# (id, bride (star, pada, sign), groom (star, pada, sign), c, r,
#  Di Ga Ma SD Yo Ra RA Va Rj Ve, matched /10, strict)
TAMIL_GOLDEN = (
    ('R01', ('Rohini', 2, 'Taurus'), ('Rohini', 1, 'Taurus'), 1, 1, 'U U x x U U U x x U', 6, 'yes'),
    ('R02', ('Ardra', 3, 'Gemini'), ('Ardra', 1, 'Gemini'), 1, 1, 'U U x x U U U x x U', 6, 'yes'),
    ('R03', ('Magha', 4, 'Leo'), ('Magha', 2, 'Leo'), 1, 1, 'U U x x U U U x x U', 6, 'yes'),
    ('R04', ('Vishakha', 3, 'Libra'), ('Vishakha', 1, 'Libra'), 1, 1, 'U U x x U U U x x U', 6, 'yes'),
    ('R05', ('Purva Bhadrapada', 1, 'Aquarius'), ('Purva Bhadrapada', 4, 'Pisces'), 1, 2, 'x U x x U x M x x U', 4, 'yes'),
    ('R06', ('Uttara Bhadrapada', 4, 'Pisces'), ('Uttara Bhadrapada', 2, 'Pisces'), 1, 1, 'U U x x U U U x x U', 6, 'yes'),
    ('R07', ('Purva Ashadha', 3, 'Sagittarius'), ('Uttara Ashadha', 2, 'Capricorn'), 2, 2, 'U U x x P x M x U U', 6, 'Yo grade'),
    ('R08', ('Dhanishta', 2, 'Capricorn'), ('Shatabhisha', 3, 'Aquarius'), 2, 2, 'U U x x P x U U U U', 7, 'Yo grade'),
    ('R09', ('Krittika', 2, 'Taurus'), ('Ardra', 4, 'Gemini'), 4, 2, 'U x U x P x U x U U', 6, 'Yo grade'),
    ('R10', ('Punarvasu', 4, 'Cancer'), ('Magha', 3, 'Leo'), 4, 2, 'U M U x x x U x U U', 6, 'yes'),
    ('R11', ('Uttara Ashadha', 4, 'Capricorn'), ('Shatabhisha', 1, 'Aquarius'), 4, 2, 'U M U x P x U U U U', 8, 'Yo grade'),
    ('R12', ('Revati', 2, 'Pisces'), ('Magha', 1, 'Leo'), 11, 6, 'U M x M P x U x x x', 5, 'Yo grade'),
    ('R13', ('Hasta', 3, 'Virgo'), ('Purva Bhadrapada', 4, 'Pisces'), 13, 7, 'U M U M P U x U U U', 9, 'Yo grade'),
    ('R14', ('Chitra', 2, 'Virgo'), ('Uttara Bhadrapada', 3, 'Pisces'), 13, 7, 'U x U M x U x U U U', 7, 'yes'),
    ('R15', ('Purva Ashadha', 2, 'Sagittarius'), ('Mrigashira', 3, 'Gemini'), 13, 7, 'U M U M P U x x U U', 8, 'Yo grade'),
    ('R16', ('Purva Bhadrapada', 4, 'Pisces'), ('Magha', 2, 'Leo'), 13, 6, 'U M U M P x U x U U', 8, 'Yo grade'),
    ('R17', ('Vishakha', 4, 'Scorpio'), ('Mrigashira', 1, 'Taurus'), 17, 7, 'x x x U P U M x U U', 6, 'Yo grade'),
    ('R18', ('Purva Bhadrapada', 4, 'Pisces'), ('Chitra', 2, 'Virgo'), 17, 7, 'x M x U P U x M U U', 7, 'Yo grade'),
    ('R19', ('Krittika', 3, 'Taurus'), ('Uttara Ashadha', 2, 'Capricorn'), 19, 9, 'x x U U P U U x x U', 6, 'Yo grade'),
    ('R20', ('Rohini', 4, 'Taurus'), ('Shravana', 3, 'Capricorn'), 19, 9, 'x M U U P U U x x U', 7, 'Yo grade'),
    ('R21', ('Uttara Ashadha', 1, 'Sagittarius'), ('Uttara Phalguni', 2, 'Virgo'), 19, 10, 'x U U U P U x x x U', 6, 'Yo grade'),
    ('R22', ('Krittika', 1, 'Aries'), ('Shravana', 2, 'Capricorn'), 20, 10, 'U x x U x U x M U U', 6, 'yes'),
    ('R23', ('Hasta', 4, 'Virgo'), ('Mrigashira', 4, 'Gemini'), 20, 10, 'U U x U P U U U U U', 9, 'Yo grade'),
    ('R24', ('Purva Ashadha', 4, 'Sagittarius'), ('Uttara Phalguni', 3, 'Virgo'), 20, 10, 'U U x U P U x x U U', 7, 'Yo grade'),
    ('R25', ('Ashwini', 3, 'Aries'), ('Shravana', 4, 'Capricorn'), 22, 10, 'x U U U P U x M U U', 8, 'Yo grade'),
    ('R26', ('Punarvasu', 2, 'Gemini'), ('Ashwini', 1, 'Aries'), 22, 11, 'x U U U P U x x U U', 7, 'Yo grade'),
    ('R27', ('Chitra', 3, 'Libra'), ('Pushya', 2, 'Cancer'), 22, 10, 'x x U U P U x x U U', 6, 'Yo grade'),
    ('R28', ('Vishakha', 4, 'Scorpio'), ('Uttara Phalguni', 1, 'Leo'), 24, 10, 'U x x U x U U x x U', 5, 'yes'),
    ('R29', ('Uttara Bhadrapada', 3, 'Pisces'), ('Shravana', 1, 'Capricorn'), 24, 11, 'U M x U P U M U U U', 9, 'Yo grade'),
    ('R30', ('Revati', 4, 'Pisces'), ('Dhanishta', 2, 'Capricorn'), 24, 11, 'U M x U x U M U U U', 8, 'yes'),
)
TAMIL_KEYS = ("dinam", "ganam", "mahendram", "stree_deergham", "yoni",
              "rasi", "rasi_athipathi", "vasiyam", "rajju", "vedhai")

# Nk Ga Ma SD Yo Ra RA Va Rj Ve Go Vn Li Na
SINHALA_GOLDEN = {
    'R01': 'U U x x U U U x x U x U x x',
    'R02': 'U U x x U U U x x U x U x x',
    'R03': 'U U x x U U U x x U x U x x',
    'R04': 'U U x x U U U x x U x U U x',
    'R05': 'x U x x U x M x x U x U x x',
    'R06': 'U U x x U U U x x U x U x x',
    'R07': 'U U x x P x M x U U U x U U',
    'R08': 'U U x x P x U U U U U x M U',
    'R09': 'U x U x P x U x U U U x U U',
    'R10': 'U x U x x x U x U U U x x U',
    'R11': 'U x U x P x U U U U U x M U',
    'R12': 'U x x M P x U x x x U x U x',
    'R13': 'U M U M P U x U U U U U U x',
    'R14': 'U x U M x U x U U U U U x x',
    'R15': 'U M U M P U x x U U U x M x',
    'R16': 'U x U M P x U x U U U x x U',
    'R17': 'U x x U P U M x U U U x M U',
    'R18': 'U x x U P U x M U U U x x U',
    'R19': 'x x U U P U U x x U U U U x',
    'R20': 'x M U U P U U x x U U U x x',
    'R21': 'x U U U P U x x x U U x U U',
    'R22': 'U x x U x U x M U U U x U x',
    'R23': 'U U x U P U U U U U U x M U',
    'R24': 'U U x U P U x x U U U x U U',
    'R25': 'U U U U P U x M U U U x x U',
    'R26': 'U U U U P U x x U U U U x x',
    'R27': 'U x U U P U x x U U U U x x',
    'R28': 'U x x U x U U x x U U x U U',
    'R29': 'U M x U P U M U U U U x x U',
    'R30': 'U x x U x U M U U U U x U U',
}
SINHALA_GOLDEN_KEYS = ("nakath", "gana", "mahendra", "stree_deergha", "yoni", "rashi",
                       "rashyadhipathi", "vashya", "rajju", "vedha", "gotra", "varna",
                       "linga", "nadi")

# Vruksha, Ayusha (grade, c28, difference), Pakshi, Bhuta -- reconciled defaults.
SINHALA_11_TO_14 = {
    'R01': ('x', 'U', 1, 0, 'U', 'U'),
    'R02': ('x', 'U', 1, 0, 'U', 'U'),
    'R03': ('U', 'U', 1, 0, 'U', 'U'),
    'R04': ('x', 'U', 1, 0, 'U', 'U'),
    'R05': ('U', 'U', 1, 0, 'U', 'U'),
    'R06': ('x', 'U', 1, 0, 'U', 'U'),
    'R07': ('M', 'x', 2, 26, 'U', 'U'),
    'R08': ('x', 'x', 2, 26, 'U', 'U'),
    'R09': ('x', 'x', 4, 22, 'x', 'U'),
    'R10': ('M', 'x', 4, 22, 'U', 'U'),
    'R11': ('U', 'x', 5, 20, 'M', 'U'),
    'R12': ('U', 'U', 11, 8, 'x', 'M'),
    'R13': ('M', 'U', 14, 2, 'M', 'U'),
    'R14': ('x', 'U', 14, 2, 'M', 'U'),
    'R15': ('x', 'U', 14, 2, 'x', 'U'),
    'R16': ('U', 'U', 13, 4, 'x', 'M'),
    'R17': ('x', 'U', 18, 6, 'M', 'M'),
    'R18': ('U', 'U', 17, 4, 'M', 'U'),
    'R19': ('M', 'U', 19, 8, 'x', 'U'),
    'R20': ('M', 'M', 20, 10, 'x', 'U'),
    'R21': ('U', 'M', 20, 10, 'U', 'U'),
    'R22': ('M', 'M', 21, 12, 'x', 'U'),
    'R23': ('x', 'M', 21, 12, 'M', 'M'),
    'R24': ('M', 'M', 21, 12, 'U', 'U'),
    'R25': ('M', 'M', 23, 16, 'x', 'U'),
    'R26': ('x', 'M', 23, 16, 'x', 'U'),
    'R27': ('M', 'M', 23, 16, 'x', 'x'),
    'R28': ('M', 'x', 25, 20, 'U', 'U'),
    'R29': ('M', 'x', 25, 20, 'M', 'U'),
    'R30': ('U', 'x', 25, 20, 'U', 'U'),
}

# Which cells of points 11-14 the reconciled rule set names as contested, per
# couple. Pakshi, Bhuta and Ayusha are asserted exactly; Vruksha is asserted as
# a subset, because the rule section marks BOTH mixed kiri/hara cells contested
# while this listing names only the cells where the two input specifications
# also disagree.
SINHALA_11_TO_14_CONTESTED = {
    'R01': {"ayusha"}, 'R02': {"ayusha", "bhuta"}, 'R03': {"ayusha", "bhuta"},
    'R04': {"ayusha", "bhuta"}, 'R05': {"ayusha", "bhuta"}, 'R06': {"ayusha", "bhuta"},
    'R07': {"bhuta"}, 'R08': {"bhuta"}, 'R09': set(), 'R10': {"bhuta"},
    'R11': {"vruksha", "pakshi"}, 'R12': {"vruksha"}, 'R13': {"pakshi"},
    'R14': {"pakshi"}, 'R15': set(), 'R16': set(), 'R17': {"pakshi", "bhuta"},
    'R18': {"vruksha", "pakshi"}, 'R19': set(), 'R20': set(), 'R21': set(),
    'R22': set(), 'R23': {"pakshi", "bhuta"}, 'R24': set(), 'R25': set(),
    'R26': set(), 'R27': {"pakshi"}, 'R28': {"bhuta"}, 'R29': {"pakshi"},
    'R30': {"vruksha", "bhuta"},
}

# (id, bride, groom, c, r, Tamil cells A/B/rec, Sinhala cells A/B/rec)
CONTESTED = (
    ('X01', ('Pushya', 1, 'Cancer'), ('Punarvasu', 4, 'Cancer'), 27, 1, 'Dinam U/x/U; Yoni M/U/M', 'Yoni M/U/M; Gotra x/U/x; Varna U/M/U; Vruksha M/U/U'),
    ('X02', ('Hasta', 2, 'Virgo'), ('Hasta', 2, 'Virgo'), 1, 1, 'Dinam x/U/x', 'Rashi U/M/M'),
    ('X03', ('Krittika', 1, 'Aries'), ('Krittika', 3, 'Taurus'), 1, 2, 'none', 'Nakath M/x/x; Varna x/U/U'),
    ('X04', ('Ashwini', 1, 'Aries'), ('Mrigashira', 3, 'Gemini'), 5, 3, 'Yoni M/U/M; Rasi x/U/M', 'Nakath x/M/M; Yoni M/U/M; Linga M/x/x'),
    ('X05', ('Ashwini', 2, 'Aries'), ('Pushya', 1, 'Cancer'), 8, 4, 'Yoni M/U/M; Rasi x/U/M; Rasi Athipathi M/U/M', 'Yoni M/U/M; Rashyadhipathi M/U/M; Gotra U/x/U; Varna U/x/x'),
    ('X06', ('Anuradha', 1, 'Scorpio'), ('Uttara Bhadrapada', 2, 'Pisces'), 10, 5, 'Yoni M/U/M; Rasi x/U/M', 'Yoni M/U/M; Varna U/M/U'),
    ('X07', ('Bharani', 1, 'Aries'), ('Hasta', 1, 'Virgo'), 12, 6, 'Yoni M/U/M; Rasi x/U/x', 'Nakath x/M/M; Yoni M/U/M; Varna x/M/U; Linga M/x/x'),
    ('X08', ('Chitra', 2, 'Virgo'), ('Ashwini', 4, 'Aries'), 15, 8, 'Yoni M/U/M; Rasi U/x/x', 'Yoni M/U/M; Varna U/M/U'),
    ('X09', ('Ashwini', 1, 'Aries'), ('Jyeshtha', 1, 'Scorpio'), 18, 8, 'Yoni M/U/M; Rasi U/U/x', 'Yoni M/U/M; Varna U/x/x'),
    ('X10', ('Magha', 1, 'Leo'), ('Ashlesha', 4, 'Cancer'), 27, 12, 'Rasi U/x/x', 'Gotra x/U/x; Varna U/M/U; Linga M/x/x'),
    ('X11', ('Pushya', 2, 'Cancer'), ('Shravana', 2, 'Capricorn'), 15, 7, 'Rasi U/x/x', 'none'),
    ('X12', ('Magha', 1, 'Leo'), ('Dhanishta', 3, 'Aquarius'), 14, 7, 'Yoni M/U/M; Rasi U/x/x', 'Nakath x/M/M; Yoni M/U/M; Gotra U/x/U; Linga M/x/x; Vruksha M/U/U'),
    ('X13', ('Ashwini', 1, 'Aries'), ('Bharani', 1, 'Aries'), 2, 1, 'Yoni M/U/M; Rasi U/x/U', 'Yoni M/U/M; Rashi U/M/M; Gotra x/U/x; Varna U/x/x'),
    ('X14', ('Magha', 1, 'Leo'), ('Mrigashira', 3, 'Gemini'), 23, 11, 'Yoni M/U/M; Rasi Athipathi M/U/M', 'Nakath x/M/M; Yoni M/U/M; Rashyadhipathi M/U/M; Linga M/x/x; Vruksha M/U/U'),
    ('X15', ('Ashwini', 1, 'Aries'), ('Rohini', 1, 'Taurus'), 4, 2, 'Yoni M/U/M', 'Yoni M/U/M; Gotra x/U/x'),
    ('X16', ('Pushya', 1, 'Cancer'), ('Ardra', 1, 'Gemini'), 26, 12, 'Yoni M/U/M; Rasi U/x/x; Rasi Athipathi x/M/x', 'Yoni M/U/M; Rashyadhipathi x/M/x; Gotra x/U/x; Vruksha M/U/U'),
    ('X17', ('Swati', 1, 'Libra'), ('Hasta', 1, 'Virgo'), 26, 12, 'Rasi U/x/x; Vasiyam U/x/U', 'Vashya U/x/U; Gotra x/U/x; Varna U/M/U; Linga M/x/x'),
    ('X18', ('Hasta', 1, 'Virgo'), ('Swati', 1, 'Libra'), 3, 2, 'Vasiyam M/x/M', 'Nakath x/M/M; Vashya M/x/M; Gotra x/U/x'),
    ('X19', ('Anuradha', 1, 'Scorpio'), ('Hasta', 1, 'Virgo'), 24, 11, 'Yoni M/U/M; Vasiyam x/U/x', 'Yoni M/U/M; Vashya x/U/x; Varna x/M/U'),
    ('X20', ('Hasta', 1, 'Virgo'), ('Anuradha', 1, 'Scorpio'), 5, 3, 'Yoni M/U/M; Rasi x/U/M; Vasiyam x/M/x', 'Nakath x/M/M; Yoni M/U/M; Vashya x/M/x; Varna U/x/x'),
    ('X21', ('Mrigashira', 2, 'Taurus'), ('Shravana', 1, 'Capricorn'), 18, 9, 'Yoni M/U/M', 'Yoni M/U/M; Varna U/M/U; Linga M/x/x'),
    ('X22', ('Ashlesha', 1, 'Cancer'), ('Rohini', 1, 'Taurus'), 23, 11, 'Yoni M/U/M', 'Nakath x/M/M; Yoni M/U/M; Vruksha M/U/U'),
    ('X23', ('Rohini', 2, 'Taurus'), ('Rohini', 3, 'Taurus'), 1, 1, 'none', 'Nakath U/x/M; Rashi U/M/M'),
    ('X24', ('Bharani', 3, 'Aries'), ('Bharani', 1, 'Aries'), 1, 1, 'none', 'Nakath x/U/U'),
    ('X25', ('Rohini', 1, 'Taurus'), ('Purva Phalguni', 1, 'Leo'), 8, 4, 'Yoni M/U/M; Rasi x/U/M', 'Yoni M/U/M; Gotra U/x/U; Varna U/x/x; Linga M/x/x'),
    ('X26', ('Uttara Phalguni', 1, 'Leo'), ('Bharani', 1, 'Aries'), 18, 9, 'Yoni M/U/M', 'Yoni M/U/M; Varna U/M/U; Vruksha M/U/U'),
    ('X27', ('Ashwini', 1, 'Aries'), ('Krittika', 2, 'Taurus'), 3, 2, 'Yoni M/U/M', 'Nakath x/M/M; Yoni M/U/M; Gotra x/U/x; Linga M/x/x'),
    ('X28', ('Mula', 1, 'Sagittarius'), ('Purva Bhadrapada', 4, 'Pisces'), 7, 4, 'Yoni M/U/M; Rasi x/U/M', 'Nakath x/M/M; Yoni M/U/M; Gotra U/x/U; Linga M/x/x'),
    ('X29', ('Krittika', 1, 'Aries'), ('Jyeshtha', 1, 'Scorpio'), 16, 8, 'Yoni M/U/M; Rasi U/U/x', 'Nakath x/M/M; Yoni M/U/M; Varna U/x/x'),
    ('X30', ('Pushya', 1, 'Cancer'), ('Hasta', 1, 'Virgo'), 6, 3, 'Yoni M/U/M; Rasi x/U/M; Rasi Athipathi x/M/x', 'Yoni M/U/M; Rashyadhipathi x/M/x; Varna x/M/U; Linga M/x/x; Vruksha M/U/U'),
    ('X31', ('Revati', 4, 'Pisces'), ('Ashwini', 1, 'Aries'), 2, 2, 'Yoni M/U/M', 'Yoni M/U/M; Varna x/M/U; Vruksha x/x/U'),
    ('X32', ('Ardra', 2, 'Gemini'), ('Hasta', 3, 'Virgo'), 8, 4, 'Yoni M/U/M; Rasi x/U/M', 'Yoni M/U/M; Gotra U/x/U; Varna U/M/U; Linga M/x/x'),
)

# For each contested cell: the match key, and the variant bundle that
# reproduces specification A's rule and specification B's rule for it. An empty
# bundle asserts that specification agrees with the reconciled default there.
TAMIL_CELLS = {
    "Dinam": ("dinam", (), (V.DINA_27X, V.DINA_SAMEPADA_CLASS)),
    "Yoni": ("yoni", (), (V.YONI_BINARY,)),
    "Rasi": ("rasi", (V.RASI_R,), (V.RASI_B,)),
    "Rasi Athipathi": ("rasi_athipathi", (), (V.LORD_B,)),
    "Vasiyam": ("vasiyam", (), (V.VASYA_PK,)),
}
SINHALA_CELLS = {
    "Nakath": ("nakath", (V.NAKATH_BINARY, V.NAKATH_SAMESTAR_CLASS), (V.NAKATH_SAMESTAR_B,)),
    "Yoni": ("yoni", (), (V.YONI_BINARY,)),
    "Rashi": ("rashi", (V.RASHI_SAMESIGN_A,), ()),
    "Rashyadhipathi": ("rashyadhipathi", (), (V.LORD_B,)),
    "Vashya": ("vashya", (), (V.VASYA_PK,)),
    "Gotra": ("gotra", (), (V.GOTRA_CYCLIC,)),
    "Varna": ("varna", (V.VARNA_SIGN,), (V.VARNA_B,)),
    "Linga": ("linga", (V.LINGA_A,), ()),
    "Vruksha": ("vruksha", (V.VRUKSHA_A, V.VRUKSHA_TEN_KIRI), (V.VRUKSHA_TEN_KIRI,)),
}


def _pos(person: tuple[str, int, str]) -> pd.MoonPosition:
    star, pada, sign = person
    position = pd.MoonPosition(star=utils.NAKSHATRAS.index(star) + 1, pada=pada)
    # The sign printed beside each couple is derived, never supplied: this
    # pins the star-and-pada-to-sign rule on every golden row.
    assert position.sign_name == sign, (person, position.sign_name)
    return position


def _cells(text: str) -> list[str]:
    return text.split()


def _expect(cell: str) -> str:
    return "M" if cell == "P" else cell


# ---------------------------------------------------------------------------
# Tamil ten
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("row", TAMIL_GOLDEN, ids=[r[0] for r in TAMIL_GOLDEN])
def test_tamil_golden_couple(row):
    rid, bride, groom, c, r, cells, matched, _strict = row
    report = pd.match_tamil(_pos(bride), _pos(groom))
    assert (report.star_count, report.sign_count) == (c, r)
    got = [report.grade(k) for k in TAMIL_KEYS]
    assert got == [_expect(x) for x in _cells(cells)], rid
    assert report.counts.present == matched
    assert report.counts.assessed == 10
    assert report.counts.uttama + report.counts.madhyama + report.counts.adhama == 10


@pytest.mark.parametrize("row", TAMIL_GOLDEN, ids=[r[0] for r in TAMIL_GOLDEN])
def test_tamil_golden_yoni_present_under_two_step_grading(row):
    _rid, bride, groom, _c, _r, cells, matched, strict = row
    yoni_cell = _cells(cells)[4]
    report = pd.match_tamil(_pos(bride), _pos(groom), [V.YONI_BINARY])
    expected = "U" if yoni_cell == "P" else yoni_cell
    assert report.grade("yoni") == expected
    # Present-or-absent never moves with the Yoni grading, so neither does the count.
    assert report.counts.present == matched
    if strict == "yes":
        assert yoni_cell != "P"


# ---------------------------------------------------------------------------
# Sinhala twenty
# ---------------------------------------------------------------------------

def _row(rid: str):
    return next(r for r in TAMIL_GOLDEN if r[0] == rid)


@pytest.mark.parametrize("rid", sorted(SINHALA_GOLDEN))
def test_sinhala_golden_couple(rid):
    _, bride, groom, c, r, _t, _m, _s = _row(rid)
    report = pd.match_sinhala(_pos(bride), _pos(groom))
    assert (report.star_count, report.sign_count) == (c, r)
    got = [report.grade(k) for k in SINHALA_GOLDEN_KEYS]
    assert got == [_expect(x) for x in _cells(SINHALA_GOLDEN[rid])], rid


@pytest.mark.parametrize("rid", sorted(SINHALA_GOLDEN))
def test_sinhala_golden_yoni_under_two_step_grading(rid):
    _, bride, groom, *_ = _row(rid)
    yoni_cell = _cells(SINHALA_GOLDEN[rid])[4]
    report = pd.match_sinhala(_pos(bride), _pos(groom), [V.YONI_BINARY])
    assert report.grade("yoni") == ("U" if yoni_cell == "P" else yoni_cell)


@pytest.mark.parametrize("rid", sorted(SINHALA_11_TO_14))
def test_sinhala_points_11_to_14_reconciled_defaults(rid):
    _, bride, groom, *_ = _row(rid)
    vr, ay, c28, diff, pa, bh = SINHALA_11_TO_14[rid]
    report = pd.match_sinhala(_pos(bride), _pos(groom))
    assert report.grade("vruksha") == vr
    assert report.grade("ayusha") == ay
    assert report.star_count_28 == c28
    assert report.ayusha_difference == diff
    assert report.grade("pakshi") == pa
    assert report.grade("bhuta") == bh


@pytest.mark.parametrize("rid", sorted(SINHALA_11_TO_14_CONTESTED))
def test_sinhala_points_11_to_14_contested_cells_are_marked(rid):
    _, bride, groom, *_ = _row(rid)
    report = pd.match_sinhala(_pos(bride), _pos(groom))
    marked = {k for k in ("vruksha", "ayusha", "pakshi", "bhuta") if report.match(k).contested_cell}
    listed = SINHALA_11_TO_14_CONTESTED[rid]
    assert marked - {"vruksha"} == listed - {"vruksha"}
    assert listed & {"vruksha"} <= marked


@pytest.mark.parametrize("rid", sorted(SINHALA_GOLDEN))
def test_sinhala_golden_counts_cover_eighteen_star_points(rid):
    _, bride, groom, *_ = _row(rid)
    report = pd.match_sinhala(_pos(bride), _pos(groom))
    # No weekday was supplied: Dina and Graha are not assessed, N = 18.
    assert report.grade("dina") is None
    assert report.grade("graha") is None
    assert report.counts.assessed == 18
    assert report.counts.not_assessed == 2
    assert report.counts.uttama + report.counts.madhyama + report.counts.adhama == 18


# ---------------------------------------------------------------------------
# Contested couples, per variant
# ---------------------------------------------------------------------------

def _contested_cases():
    for rid, bride, groom, c, r, tamil, sinhala in CONTESTED:
        for system, text, table in (("tamil", tamil, TAMIL_CELLS), ("sinhala", sinhala, SINHALA_CELLS)):
            if text == "none":
                continue
            for part in text.split("; "):
                name, values = part.rsplit(" ", 1)
                a, b, rec = values.split("/")
                key, a_variants, b_variants = table[name]
                yield pytest.param(system, rid, bride, groom, c, r, key, (), rec,
                                   id=f"{rid}-{system}-{key}-reconciled")
                yield pytest.param(system, rid, bride, groom, c, r, key, a_variants, a,
                                   id=f"{rid}-{system}-{key}-A")
                yield pytest.param(system, rid, bride, groom, c, r, key, b_variants, b,
                                   id=f"{rid}-{system}-{key}-B")


@pytest.mark.parametrize("system,rid,bride,groom,c,r,key,variants,expected",
                         list(_contested_cases()))
def test_contested_couple_per_variant(system, rid, bride, groom, c, r, key, variants, expected):
    match = pd.match_tamil if system == "tamil" else pd.match_sinhala
    default = match(_pos(bride), _pos(groom))
    assert (default.star_count, default.sign_count) == (c, r)
    report = match(_pos(bride), _pos(groom), variants)
    assert report.grade(key) == expected, (rid, key, variants)
    if not variants:
        # An empty bundle claims that specification already IS the default here.
        assert default.grade(key) == expected


def test_every_contested_row_is_exercised():
    ids = {case.id.split("-")[0] for case in _contested_cases()}
    assert ids == {row[0] for row in CONTESTED}
    assert len(CONTESTED) == 32
    assert len(TAMIL_GOLDEN) == 30
    assert len(SINHALA_GOLDEN) == 30
