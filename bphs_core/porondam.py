"""
Star-based marriage compatibility: the Tamil ten (pathu porutham) and the
Sinhala twenty (visi porondam).  All logic is deterministic -- no LLM calls.

What this module serves, and what it deliberately does not
------------------------------------------------------------
For an ORDERED couple -- the bride and the groom, named as such -- it grades
each match uttama (``"U"``, full), madhyama (``"M"``, medium) or adhama
(``"x"``, absent), or leaves it not assessed (``None``) when an input it needs
is missing.  It counts those grades.  It reports every classical exception
(dosha cancellation) beside the match it concerns, with whether its condition
holds for this couple -- and it NEVER applies one: an exception never turns an
absent match into a present one.  It returns NO verdict: how many matches make
a couple acceptable is not settled, so nothing here says "good" or "bad".

The rules
---------
The rules, tables and grades are those of a reconciliation of two independent
rule specifications (called A and B below), each re-checked against the
sources it cites: B. V. Raman's *Muhurtha* (the Tamil ten, as A tabulates it),
the Sinhala Wikipedia article on porondam, a Lankadeepa column on Ayusha, and
several Tamil- and Sinhala-language pages.  Where the sources disagree the
reconciliation decides a DEFAULT, and the other reading stays selectable
through an explicit, named ``Variant`` -- never through a silent branch.  The
default and every variant are typed out in this module, never read from a
library, so a dependency bump cannot move a served grade.

Conventions (shared by every rule)
----------------------------------
* Star ``n`` is the Moon's sidereal nakshatra, 1 (Ashwini) to 27 (Revati),
  Lahiri ayanamsa; pada ``p`` is 1 to 4; the sign is
  ``s = ((n - 1) * 4 + (p - 1)) // 9 + 1``.  Boundaries are half-open: a
  longitude exactly on a star, pada or sign boundary belongs to the later one.
* Every count runs from the BRIDE, inclusively: the star count
  ``c = ((nG - nB) mod 27) + 1`` (the same star gives 1), the reverse count
  ``c' = ((nB - nG) mod 27) + 1`` and the sign count
  ``r = ((sG - sB) mod 12) + 1``.  ``V-DIR`` counts from the groom instead; it
  is the default nowhere.
* Ayusha counts on the 28-star circle, with Abhijit between Uttara Ashadha
  (21) and Shravana (22): ``i28(n) = n`` for ``n <= 21`` and ``n + 1`` after.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, time, timedelta
from enum import Enum
from typing import Iterable, NamedTuple

import swisseph as swe
from jhora.panchanga import drik

from . import utils
from .compat import _VARNA_LEVEL
from .dashas import NAKSHATRA_LORDS
from .muhurat import _event_hours

TAMIL = "tamil"
SINHALA = "sinhala"

UTTAMA, MADHYAMA, ADHAMA = "U", "M", "x"

_STAR_SPAN = 40.0 / 3.0          # 13 deg 20 min
_PADA_SPAN = 10.0 / 3.0          # 3 deg 20 min
_NEAR_BOUNDARY_DEG = 1.0 / 60.0  # one arc-minute

WEEKDAYS = ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")


# ---------------------------------------------------------------------------
# The master star table
# ---------------------------------------------------------------------------

class StarRow(NamedTuple):
    name: str
    gana: str
    yoni: str
    yoni_sex: str
    rajju: str
    nadi: str
    linga: str
    gotra_block: str
    gotra_cyclic: str
    varna: str
    bird: str
    element: str
    tree: str
    same_star_class: str


# Gana, Yoni, Rajju, Nadi, Linga and the bird and element groups are what
# both specifications state.  Gotra, Varna and Tree are decided: the block
# Gotra and the eleven kiri stars (Revati the eleventh) follow the Sinhala
# Wikipedia article; the cyclic Gotra (every seventh star on the 28-star
# circle) is the classical gotra kuta and is ``V-GOTRA-CYCLIC``.  Varna is the
# six-class star table that article prints.  ``yoni_sex`` carries the animal
# sex used by ``V-YONI-SEX`` (B. V. Raman, Muhurtha, Ch. XI; matches
# ``bphs_core.compat.NAKSHATRA_YONI``).
STARS: tuple[StarRow, ...] = (
    StarRow("Ashwini", "deva", "horse", "male", "pada", "adi", "male", "Marichi", "Marichi", "Brahmana", "Bherunda", "Earth", "hara", "ordinary"),
    StarRow("Bharani", "manushya", "elephant", "male", "kati", "madhya", "male", "Marichi", "Vasishtha", "Kshatriya", "Bherunda", "Earth", "hara", "rejected"),
    StarRow("Krittika", "rakshasa", "goat", "female", "nabhi", "antya", "female", "Marichi", "Angiras", "Vaishya", "Bherunda", "Earth", "hara", "ordinary"),
    StarRow("Rohini", "manushya", "serpent", "male", "kantha", "antya", "male", "Marichi", "Atri", "Shudra", "Bherunda", "Earth", "hara", "approved"),
    StarRow("Mrigashira", "deva", "serpent", "female", "siro", "madhya", "neuter", "Atri", "Pulastya", "Panchama", "Bherunda", "Earth", "hara", "ordinary"),
    StarRow("Ardra", "manushya", "dog", "female", "kantha", "adi", "male", "Atri", "Pulaha", "Sankara", "Pingala", "Water", "hara", "approved"),
    StarRow("Punarvasu", "deva", "cat", "female", "nabhi", "adi", "male", "Atri", "Kratu", "Brahmana", "Pingala", "Water", "hara", "ordinary"),
    StarRow("Pushya", "deva", "goat", "male", "kati", "madhya", "male", "Atri", "Marichi", "Kshatriya", "Pingala", "Water", "kiri", "ordinary"),
    StarRow("Ashlesha", "rakshasa", "cat", "male", "pada", "antya", "female", "Vasishtha", "Vasishtha", "Vaishya", "Pingala", "Water", "kiri", "rejected"),
    StarRow("Magha", "rakshasa", "rat", "male", "pada", "antya", "male", "Vasishtha", "Angiras", "Shudra", "Pingala", "Water", "kiri", "approved"),
    StarRow("Purva Phalguni", "manushya", "rat", "female", "kati", "madhya", "female", "Vasishtha", "Atri", "Panchama", "Pingala", "Water", "kiri", "ordinary"),
    StarRow("Uttara Phalguni", "manushya", "cow", "male", "nabhi", "adi", "female", "Vasishtha", "Pulastya", "Sankara", "Kaka", "Fire", "kiri", "ordinary"),
    StarRow("Hasta", "deva", "buffalo", "female", "kantha", "adi", "female", "Angiras", "Pulaha", "Brahmana", "Kaka", "Fire", "hara", "approved"),
    StarRow("Chitra", "rakshasa", "tiger", "female", "siro", "madhya", "male", "Angiras", "Kratu", "Kshatriya", "Kaka", "Fire", "hara", "ordinary"),
    StarRow("Swati", "deva", "buffalo", "male", "kantha", "antya", "male", "Angiras", "Marichi", "Vaishya", "Kaka", "Fire", "hara", "rejected"),
    StarRow("Vishakha", "rakshasa", "tiger", "male", "nabhi", "antya", "female", "Angiras", "Vasishtha", "Shudra", "Kaka", "Fire", "hara", "approved"),
    StarRow("Anuradha", "deva", "deer", "female", "kati", "madhya", "female", "Pulastya", "Angiras", "Panchama", "Kukkuta", "Air", "hara", "ordinary"),
    StarRow("Jyeshtha", "rakshasa", "deer", "male", "pada", "adi", "male", "Pulastya", "Atri", "Sankara", "Kukkuta", "Air", "kiri", "rejected"),
    StarRow("Mula", "rakshasa", "dog", "male", "pada", "adi", "neuter", "Pulastya", "Pulastya", "Brahmana", "Kukkuta", "Air", "kiri", "rejected"),
    StarRow("Purva Ashadha", "manushya", "monkey", "male", "kati", "madhya", "female", "Pulastya", "Pulaha", "Kshatriya", "Kukkuta", "Air", "hara", "ordinary"),
    StarRow("Uttara Ashadha", "manushya", "mongoose", "male", "nabhi", "antya", "female", "Pulaha", "Kratu", "Vaishya", "Kukkuta", "Air", "kiri", "ordinary"),
    StarRow("Shravana", "deva", "monkey", "female", "kantha", "antya", "male", "Pulaha", "Vasishtha", "Shudra", "Kukkuta", "Air", "kiri", "approved"),
    StarRow("Dhanishta", "rakshasa", "lion", "female", "siro", "madhya", "female", "Pulaha", "Angiras", "Panchama", "Mayura", "Space", "hara", "rejected"),
    StarRow("Shatabhisha", "rakshasa", "horse", "female", "kantha", "adi", "neuter", "Kratu", "Atri", "Sankara", "Mayura", "Space", "hara", "rejected"),
    StarRow("Purva Bhadrapada", "manushya", "lion", "male", "nabhi", "adi", "male", "Kratu", "Pulastya", "Brahmana", "Mayura", "Space", "kiri", "rejected"),
    StarRow("Uttara Bhadrapada", "manushya", "cow", "female", "kati", "madhya", "male", "Kratu", "Pulaha", "Kshatriya", "Mayura", "Space", "hara", "approved"),
    StarRow("Revati", "deva", "elephant", "female", "pada", "antya", "female", "Kratu", "Kratu", "Vaishya", "Mayura", "Space", "kiri", "approved"),
)

VARNA_ORDER = ("Brahmana", "Kshatriya", "Vaishya", "Shudra", "Panchama", "Sankara")
BIRDS = ("Bherunda", "Pingala", "Kaka", "Kukkuta", "Mayura")
ELEMENTS = ("Earth", "Water", "Fire", "Air", "Space")

# The reference vendor's page approves a different set of stars for the same
# star (``V-SAMESTAR-PK``); a star it drops from the approved list is read as
# ordinary, and the rejected list is unchanged.
_SAMESTAR_APPROVED_PK = frozenset({"Ardra", "Rohini", "Hasta", "Pushya", "Magha", "Shravana"})

# Hostile Yoni pairs (both specifications).  ``V-YONI-RAT`` adds serpent-rat.
_HOSTILE_YONI = frozenset(frozenset(p) for p in (
    ("cow", "tiger"), ("elephant", "lion"), ("horse", "buffalo"), ("dog", "deer"),
    ("serpent", "mongoose"), ("monkey", "goat"), ("cat", "rat"),
))
_HOSTILE_YONI_RAT = _HOSTILE_YONI | {frozenset(("serpent", "rat"))}
# ``V-YONI-PK-ANIMALS``: the reference vendor's page gives Purva Phalguni the
# cow and Uttara Phalguni the rat (the other way round from both specifications).
_YONI_PK_ANIMALS = {"Purva Phalguni": "cow", "Uttara Phalguni": "rat"}


def _pairs(*names: tuple[str, str]) -> frozenset[frozenset[int]]:
    return frozenset(frozenset(utils.NAKSHATRAS.index(n) + 1 for n in pair) for pair in names)


# Fifteen unordered Vedha pairs: twelve pairs and the Mrigashira-Chitra-
# Dhanishta triad.  Held as a typed table; the "star numbers sum to 19, 28 or
# 37" shortcut adds pairs no source lists, and is not used.
VEDHA_PAIRS = _pairs(
    ("Ashwini", "Jyeshtha"), ("Bharani", "Anuradha"), ("Krittika", "Vishakha"),
    ("Rohini", "Swati"), ("Ardra", "Shravana"), ("Punarvasu", "Uttara Ashadha"),
    ("Pushya", "Purva Ashadha"), ("Ashlesha", "Mula"), ("Magha", "Revati"),
    ("Purva Phalguni", "Uttara Bhadrapada"), ("Uttara Phalguni", "Purva Bhadrapada"),
    ("Hasta", "Shatabhisha"),
    ("Mrigashira", "Chitra"), ("Mrigashira", "Dhanishta"), ("Chitra", "Dhanishta"),
)
_VEDHA_KERALA_OMITS = _pairs(("Mrigashira", "Chitra"), ("Chitra", "Dhanishta"))

# Vasya (Vasiyam / Vashya).  The signs on the right are vasya to the sign on
# the left; a sign is never vasya to itself.  This is NOT the Ashtakoota Vasya
# of compat.py and the two must not share a table.  ``V-VASYA-PK`` is the
# reference vendor's two rows for Libra and Scorpio.
_SIGN = {name: i + 1 for i, name in enumerate(utils.SIGNS)}
VASYA: dict[int, frozenset[int]] = {_SIGN[k]: frozenset(_SIGN[s] for s in v) for k, v in {
    "Aries": ("Leo", "Scorpio"), "Taurus": ("Cancer", "Libra"), "Gemini": ("Virgo",),
    "Cancer": ("Scorpio", "Sagittarius"), "Leo": ("Libra",), "Virgo": ("Gemini", "Pisces"),
    "Libra": ("Virgo", "Capricorn"), "Scorpio": ("Cancer",), "Sagittarius": ("Pisces",),
    "Capricorn": ("Aries", "Aquarius"), "Aquarius": ("Aries",), "Pisces": ("Capricorn",),
}.items()}
_VASYA_PK = {**VASYA, _SIGN["Libra"]: frozenset({_SIGN["Capricorn"]}),
             _SIGN["Scorpio"]: frozenset({_SIGN["Cancer"], _SIGN["Virgo"]})}

# Pakshi (bird) and Bhuta (element) matrices, symmetric.  Rows and columns in
# BIRDS / ELEMENTS order.  Cells marked in the _CONTESTED sets are graded by the
# reconciliation where its sources disagree or are silent.
_PAKSHI = (
    "U x M x x",
    "x U x x x",
    "M x U U M",
    "x x U U M",
    "x x M M U",
)
_PAKSHI_CONTESTED = frozenset(frozenset(p) for p in (
    ("Bherunda", "Kaka"), ("Pingala", "Kaka"), ("Kaka", "Mayura"), ("Kukkuta", "Mayura")))
_BHUTA = (
    "U U M U M",
    "U U x M M",
    "M x U U U",
    "U M U U U",
    "M M U U U",
)
_BHUTA_CONTESTED = frozenset(frozenset(p) for p in (
    ("Water",), ("Fire",), ("Air",), ("Space",), ("Earth", "Fire"), ("Earth", "Space")))


# ---------------------------------------------------------------------------
# Variants
# ---------------------------------------------------------------------------

class Variant(str, Enum):
    """Every reading the reconciliation leaves selectable.  Never applied unless
    the caller names it; the default is the reconciled rule."""
    DIR = "V-DIR"
    DINA_R = "V-DINA-R"
    DINA_27X = "V-DINA-27X"
    DINA_SAMEPADA_CLASS = "V-DINA-SAMEPADA-CLASS"
    SAMESTAR_PK = "V-SAMESTAR-PK"
    GANA_STRICT = "V-GANA-STRICT"
    SD_9 = "V-SD-9"
    SD_13 = "V-SD-13"
    SD_15 = "V-SD-15"
    YONI_BINARY = "V-YONI-BINARY"
    YONI_SEX = "V-YONI-SEX"
    YONI_RAT = "V-YONI-RAT"
    YONI_PK_ANIMALS = "V-YONI-PK-ANIMALS"
    RASI_R = "V-RASI-R"
    RASI_B = "V-RASI-B"
    RASI_68X = "V-RASI-68X"
    LORD_B = "V-LORD-B"
    LORD_DIRECTIONAL = "V-LORD-DIRECTIONAL"
    VASYA_PK = "V-VASYA-PK"
    VASYA_ONEWAY = "V-VASYA-ONEWAY"
    RAJJU_ARO = "V-RAJJU-ARO"
    VEDHA_KERALA = "V-VEDHA-KERALA"
    NAKATH_BINARY = "V-NAKATH-BINARY"
    NAKATH_SAMESTAR_B = "V-NAKATH-SAMESTAR-B"
    NAKATH_SAMESTAR_CLASS = "V-NAKATH-SAMESTAR-CLASS"
    RASHI_SAMESIGN_A = "V-RASHI-SAMESIGN-A"
    GOTRA_CYCLIC = "V-GOTRA-CYCLIC"
    VARNA_SIGN = "V-VARNA-SIGN"
    VARNA_B = "V-VARNA-B"
    LINGA_A = "V-LINGA-A"
    VRUKSHA_TEN_KIRI = "V-VRUKSHA-TEN-KIRI"
    VRUKSHA_A = "V-VRUKSHA-A"
    PAKSHI_BK_ENEMY = "V-PAKSHI-BK-ENEMY"
    PAKSHI_PK_FRIEND = "V-PAKSHI-PK-FRIEND"


_BOTH = frozenset({TAMIL, SINHALA})
_T = frozenset({TAMIL})
_S = frozenset({SINHALA})

# (systems, description) for every variant.  The description is served in the
# API documentation, so it states the rule, not merely its name.
_VARIANTS: dict[Variant, tuple[frozenset[str], str]] = {
    Variant.DIR: (_BOTH, "Every star and sign count runs from the groom instead of the bride."),
    Variant.DINA_R: (_T, "Dinam by the remainder rule: counts 17, 22 and 27 also pass, the 27th in any sign."),
    Variant.DINA_27X: (_T, "Dinam: the 27th star always fails, even in the same sign."),
    Variant.DINA_SAMEPADA_CLASS: (_T, "Dinam, same star and same pada: graded by the star's same-star class instead of failing."),
    Variant.SAMESTAR_PK: (_T, "Dinam, same star: the approved stars are Ardra, Rohini, Hasta, Pushya, Magha and Shravana; any other non-rejected star is ordinary."),
    Variant.GANA_STRICT: (_T, "Ganam: any Rakshasa star with a non-Rakshasa star fails in either direction."),
    Variant.SD_9: (_T, "Stree Deergham: counts up to 9 fail, 10 to 13 medium, 14 and above full."),
    Variant.SD_13: (_T, "Stree Deergham: full only when the count exceeds 13; no medium grade."),
    Variant.SD_15: (_T, "Stree Deergham: full only when the count exceeds 15; no medium grade."),
    Variant.YONI_BINARY: (_BOTH, "Yoni: every non-hostile pair is full (no medium grade)."),
    Variant.YONI_SEX: (_BOTH, "Yoni: grade by animal sex as well as hostility (B. V. Raman, Muhurtha, Ch. XI): non-hostile female bride with male groom is full, two females medium, and two males or male bride with female groom absent."),
    Variant.YONI_RAT: (_BOTH, "Yoni: serpent with rat is also a hostile pair."),
    Variant.YONI_PK_ANIMALS: (_T, "Yoni: Purva Phalguni is the cow and Uttara Phalguni the rat."),
    Variant.RASI_R: (_T, "Rasi: the same sign or the 7th to 12th pass; the 2nd to 6th fail."),
    Variant.RASI_B: (_T, "Rasi: 3, 4, 5, 9, 10, 11 full; 2, 6, 8, 12 fail except Taurus-Libra, Scorpio-Aries, Aries-Virgo, Gemini-Scorpio, Libra-Pisces, Sagittarius-Taurus, Aquarius-Cancer at the 6th and Aries-Scorpio, Libra-Taurus at the 8th; the same sign fails when the bride's star is first."),
    Variant.RASI_68X: (_T, "Rasi: the reconciled rule, with the six classical favourable 6th pairs (Taurus-Libra, Cancer-Sagittarius, Virgo-Aquarius, Scorpio-Aries, Capricorn-Gemini, Pisces-Leo) passing."),
    Variant.LORD_B: (_BOTH, "Sign lords: a friend with a neutral is full and a friend with an enemy medium."),
    Variant.LORD_DIRECTIONAL: (_BOTH, "Sign lords: only the bride's lord's view of the groom's is read (friend full, neutral medium, enemy absent)."),
    Variant.VASYA_PK: (_BOTH, "Vasya: Libra - Capricorn only; Scorpio - Cancer and Virgo."),
    Variant.VASYA_ONEWAY: (_BOTH, "Vasya: only the groom's sign being vasya to the bride's passes; the reverse-only case fails."),
    Variant.RAJJU_ARO: (_BOTH, "Rajju: a shared group passes when one star ascends and the other descends (head stars never)."),
    Variant.VEDHA_KERALA: (_BOTH, "Vedha: Mrigashira-Chitra and Chitra-Dhanishta are not Vedha pairs."),
    Variant.NAKATH_BINARY: (_S, "Nakath: a good forward count is full, anything else absent (no medium grade)."),
    Variant.NAKATH_SAMESTAR_B: (_S, "Nakath, same star and sign: the bride's pada earlier fails."),
    Variant.NAKATH_SAMESTAR_CLASS: (_S, "Nakath, same star: the same pada fails, otherwise graded by the star's same-star class."),
    Variant.RASHI_SAMESIGN_A: (_S, "Rashi: the same sign is always full."),
    Variant.GOTRA_CYCLIC: (_S, "Gotra: every seventh star on the 28-star circle shares a sage."),
    Variant.VARNA_SIGN: (_S, "Varna: four classes by Moon sign instead of six by star."),
    Variant.VARNA_B: (_S, "Varna: the same class full, the groom's higher medium, the bride's higher absent."),
    Variant.LINGA_A: (_S, "Linga: every pair the Sinhala source leaves ungraded is medium."),
    Variant.VRUKSHA_TEN_KIRI: (_S, "Vruksha: ten kiri stars; Revati is hara."),
    Variant.VRUKSHA_A: (_S, "Vruksha: one kiri star with one hara star is medium in either direction."),
    Variant.PAKSHI_BK_ENEMY: (_S, "Pakshi: Bherunda with Kaka is hostile."),
    Variant.PAKSHI_PK_FRIEND: (_S, "Pakshi: Pingala with Kaka is friendly."),
}
VARIANT_SYSTEMS: dict[Variant, frozenset[str]] = {v: s for v, (s, _) in _VARIANTS.items()}
VARIANT_DESCRIPTIONS: dict[Variant, str] = {v: d for v, (_, d) in _VARIANTS.items()}

# Variants that answer the same question differently.  Naming two of one group
# is refused rather than resolved by an order nobody chose.
EXCLUSIVE_VARIANTS: tuple[frozenset[Variant], ...] = (
    frozenset({Variant.DINA_R, Variant.DINA_27X}),
    frozenset({Variant.SD_9, Variant.SD_13, Variant.SD_15}),
    frozenset({Variant.YONI_BINARY, Variant.YONI_SEX}),
    frozenset({Variant.RASI_R, Variant.RASI_B, Variant.RASI_68X}),
    frozenset({Variant.LORD_B, Variant.LORD_DIRECTIONAL}),
    frozenset({Variant.NAKATH_SAMESTAR_B, Variant.NAKATH_SAMESTAR_CLASS}),
)


def variants_for(system: str) -> tuple[Variant, ...]:
    return tuple(v for v in Variant if system in VARIANT_SYSTEMS[v])


def check_variants(system: str, variants: Iterable[Variant | str]) -> frozenset[Variant]:
    """The variant set, validated: an unknown name, a variant of the other
    system or two conflicting variants raise ValueError."""
    chosen = frozenset(Variant(v) for v in variants)
    for v in sorted(chosen, key=lambda x: x.value):
        if system not in VARIANT_SYSTEMS[v]:
            raise ValueError(f"variant {v.value} does not apply to the {system} rules")
    for group in EXCLUSIVE_VARIANTS:
        clash = chosen & group
        if len(clash) > 1:
            names = ", ".join(sorted(v.value for v in clash))
            raise ValueError(f"variants {names} cannot be combined: they answer the same question")
    return chosen


# ---------------------------------------------------------------------------
# Positions
# ---------------------------------------------------------------------------

def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass(frozen=True)
class MoonPosition:
    """The Moon's star (1-27) and pada (1-4), with the birth weekday when known
    (0 = Sunday .. 6 = Saturday, the day running from sunrise to sunrise)."""
    star: int
    pada: int
    near_boundary: bool = False
    weekday: int | None = None

    def __post_init__(self):
        if not _is_int(self.star) or not 1 <= self.star <= 27:
            raise ValueError(f"star must be an integer 1-27, got {self.star!r}")
        if not _is_int(self.pada) or not 1 <= self.pada <= 4:
            raise ValueError(f"pada must be an integer 1-4, got {self.pada!r}")
        if self.weekday is not None and (not _is_int(self.weekday) or not 0 <= self.weekday <= 6):
            raise ValueError(f"weekday must be an integer 0-6 or None, got {self.weekday!r}")

    @property
    def sign(self) -> int:
        return ((self.star - 1) * 4 + (self.pada - 1)) // 9 + 1

    @property
    def sign_name(self) -> str:
        return utils.SIGNS[self.sign - 1]

    @property
    def nakshatra(self) -> str:
        return utils.NAKSHATRAS[self.star - 1]

    @property
    def navamsa_sign(self) -> int:
        """The navamsa sign the pada falls in (each pada is one navamsa)."""
        return ((self.star - 1) * 4 + (self.pada - 1)) % 12 + 1


def position_from_longitude(longitude: float, weekday: int | None = None) -> MoonPosition:
    """Star, pada and near-boundary flag from an unrounded sidereal longitude.

    Half-open: a longitude exactly on a boundary belongs to the later star,
    pada or sign.  ``near_boundary`` is set within one arc-minute of any pada
    boundary -- every star and sign boundary is also a pada boundary.
    """
    if not math.isfinite(longitude):
        raise ValueError(f"longitude must be finite, got {longitude!r}")
    lon = longitude % 360.0
    # lon * 3 / 10 rather than lon // (10 / 3): 10 / 3 is not exact in binary,
    # and the floor division puts 30.0 deg (a sign boundary) in the pada before it.
    index = math.floor(lon * 3.0 / 10.0)
    if index >= 108:   # a float a hair under 360 that rounds onto it
        index = 107
    into = lon - index * _PADA_SPAN
    near = into < _NEAR_BOUNDARY_DEG or (_PADA_SPAN - into) < _NEAR_BOUNDARY_DEG
    return MoonPosition(star=index // 4 + 1, pada=index % 4 + 1, near_boundary=near, weekday=weekday)


@utils.serialized_ephemeris
def birth_weekday(birth_date: date, birth_time: time, latitude: float, longitude: float,
                  timezone_offset_hours: float) -> int | None:
    """The weekday (0 = Sunday) of the vaara holding the birth, which runs from
    sunrise to sunrise at the birthplace: a birth before that date's sunrise
    belongs to the previous day.  ``None`` where the Sun does not rise that day
    (polar night or day), so that Dina is left not assessed rather than guessed.
    """
    place = utils.make_place("birth", latitude, longitude, timezone_offset_hours)
    jd_local_noon = swe.julday(birth_date.year, birth_date.month, birth_date.day, 12.0)
    try:
        sunrise_hours = _event_hours(drik.sunrise(jd_local_noon, place)[0])
    except (TypeError, ValueError):
        return None
    birth_hours = birth_time.hour + birth_time.minute / 60.0 + birth_time.second / 3600.0
    day = birth_date if birth_hours >= sunrise_hours else birth_date - timedelta(days=1)
    return day.isoweekday() % 7


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class MatchResult:
    key: str
    number: int
    name: str
    grade: str | None          # "U", "M", "x", or None when not assessed
    contested_cell: bool = False
    notes: tuple[str, ...] = ()

    @property
    def present(self) -> bool | None:
        return None if self.grade is None else self.grade != ADHAMA


@dataclass(frozen=True)
class ExceptionCondition:
    text: str
    holds: bool | None         # None: not computable from the two stars


@dataclass(frozen=True)
class ExceptionReport:
    id: str
    applies_to: tuple[str, ...]
    fault_present: bool
    conditions: tuple[ExceptionCondition, ...]


@dataclass(frozen=True)
class Counts:
    assessed: int
    not_assessed: int
    uttama: int
    madhyama: int
    adhama: int

    @property
    def present(self) -> int:
        return self.uttama + self.madhyama


@dataclass(frozen=True)
class MatchReport:
    system: str
    variants: tuple[str, ...]
    bride: MoonPosition
    groom: MoonPosition
    star_count: int
    reverse_star_count: int
    sign_count: int
    matches: tuple[MatchResult, ...]
    counts: Counts
    exceptions: tuple[ExceptionReport, ...]
    flags: tuple[str, ...]
    principal_absent: tuple[str, ...] = ()
    nadi_line: MatchResult | None = None
    star_count_28: int | None = None
    ayusha_difference: int | None = None

    def match(self, key: str) -> MatchResult:
        for m in self.matches:
            if m.key == key:
                return m
        raise KeyError(key)

    def grade(self, key: str) -> str | None:
        return self.match(key).grade


def _counts(matches: Iterable[MatchResult]) -> Counts:
    grades = [m.grade for m in matches]
    return Counts(
        assessed=sum(g is not None for g in grades),
        not_assessed=sum(g is None for g in grades),
        uttama=grades.count(UTTAMA),
        madhyama=grades.count(MADHYAMA),
        adhama=grades.count(ADHAMA),
    )


# ---------------------------------------------------------------------------
# Shared rule pieces
# ---------------------------------------------------------------------------

_SAME_STAR_NOTE = "Always so when both have the same star."
_DINAM_FULL = frozenset({2, 4, 6, 8, 9, 11, 13, 15, 18, 20, 24, 26})
_MAHENDRA = frozenset({4, 7, 10, 13, 16, 19, 22, 25})
# Sinhala "good" counts: remainder 2, 4, 6, 8 or 0 on division by 9.
_GOOD_COUNTS = frozenset(c for c in range(1, 28) if c % 9 in (0, 2, 4, 6, 8))
_SEVENTH_FAIL = frozenset(frozenset(_SIGN[s] for s in p) for p in (("Cancer", "Capricorn"), ("Leo", "Aquarius")))
# Specification B's calculator-specific 6th/8th exemptions, preserved verbatim
# to reproduce specification B (pinned in tests/test_porondam_golden.py).
_RASI_B_EXEMPT = frozenset((_SIGN[a], _SIGN[b]) for a, b in (
    ("Taurus", "Libra"), ("Scorpio", "Aries"), ("Aries", "Virgo"), ("Gemini", "Scorpio"),
    ("Libra", "Pisces"), ("Sagittarius", "Taurus"), ("Aquarius", "Cancer"),
    ("Aries", "Scorpio"), ("Libra", "Taurus"),
))
# Classical Subha Shashtashtaka (even sign -> 6th): the six 6th-house pairs
# whose sign lords are the same planet or friends (Muhurta Chintamani vv. 46-47;
# B. V. Raman, Muhurtha, Ch. XI Rasi Kuta).
_RASI_68X_PAIRS = frozenset((_SIGN[a], _SIGN[b]) for a, b in (
    ("Taurus", "Libra"), ("Cancer", "Sagittarius"), ("Virgo", "Aquarius"),
    ("Scorpio", "Aries"), ("Capricorn", "Gemini"), ("Pisces", "Leo"),
))


def _row(position: MoonPosition) -> StarRow:
    return STARS[position.star - 1]


def _lord(sign: int) -> str:
    return utils.SIGN_LORDS[utils.SIGNS[sign - 1]]


def _view(a: str, b: str) -> str:
    """How planet *a* regards planet *b*: friend, neutral or enemy."""
    if b in utils._FRIENDLY[a]:
        return "friend"
    if b in utils._ENEMY[a]:
        return "enemy"
    return "neutral"


def _mutual_friends(a: str, b: str) -> bool:
    return a == b or (_view(a, b) == "friend" and _view(b, a) == "friend")


def _lords_grade(bride_sign: int, groom_sign: int, v: frozenset[Variant]) -> str:
    lb, lg = _lord(bride_sign), _lord(groom_sign)
    if lb == lg:
        return UTTAMA
    if Variant.LORD_DIRECTIONAL in v:
        return {"friend": UTTAMA, "neutral": MADHYAMA, "enemy": ADHAMA}[_view(lb, lg)]
    views = sorted((_view(lb, lg), _view(lg, lb)))
    if Variant.LORD_B in v:
        table = {("friend", "friend"): UTTAMA, ("friend", "neutral"): UTTAMA,
                 ("neutral", "neutral"): MADHYAMA, ("enemy", "friend"): MADHYAMA}
        return table.get(tuple(views), ADHAMA)
    table = {("friend", "friend"): UTTAMA, ("friend", "neutral"): MADHYAMA,
             ("neutral", "neutral"): MADHYAMA}
    return table.get(tuple(views), ADHAMA)


def _vasya_grade(bride_sign: int, groom_sign: int, v: frozenset[Variant]) -> str:
    # No sign is vasya to itself in either table, so the same sign is absent.
    table = _VASYA_PK if Variant.VASYA_PK in v else VASYA
    if groom_sign in table[bride_sign]:
        return UTTAMA
    if bride_sign in table[groom_sign] and Variant.VASYA_ONEWAY not in v:
        return MADHYAMA
    return ADHAMA


def _yoni(position: MoonPosition, v: frozenset[Variant]) -> str:
    if Variant.YONI_PK_ANIMALS in v and position.nakshatra in _YONI_PK_ANIMALS:
        return _YONI_PK_ANIMALS[position.nakshatra]
    return _row(position).yoni


def _yoni_match(bride: MoonPosition, groom: MoonPosition, v: frozenset[Variant]) -> MatchResult:
    a, b = _yoni(bride, v), _yoni(groom, v)
    hostile = _HOSTILE_YONI_RAT if Variant.YONI_RAT in v else _HOSTILE_YONI
    is_hostile = a != b and frozenset((a, b)) in hostile
    default_grade = ADHAMA if is_hostile else (UTTAMA if a == b else MADHYAMA)
    sb, sg = _row(bride).yoni_sex, _row(groom).yoni_sex
    if is_hostile:
        sex_grade = ADHAMA
    elif sb == "female" and sg == "male":
        sex_grade = UTTAMA
    elif sb == "female" and sg == "female":
        sex_grade = MADHYAMA
    else:
        sex_grade = ADHAMA
    if Variant.YONI_SEX in v:
        grade = sex_grade
    elif Variant.YONI_BINARY in v:
        grade = ADHAMA if is_hostile else UTTAMA
    else:
        grade = default_grade
    return MatchResult("yoni", 5, "Yoni", grade, contested_cell=(default_grade != sex_grade))


def rajju_direction(star: int) -> str:
    """Ascending, head or descending, by the star's place in its run of nine
    (1-9, 10-18, 19-27): places 1-4 ascend, 5 is the head, 6-9 descend.  Only
    ``V-RAJJU-ARO`` reads it; the list is a derivation no source confirms."""
    at = (star - 1) % 9 + 1
    return "ascending" if at <= 4 else "head" if at == 5 else "descending"


def _rajju(bride: MoonPosition, groom: MoonPosition, v: frozenset[Variant], key: str, number: int,
           name: str) -> MatchResult:
    rb, rg = _row(bride).rajju, _row(groom).rajju
    if rb != rg:
        return MatchResult(key, number, name, UTTAMA)
    if Variant.RAJJU_ARO in v and {rajju_direction(bride.star), rajju_direction(groom.star)} == {
            "ascending", "descending"}:
        return MatchResult(key, number, name, UTTAMA,
                           notes=("A shared Rajju group, one star ascending and the other descending.",))
    notes = (_SAME_STAR_NOTE,) if bride.star == groom.star else ()
    return MatchResult(key, number, name, ADHAMA, notes=(f"Both stars share the {rb} Rajju.",) + notes)


def _vedha_grade(bride: MoonPosition, groom: MoonPosition, v: frozenset[Variant]) -> str:
    pair = frozenset((bride.star, groom.star))
    pairs = VEDHA_PAIRS - _VEDHA_KERALA_OMITS if Variant.VEDHA_KERALA in v else VEDHA_PAIRS
    return ADHAMA if pair in pairs else UTTAMA


def _nadi(bride: MoonPosition, groom: MoonPosition, key: str, number: int, name: str) -> MatchResult:
    if _row(bride).nadi != _row(groom).nadi:
        return MatchResult(key, number, name, UTTAMA)
    notes = (_SAME_STAR_NOTE,) if bride.star == groom.star else ()
    return MatchResult(key, number, name, ADHAMA, notes=notes)


def _same_star_class(position: MoonPosition, v: frozenset[Variant]) -> str:
    klass = _row(position).same_star_class
    if Variant.SAMESTAR_PK in v and klass != "rejected":
        return "approved" if position.nakshatra in _SAMESTAR_APPROVED_PK else "ordinary"
    return klass


_CLASS_GRADE = {"approved": UTTAMA, "ordinary": MADHYAMA, "rejected": ADHAMA}


@dataclass(frozen=True)
class _Counts:
    c: int
    c_rev: int
    r: int
    c28: int


def _star_counts(bride: MoonPosition, groom: MoonPosition, v: frozenset[Variant]) -> _Counts:
    start, end = (groom, bride) if Variant.DIR in v else (bride, groom)
    i28 = lambda n: n if n <= 21 else n + 1  # noqa: E731
    return _Counts(
        c=(end.star - start.star) % 27 + 1,
        c_rev=(start.star - end.star) % 27 + 1,
        r=(end.sign - start.sign) % 12 + 1,
        c28=(i28(end.star) - i28(start.star)) % 28 + 1,
    )


def ayusha_difference(c28: int) -> int:
    """|r1 - r2| where r1, r2 are each 28-star count times 27, mod 28."""
    if not _is_int(c28) or not 1 <= c28 <= 28:
        raise ValueError(f"a 28-star count must be an integer 1-28, got {c28!r}")
    forward, backward = c28, (29 - c28) % 28 + 1
    return abs((forward * 27) % 28 - (backward * 27) % 28)


def ayusha_grade(difference: int) -> str:
    """Bands from the Lankadeepa column: 1-9 full, 10-18 medium, 19-28 absent.
    A difference of 0 (the same star, or the 15th) is graded full, a value no
    source states."""
    if difference <= 9:
        return UTTAMA
    if difference <= 18:
        return MADHYAMA
    return ADHAMA


def _cond(text: str, holds: bool | None) -> ExceptionCondition:
    return ExceptionCondition(text, holds)


def _exception(xid: str, applies_to: tuple[str, ...], grades: dict[str, str | None],
               *conditions: ExceptionCondition) -> ExceptionReport:
    keys = grades if applies_to == ("all",) else applies_to
    fault = any(grades[k] == ADHAMA for k in keys)
    return ExceptionReport(xid, applies_to, fault, tuple(conditions))


def _present(grade: str | None) -> bool:
    return grade in (UTTAMA, MADHYAMA)


# ---------------------------------------------------------------------------
# The Tamil ten
# ---------------------------------------------------------------------------

def _dinam(bride: MoonPosition, groom: MoonPosition, n: _Counts, v: frozenset[Variant]) -> MatchResult:
    def result(grade: str, notes: tuple[str, ...] = ()) -> MatchResult:
        return MatchResult("dinam", 1, "Dinam", grade, notes=notes)

    if bride.star == groom.star:
        klass = _same_star_class(bride, v)
        note = (f"Same star; its same-star class is {klass}.",)
        if bride.pada == groom.pada and Variant.DINA_SAMEPADA_CLASS not in v:
            return result(ADHAMA, note + ("The same pada fails.",))
        return result(_CLASS_GRADE[klass], note)
    if n.c == 27:
        if Variant.DINA_27X in v:
            return result(ADHAMA)
        if Variant.DINA_R in v or bride.sign == groom.sign:
            return result(UTTAMA)
        return result(ADHAMA, ("The 27th star passes only in the same sign.",))
    full = _GOOD_COUNTS if Variant.DINA_R in v else _DINAM_FULL
    return result(UTTAMA if n.c in full else ADHAMA)


def _ganam(bride: MoonPosition, groom: MoonPosition, v: frozenset[Variant]) -> MatchResult:
    gb, gg = _row(bride).gana, _row(groom).gana
    notes: tuple[str, ...] = ()
    if gb == gg:
        grade = UTTAMA
        if gb == "rakshasa":
            notes = ("Two Rakshasa stars: graded full, though one source adds it is not recommended.",)
    elif "rakshasa" not in (gb, gg):
        grade = MADHYAMA
    elif gb == "rakshasa" or Variant.GANA_STRICT in v:
        grade = ADHAMA
    else:
        grade = MADHYAMA
    return MatchResult("ganam", 2, "Ganam", grade, notes=notes)


def _stree_deergham(c: int, v: frozenset[Variant]) -> str:
    if Variant.SD_15 in v:
        return UTTAMA if c > 15 else ADHAMA
    if Variant.SD_13 in v:
        return UTTAMA if c > 13 else ADHAMA
    if c >= 14:
        return UTTAMA
    low = 10 if Variant.SD_9 in v else 8
    return MADHYAMA if c >= low else ADHAMA


def _rasi(bride: MoonPosition, groom: MoonPosition, r: int, v: frozenset[Variant]) -> str:
    start, end = (groom, bride) if Variant.DIR in v else (bride, groom)
    pair = (start.sign, end.sign)
    if Variant.RASI_R in v:
        return UTTAMA if r == 1 or r >= 7 else ADHAMA
    if Variant.RASI_B in v:
        if r == 1:
            return ADHAMA if start.star < end.star else UTTAMA
        if r == 7:
            return ADHAMA if frozenset(pair) in _SEVENTH_FAIL else UTTAMA
        if r in (3, 4, 5, 9, 10, 11):
            return UTTAMA
        return UTTAMA if r in (6, 8) and pair in _RASI_B_EXEMPT else ADHAMA
    if r in (1, 9, 10, 11):
        return UTTAMA
    if r == 7:
        return ADHAMA if frozenset(pair) in _SEVENTH_FAIL else UTTAMA
    if r in (3, 4, 5):
        return MADHYAMA
    if r == 6 and Variant.RASI_68X in v and pair in _RASI_68X_PAIRS:
        return UTTAMA
    return ADHAMA


_TAMIL_PRINCIPAL = ("dinam", "ganam", "yoni", "rasi")


def match_tamil(bride: MoonPosition, groom: MoonPosition,
                variants: Iterable[Variant | str] = ()) -> MatchReport:
    """The ten poruthams for an ordered bride and groom.  No verdict."""
    v = check_variants(TAMIL, variants)
    n = _star_counts(bride, groom, v)
    lord_grade = _lords_grade(bride.sign, groom.sign, v)
    matches = (
        _dinam(bride, groom, n, v),
        _ganam(bride, groom, v),
        MatchResult("mahendram", 3, "Mahendram", UTTAMA if n.c in _MAHENDRA else ADHAMA),
        MatchResult("stree_deergham", 4, "Stree Deergham", _stree_deergham(n.c, v)),
        _yoni_match(bride, groom, v),
        MatchResult("rasi", 6, "Rasi", _rasi(bride, groom, n.r, v)),
        MatchResult("rasi_athipathi", 7, "Rasi Athipathi", lord_grade),
        MatchResult("vasiyam", 8, "Vasiyam", _vasya_grade(bride.sign, groom.sign, v)),
        _rajju(bride, groom, v, "rajju", 9, "Rajju"),
        MatchResult("vedhai", 10, "Vedhai", _vedha_grade(bride, groom, v)),
    )
    g = {m.key: m.grade for m in matches}

    flags = []
    if bride.star == groom.star:
        flags.append("same_star")
        if bride.sign != groom.sign:
            flags.append("same_star_two_signs")
    if bride.sign == groom.sign and bride.star < groom.star:
        flags.append("stree_purva")

    lb, lg = _lord(bride.sign), _lord(groom.sign)
    nb, ng = _lord(bride.navamsa_sign), _lord(groom.navamsa_sign)
    from_groom = (bride.star - groom.star) % 27 + 1
    exceptions = (
        _exception("T-X2", ("ganam",), g, _cond(
            "A Rakshasa bride whose star lies beyond the 14th from the groom's.",
            _row(bride).gana == "rakshasa" and from_groom > 14)),
        _exception("T-X3", ("stree_deergham",), g, _cond(
            "Rasi and Rasi Athipathi both present.",
            _present(g["rasi"]) and _present(g["rasi_athipathi"]))),
        _exception("T-X4", ("rasi",), g, _cond(
            "The two signs have the same lord, or the lords are mutual friends.",
            _mutual_friends(lb, lg))),
        _exception("T-X5", ("rasi_athipathi",), g, _cond(
            "The navamsa lords of the two Moons are the same planet or mutual friends.",
            _mutual_friends(nb, ng))),
        _exception("T-X6", ("rajju",), g, _cond(
            "Rasi Athipathi, Rasi, Dinam and Mahendram all present.",
            all(_present(g[k]) for k in ("rasi_athipathi", "rasi", "dinam", "mahendram")))),
        _exception("T-X7", ("all",), g, _cond(
            "The same Moon sign with the groom's star earlier.",
            bride.sign == groom.sign and groom.star < bride.star)),
        _exception("T-X8", ("dinam", "rasi_athipathi"), g, _cond(
            "Mahendram present.", _present(g["mahendram"]))),
    )
    return MatchReport(
        system=TAMIL,
        variants=tuple(sorted(x.value for x in v)),
        bride=bride, groom=groom,
        star_count=n.c, reverse_star_count=n.c_rev, sign_count=n.r,
        matches=matches,
        counts=_counts(matches),
        exceptions=exceptions,
        flags=tuple(flags),
        principal_absent=tuple(k for k in _TAMIL_PRINCIPAL if g[k] == ADHAMA),
        nadi_line=_nadi(bride, groom, "nadi", 11, "Nadi"),
    )


# ---------------------------------------------------------------------------
# The Sinhala twenty
# ---------------------------------------------------------------------------

def _nakath(bride: MoonPosition, groom: MoonPosition, n: _Counts, v: frozenset[Variant]) -> MatchResult:
    def result(grade: str, contested: bool = False, notes: tuple[str, ...] = ()) -> MatchResult:
        return MatchResult("nakath", 1, "Nakath", grade, contested, notes)

    if bride.star == groom.star:
        klass = _row(bride).same_star_class
        note = (f"Same star; its same-star class (a South Indian grading) is {klass}.",)
        if Variant.NAKATH_SAMESTAR_CLASS in v:
            if bride.pada == groom.pada:
                return result(ADHAMA, notes=note)
            return result(_CLASS_GRADE[klass], notes=note)
        if bride.sign != groom.sign or bride.pada == groom.pada:
            return result(ADHAMA, notes=note)
        if groom.pada < bride.pada:
            return result(UTTAMA, notes=note)
        if Variant.NAKATH_SAMESTAR_B in v:
            return result(ADHAMA, notes=note)
        return result(MADHYAMA, contested=True, notes=note)
    if n.c in _GOOD_COUNTS:
        return result(UTTAMA)
    if n.c_rev in _GOOD_COUNTS and Variant.NAKATH_BINARY not in v:
        return result(MADHYAMA)
    return result(ADHAMA)


def _sinhala_gana(bride: MoonPosition, groom: MoonPosition) -> str:
    gb, gg = _row(bride).gana, _row(groom).gana
    if gb == gg:
        return UTTAMA
    return ADHAMA if "rakshasa" in (gb, gg) else MADHYAMA


def _sinhala_stree_deergha(c: int) -> str:
    return UTTAMA if c >= 14 else MADHYAMA if c >= 10 else ADHAMA


def _rashi(bride: MoonPosition, groom: MoonPosition, r: int, v: frozenset[Variant]) -> str:
    if r == 1:
        if Variant.RASHI_SAMESIGN_A in v:
            return UTTAMA
        if bride.star != groom.star:
            return UTTAMA if groom.star < bride.star else MADHYAMA
        return UTTAMA if groom.pada < bride.pada else MADHYAMA
    if r in (7, 9, 10, 11):
        return UTTAMA
    if r in (3, 4, 8, 12):
        return MADHYAMA
    return ADHAMA


def _vruksha(bride: MoonPosition, groom: MoonPosition, v: frozenset[Variant]) -> MatchResult:
    def kiri(position: MoonPosition) -> bool:
        if Variant.VRUKSHA_TEN_KIRI in v and position.nakshatra == "Revati":
            return False
        return _row(position).tree == "kiri"

    kb, kg = kiri(bride), kiri(groom)
    if kb and kg:
        grade = UTTAMA
    elif not kb and not kg:
        grade = ADHAMA
    elif Variant.VRUKSHA_A in v:
        grade = MADHYAMA
    else:
        grade = UTTAMA if kb else MADHYAMA
    contested = _row(bride).tree != _row(groom).tree or "Revati" in (bride.nakshatra, groom.nakshatra)
    return MatchResult("vruksha", 11, "Vruksha", grade, contested)


def _pakshi(bride: MoonPosition, groom: MoonPosition, v: frozenset[Variant]) -> MatchResult:
    a, b = _row(bride).bird, _row(groom).bird
    pair = frozenset((a, b))
    grade = _PAKSHI[BIRDS.index(a)].split()[BIRDS.index(b)]
    if Variant.PAKSHI_BK_ENEMY in v and pair == frozenset(("Bherunda", "Kaka")):
        grade = ADHAMA
    if Variant.PAKSHI_PK_FRIEND in v and pair == frozenset(("Pingala", "Kaka")):
        grade = UTTAMA
    return MatchResult("pakshi", 13, "Pakshi", grade, pair in _PAKSHI_CONTESTED)


def _bhuta(bride: MoonPosition, groom: MoonPosition) -> MatchResult:
    a, b = _row(bride).element, _row(groom).element
    grade = _BHUTA[ELEMENTS.index(a)].split()[ELEMENTS.index(b)]
    return MatchResult("bhuta", 14, "Bhuta", grade, frozenset((a, b)) in _BHUTA_CONTESTED)


def _gotra(bride: MoonPosition, groom: MoonPosition, v: frozenset[Variant]) -> MatchResult:
    field = "gotra_cyclic" if Variant.GOTRA_CYCLIC in v else "gotra_block"
    if getattr(_row(bride), field) != getattr(_row(groom), field):
        return MatchResult("gotra", 15, "Gotra", UTTAMA)
    notes = (_SAME_STAR_NOTE,) if bride.star == groom.star else ()
    return MatchResult("gotra", 15, "Gotra", ADHAMA, notes=notes)


def _varna(bride: MoonPosition, groom: MoonPosition, v: frozenset[Variant]) -> str:
    if Variant.VARNA_SIGN in v:
        # Four classes by Moon sign (the Ashtakoota table): a higher number is a higher class.
        rank_b, rank_g = (-_VARNA_LEVEL[p.sign_name] for p in (bride, groom))
    else:
        rank_b, rank_g = (VARNA_ORDER.index(_row(p).varna) for p in (bride, groom))
    if rank_g == rank_b:
        return UTTAMA
    if rank_g < rank_b:   # the groom's class is higher
        return MADHYAMA if Variant.VARNA_B in v else UTTAMA
    return ADHAMA


_LINGA = {("female", "male"): (UTTAMA, False), ("female", "female"): (UTTAMA, False),
          ("male", "male"): (ADHAMA, False), ("neuter", "neuter"): (ADHAMA, False),
          ("female", "neuter"): (MADHYAMA, False), ("male", "female"): (ADHAMA, True),
          ("male", "neuter"): (ADHAMA, True), ("neuter", "male"): (ADHAMA, True),
          ("neuter", "female"): (ADHAMA, True)}


def _linga(bride: MoonPosition, groom: MoonPosition, v: frozenset[Variant]) -> MatchResult:
    grade, contested = _LINGA[(_row(bride).linga, _row(groom).linga)]
    if contested and Variant.LINGA_A in v:
        grade = MADHYAMA
    return MatchResult("linga", 17, "Linga", grade, contested)


def _dina(bride: MoonPosition, groom: MoonPosition) -> MatchResult:
    if bride.weekday is None or groom.weekday is None:
        return MatchResult("dina", 19, "Dina", None,
                           notes=("Needs both birth weekdays, reckoned from sunrise.",))
    w = (groom.weekday - bride.weekday) % 7
    return MatchResult("dina", 19, "Dina", UTTAMA if w <= 4 else ADHAMA)


def match_sinhala(bride: MoonPosition, groom: MoonPosition,
                  variants: Iterable[Variant | str] = ()) -> MatchReport:
    """The twenty porondam for an ordered bride and groom.  No verdict."""
    v = check_variants(SINHALA, variants)
    n = _star_counts(bride, groom, v)
    diff = ayusha_difference(n.c28)
    matches = (
        _nakath(bride, groom, n, v),
        MatchResult("gana", 2, "Gana", _sinhala_gana(bride, groom)),
        MatchResult("mahendra", 3, "Mahendra", UTTAMA if n.c in _MAHENDRA else ADHAMA),
        MatchResult("stree_deergha", 4, "Stree Deergha", _sinhala_stree_deergha(n.c)),
        _yoni_match(bride, groom, v),
        MatchResult("rashi", 6, "Rashi", _rashi(bride, groom, n.r, v)),
        MatchResult("rashyadhipathi", 7, "Rashyadhipathi", _lords_grade(bride.sign, groom.sign, v)),
        MatchResult("vashya", 8, "Vashya", _vasya_grade(bride.sign, groom.sign, v)),
        _rajju(bride, groom, v, "rajju", 9, "Rajju"),
        MatchResult("vedha", 10, "Vedha", _vedha_grade(bride, groom, v)),
        _vruksha(bride, groom, v),
        MatchResult("ayusha", 12, "Ayusha", ayusha_grade(diff), diff == 0),
        _pakshi(bride, groom, v),
        _bhuta(bride, groom),
        _gotra(bride, groom, v),
        MatchResult("varna", 16, "Varna", _varna(bride, groom, v)),
        _linga(bride, groom, v),
        _nadi(bride, groom, "nadi", 18, "Nadi"),
        _dina(bride, groom),
        MatchResult("graha", 20, "Graha", None,
                    notes=("No computable rule is stated; not assessed.",)),
    )
    g = {m.key: m.grade for m in matches}

    flags = []
    if bride.star == groom.star:
        flags.append("same_star")
        if bride.sign != groom.sign:
            flags.append("same_star_two_signs")

    star_lord = lambda p: NAKSHATRA_LORDS[p.nakshatra]  # noqa: E731
    exceptions = (
        _exception("S-X1", ("nadi",), g,
                   _cond("The same Moon sign.", bride.sign == groom.sign),
                   _cond("The same star lord.", star_lord(bride) == star_lord(groom)),
                   _cond("Rashi and Rajju both uttama.", g["rashi"] == UTTAMA and g["rajju"] == UTTAMA)),
        _exception("S-X2", ("gana",), g,
                   _cond("Rashi and Nadi both favourable.", _present(g["rashi"]) and _present(g["nadi"])),
                   _cond("Nadi or Rajju favourable.", _present(g["nadi"]) or _present(g["rajju"])),
                   _cond("The sign lords are friendly (Rashyadhipathi uttama).", g["rashyadhipathi"] == UTTAMA)),
        _exception("S-X3", ("stree_deergha",), g,
                   _cond("Rashyadhipathi and Graha favourable.", None),
                   _cond("Rashi and Graha agree.", None)),
        _exception("S-X4", ("yoni",), g,
                   _cond("Rashi and Rashyadhipathi both uttama.",
                         g["rashi"] == UTTAMA and g["rashyadhipathi"] == UTTAMA),
                   _cond("Rashi and Vashya both favourable (reduces the fault).",
                         _present(g["rashi"]) and _present(g["vashya"]))),
        _exception("S-X5", ("rajju",), g,
                   _cond("Rashi, Rashyadhipathi and Mahendra all uttama.",
                         all(g[k] == UTTAMA for k in ("rashi", "rashyadhipathi", "mahendra"))),
                   _cond("A strong Rashyadhipathi in the two charts.", None)),
        _exception("S-X6", ("nakath",), g,
                   _cond("A strong Moon in both charts.", None)),
        _exception("S-X7", ("rashyadhipathi",), g,
                   _cond("Nakath and Rashi both favourable.", _present(g["nakath"]) and _present(g["rashi"])),
                   _cond("Friendship of the lords by position in the two charts.", None)),
        _exception("S-X8", ("gotra",), g,
                   _cond("A shared Bhuta (the same element).", _row(bride).element == _row(groom).element),
                   _cond("A strong Bhuta.", None),
                   _cond("The stars or the padas differ.",
                         (bride.star, bride.pada) != (groom.star, groom.pada))),
    )
    return MatchReport(
        system=SINHALA,
        variants=tuple(sorted(x.value for x in v)),
        bride=bride, groom=groom,
        star_count=n.c, reverse_star_count=n.c_rev, sign_count=n.r,
        matches=matches,
        counts=_counts(matches),
        exceptions=exceptions,
        flags=tuple(flags),
        star_count_28=n.c28,
        ayusha_difference=diff,
    )
