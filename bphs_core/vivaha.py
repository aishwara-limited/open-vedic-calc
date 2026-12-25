"""
Vivaha (wedding) muhurta: the electional rules for a marriage, evaluated at the
venue for a couple, minute by minute.

The general-purpose lagna-shuddhi scan (``bphs_core.lagna_shuddhi``) scores an
instant for one person and treats most classical wedding doshas as soft
penalties. A wedding muhurta is stricter: the classical texts (Muhurta
Chintamani's Vivaha-prakarana, as the panchanga publishers apply it) name the
conditions under which a marriage is simply not performed. This module applies
them as VETOES, for both partners at once, at one venue. The traditions differ
on which of these are vetoes and which only lower the score, so each profile has
its own column of defaults (``_PROFILE_DEFAULTS``), every one with its source:

* the eleven wedding nakshatras, with the gandanta-pada exclusions;
* the Rikta tithis, Amavasya, the weekday-tithi doshas and the Tuesday veto;
* the Vishti karana and the three fixed karanas that end the dark fortnight;
* Vyatipata, Vaidhriti and the five yogas named as prohibited;
* Rahu kalam, Yamagandam, Gulika kalam, Durmuhurtam and Varjyam;
* Venus or Jupiter combust;
* the solar-month gate, the sankranti, Adhika masa, every date the visible phase
  of an eclipse touches and, for the north, Chaturmas;
* lagna suitability: the sign class of the rasi lagna AND its navamsa, the
  lagna gandanta, the house conditions of the event chart, and the ashtama
  lagna of either partner;
* the couple's tara bala and chandra bala, for each partner separately.

A minute is served whole, so it must be clean at the instant that opens it and
at the instant that closes it. Every veto, whatever its rule, is then widened by
the guard band (D11): a minute that opens or closes within ``guard_minutes`` of
a vetoed instant is vetoed too, under the same rule, across sunrise, civil
midnight, a clock change and the edge of the allowed hours alike.

Every rule is a row of data, and every point where the sources disagree is a
named selector on :class:`VivahaOptions` whose default is the profile's
documented default and whose alternatives are the documented variants
(``DISAGREEMENT_SELECTORS``). The points a profile's own sources leave open are
served on every result with the reading in force (``vivaha_sources.RULES``), and so are
the rules this module does not apply (``RULES_NOT_APPLIED``), so a report never
implies a check that was not made or an agreement that does not exist.

Determinism: every limb is a pure function of the Julian Day and the venue,
read through the engine's own boundaries (``utils.graha_sidereal_longitude``,
``lagna_shuddhi.compute_lagna_at_jd``, ``muhurat.panchanga_from_longitudes``,
``eclipses.visible_between``, the day frame of ``lagna_shuddhi._ScanDays``), and
every ordering carries an explicit total tie-break.

Fail closed: a limb that cannot be computed raises (``MuhurtaLimbError`` from
the day frame -- a polar day, for one -- or the ephemeris error itself); it
never resolves to a pass.
"""
from __future__ import annotations

import functools
import math
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Literal, get_args, get_type_hints

import swisseph as swe

from . import eclipses, event_clock, muhurat, panchaka, utils, vivaha_sources
from . import lagna_shuddhi as ls
from .chart import _COMBUSTION_ORB

Profile = Literal["sinhala", "tamil", "tamil_jaffna", "north"]
Role = Literal["bride", "groom"]

# ---------------------------------------------------------------------------
# Rule tables (data, not branches)
# ---------------------------------------------------------------------------

# Sources, cited below by these short names. All are public.
#   MC   Muhurta Chintamani, marriage chapter (Vivaha-prakarana), verse numbers of
#        the two printed editions at https://archive.org/details/muhurta-chintamani-hindi
#        and https://archive.org/details/UCCy_muhurta-chintamani-of-rama-daivajnya-with-commentary-by-pyarelal-mishra-chhannul
#   BS   Brihat Samhita ch. 103, https://www.wisdomlib.org/hinduism/book/brihat-samhita/d/doc229367.html
#   RAM  B. V. Raman, Muhurtha, https://archive.org/details/in.ernet.dli.2015.128092
#   DRIK Drik Panchang's rules page,
#        https://www.drikpanchang.com/shubh-dates/info/choosing-auspicious-marriage-date.html,
#        and its rising-sign page,
#        https://www.drikpanchang.com/shubh-dates/sanskara/marriage/vivaha-muhurat-dates.html
#   FS1, FS2  Future Samachar, https://www.futuresamachar.com/hi/marriage-muhurata-1527
#        and https://www.futuresamachar.com/hi/auspicious-muhurt-for-marriage-1197
#   JAF  Raghunatha Iyer Vakya almanac 2023-24 (Kokuvil, Jaffna), printed pages 25, 78
#        and 79, https://www.noolaham.org/wiki/index.php/சோபகிருது_வருஷ_வாக்கிய_பஞ்சாங்கம்_2023-2024
#   NITH https://nithramatrimony.net/horoscope/thirumana-suba-muhurtham-kurikka-therinthu-kolla-vendiyavai
#   MRON https://mronlineastro.com/weddingdatefixing2
#   DINA https://m.dinakaran.com/article/news-detail/545524
#   DIV  Divaina articles https://www.divaina.lk/nakatha/103299,
#        https://www.divaina.lk/extras/11107 and https://www.divaina.lk/nakatha/122101,
#        and the wedding days of its weekly column (tests/goldens/vivaha_published_days.json)

# Solar month: the Sun's SIDEREAL sign at the instant (D3).
#   north             MC 13 and DRIK's rules page: closed in Cancer to Libra,
#                     Sagittarius and Pisces (Kharmas).
#   north_open_libra  the same with Libra open once Chaturmas ends, as DRIK's own
#                     yearly list has it, against its rules page.
#   tamil             Aadi (Cancer), Purattasi (Virgo), Margazhi (Sagittarius): NITH;
#                     JAF lists no wedding in any of the three.
#   kona              the Sinhala "kona" months, Gemini, Virgo, Sagittarius and
#                     Pisces: DIV. No Sinhala source closes Cancer, and DIV's column
#                     offers weddings in it.
#   kona_open_gemini  the same with Gemini open: DIV's column offers two days in it.
_FORBIDDEN_SUN_SIGNS: dict[str, frozenset[str]] = {
    "north": frozenset({"Cancer", "Leo", "Virgo", "Libra", "Sagittarius", "Pisces"}),
    "north_open_libra": frozenset({"Cancer", "Leo", "Virgo", "Sagittarius", "Pisces"}),
    "tamil": frozenset({"Cancer", "Virgo", "Sagittarius"}),
    "kona": frozenset({"Gemini", "Virgo", "Sagittarius", "Pisces"}),
    "kona_open_gemini": frozenset({"Virgo", "Sagittarius", "Pisces"}),
}
# Months whose wedding days JAF itself marks middling: Aani, Aavani, Panguni.
_MIDDLING_SUN_SIGNS = {"tamil_jaffna": frozenset({"Gemini", "Leo", "Pisces"})}

# The eleven wedding nakshatras. Sthira (fixed) stars are preferred for a
# permanent act.
_STHIRA_STARS = frozenset({"Rohini", "Uttara Phalguni", "Uttara Ashadha", "Uttara Bhadrapada"})
WEDDING_STARS = _STHIRA_STARS | frozenset({
    "Mrigashira", "Magha", "Hasta", "Swati", "Anuradha", "Mula", "Revati",
})
# Stars one source calls "moderate" for a wedding (D7).
_MODERATE_STARS = frozenset({"Ashwini", "Chitra", "Shravana", "Dhanishta"})
# The seven beyond the eleven that Tamil Nadu's muhurtham-day calendars use (D7),
# for example https://calendar.tamildot.com/subha-muhurtham-dates. JAF's wedding
# list keeps to the eleven, but for one day within hours of one of them.
_CALENDAR_STARS = _MODERATE_STARS | {"Punarvasu", "Pushya", "Shatabhisha"}
_EXTRA_STARS = {"veto": frozenset(), "allow": _MODERATE_STARS, "allow_seven": _CALENDAR_STARS}
# The gandanta padas among the wedding stars.
_GANDANTA_PADAS = frozenset({("Magha", 1), ("Mula", 1), ("Revati", 4)})

# Tithi numbers WITHIN a paksha (1-15); Amavasya is tithi 30 overall.
_RIKTA = frozenset({4, 9, 14})
# Weekday-tithi doshas: vaara (1-7 from Sunday) -> tithi within the paksha.
_DAGDHA = {1: 12, 2: 11, 3: 5, 4: 3, 5: 6, 6: 8, 7: 9}
_HUTASHANA = {1: 12, 2: 6, 3: 7, 4: 8, 5: 9, 6: 10, 7: 11}

_PATA_YOGAS = frozenset({"Vyatipata", "Vaidhriti"})
_PROHIBITED_YOGAS = frozenset({"Vishkumbha", "Atiganda", "Shula", "Ganda", "Vyaghata"})
_PENALTY_YOGAS = frozenset({"Vajra", "Parigha"})

_FIXED_KARANAS_VETOED = frozenset({"Shakuni", "Chatushpada", "Naga"})
# Bhadra (Vishti) is "on earth" while the Moon is in these signs (D10).
_BHADRA_ON_EARTH = frozenset({"Cancer", "Leo", "Aquarius", "Pisces"})

_VARA_NAMES = {1: "Sunday", 2: "Monday", 3: "Tuesday", 4: "Wednesday",
               5: "Thursday", 6: "Friday", 7: "Saturday"}
_VARA_DELTA = {1: 0, 2: 5, 4: 5, 5: 5, 6: 5, 7: -5}
_SATURDAY_IS_PLAIN = frozenset({"tamil_jaffna"})     # JAF: three of its 16 days are Saturdays
_TUESDAY, _SATURDAY = 3, 7

# Day-frame windows that veto, by the label the day frame serves them under.
_TIME_VETOES = (
    ("rahu_kalam", "Rahu"),
    ("yamagandam", "Yamagan"),
    ("gulika_kalam", "Gulika"),
    ("durmuhurtam", "Durmuhurt"),
    ("varjyam", "Varjyam"),
)

# Saturday's Durmuhurtam (D21), as (the first two of the day's fifteen muhurtas,
# the one the day frame serves, which is the third). Some panchangas list the
# first two; the table the day frame reads lists the third.
_SATURDAY_DURMUHURTAM = {"both": (True, True), "first_two": (True, False), "third": (False, True)}

# Combustion orbs: the ones the engine uses for charts (bphs_core.chart).
_COMBUST_ORB = {"Venus": 10.0, "Jupiter": 11.0}
_COMBUST_ORB_RETRO = {"Venus": 8.0}
# The fixed distance nearest to DRIK's dates for Venus at New Delhi, where it is lost
# within 6.1 to 6.4 degrees of the Sun around a superior conjunction (D24 ``narrow_orb``).
_NARROW_VENUS_ORB = 6.5

# The other measure of combustion (D24 ``rising_setting``): the star's own setting
# (Asta) and rising at the venue. It is seen at a rise before the Sun, or at a set
# after it, when the Sun's centre is then at least this many degrees below the
# horizon: (as a morning star, as an evening star drawing away from the Sun, as an
# evening star closing on it). Venus is largest and brightest as it closes, and is
# seen lower. The values reproduce all twenty-nine events DRIK publishes that were
# found, in seven cities from 34 S to 53 N (tests/test_vivaha_asta.py).
#   https://www.drikpanchang.com/planet/asta/shukra-asta-date-time.html
#   https://www.drikpanchang.com/planet/asta/guru-asta-date-time.html
_VISIBLE_DEPRESSION = {"Venus": (6.3, 6.3, 5.5), "Jupiter": (9.5, 7.7, 7.7)}
# Days either side of an Asta that DRIK's list closes too, as the star's old age and
# childhood (Vriddhatva, Balatva): 9 to 11 October 2026 before the setting of the
# 12th, and 2 to 4 February 2026 after the rising of the 1st.
_ASTA_BUFFER_DAYS = 3

# The fault exceptions (D31) a planet earns by its own weakness (MC 88), and the six
# signs in which a lagna 8th from the natal sign is no fault, because the lords of
# the two signs are one or are friends (MC 46-47; FS2 names the same six).
_ASHTAMA_EXEMPT_SIGNS = frozenset({
    "Taurus", "Cancer", "Virgo", "Scorpio", "Capricorn", "Pisces"})
# Malefics in the 8th (D28): the ones that veto, and the ones that only lower the
# score. BS 103.8 and MC 87 both call the Sun and Saturn good there; on Rahu (and
# Ketu, whom BS does not name) the two texts disagree.
_MALEFICS_IN_8: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    "all": (frozenset({"Sun", "Mars", "Saturn", "Rahu", "Ketu"}), frozenset()),
    "mars_nodes_scored": (frozenset({"Mars"}), frozenset({"Rahu", "Ketu"})),
    "mars_rahu": (frozenset({"Mars", "Rahu"}), frozenset()),              # BS 103.8
    "mars_only": (frozenset({"Mars"}), frozenset()),                      # MC 87
}
# The navamsas MC 84 admits for a wedding (Pisces is its optional fifth) (D33).
_MC_NAVAMSAS = frozenset({"Gemini", "Virgo", "Libra", "Sagittarius", "Pisces"})
# Angles and trines: where Jupiter, Venus or Mercury cancels a kartari (MC 90, FS2).
_KENDRA_TRIKONA = frozenset({1, 4, 5, 7, 9, 10})
_CANCELLING_BENEFICS = ("Jupiter", "Venus", "Mercury")

# Lagna classes for a wedding.
_LAGNA_BEST = frozenset({"Gemini", "Virgo", "Libra"})
_LAGNA_GOOD = frozenset({"Taurus", "Cancer", "Sagittarius", "Pisces"})
_CLASS_RANK = {"avoid": 0, "good": 1, "best": 2}
_CLASS_DELTA = {"avoid": 0, "good": 8, "best": 15}

_MALEFICS = ("Sun", "Mars", "Saturn", "Rahu", "Ketu")
_BENEFICS = ("Jupiter", "Venus", "Mercury", "Moon")

TARA_NAMES = ("Janma", "Sampat", "Vipat", "Kshema", "Pratyak",
              "Sadhana", "Naidhana", "Mitra", "Paramitra")
_TARA_VETO = frozenset({"Vipat", "Pratyak", "Naidhana"})
_TARA_PLUS5 = frozenset({"Sampat", "Sadhana"})

# Allowed clock hours per profile, minutes of the civil day, [start, end).
_ALLOWED_HOURS = {"sinhala": (270, 1140), "tamil": (270, 1140),
                  "tamil_jaffna": (270, 1140), "north": (0, 1440)}
# The morning preference (+5) of the southern profiles; the north prefers an
# evening or night lagna (after the venue's sunset).
_PREFERRED_HOURS = {"tamil": (270, 720), "tamil_jaffna": (270, 720), "sinhala": (360, 720)}
_TAMIL_PROFILES = frozenset({"tamil", "tamil_jaffna"})

# Amanta lunar months, as ``muhurat.lunar_month_at`` numbers them from 1.
MASA_NAMES = ("Chaitra", "Vaishakha", "Jyeshtha", "Ashadha", "Shravana", "Bhadrapada",
              "Ashvin", "Kartika", "Margashirsha", "Pausha", "Magha", "Phalguna")
_ASHADHA, _KARTIKA = 4, 8
# Where Chaturmas ends (D20): the first tithi of Kartika whose presence AT
# SUNRISE opens the vaara (a later one does too); None reads the instant instead.
_CHATURMAS_END_AT_SUNRISE = {
    "dwadashi_sunrise": 12, "ekadashi_sunrise": 11, "ekadashi_instant": None,
}

# The days either side of an eclipse date that carry its vedha (D9).
_ECLIPSE_VEDHA_DAYS = 3

_GHATI_DAYS = 1.0 / 60.0          # one ghati, 24 minutes
_NAK_SPAN = 360.0 / 27.0
_PADA_SPAN = 360.0 / 108.0

# Rules this module does not apply, with the reason; served on every result.
RULES_NOT_APPLIED = (
    {"rule": "kshaya_masa", "reason": "no Kshaya masa detector"},
    {"rule": "holashtak",
     "reason": "the north-only Phalguna gate (Shukla Ashtami to Purnima) is not modelled"},
    {"rule": "kari_naal", "reason": "no sourced Tamil day table"},
    {"rule": "poya_calendar",
     "reason": "the official Poya calendar is not an input; the computed Purnima is vetoed instead (sinhala)"},
    {"rule": "sinhala_visha_yoga_shakata_soola",
     "reason": "the Sinhala dosha tables await domain review"},
    {"rule": "guru_bala_surya_bala", "reason": "tri-bala by role is not modelled"},
    {"rule": "lattadi_kranti_samya_ekargala_upagraha", "reason": "not modelled"},
    {"rule": "nakshatra_vedha",
     "reason": "the vedha of the wedding star by another planet is not modelled"},
    {"rule": "benefic_cancels_every_fault",
     "reason": "the broad cancellation of any fault by a benefic in an angle or trine is "
               "not used; it is read only for kartari and, as a variant, for the "
               "weekday-tithi doshas"},
    {"rule": "second_house_empty",
     "reason": "a rule for the 2nd house from the lagna is not applied, so a planet there "
               "neither bars nor lowers a minute: two Tamil sites, nithramatrimony and "
               "mronlineastro, want it clean with the 7th and the 8th (tamil), and "
               "Sithmalaya wants no malefic in it (sinhala)"},
)

# Disagreement id -> the VivahaOptions field that selects it. D14 (the Sinhala
# NAMES of tithis 6 and 7) has no selector: the weekday-tithi tables are keyed
# by tithi NUMBER, so no verdict can depend on which name is printed.
DISAGREEMENT_SELECTORS = {
    "D1": "limb_reference", "D2": "rikta", "D3": "solar_months", "D4": "purnima",
    "D5": "tuesday", "D6": "ashtami_navami", "D7": "moderate_nakshatras",
    "D8": "combustion_buffer_days", "D9": "eclipse_vedha", "D10": "vishti",
    "D11": "guard_minutes", "D12": "panchaka", "D13": "allowed_hours",
    "D15": "house_rule", "D16": "janma_tara", "D17": "chandra_259",
    "D18": "dhanu_lagna", "D19": "lagna_list", "D20": "chaturmas_end",
    "D21": "durmuhurtam_saturday", "D22": "weekday_tithi", "D23": "day_windows",
    "D24": "combustion", "D25": "adhika_masa", "D26": "partner_bala",
    "D27": "tara_repeats", "D28": "malefics_in_8", "D29": "kartari",
    "D30": "lagna_faults", "D31": "fault_exceptions", "D32": "lagna_sign",
    "D33": "navamsa_rule", "D34": "malefic_in_lagna",
}

# What "profile" means for each selector that has it. A selector the tradition's own
# sources settle carries their reading; one they leave open keeps the reading this
# engine had (and is open in vivaha_sources.RULES).
_COMMON_DEFAULTS: dict[str, object] = {
    "rikta": "veto", "solar_months": "tamil", "purnima": "allow", "tuesday": "veto",
    "ashtami_navami": "penalty", "combustion_buffer_days": 0,
    "panchaka": "veto_mrityu_roga", "house_rule": "relaxed", "janma_tara": "penalty",
    "weekday_tithi": "veto", "day_windows": "veto", "combustion": "orb",
    "adhika_masa": "veto", "partner_bala": "both", "tara_repeats": "all",
    "malefics_in_8": "all", "kartari": "any", "lagna_faults": "standard",
    "fault_exceptions": "off", "lagna_sign": "veto", "navamsa_rule": "class",
    "malefic_in_lagna": "veto",
}
_TAMIL_DEFAULTS: dict[str, object] = {
    **_COMMON_DEFAULTS,
    "ashtami_navami": "veto",
    # The 8th wholly empty: NITH; in JAF it is empty in 18 of 19 windows.
    "house_rule": "eighth_empty",
    # Of the 4th, 8th and 12th Moon only the 8th is a ban: MRON, DINA, JAF.
    "partner_bala": "moon_8th_only",
}
_PROFILE_DEFAULTS: dict[str, dict[str, object]] = {
    "sinhala": {
        **_COMMON_DEFAULTS, "solar_months": "kona", "purnima": "veto", "panchaka": "penalty",
    },
    "tamil": _TAMIL_DEFAULTS,
    "tamil_jaffna": {
        **_TAMIL_DEFAULTS,
        "day_windows": "score_gulika",   # JAF: two windows overlap Gulika by about an hour
        "combustion": "penalty",         # JAF: inferior, usable after a rite
        "kartari": "penalty",            # JAF: propitiated, and does not close a window
        "tara_repeats": "first_only",    # JAF p. 25: the 3rd, 5th and 7th; repeats middling
        "janma_tara": "veto_groom",      # JAF p. 25: out, but for the groom's 10th
    },
    "north": {
        **_COMMON_DEFAULTS, "solar_months": "north",
        # DRIK: weekday and tithi are preferences, not part of its test.
        "rikta": "penalty", "tuesday": "penalty", "weekday_tithi": "penalty",
        # DRIK does not test Rahu kalam and the like for a wedding: a southern rule.
        "day_windows": "penalty",
        # DRIK closes the days between the star's own setting and rising, and its list
        # three more either side.
        "combustion": "rising_setting", "combustion_buffer_days": _ASTA_BUFFER_DAYS,
        "partner_bala": "either",        # DRIK: one of star and Moon for each partner
        "panchaka": "veto_solar_mrityu",                               # MC 73-74, FS1
        "house_rule": "strict",          # RAM; MC 67, 86: the 7th empty, no benefic in the 8th
        "malefics_in_8": "mars_nodes_scored",                          # MC 87, BS 103.8
        "kartari": "directional",                                      # MC 44, 88, 90; FS2
        "lagna_faults": "extended",                                    # MC 86
        "fault_exceptions": "on",                                      # MC 46-47, 88
        "lagna_sign": "penalty",         # DRIK: a preference, not applied to its list; RAM
    },
}


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------

def signs_of_nakshatra(nakshatra: str) -> tuple[str, ...]:
    """The rasi(s) a nakshatra's 13 deg 20 min arc overlaps, in order."""
    n = utils.NAKSHATRAS.index(nakshatra)
    first = int(n * _NAK_SPAN // 30)
    last = int(((n + 1) * _NAK_SPAN - 1e-9) // 30)
    return tuple(utils.SIGNS[i % 12] for i in range(first, last + 1))


@dataclass(frozen=True)
class Partner:
    """One partner: birth star, natal Moon sign and (optional) natal lagna."""
    role: Role
    nakshatra: str
    moon_sign: str
    lagna_sign: str | None = None

    def __post_init__(self) -> None:
        if self.role not in ("bride", "groom"):
            raise ValueError(f"unknown role {self.role!r}")
        if self.nakshatra not in utils.NAKSHATRAS:
            raise ValueError(f"unknown nakshatra {self.nakshatra!r}")
        if self.moon_sign not in utils.SIGNS:
            raise ValueError(f"unknown moon sign {self.moon_sign!r}")
        if self.lagna_sign is not None and self.lagna_sign not in utils.SIGNS:
            raise ValueError(f"unknown lagna sign {self.lagna_sign!r}")
        spans = signs_of_nakshatra(self.nakshatra)
        if self.moon_sign not in spans:
            raise ValueError(
                f"{self.nakshatra} does not lie in {self.moon_sign}; it spans "
                f"{' and '.join(spans)}"
            )


@dataclass(frozen=True)
class VivahaOptions:
    """The tradition profile and every disagreement selector. ``"profile"`` (and None
    for the buffer) is the profile's own documented default, ``_PROFILE_DEFAULTS``;
    each other value is a named reading, whatever the profile."""
    profile: Profile = "sinhala"
    limb_reference: Literal["instant", "sunrise"] = "instant"                   # D1
    rikta: Literal["profile", "veto", "penalty"] = "profile"                    # D2
    solar_months: Literal[
        "profile", "north", "tamil", "north_open_libra", "kona", "kona_open_gemini",
    ] = "profile"                                                               # D3
    purnima: Literal["profile", "veto", "allow"] = "profile"                    # D4
    tuesday: Literal["profile", "veto", "penalty"] = "profile"                  # D5
    ashtami_navami: Literal["profile", "veto", "penalty"] = "profile"           # D6
    moderate_nakshatras: Literal["veto", "allow", "allow_seven"] = "veto"       # D7
    combustion_buffer_days: int | None = None                                   # D8
    eclipse_vedha: Literal["penalty", "veto", "off"] = "penalty"                # D9
    vishti: Literal["all", "residence"] = "all"                                 # D10
    guard_minutes: int = 2                                                      # D11
    panchaka: Literal[
        "profile", "veto_mrityu_roga", "penalty", "off", "veto_solar_mrityu",
    ] = "profile"                                                               # D12
    allowed_hours: tuple[int, int] | None = None                                # D13
    house_rule: Literal["profile", "relaxed", "strict", "eighth_empty"] = "profile"  # D15
    janma_tara: Literal["profile", "penalty", "veto", "veto_groom"] = "profile"  # D16
    chandra_259: Literal["paksha", "neutral"] = "paksha"                        # D17
    dhanu_lagna: Literal["whole", "first_half"] = "whole"                       # D18
    lagna_list: Literal["standard", "alternate"] = "standard"                   # D19
    chaturmas_end: Literal[
        "dwadashi_sunrise", "ekadashi_sunrise", "ekadashi_instant",
    ] = "dwadashi_sunrise"                                                      # D20
    durmuhurtam_saturday: Literal["both", "first_two", "third"] = "both"        # D21
    weekday_tithi: Literal[
        "profile", "veto", "veto_unless_benefic", "penalty"] = "profile"        # D22
    day_windows: Literal["profile", "veto", "score_gulika", "penalty"] = "profile"  # D23
    combustion: Literal[
        "profile", "orb", "rising_setting", "penalty", "narrow_orb"] = "profile"  # D24
    adhika_masa: Literal["profile", "veto", "penalty"] = "profile"              # D25
    partner_bala: Literal["profile", "both", "either", "moon_8th_only"] = "profile"  # D26
    tara_repeats: Literal["profile", "all", "first_only"] = "profile"           # D27
    malefics_in_8: Literal[
        "profile", "all", "mars_nodes_scored", "mars_rahu", "mars_only"] = "profile"  # D28
    kartari: Literal[
        "profile", "any", "any_unless_benefic", "directional", "penalty"] = "profile"  # D29
    lagna_faults: Literal["profile", "standard", "extended"] = "profile"        # D30
    fault_exceptions: Literal["profile", "off", "on"] = "profile"               # D31
    lagna_sign: Literal["profile", "veto", "penalty"] = "profile"               # D32
    navamsa_rule: Literal["profile", "class", "verse_84"] = "profile"           # D33
    malefic_in_lagna: Literal["profile", "veto", "penalty"] = "profile"         # D34

    def __post_init__(self) -> None:
        for name, values in _choices().items():
            if getattr(self, name) not in values:
                raise ValueError(f"unknown {name} {getattr(self, name)!r}")
        if self.combustion_buffer_days is not None and not 0 <= self.combustion_buffer_days <= 15:
            raise ValueError("combustion_buffer_days must be 0..15")
        if not 0 <= self.guard_minutes <= 10:
            raise ValueError("guard_minutes must be 0..10")
        if self.allowed_hours is not None:
            s, e = self.allowed_hours
            if not 0 <= s < e <= 1440:
                raise ValueError("allowed_hours must satisfy 0 <= start < end <= 1440")

    def hours(self) -> tuple[int, int]:
        return self.allowed_hours or _ALLOWED_HOURS[self.profile]

    def in_force(self) -> VivahaOptions:
        """These options with every "profile" replaced by the reading it stands for."""
        return replace(self, **{
            name: default for name, default in _PROFILE_DEFAULTS[self.profile].items()
            if getattr(self, name) in ("profile", None)})

    def selectors(self) -> dict[str, object]:
        """Every disagreement id -> the reading in force, served for the record."""
        now = self.in_force()
        return {did: list(now.hours()) if attr == "allowed_hours" else getattr(now, attr)
                for did, attr in DISAGREEMENT_SELECTORS.items()}

    def disputed(self) -> list[dict]:
        """The points the profile's own sources leave open: every open cell of
        ``vivaha_sources.RULES``, with the reading in force and the other readings a
        request can name. A rule no variant moves has no disagreement id and no selector."""
        in_force = self.selectors()
        out = []
        for row, cell in vivaha_sources.open_points(self.profile):
            did = row.disagreement
            name = DISAGREEMENT_SELECTORS[did] if did else None
            now = in_force[did] if did else cell.does
            out.append({
                "rule": row.rules[0], "disagreement": did, "selector": name, "in_force": now,
                "alternatives": [v for v in _choices().get(name, ()) if v not in ("profile", now)],
                "reason": cell.open})
        return out


@functools.cache
def _choices() -> dict[str, tuple[str, ...]]:
    """Every selector with a closed set of values -> those values, in order."""
    hints = get_type_hints(VivahaOptions)
    return {name: get_args(t) for name, t in hints.items()
            if get_args(t) and all(isinstance(v, str) for v in get_args(t))}


@dataclass(frozen=True)
class Venue:
    """Where the wedding is held: one place and one clock for both partners."""
    lat: float
    lon: float
    tz_offset: float
    tz_name: str | None = None


# ---------------------------------------------------------------------------
# The ledger of one instant
# ---------------------------------------------------------------------------

@dataclass
class Verdict:
    """Every veto and score adjustment that applied at one instant."""
    instant: str
    vetoes: list[dict] = field(default_factory=list)
    adjustments: list[dict] = field(default_factory=list)
    limbs: dict = field(default_factory=dict)

    def veto(self, rule: str, detail: str, *, lagna: bool = False,
             disagreement: str | None = None) -> None:
        self.vetoes.append({"rule": rule, "detail": detail, "lagna": lagna,
                            "disagreement": disagreement})

    def adjust(self, rule: str, delta: int, detail: str,
               disagreement: str | None = None) -> None:
        if delta:
            self.adjustments.append({"rule": rule, "delta": delta, "detail": detail,
                                     "disagreement": disagreement})

    @property
    def vetoed(self) -> bool:
        return bool(self.vetoes)

    @property
    def panchanga_pure(self) -> bool:
        """Clean but for (possibly) the lagna-family vetoes."""
        return all(v["lagna"] for v in self.vetoes)

    @property
    def score(self) -> int:
        return max(0, min(100, 50 + sum(a["delta"] for a in self.adjustments)))

    def band(self) -> str | None:
        """Excellent >= 80 with no penalty larger than 5; Good >= 65; Fair >= 50.
        Vetoed, or below 50: not offered (None)."""
        if self.vetoed:
            return None
        s = self.score
        worst = min((a["delta"] for a in self.adjustments), default=0)
        if s >= 80 and worst >= -5:
            return "Excellent"
        if s >= 65:
            return "Good"
        if s >= 50:
            return "Fair"
        return None


_BAND_ORDER = {"Excellent": 3, "Good": 2, "Fair": 1}


# ---------------------------------------------------------------------------
# Pure rule helpers
# ---------------------------------------------------------------------------

def tara_of(transit_star: int, birth_star: int) -> str:
    """The tara of a transit star (1-27) counted from a birth star (1-27)."""
    count = (transit_star - birth_star) % 27 + 1
    return TARA_NAMES[(count - 1) % 9]


def chandra_house(event_moon_sign: str, natal_moon_sign: str) -> int:
    """House (1-12) of the event Moon counted from the natal Moon sign."""
    return (utils.SIGNS.index(event_moon_sign) - utils.SIGNS.index(natal_moon_sign)) % 12 + 1


def in_chaturmas(masa: int, tithi_index: int, sunrise_tithi: int,
                 end: str = "dwadashi_sunrise") -> bool:
    """Chaturmas: from the instant Ashadha Shukla Ekadashi (Devshayani) begins
    until the bright fortnight of Kartika opens the wedding season again. *masa*
    is the amanta month (1 Chaitra .. 12 Phalguna), *tithi_index* 1-30 within it
    at the instant, *sunrise_tithi* the tithi at the sunrise that opened the
    instant's vaara. Pitru paksha (Bhadrapada's dark fortnight) lies inside it.

    The START has one reading, the strictest: Ekadashi's own first instant,
    which no sunrise convention precedes. The sources differ on the END (D20),
    and the three readings open in this order, each strictly inside the last:

    * ``ekadashi_instant``: the instant Kartika Shukla Ekadashi begins, which
      can be the evening of a day still named Dashami;
    * ``ekadashi_sunrise``: the first sunrise in Ekadashi (Prabodhini) or later;
    * ``dwadashi_sunrise`` (default, the strictest): the first sunrise in
      Dwadashi (the day of Tulsi vivah) or later, so a Dwadashi that no sunrise
      sees opens the season at the next one.
    """
    if masa == _ASHADHA:
        return tithi_index >= 11
    if masa == _KARTIKA:
        opens_at = _CHATURMAS_END_AT_SUNRISE[end]
        return tithi_index <= 10 or (opens_at is not None and sunrise_tithi < opens_at)
    return _ASHADHA < masa < _KARTIKA


def lagna_class(sign: str, deg_in_sign: float | None, opts: VivahaOptions) -> str:
    """best / good / avoid for a rasi lagna (degree given) or a navamsa (None)."""
    best = _LAGNA_BEST
    if opts.lagna_list == "alternate":                       # D19 variant
        best = best - {"Gemini", "Virgo"}
    if sign in best:
        return "best"
    if sign in _LAGNA_GOOD:
        if (sign == "Sagittarius" and deg_in_sign is not None
                and opts.dhanu_lagna == "first_half" and deg_in_sign >= 15.0):
            return "avoid"                                   # D18 variant
        return "good"
    return "avoid"


@utils.serialized_ephemeris
def _sun_moon(jd: float) -> tuple[float, float]:
    return utils.graha_sidereal_longitude(jd, "Sun"), utils.graha_sidereal_longitude(jd, "Moon")


def _tithi_at(jd: float) -> int:
    return muhurat.tithi_index_from_longitudes(*_sun_moon(jd))


@utils.serialized_ephemeris
def combustion(jd: float, graha: str, narrow: bool = False) -> tuple[bool, float]:
    """(combust, separation from the Sun in degrees) for Venus or Jupiter.

    Venus's orb narrows to 8 degrees while it is retrograde, judged by the sign
    of a one-hour central difference of its longitude. *narrow* takes
    ``_NARROW_VENUS_ORB`` for Venus instead, whichever way it moves."""
    sun = utils.graha_sidereal_longitude(jd, "Sun")
    lon = utils.graha_sidereal_longitude(jd, graha)
    orb = _COMBUST_ORB[graha]
    if graha in _COMBUST_ORB_RETRO:
        ahead = utils.graha_sidereal_longitude(jd + 1 / 48, graha)
        behind = utils.graha_sidereal_longitude(jd - 1 / 48, graha)
        if ((ahead - behind + 540.0) % 360.0) - 180.0 < 0:
            orb = _COMBUST_ORB_RETRO[graha]
    if narrow and graha == "Venus":
        orb = _NARROW_VENUS_ORB
    sep = abs(lon - sun) % 360.0
    sep = min(sep, 360.0 - sep)
    return sep <= orb, sep


@utils.serialized_ephemeris
def sankranti_within_12h(jd: float) -> bool:
    """True when the Sun changes sign within 12 hours either side of *jd*.

    The Sun never changes sign twice in a day, so the sign at jd - 12 h and at
    jd + 12 h differ exactly when an ingress lies between them."""
    before = utils.graha_sidereal_longitude(jd - 0.5, "Sun")
    after = utils.graha_sidereal_longitude(jd + 0.5, "Sun")
    return int(before // 30) != int(after // 30)


def _utc_of(jd: float) -> datetime:
    """The naive UTC datetime of a UT Julian Day, to the second."""
    y, m, d, hours = swe.revjul(jd)
    return datetime(y, m, d) + timedelta(seconds=round(hours * 3600.0))


def eclipse_dates(venue: Venue, clock: event_clock.EventClock, first: date,
                  last: date) -> dict[date, str]:
    """Every venue date from *first* to *last* on which some part of an eclipse
    is visible there -> what it is, for the record.

    The visible phase runs from the first contact to the last while the body is
    up (``eclipses.VisibleEclipse``). It is an interval of hours, so it can cross
    civil midnight: EVERY date it touches is an eclipse date, not only the one
    that holds the maximum. The contacts are read on the venue's own clock, so
    the dates are right across a clock change too."""
    place = utils.make_place("venue", venue.lat, venue.lon, 0.0)     # searched in UT
    # UT days that cover the venue dates whatever the offset (-12 h .. +14 h).
    jd_lo = swe.julday(first.year, first.month, first.day, 0.0) - 1.0
    jd_hi = swe.julday(last.year, last.month, last.day, 0.0) + 2.0
    with muhurat._require("eclipse", first, "vivaha_eclipse_failed",
                          "the visible eclipses of the venue could not be computed"):
        spans = eclipses.visible_between(jd_lo, jd_hi, place)
    out: dict[date, str] = {}
    for e in spans:
        begin, end = clock.local(_utc_of(e.first)), clock.local(_utc_of(e.last))
        d = max(begin.date(), first)
        while d <= min(end.date(), last):
            out[d] = f"{e.kind} eclipse visible {begin:%Y-%m-%d %H:%M} to {end:%Y-%m-%d %H:%M}"
            d += timedelta(days=1)
    return out


# ---------------------------------------------------------------------------
# One instant
# ---------------------------------------------------------------------------

def _named(partners: tuple[Partner, ...]) -> tuple[tuple[str, Partner], ...]:
    """The couple, each under the name a verdict uses for them: the role, or the
    role with a number (``bride_1``, ``bride_2``) when both have the same one."""
    roles = [p.role for p in partners]
    return tuple(
        (p.role if roles.count(p.role) == 1 else f"{p.role}_{n}", p)
        for n, p in enumerate(partners, 1)
    )


class _Context:
    """Venue, couple, options and the per-date caches of one run. *exhaustive*
    names every veto of an instant instead of stopping at the first that settles
    it: a scan needs only the verdict, a single minute is asked for its reasons."""

    def __init__(self, venue: Venue, partners: tuple[Partner, ...],
                 opts: VivahaOptions, first: date, last: date, *,
                 exhaustive: bool = False) -> None:
        if len(partners) != 2:
            raise ValueError("a wedding muhurta takes exactly two partners")
        self.venue, self.opts = venue, opts.in_force()
        self.partners = _named(partners)
        self.clock = event_clock.make_clock(venue.tz_offset, venue.tz_name)
        # The guard of the run's first and last minutes reads past both midnights
        # (``_guard``), into whatever vaara lies there.
        self.days = ls._ScanDays("venue", venue.lat, venue.lon, self.clock,
                                 first, last, None, None, reach=opts.guard_minutes + 1)
        self._span = (first, last)
        self._exhaustive = exhaustive
        self._masa: dict[tuple[date, int], tuple[int, bool]] = {}
        self._sunrise_tithi: dict[float, int] = {}
        self._base: dict[tuple[date, int], Verdict] = {}
        self._seen: dict[tuple[str, int, bool], bool] = {}
        self._asta: dict[tuple[str, int], int | None] = {}
        self._always_up: set[tuple[str, int, bool]] = set()

    @functools.cached_property
    def eclipse_dates(self) -> dict[date, str]:
        """The eclipse dates an instant of this run can be read against: its own
        date (the guard reaches one date beyond the run) and the vedha dates."""
        reach = timedelta(days=_ECLIPSE_VEDHA_DAYS + 1)
        return eclipse_dates(self.venue, self.clock, self._span[0] - reach,
                             self._span[1] + reach)

    def masa(self, vedic_day: date, tithi_index: int, jd: float,
             civil: date) -> tuple[int, bool]:
        """The lunar month of an instant of *vedic_day* with this tithi, and
        whether it is Adhika. One vaara never holds the same tithi number in two
        lunations, so the month is computed once per (vaara, tithi) and at an
        instant that has it. RAISES when it cannot be computed: an unknown month
        is never read as a regular one, nor as one outside Chaturmas."""
        key = (vedic_day, tithi_index)
        if key not in self._masa:
            with muhurat._require("lunar_month", civil, "vivaha_lunar_month_failed",
                                  "the lunar month (Adhika masa, Chaturmas) could not "
                                  "be computed"):
                self._masa[key] = muhurat.lunar_month_at(jd)
        return self._masa[key]

    def sunrise_tithi(self, sunrise: float) -> int:
        """The tithi prevailing at the UT instant of a *sunrise*."""
        if sunrise not in self._sunrise_tithi:
            self._sunrise_tithi[sunrise] = _tithi_at(sunrise)
        return self._sunrise_tithi[sunrise]

    def _star_seen(self, graha: str, noon: int, morning: bool) -> bool:
        """Whether *graha* can be seen rising before the sunrise that precedes a local
        mean noon, or setting after the sunset that follows it. *noon* numbers it: the
        Julian Day of that noon at Greenwich."""
        key = (graha, noon, morning)
        if key not in self._seen:
            jd = noon - self.venue.lon / 360.0
            from_sun = combustion(jd, graha)[1]
            if from_sun > 90.0:                         # nowhere near the Sun
                self._seen[key] = True
            else:
                depression = utils.sun_depression_at_horizon(
                    jd - 1.0 if morning else jd, graha, self.venue.lat, self.venue.lon, morning)
                if depression is None:
                    depression = self._all_night(graha, jd - 0.5 if morning else jd + 0.5)
                    if depression > -math.inf:
                        self._always_up.add(key)
                as_morning, drawing_away, closing = _VISIBLE_DEPRESSION[graha]
                needed = as_morning if morning else (
                    closing if combustion(jd + 1.0, graha)[1] < from_sun else drawing_away)
                self._seen[key] = depression >= needed
        return self._seen[key]

    def _all_night(self, graha: str, midnight: float) -> float:
        """How far below the horizon the Sun stands at a local mean midnight on which
        *graha* neither rises nor sets. A star that stays up is in the sky then and can be
        seen if the night is dark enough; one that stays below the horizon cannot be, however
        dark: that day is one of its Asta, like any other on which it is not seen."""
        if utils.altitude(midnight, graha, self.venue.lat, self.venue.lon) < 0.0:
            return -math.inf
        return -utils.altitude(midnight, "Sun", self.venue.lat, self.venue.lon)

    def days_from_asta(self, graha: str, vedic_day: date, sunrise: float) -> int | None:
        """How many days a vaara is from one on which *graha* is set (Asta): 0 on
        such a day, None beyond the buffer (D8). A day is clear of it when the star is
        seen before this sunrise and the next, or after the sunsets before, on and
        after the day: the day whose evening shows the star for the last time is the
        first of its Asta, as DRIK's list labels it. A day on which the star does not cross
        the horizon has no setting or rising to judge, and is closed too, but only itself:
        a star that stays up is in sight, so it lends no buffer to the days beside it."""
        noon = self._noon(sunrise)
        key = (graha, noon)
        if key not in self._asta:

            def asta(n: int) -> bool:
                return not (
                    self._star_seen(graha, n, True) and self._star_seen(graha, n + 1, True)
                    or all(self._star_seen(graha, n + k, False) for k in (-1, 0, 1)))

            with muhurat._require("combustion", vedic_day, "vivaha_asta_failed",
                                  f"the rising and setting of {graha} could not be computed"):
                reach = self.opts.combustion_buffer_days or 0
                self._asta[key] = 0 if self.stays_up(graha, sunrise) else next(
                    (k for k in range(reach + 1) if asta(noon - k) or asta(noon + k)), None)
        return self._asta[key]

    def _noon(self, sunrise: float) -> int:
        """The number of the local mean noon that follows a sunrise (``_star_seen``)."""
        return math.floor(sunrise + self.venue.lon / 360.0) + 1

    def stays_up(self, graha: str, sunrise: float) -> bool:
        """Whether *graha*, near the Sun, does not rise or does not set on the day of this
        *sunrise* because it stays above the horizon, as happens far from the equator."""
        noon = self._noon(sunrise)
        for morning in (True, False):
            self._star_seen(graha, noon, morning)
        return bool({(graha, noon, True), (graha, noon, False)} & self._always_up)

    # An instant is addressed as (its civil date on the venue clock, minutes
    # past that date's midnight ON THAT DATE'S OFFSET, the one in force at its
    # noon). For every wall time the clock can stand behind, that is the wall
    # time itself. On a clock-change date the instants before the change carry
    # another offset: they are real, they are addressed by the same pair, and
    # only their wall time differs from it.

    def jd(self, civil: date, minute: int) -> float:
        return ls._jd_for_local(civil.isoformat(), minute, self.clock.offset_for(civil))

    def _utc(self, civil: date, minute: int) -> datetime:
        return (datetime(civil.year, civil.month, civil.day) + timedelta(minutes=minute)
                - timedelta(hours=self.clock.offset_for(civil)))

    def wall(self, civil: date, minute: int) -> str:
        return f"{self.clock.local(self._utc(civil, minute)):%Y-%m-%d %H:%M}"

    def after(self, civil: date, minute: int, k: int) -> tuple[date, int]:
        """The address of the instant *k* minutes of REAL time after an instant
        (before it when *k* is negative), on whichever date it falls."""
        utc = self._utc(civil, minute) + timedelta(minutes=k)
        day = self.clock.local(utc).date()
        return day, round((utc - self._utc(day, 0)) / timedelta(minutes=1))

    def base(self, civil: date, minute: int) -> Verdict:
        """The unguarded verdict of one instant (cached). It answers for every
        real instant; which of them a scan may OFFER is ``clock.usable``."""
        key = (civil, minute)
        if key not in self._base:
            self._base[key] = evaluate(self, civil, minute, exhaustive=self._exhaustive)
        return self._base[key]

    def prime(self, civil: date, minutes: Sequence[int]) -> None:
        """Evaluate *minutes* of a date ahead of their use, a short run at a time.

        Every ephemeris call takes the process-wide lock. Scans that run side by side and
        take it a call at a time hand it to each other tens of thousands of times a day of
        the search, and each hand-over waits for the interpreter: three such scans took
        almost six times as long as one. A run of ``_LOCK_RUN`` instants holds it once,
        for a few milliseconds, so a chart request still waits for no more than that."""
        for i in range(0, len(minutes), _LOCK_RUN):
            _evaluate_run(self, civil, minutes[i:i + _LOCK_RUN])

    def forget_before(self, civil: date) -> None:
        for key in [k for k in self._base if k[0] < civil]:
            del self._base[key]


# How many instants a scan evaluates under one hold of the ephemeris lock.
_LOCK_RUN = 20


def _evaluate_run(ctx: _Context, civil: date, minutes: Sequence[int]) -> None:
    """Fill the context's cache with a short run of one date's instants. The first is read
    on its own: it may need a day or the run's eclipses computed, which take their own,
    longer holds, one after another."""
    if minutes:
        ctx.base(civil, minutes[0])
        _hold_for(ctx, civil, minutes[1:])


@utils.serialized_ephemeris
def _hold_for(ctx: _Context, civil: date, minutes: Sequence[int]) -> None:
    for m in minutes:
        ctx.base(civil, m)


def _after_sunrise(view: dict, hhmm: str) -> int:
    """The minute, on the vaara's own clock, of a wall time of its day or night:
    one that reads earlier than the sunrise is past the coming midnight."""
    m = ls._hhmm_to_mins(hhmm)
    return m if m >= ls._hhmm_to_mins(view["sunrise"]) else m + ls._DAY_MINS


def _in_window(m: int, w: dict) -> bool:
    """True when the instant *m*:00 lies inside a day-frame window. The frame
    TRUNCATES both edges, read to the nearest second, to the minute: so the true
    start lies within the minute ``start`` names and the true end within the one
    ``end`` names, the instant ``start``:00 is not inside yet, and the instant
    ``end``:00 still is, each to half a second."""
    return ls._hhmm_to_mins(w["start"]) < m <= ls._hhmm_to_mins(w["end"])


_FIRST_TWO_LABEL = "Durmuhurtam (Saturday, muhurtas 1 and 2)"


def _saturday_durmuhurtam(view: dict, served: list[dict], reading: str) -> list[dict]:
    """Saturday's Durmuhurtam windows under one reading of D21. The first two
    muhurtas are read from the day's own table of thirty, which the day panel may
    serve empty (it is a supplementary limb there); a veto that cannot be placed
    RAISES."""
    first_two, third = _SATURDAY_DURMUHURTAM[reading]
    windows = list(served) if third else []
    if first_two:
        muhurtas = view.get("all_muhurtas") or []
        if len(muhurtas) < 2:
            raise muhurat.MuhurtaLimbError(
                "durmuhurtam", date.fromisoformat(view["date"]),
                "the day's muhurtas could not be computed, so Saturday's Durmuhurtam "
                "cannot be placed")
        start, end = (_after_sunrise(view, t) for t in (muhurtas[0]["start"], muhurtas[1]["end"]))
        windows.append({"label": _FIRST_TWO_LABEL,
                        "start": ls._ext_hhmm(start), "end": ls._ext_hhmm(end)})
    return windows


def _guard(ctx: _Context, civil: date, minute: int, v: Verdict) -> Verdict:
    """The verdict of the whole MINUTE that opens at the instant of *v*.

    A minute is served whole, so the instant that closes it (one minute on) is
    part of it: a rule that vetoes there began inside the minute and vetoes it
    outright, whatever the guard band. The band (D11) then reaches
    ``guard_minutes`` beyond each of the two ends, so a served minute is at least
    that far, in real time, from every vetoed instant; with ``guard_minutes=0`` a
    served minute may touch a veto and never overlaps one. (A veto shorter than a
    minute, lying wholly between two whole minutes, is below this resolution.)

    Neighbours are the instants k minutes of REAL time away (``_Context.after``),
    read under their own rule and lagna family, so the band crosses sunrise (into
    the other vaara's frame), civil midnight, a clock change and the edge of the
    allowed hours. The guard is applied to a vetoed minute as well, so every rule
    that reaches a minute is named on it; the cached verdicts are never modified."""
    g = ctx.opts.guard_minutes
    out = Verdict(v.instant, list(v.vetoes), list(v.adjustments), dict(v.limbs))
    seen = {x["rule"] for x in v.vetoes}
    # Nearest first, and the closing instant before any other.
    for k in sorted((k for k in range(-g, g + 2) if k), key=lambda k: (abs(k), -k)):
        n = ctx.base(*ctx.after(civil, minute, k))
        for x in n.vetoes:
            if x["rule"] in seen:
                continue
            seen.add(x["rule"])
            if k == 1:
                out.veto(x["rule"], f"{x['detail']} (from within this minute)",
                         lagna=x["lagna"], disagreement=x["disagreement"])
            else:
                out.veto(x["rule"], f"guard band ({g} min): {x['rule']} at {n.instant}",
                         lagna=x["lagna"], disagreement="D11")
    return out


def evaluate(ctx: _Context, civil: date, minute: int, *, exhaustive: bool = True) -> Verdict:
    """Evaluate one instant at the venue, addressed as ``_Context`` does: the
    civil date and the minute of day of any wall time the clock can stand behind.

    With ``exhaustive=False`` evaluation stops at the first veto that is not a
    lagna-family veto (a scan needs nothing more from a vetoed minute). The
    lagna family is evaluated in full whenever the rest is clean, so the
    no-window fallback can name what failed.
    """
    o = ctx.opts
    view, vmins = ctx.days.locate(civil.isoformat(), minute)
    jd = ctx.jd(civil, minute)
    v = Verdict(ctx.wall(civil, minute))

    def stop() -> bool:
        return not exhaustive and v.vetoed

    vedic_day = date.fromisoformat(view["date"])
    vara = panchaka.vaara_at(view.get("panchaka_segments"), jd, vedic_day)
    v.limbs["vara"] = _VARA_NAMES[vara]

    # Weekday (D5).
    if vara == _TUESDAY:
        if o.tuesday == "veto":
            v.veto("tuesday", "Tuesday (Mangala vaara)", disagreement="D5")
        else:
            v.adjust("tuesday", -10, "Tuesday (Mangala vaara)", disagreement="D5")
    elif vara != _SATURDAY or o.profile not in _SATURDAY_IS_PLAIN:
        v.adjust("vara", _VARA_DELTA[vara], _VARA_NAMES[vara])
    if stop():
        return v

    # Day-frame windows (the minute and its guard band are read later, as for
    # every veto).
    for rule, prefix in _TIME_VETOES:
        windows = [w for w in view.get("inauspicious_periods", [])
                   if prefix in (w.get("label") or "")]
        if rule == "durmuhurtam" and vara == _SATURDAY:
            windows = _saturday_durmuhurtam(view, windows, o.durmuhurtam_saturday)
        hit = next((w for w in windows if _in_window(vmins, w)), None)
        if hit is None:
            continue
        detail = f"{hit['label']} {hit['start']}-{hit['end']}"
        if o.day_windows == "penalty" or (                             # D23
                o.day_windows == "score_gulika" and rule == "gulika_kalam"):
            v.adjust(rule, -10, detail, disagreement="D23")
        else:
            v.veto(rule, detail, disagreement="D21" if hit["label"] == _FIRST_TWO_LABEL else None)
    if stop():
        return v

    # Every date the visible phase of an eclipse touches, and its vedha.
    if civil in ctx.eclipse_dates:
        v.veto("eclipse", ctx.eclipse_dates[civil])
    if stop():
        return v
    if o.eclipse_vedha != "off":                                       # D9
        near = (civil + timedelta(days=k)
                for k in range(-_ECLIPSE_VEDHA_DAYS, _ECLIPSE_VEDHA_DAYS + 1) if k)
        hit_day = next((d for d in near if d in ctx.eclipse_dates), None)
        if hit_day is not None:
            if o.eclipse_vedha == "veto":
                v.veto("eclipse_vedha", f"eclipse on {hit_day}", disagreement="D9")
            else:
                v.adjust("eclipse_vedha", -10, f"eclipse on {hit_day}", disagreement="D9")
    if stop():
        return v

    # The Sun and Moon at the instant.
    sun, moon = _sun_moon(jd)
    sun_sign = utils.SIGNS[int(sun // 30) % 12]
    v.limbs["sun_sign"] = sun_sign

    if sun_sign in _FORBIDDEN_SUN_SIGNS[o.solar_months]:               # D3
        v.veto("solar_month", f"Sun in {sun_sign} ({o.solar_months} table)", disagreement="D3")
    elif sun_sign in _MIDDLING_SUN_SIGNS.get(o.profile, ()):
        v.adjust("middling_month", -5, f"Sun in {sun_sign}")
    # The Sun moves at most 1.02 degrees a day, so an ingress within 12 hours needs it
    # within 0.51 of a sign's edge; further in, there is nothing to look for.
    if not 0.6 < sun % 30.0 < 29.4 and sankranti_within_12h(jd):
        v.veto("sankranti", "within 12 hours of the Sun's sign ingress")
    if stop():
        return v

    # The four limbs and lunar positions reported with them, at the instant (D1
    # default) or at the vaara's sunrise: the sunrise itself, since a limb can
    # turn within the minute it is printed as.
    sunrise = panchaka.vaara_sunrise(view.get("panchaka_segments"), jd, vedic_day)
    if o.limb_reference == "sunrise":
        ref_sun, ref_moon = _sun_moon(sunrise)
    else:
        ref_sun, ref_moon = sun, moon
    ref_moon_sign = utils.SIGNS[int(ref_moon // 30) % 12]
    limbs = muhurat.panchanga_from_longitudes(ref_sun, ref_moon)
    star = utils.NAKSHATRAS[limbs.nakshatra_index - 1]
    pada = int((ref_moon % _NAK_SPAN) // _PADA_SPAN) % 4 + 1
    t = limbs.tithi_index
    tp = (t - 1) % 15 + 1                 # tithi within its paksha
    shukla = t <= 15
    v.limbs.update({"moon_sign": ref_moon_sign, "tithi": limbs.tithi, "tithi_index": t,
                    "nakshatra": star, "pada": pada, "yoga": limbs.yoga, "karana": limbs.karana})

    # Tithi (D2, D4, D6).
    if t == 30:
        v.veto("amavasya", "Amavasya (new moon)")
    elif tp in _RIKTA:
        if o.rikta == "veto":
            v.veto("rikta_tithi", limbs.tithi, disagreement="D2")
        else:
            v.adjust("rikta_tithi", -10, limbs.tithi, disagreement="D2")
    if t == 15 and o.purnima == "veto":
        v.veto("purnima", "Purnima (Poya)", disagreement="D4")
    if tp == 8:
        if o.ashtami_navami == "veto":
            v.veto("ashtami", limbs.tithi, disagreement="D6")
        else:
            v.adjust("ashtami", -10, limbs.tithi, disagreement="D6")
    if tp == 9 and o.ashtami_navami == "veto" and o.rikta != "veto":
        v.veto("navami", limbs.tithi, disagreement="D6")
    doshas = [rule for rule, table in (("dagdha_tithi", _DAGDHA), ("hutashana", _HUTASHANA))
              if table[vara] == tp]
    for rule in doshas:                                                # D22
        detail = f"{limbs.tithi} on a {_VARA_NAMES[vara]}"
        if o.weekday_tithi == "veto":
            v.veto(rule, detail, disagreement="D22")
        elif o.weekday_tithi == "penalty":
            v.adjust(rule, -10, detail, disagreement="D22")
        # veto_unless_benefic is read with the houses, in _lagna_rules.
    if tp == 1:
        v.adjust("pratipada", -5, limbs.tithi)
    if shukla:
        v.adjust("shukla_paksha", 8 if o.profile in _TAMIL_PROFILES else 5, "Shukla paksha")
    if stop():
        return v

    # The lunar month of the INSTANT, with the instant's own tithi, whatever D1
    # reads the four limbs at: Adhika masa for every profile, Chaturmas (D20) for
    # the north. Both begin at an instant, and a month is not one of the limbs.
    now = muhurat.tithi_index_from_longitudes(sun, moon)
    masa, adhika = ctx.masa(vedic_day, now, jd, civil)
    v.limbs["lunar_month"] = MASA_NAMES[masa - 1]
    if adhika:                                                         # D25
        detail = f"Adhika (intercalary) {MASA_NAMES[masa - 1]}"
        if o.adhika_masa == "veto":
            v.veto("adhika_masa", detail, disagreement="D25")
        else:
            v.adjust("adhika_masa", -10, detail, disagreement="D25")
    if (o.profile == "north"
            and in_chaturmas(masa, now, ctx.sunrise_tithi(sunrise), o.chaturmas_end)):
        v.veto("chaturmas", f"Chaturmas: {MASA_NAMES[masa - 1]} {muhurat.get_tithi_name(now)}",
               disagreement="D20" if masa == _KARTIKA and now > 10 else None)
    if stop():
        return v

    # Nakshatra (D7).
    if star in WEDDING_STARS:
        if (star, pada) in _GANDANTA_PADAS:
            v.veto("gandanta_pada", f"{star} pada {pada}")
        v.adjust("nakshatra", 10 if star in _STHIRA_STARS else 5, f"{star} pada {pada}")
    elif star in _EXTRA_STARS[o.moderate_nakshatras]:
        v.limbs["moderate_nakshatra"] = star                         # D7 variant: no bonus
    else:
        v.veto("nakshatra", f"{star} is not a wedding nakshatra",
               disagreement="D7" if star in _CALENDAR_STARS else None)
    if stop():
        return v

    # Yoga.
    if limbs.yoga in _PATA_YOGAS:
        v.veto("vyatipata_vaidhriti", limbs.yoga)
    elif limbs.yoga in _PROHIBITED_YOGAS:
        v.veto("prohibited_yoga", limbs.yoga)
    elif limbs.yoga in _PENALTY_YOGAS:
        v.adjust("avoided_yoga", -10, limbs.yoga)
    if stop():
        return v

    # Karana (D10).
    if limbs.karana == "Vishti":
        if o.vishti == "all" or ref_moon_sign in _BHADRA_ON_EARTH:
            v.veto("vishti", f"Vishti (Bhadra), Moon in {ref_moon_sign}", disagreement="D10")
    elif limbs.karana in _FIXED_KARANAS_VETOED:
        v.veto("fixed_karana", limbs.karana)
    if stop():
        return v

    # Combustion of Venus and Jupiter (D24, with the buffer of D8).
    for graha in ("Venus", "Jupiter"):
        _combustion_rule(ctx, v, jd, graha, vedic_day, sunrise)
    if stop():
        return v

    # The couple: tara bala and chandra bala of each partner (D16, D17, D26, D27),
    # from the same reference moment as the reported nakshatra, moon_sign and paksha.
    for who, p in ctx.partners:
        _partner_rules(o, v, who, p, limbs.nakshatra_index, ref_moon_sign, shukla)
    if stop():
        return v

    # Tithi gandanta: the last ghati of tithis 5/10/15, the first of 1/6/11. The
    # junction is an instant, so it is read from the tithi in force at this one,
    # under either reading of D1.
    now_in_paksha = (now - 1) % 15 + 1
    if now_in_paksha in (5, 10, 15) and _tithi_at(jd + _GHATI_DAYS) != now:
        v.adjust("tithi_gandanta", -10, f"last ghati of {muhurat.get_tithi_name(now)}")
    elif now_in_paksha in (1, 6, 11) and _tithi_at(jd - _GHATI_DAYS) != now:
        v.adjust("tithi_gandanta", -10, f"first ghati of {muhurat.get_tithi_name(now)}")

    # Muhurta bonuses and the profile's time preference.
    label = next((w["label"] for w in view.get("auspicious_muhurtas", [])
                  if w["label"] in ("Abhijit Muhurta", "Godhuli Muhurtha")
                  and _in_window(vmins, w)), None)
    if label == "Abhijit Muhurta":
        v.adjust("abhijit", 5, "Abhijit muhurta")
    if o.profile == "north":
        if label == "Godhuli Muhurtha":
            v.adjust("godhuli", 5, "Godhuli (use with caution)")
        if vmins > _after_sunrise(view, view["sunset"]):          # printed cut to its minute
            v.adjust("time_preference", 5, "evening or night lagna")
    else:
        lo, hi = _PREFERRED_HOURS[o.profile]
        if lo <= minute < hi:
            v.adjust("time_preference", 5, "morning muhurta")

    _lagna_rules(ctx, v, jd, vara, limbs, stop, doshas)
    return v


def _combustion_rule(ctx: _Context, v: Verdict, jd: float, graha: str,
                     vedic_day: date, sunrise: float) -> None:
    """Venus or Jupiter too near the Sun (D24): by its distance from the Sun at the
    instant, or by its own setting and rising at the venue."""
    o = ctx.opts
    buffer = o.combustion_buffer_days
    if o.combustion == "rising_setting":
        away = ctx.days_from_asta(graha, vedic_day, sunrise)
        if away == 0:
            v.veto("combust", f"{graha} stays above the horizon at the venue that day, so its "
                   "setting and rising cannot be judged" if ctx.stays_up(graha, sunrise)
                   else f"{graha} is set (Asta): not seen at the venue that day",
                   disagreement="D24")
        elif away is not None:
            v.veto("combust_buffer", f"{graha} is set (Asta) within {buffer} days",
                   disagreement="D8")
        return
    narrow = o.combustion == "narrow_orb"
    combust, sep = combustion(jd, graha, narrow)
    if combust:
        detail = f"{graha} combust ({sep:.2f} deg from the Sun)"
        if o.combustion == "penalty":
            v.adjust("combust", -10, detail, disagreement="D24")
        else:
            v.veto("combust", detail, disagreement="D24")
    elif any(combustion(jd + k, graha, narrow)[0] for k in range(-buffer, buffer + 1) if k):
        detail = f"{graha} combust within {buffer} days"
        if o.combustion == "penalty":
            v.adjust("combust_buffer", -5, detail, disagreement="D8")
        else:
            v.veto("combust_buffer", detail, disagreement="D8")


def _partner_rules(o: VivahaOptions, v: Verdict, who: str, p: Partner,
                   transit_star: int, moon_sign: str, shukla: bool) -> None:
    """Tara bala and chandra bala of one partner. What fails is collected first, and
    ``partner_bala`` (D26) then says what a failure of the star, of the Moon or of
    both means."""
    birth_star = utils.NAKSHATRAS.index(p.nakshatra) + 1
    tara = tara_of(transit_star, birth_star)
    cycle = (transit_star - birth_star) % 27 // 9            # 0: the first nine stars
    house = chandra_house(moon_sign, p.moon_sign)
    v.limbs[f"{who}_tara"] = tara
    v.limbs[f"{who}_chandra_house"] = house

    star_fault = moon_fault = None                           # (detail, disagreement)
    if tara in _TARA_VETO:
        if o.tara_repeats == "all" or cycle == 0:
            star_fault = (f"{who}: {tara}", None)
        else:                                                                  # D27
            v.adjust("tara_bala", -10, f"{who}: {tara}, repeated", disagreement="D27")
    elif tara == "Janma":
        if o.janma_tara == "veto" or (
                o.janma_tara == "veto_groom" and p.role == "groom" and cycle != 1):
            star_fault = (f"{who}: Janma", "D16")
        else:
            v.adjust("janma_tara", -10, f"{who}: Janma", disagreement="D16")
    else:
        v.adjust("tara_bala", 5 if tara in _TARA_PLUS5 else 3, f"{who}: {tara}")

    if house in (4, 8, 12):
        detail = f"{who}: Moon in the {house}th from the natal Moon"
        if o.partner_bala == "moon_8th_only" and house != 8:
            v.adjust("chandra_bala", -5, detail, disagreement="D26")
        else:
            moon_fault = (detail, None)
    elif house in (2, 5, 9):
        if o.chandra_259 == "paksha" and shukla:
            v.adjust("chandra_bala", 3, f"{who}: house {house} in Shukla paksha",
                     disagreement="D17")
    else:
        v.adjust("chandra_bala", 3, f"{who}: house {house}")

    one_is_enough = o.partner_bala == "either" and not (star_fault and moon_fault)
    for rule, fault in (("tara_bala", star_fault), ("chandra_bala", moon_fault)):
        if fault is None:
            continue
        if one_is_enough:
            v.adjust(rule, -5, fault[0], disagreement="D26")
        else:
            v.veto(rule, fault[0], disagreement=fault[1])


def _weakened(jd: float, graha: str, sign: str) -> str | None:
    """Why *graha* in *sign* is too weak to do its harm (MC 88): debilitated, in the
    sign of its enemy, or combust. None when it is not. The verse names all three for
    a malefic, the first two for Venus and the first for the Moon, who has no enemy.
    The nodes have no lordship or combustion and are never weakened."""
    if utils._DEBILITATION.get(graha) == sign:
        return "debilitated"
    if utils.get_sign_lord(sign) in utils._ENEMY.get(graha, ()):
        return "in an enemy's sign"
    if graha in ("Mars", "Saturn"):
        sun = utils.graha_sidereal_longitude(jd, "Sun")
        sep = abs((utils.graha_sidereal_longitude(jd, graha) - sun + 180.0) % 360.0 - 180.0)
        if sep <= _COMBUSTION_ORB[graha]:
            return "combust"
    return None


def _retrograde(jd: float, graha: str) -> bool:
    """Whether *graha* moves backward, by a one-hour central difference."""
    if graha == "Sun":
        return False
    if graha in utils.PERPETUALLY_RETROGRADE_GRAHAS:
        return utils.graha_is_retrograde(graha, computed=True)
    ahead = utils.graha_sidereal_longitude(jd + 1 / 48, graha)
    behind = utils.graha_sidereal_longitude(jd - 1 / 48, graha)
    return ((ahead - behind + 540.0) % 360.0) - 180.0 < 0


def _kartari_rule(o: VivahaOptions, v: Verdict, jd: float, house: dict[str, int],
                  sign_of, rule: str, before: int, after: int) -> None:
    """Malefics on both sides of the lagna or of the 7th (D29).

    ``directional`` is MC 44: only the lagna, only with the one in the 12th moving
    forward and the one in the 2nd backward (they close in on it), and only when
    neither exception holds: both of them weakened (MC 88), or Jupiter, Venus or
    Mercury in an angle or trine (MC 90, FS2). Any other pair lowers the score."""
    behind = [g for g in _MALEFICS if house[g] == before]
    ahead = [g for g in _MALEFICS if house[g] == after]
    if not (behind and ahead):
        return
    detail = f"malefics in the {ls._ordinal(before)} and the {ls._ordinal(after)}"
    cancelled = [g for g in _CANCELLING_BENEFICS if house[g] in _KENDRA_TRIKONA]
    if o.kartari == "any":
        vetoed = True
    elif o.kartari == "any_unless_benefic":
        vetoed = not cancelled
    elif o.kartari == "directional" and before == 12 and not cancelled:
        closing = [g for g in behind if not _retrograde(jd, g)]
        closed = [g for g in ahead if _retrograde(jd, g)]
        vetoed = any(not (_weakened(jd, a, sign_of(before)) and _weakened(jd, b, sign_of(after)))
                     for a in closing for b in closed)
    else:
        vetoed = False
    if vetoed:
        v.veto(rule, detail, lagna=True, disagreement="D29")
    else:
        v.adjust(rule, -10, detail, disagreement="D29")


def _lagna_rules(ctx: _Context, v: Verdict, jd: float, vara: int,
                 limbs: muhurat.InstantPanchanga, stop, doshas: list[str]) -> None:
    """Panchaka-rahita, then the lagna family (sign class, gandanta, houses,
    ashtama lagna). *doshas* are the weekday-tithi doshas of the instant."""
    o = ctx.opts
    lagna_sign, lagna_lord, asc = ls.compute_lagna_at_jd(jd, ctx.venue.lat, ctx.venue.lon)
    deg = asc % 30.0
    nav = ls._navamsa_sign(asc)
    v.limbs.update({"lagna": lagna_sign, "lagna_degree": round(deg, 4), "navamsa": nav})

    # Panchaka (D12): either the northern solar Mrityu reckoning (MC 73-74) or
    # 4-limb Panchaka-rahita from the limbs in force (D1) and the rising lagna.
    if o.panchaka == "veto_solar_mrityu":
        # The northern reckoning (MC 73-74): the whole degrees the Sun has gone in its
        # sign, plus four, leave five when divided by nine. Only Mrityu bars a wedding.
        gone = int(utils.graha_sidereal_longitude(jd, "Sun") % 30.0)
        if (gone + 4) % 9 == 5:
            v.limbs["panchaka"] = "Mrityu"
            v.veto("panchaka", f"Mrityu panchaka (Sun {gone} deg into its sign)",
                   disagreement="D12")
        else:
            v.limbs["panchaka"] = "Shubha"
    else:
        pk = panchaka.panchaka_from_limbs(limbs.tithi_index, vara, limbs.nakshatra_index,
                                          utils.SIGNS.index(lagna_sign) + 1)
        v.limbs["panchaka"] = pk["name"]
        if not pk["is_free"] and o.panchaka != "off":
            if o.panchaka == "veto_mrityu_roga" and pk["name"] in ("Mrityu", "Roga"):
                v.veto("panchaka", f"{pk['name']} panchaka", disagreement="D12")
            else:
                v.adjust("panchaka", -10, f"{pk['name']} panchaka", disagreement="D12")
    if stop():
        return

    # Sign class of the rasi lagna and its navamsa: the better of the two.
    rasi_cls = lagna_class(lagna_sign, deg, o)
    nav_cls = lagna_class(nav, None, o)
    best = max(rasi_cls, nav_cls, key=_CLASS_RANK.__getitem__)
    v.limbs.update({"lagna_class": rasi_cls, "navamsa_class": nav_cls})
    if best == "avoid":
        detail = f"{lagna_sign} lagna and {nav} navamsa both avoided"
        if o.lagna_sign == "veto":                                     # D32
            v.veto("lagna_class", detail, lagna=True, disagreement="D18/D19")
        else:
            v.adjust("lagna_class", -10, detail, disagreement="D32")
    else:
        v.adjust("lagna_class", _CLASS_DELTA[best],
                 f"{lagna_sign} ({rasi_cls}), navamsa {nav} ({nav_cls})")
    if nav == lagna_sign:
        v.adjust("vargottama", 8, f"Vargottama {nav}")
    if o.navamsa_rule == "verse_84" and nav not in _MC_NAVAMSAS:        # D33 variant
        v.veto("navamsa", f"{nav} navamsa", lagna=True, disagreement="D33")
    if utils.check_gandanta(lagna_sign, deg)[0]:
        v.veto("lagna_gandanta", f"{lagna_sign} {deg:.2f} deg", lagna=True)

    # House conditions of the event chart, whole sign from the lagna.
    li = utils.SIGNS.index(lagna_sign)
    house = {g: (int(utils.graha_sidereal_longitude(jd, g) // 30) - li) % 12 + 1
             for g in _MALEFICS + _BENEFICS}
    v.limbs["houses"] = house

    def malefics_in(h: int) -> list[str]:
        return [g for g in _MALEFICS if house[g] == h]

    def sign_of(h: int) -> str:
        return utils.SIGNS[(li + h - 1) % 12]

    def fault(rule: str, detail: str, graha: str, h: int, disagreement: str | None = None) -> None:
        """A veto, unless the planet that causes it is weakened (D31, MC 88)."""
        why = _weakened(jd, graha, sign_of(h)) if o.fault_exceptions == "on" else None
        if why is None:
            v.veto(rule, detail, lagna=True, disagreement=disagreement)
        else:
            v.adjust(rule, -5, f"{detail}, {why}", disagreement="D31")

    if o.weekday_tithi == "veto_unless_benefic":                       # D22 variant
        good = [g for g in _CANCELLING_BENEFICS if house[g] in _KENDRA_TRIKONA]
        for rule in doshas:
            if good:
                v.adjust(rule, -10, f"cancelled by {', '.join(good)}", disagreement="D22")
            else:
                v.veto(rule, "no benefic in an angle or trine", disagreement="D22")
        if stop():
            return

    if malefics_in(7):
        v.veto("malefic_in_7", ", ".join(malefics_in(7)), lagna=True)
    barred, scored = _MALEFICS_IN_8[o.malefics_in_8]                   # D28
    hard = [g for g in malefics_in(8) if g in barred]
    soft = [g for g in malefics_in(8) if g in scored]
    if hard == ["Mars"]:
        fault("malefic_in_8", "Mars", "Mars", 8, disagreement="D28")
    elif hard:
        v.veto("malefic_in_8", ", ".join(hard), lagna=True, disagreement="D28")
    if soft:
        v.adjust("malefic_in_8", -10, ", ".join(soft), disagreement="D28")
    for h in (7, 8):
        # The Moon in the 8th is its own veto below; it is not double-counted.
        benefics = [g for g in _BENEFICS if house[g] == h and not (g == "Moon" and h == 8)]
        if benefics:
            if o.house_rule == "strict" or (o.house_rule == "eighth_empty" and h == 8):  # D15
                v.veto(f"benefic_in_{h}", ", ".join(benefics), lagna=True, disagreement="D15")
            else:
                v.adjust(f"benefic_in_{h}", -10, ", ".join(benefics), disagreement="D15")
    if house["Venus"] == 6:
        fault("venus_in_6", "Venus in the 6th (Bhrigu shatka)", "Venus", 6)
    if house["Moon"] in (6, 8, 12):
        fault("moon_in_dusthana", f"Moon in the {house['Moon']}th", "Moon", house["Moon"])
    if o.lagna_faults == "extended":                                   # D30, MC 86
        for rule, broken, detail in (
            ("saturn_in_12", house["Saturn"] == 12, "Saturn in the 12th"),
            ("mars_in_10", house["Mars"] == 10, "Mars in the 10th"),
            ("venus_in_3", house["Venus"] == 3, "Venus in the 3rd"),
            ("lagna_lord_in_6", house[lagna_lord] == 6, f"{lagna_lord} in the 6th"),
            ("lagna_lord_in_8", house[lagna_lord] == 8, f"{lagna_lord} in the 8th"),
            ("moon_in_lagna", house["Moon"] == 1, "Moon in the lagna"),
        ):
            if broken:
                v.veto(rule, detail, lagna=True, disagreement="D30")
    elif house["Moon"] == 1:
        v.adjust("moon_in_lagna", -5, "Moon in the lagna", disagreement="D15")
    if malefics_in(1):
        if o.malefic_in_lagna == "veto":                               # D34
            v.veto("malefic_in_lagna", ", ".join(malefics_in(1)), lagna=True, disagreement="D34")
        else:
            v.adjust("malefic_in_lagna", -10, ", ".join(malefics_in(1)), disagreement="D34")
    _kartari_rule(o, v, jd, house, sign_of, "papa_kartari", 12, 2)
    _kartari_rule(o, v, jd, house, sign_of, "papa_kartari_7th", 6, 8)
    if house["Jupiter"] in (1, 5, 7, 9) or house["Venus"] in (1, 7):
        v.adjust("benefic_on_lagna", 10, "Jupiter or Venus in or aspecting the lagna")
    if lagna_lord in _BENEFICS and house[lagna_lord] in (1, 4, 5, 7, 9, 10):
        v.adjust("lagna_lord", 5, f"{lagna_lord} in the {ls._ordinal(house[lagna_lord])}")

    # Ashtama lagna: the 8th sign from either partner's natal Moon or lagna.
    for who, p in ctx.partners:
        for natal in (p.moon_sign, p.lagna_sign):
            if natal is None or (li - utils.SIGNS.index(natal)) % 12 + 1 != 8:
                continue
            if o.fault_exceptions == "on" and lagna_sign in _ASHTAMA_EXEMPT_SIGNS:
                v.adjust("ashtama_lagna", -5, f"{who}: 8th from natal {natal}, of friendly "
                         "lords", disagreement="D31")
            else:
                v.veto("ashtama_lagna", f"{who}: 8th from natal {natal}", lagna=True)


# ---------------------------------------------------------------------------
# Windows and ranking
# ---------------------------------------------------------------------------

# The limbs a served window carries: the day's and the lagna's, and each
# partner's, whose names begin with the partner's (``_named``).
_SERVED_LIMBS = frozenset({
    "vara", "tithi", "nakshatra", "pada", "yoga", "karana", "lagna", "navamsa",
    "lagna_class", "navamsa_class", "panchaka",
})
_SERVED_PARTNER_LIMBS = ("_tara", "_chandra_house")


def _windows_for_day(samples: list[tuple[int, Verdict]], step: int) -> list[dict]:
    """Merge consecutive offered minutes that share a rasi lagna into windows.

    A minute is offered when it is clean AND scores 50 or more (``band()`` is not
    None), so no window holds a minute below 50. The band and the core score are
    those of the core's midpoint; ``min_score`` is the lowest in the window. A
    lagna change is not a veto and carries no guard: the lagna named is the one
    at each minute's opening instant, so the sign can turn within the last
    minute of a window. A run that reaches the end of the date ends at 24:00."""
    runs: list[list[tuple[int, Verdict]]] = []
    for m, vd in samples:
        if vd.band() is None:
            continue
        if (runs and runs[-1][-1][0] + step == m
                and runs[-1][-1][1].limbs["lagna"] == vd.limbs["lagna"]):
            runs[-1].append((m, vd))
        else:
            runs.append([(m, vd)])
    out = []
    for run in runs:
        core = _core_of(run)
        mid_m, mid_v = core[(len(core) - 1) // 2]
        out.append({
            "start": ls._mins_to_hhmm(run[0][0]),
            "end": ls._ext_hhmm(run[-1][0] + step),
            "core_start": ls._mins_to_hhmm(core[0][0]),
            "core_end": ls._ext_hhmm(core[-1][0] + step),
            "core_minutes": core[-1][0] + step - core[0][0],
            "lagna": mid_v.limbs["lagna"],
            "navamsa": mid_v.limbs["navamsa"],
            "core_score": mid_v.score,
            "min_score": min(vd.score for _, vd in run),
            "band": mid_v.band(),
            "shukla": mid_v.limbs["tithi_index"] <= 15,
            "core_mid": mid_m,
            "adjustments": list(mid_v.adjustments),
            "limbs": {k: x for k, x in mid_v.limbs.items()
                      if k in _SERVED_LIMBS or k.endswith(_SERVED_PARTNER_LIMBS)},
        })
    return out


def _core_of(run: list[tuple[int, Verdict]]) -> list[tuple[int, Verdict]]:
    """The longest sub-run of one best-class navamsa; failing one, the navamsa
    sub-run with the highest midpoint score (ties: longer, then earlier)."""
    subs: list[list[tuple[int, Verdict]]] = []
    for m, vd in run:
        if subs and subs[-1][-1][1].limbs["navamsa"] == vd.limbs["navamsa"]:
            subs[-1].append((m, vd))
        else:
            subs.append([(m, vd)])
    best = [s for s in subs if s[0][1].limbs["navamsa_class"] == "best"]
    if best:
        return max(best, key=lambda s: (len(s), -s[0][0]))
    return max(subs, key=lambda s: (s[(len(s) - 1) // 2][1].score, len(s), -s[0][0]))


def _rank_key(w: dict, opts: VivahaOptions) -> tuple:
    """Band, core score, a core of 12 minutes or more, Shukla paksha (the tamil profiles),
    then the earlier date and time -- which also makes the order total."""
    return (
        -_BAND_ORDER[w["band"]],
        -w["core_score"],
        -(w["core_minutes"] >= 12),
        -(opts.profile in _TAMIL_PROFILES and w["shukla"]),
        w["date"],
        w["core_start"],
    )


def select_windows(windows: list[dict], opts: VivahaOptions, max_dates: int = 3,
                   per_date: int = 2,
                   min_separation: int = ls.ALT_MIN_SEPARATION_MINS) -> list[dict]:
    """The top *max_dates* dates, at most *per_date* windows each, the windows
    of one date at least *min_separation* minutes apart (core midpoints)."""
    chosen: dict[str, list[dict]] = {}
    out: list[dict] = []
    for w in sorted(windows, key=lambda w: _rank_key(w, opts)):
        if w["date"] not in chosen and len(chosen) >= max_dates:
            continue
        same = chosen.setdefault(w["date"], [])
        if len(same) >= per_date or any(
                abs(w["core_mid"] - x["core_mid"]) < min_separation for x in same):
            continue
        same.append(w)
        out.append(w)
    return out


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------

def _parse(d: str) -> date:
    return datetime.strptime(d, "%Y-%m-%d").date()


def evaluate_instant(venue: Venue, partners: tuple[Partner, ...], date_str: str,
                     hhmm: str, options: VivahaOptions | None = None) -> dict:
    """The verdict of the minute that opens at one wall time at the venue: every
    veto and adjustment at that instant, plus the vetoes of the rest of the
    minute and of the guard band. Refuses a wall time that names no instant, or
    two, or one on the other side of the date's clock change: a scan never offers
    one, and answering for some other instant would be silent."""
    civil = _parse(date_str)
    ctx = _Context(venue, partners, options or VivahaOptions(), civil, civil, exhaustive=True)
    minute = ls._hhmm_to_mins(hhmm)
    if not ctx.clock.usable(civil, minute):
        raise ValueError(f"{date_str} {hhmm} is not a usable wall time at the venue "
                         "(its clock changes on that date)")
    v = _guard(ctx, civil, minute, ctx.base(civil, minute))
    return {"instant": v.instant, "vetoed": v.vetoed, "vetoes": v.vetoes,
            "adjustments": v.adjustments, "score": v.score, "band": v.band(),
            "limbs": v.limbs}


def _lagna_not_clean_entry(day: str, samples: list[tuple[int, Verdict]],
                           day_windows: list[dict]) -> dict | None:
    """The fallback for a date with no window: served only when the panchanga
    passes at some minute and EVERY such minute fails on a lagna-family rule --
    exactly what its status says. A date where the lagna passed somewhere (and
    something else, a band below Fair, kept it from a window) is not one."""
    if day_windows:
        return None
    pure = [vd for _, vd in samples if vd.panchanga_pure]
    if not pure or not all(vd.vetoed for vd in pure):
        return None
    counts: dict[str, int] = {}
    for vd in pure:
        for rule in {x["rule"] for x in vd.vetoes}:
            counts[rule] = counts.get(rule, 0) + 1
    return {
        "date": day,
        "status": "panchanga_pure_lagna_not_clean",
        "band_cap": "Fair",
        "panchanga_pure_minutes": len(pure),
        "reasons": [{"rule": r, "minutes": n} for r, n in sorted(counts.items())],
    }


def _refined_minutes(ctx: _Context, d: date, lo: int, hi: int, step: int) -> list[int]:
    """The minutes of *d* to evaluate one by one. The allowed hours are sampled at
    their first minute, every *step* after it, and at their last; around every
    panchanga-pure sample the whole span between its two neighbours is taken. A
    step coarser than a minute therefore only decides where to look; every served
    edge is a minute-exact veto boundary, and a veto that begins between two
    samples splits the run it falls in. A minute the venue's clock cannot stand
    behind (a clock-change date) is never one of them."""
    samples = [*range(lo, hi - 1, step), hi - 1]
    ctx.prime(d, samples)
    out: set[int] = set()
    for before, m, after in zip([lo - 1, *samples], samples, [*samples[1:], hi]):
        if ctx.base(d, m).panchanga_pure:
            out.update(n for n in range(before + 1, after) if ctx.clock.usable(d, n))
    return sorted(out)


def scan_vivaha(venue: Venue, partners: tuple[Partner, ...], start_date: str,
                end_date: str, options: VivahaOptions | None = None,
                step_seconds: int = 60) -> dict:
    """Scan the venue's civil dates *start_date* .. *end_date* over the
    profile's allowed hours and rank the clean windows."""
    opts = options or VivahaOptions()
    step = max(1, step_seconds // 60)
    first, last = _parse(start_date), _parse(end_date)
    if last < first:
        raise ValueError("end_date must be on or after start_date")
    ctx = _Context(venue, partners, opts, first, last)
    lo, hi = opts.hours()

    windows: list[dict] = []
    unclean: list[dict] = []
    d = first
    while d <= last:
        minutes = _refined_minutes(ctx, d, lo, hi, step)
        ctx.prime(d, minutes)
        samples = [(m, _guard(ctx, d, m, ctx.base(d, m))) for m in minutes]
        day_windows = _windows_for_day(samples, 1)
        for w in day_windows:
            w["date"] = d.isoformat()
        windows.extend(day_windows)
        entry = _lagna_not_clean_entry(d.isoformat(), samples, day_windows)
        if entry is not None:
            unclean.append(entry)
        ctx.forget_before(d)
        d += timedelta(days=1)

    clean_dates = sorted({w["date"] for w in windows})
    for u in unclean:
        ud = _parse(u["date"])
        u["nearest_clean_dates"] = sorted(
            clean_dates, key=lambda c: (abs((_parse(c) - ud).days), c))[:2]

    keep = ("date", "start", "end", "core_start", "core_end", "core_minutes", "lagna",
            "navamsa", "core_score", "min_score", "band", "adjustments", "limbs")
    return {
        "windows": [{k: w[k] for k in keep} for w in select_windows(windows, opts)],
        "clean_window_count": len(windows),
        "lagna_not_clean_dates": unclean,
        "profile": opts.profile,
        "selectors": opts.selectors(),
        "disputed_rules": opts.disputed(),
        "rules_not_applied": [dict(r) for r in RULES_NOT_APPLIED],
    }
