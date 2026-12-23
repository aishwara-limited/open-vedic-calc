"""
Vivaha (wedding) muhurta: the electional rules for a marriage, evaluated at the
venue for a couple, minute by minute.

The general-purpose lagna-shuddhi scan (``bphs_core.lagna_shuddhi``) scores an
instant for one person and treats most classical wedding doshas as soft
penalties. A wedding muhurta is stricter: the classical texts (Muhurta
Chintamani's Vivaha-prakarana, as the panchanga publishers apply it) name the
conditions under which a marriage is simply not performed. This module applies
them as VETOES, for both partners at once, at one venue:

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
named selector on :class:`VivahaOptions` whose default is the documented
default and whose alternative is the documented variant
(``DISAGREEMENT_SELECTORS``). Rules this module does not apply are served on
every result (``RULES_NOT_APPLIED``), so a report never implies a check that
was not made.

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
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Literal

import swisseph as swe
from jhora.panchanga import drik

from . import eclipses, event_clock, muhurat, panchaka, utils
from . import lagna_shuddhi as ls

Profile = Literal["sinhala", "tamil", "north"]
Role = Literal["bride", "groom"]

# ---------------------------------------------------------------------------
# Rule tables (data, not branches)
# ---------------------------------------------------------------------------

# Solar month: the Sun's SIDEREAL sign at the instant. North (Drik) forbids
# Cancer through Libra, Sagittarius and Pisces (Kharmas); Tamil practice
# forbids only Aadi (Cancer), Purattasi (Virgo) and Margazhi (Sagittarius).
# The Sinhala set follows the Tamil one pending domain review.
_FORBIDDEN_SUN_SIGNS: dict[str, frozenset[str]] = {
    "north": frozenset({"Cancer", "Leo", "Virgo", "Libra", "Sagittarius", "Pisces"}),
    "tamil": frozenset({"Cancer", "Virgo", "Sagittarius"}),
    "sinhala": frozenset({"Cancer", "Virgo", "Sagittarius"}),
}

# The eleven wedding nakshatras. Sthira (fixed) stars are preferred for a
# permanent act.
_STHIRA_STARS = frozenset({"Rohini", "Uttara Phalguni", "Uttara Ashadha", "Uttara Bhadrapada"})
WEDDING_STARS = _STHIRA_STARS | frozenset({
    "Mrigashira", "Magha", "Hasta", "Swati", "Anuradha", "Mula", "Revati",
})
# Stars one source calls "moderate" for a wedding (D7).
_MODERATE_STARS = frozenset({"Ashwini", "Chitra", "Shravana", "Dhanishta"})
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
_ALLOWED_HOURS = {"sinhala": (270, 1140), "tamil": (270, 1140), "north": (0, 1440)}
# The morning preference (+5) of the southern profiles; the north prefers an
# evening or night lagna (after the venue's sunset).
_PREFERRED_HOURS = {"tamil": (270, 720), "sinhala": (360, 720)}

# Amanta lunar months, as ``drik.lunar_month`` numbers them (1 Chaitra ..
# 12 Phalguna; it serves Phalguna as 0).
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
    "D21": "durmuhurtam_saturday",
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
    """The tradition profile and every disagreement selector. Each default is
    the documented default; each alternative is the documented variant."""
    profile: Profile = "sinhala"
    limb_reference: Literal["instant", "sunrise"] = "instant"                   # D1
    rikta: Literal["veto", "penalty"] = "veto"                                  # D2
    solar_months: Literal["profile", "north", "tamil"] = "profile"              # D3
    purnima: Literal["profile", "veto", "allow"] = "profile"                    # D4
    tuesday: Literal["veto", "penalty"] = "veto"                                # D5
    ashtami_navami: Literal["profile", "veto", "penalty"] = "profile"           # D6
    moderate_nakshatras: Literal["veto", "allow"] = "veto"                      # D7
    combustion_buffer_days: int = 0                                             # D8
    eclipse_vedha: Literal["penalty", "veto", "off"] = "penalty"                # D9
    vishti: Literal["all", "residence"] = "all"                                 # D10
    guard_minutes: int = 2                                                      # D11
    panchaka: Literal["profile", "veto_mrityu_roga", "penalty", "off"] = "profile"  # D12
    allowed_hours: tuple[int, int] | None = None                                # D13
    house_rule: Literal["relaxed", "strict"] = "relaxed"                        # D15
    janma_tara: Literal["penalty", "veto"] = "penalty"                          # D16
    chandra_259: Literal["paksha", "neutral"] = "paksha"                        # D17
    dhanu_lagna: Literal["whole", "first_half"] = "whole"                       # D18
    lagna_list: Literal["standard", "alternate"] = "standard"                   # D19
    chaturmas_end: Literal[
        "dwadashi_sunrise", "ekadashi_sunrise", "ekadashi_instant",
    ] = "dwadashi_sunrise"                                                      # D20
    durmuhurtam_saturday: Literal["both", "first_two", "third"] = "both"        # D21

    def __post_init__(self) -> None:
        if self.profile not in _ALLOWED_HOURS:
            raise ValueError(f"unknown profile {self.profile!r}")
        if not 0 <= self.combustion_buffer_days <= 15:
            raise ValueError("combustion_buffer_days must be 0..15")
        if not 0 <= self.guard_minutes <= 10:
            raise ValueError("guard_minutes must be 0..10")
        if self.chaturmas_end not in _CHATURMAS_END_AT_SUNRISE:
            raise ValueError(f"unknown chaturmas_end {self.chaturmas_end!r}")
        if self.durmuhurtam_saturday not in _SATURDAY_DURMUHURTAM:
            raise ValueError(f"unknown durmuhurtam_saturday {self.durmuhurtam_saturday!r}")
        if self.allowed_hours is not None:
            s, e = self.allowed_hours
            if not 0 <= s < e <= 1440:
                raise ValueError("allowed_hours must satisfy 0 <= start < end <= 1440")

    def hours(self) -> tuple[int, int]:
        return self.allowed_hours or _ALLOWED_HOURS[self.profile]

    def selectors(self) -> dict[str, object]:
        """Every disagreement id -> the choice in force, served for the record."""
        out: dict[str, object] = {}
        for did, attr in DISAGREEMENT_SELECTORS.items():
            out[did] = list(self.hours()) if attr == "allowed_hours" else getattr(self, attr)
        return out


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
def combustion(jd: float, graha: str) -> tuple[bool, float]:
    """(combust, separation from the Sun in degrees) for Venus or Jupiter.

    Venus's orb narrows to 8 degrees while it is retrograde, judged by the sign
    of a one-hour central difference of its longitude."""
    sun = utils.graha_sidereal_longitude(jd, "Sun")
    lon = utils.graha_sidereal_longitude(jd, graha)
    orb = _COMBUST_ORB[graha]
    if graha in _COMBUST_ORB_RETRO:
        ahead = utils.graha_sidereal_longitude(jd + 1 / 48, graha)
        behind = utils.graha_sidereal_longitude(jd - 1 / 48, graha)
        if ((ahead - behind + 540.0) % 360.0) - 180.0 < 0:
            orb = _COMBUST_ORB_RETRO[graha]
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


@utils.serialized_ephemeris
def lunar_month_at(jd: float, venue: Venue, clock: event_clock.EventClock,
                   civil: date) -> tuple[int, bool]:
    """The amanta lunar month containing the UT instant *jd* at the venue, as
    (1 Chaitra .. 12 Phalguna, whether it is an Adhika month). Raises
    ``MuhurtaLimbError`` when it cannot be computed: an unknown month is never
    read as a regular one, nor as one outside Chaturmas."""
    offset = clock.offset_for(civil)
    place = utils.make_place("venue", venue.lat, venue.lon, offset)
    with muhurat._require("lunar_month", civil, "vivaha_lunar_month_failed",
                          "the lunar month (Adhika masa, Chaturmas) could not be computed"):
        number, adhika = drik.lunar_month(jd + offset / 24.0, place)[:2]   # pyjhora: local jd
        masa = int(number)
        if not 0 <= masa <= 12:
            raise ValueError(f"lunar month {masa} out of range")
        if adhika not in (True, False):
            raise ValueError(f"the Adhika flag is unanswered ({adhika!r})")
    return masa or 12, bool(adhika)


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
        self.venue, self.opts = venue, opts
        self.partners = _named(partners)
        self.clock = event_clock.make_clock(venue.tz_offset, venue.tz_name)
        # The guard of the run's first and last minutes reads past both midnights
        # (``_guard``), into whatever vaara lies there.
        self.days = ls._ScanDays("venue", venue.lat, venue.lon, self.clock,
                                 first, last, None, None, reach=opts.guard_minutes + 1)
        self._span = (first, last)
        self._exhaustive = exhaustive
        self._masa: dict[tuple[date, int], tuple[int, bool]] = {}
        self._sunrise_tithi: dict[date, int] = {}
        self._base: dict[tuple[date, int], Verdict] = {}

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
        instant that has it."""
        key = (vedic_day, tithi_index)
        if key not in self._masa:
            self._masa[key] = lunar_month_at(jd, self.venue, self.clock, civil)
        return self._masa[key]

    def sunrise_tithi(self, vedic_day: date, sunrise_hhmm: str) -> int:
        """The tithi prevailing at the sunrise that opens *vedic_day*."""
        if vedic_day not in self._sunrise_tithi:
            self._sunrise_tithi[vedic_day] = _tithi_at(
                self.jd(vedic_day, ls._hhmm_to_mins(sunrise_hhmm)))
        return self._sunrise_tithi[vedic_day]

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

    def forget_before(self, civil: date) -> None:
        for key in [k for k in self._base if k[0] < civil]:
            del self._base[key]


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
    else:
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
        if hit is not None:
            v.veto(rule, f"{hit['label']} {hit['start']}-{hit['end']}",
                   disagreement="D21" if hit["label"] == _FIRST_TWO_LABEL else None)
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
    moon_sign = utils.SIGNS[int(moon // 30) % 12]
    v.limbs.update({"sun_sign": sun_sign, "moon_sign": moon_sign})

    table = o.profile if o.solar_months == "profile" else o.solar_months   # D3
    if sun_sign in _FORBIDDEN_SUN_SIGNS[table]:
        v.veto("solar_month", f"Sun in {sun_sign} ({table} table)", disagreement="D3")
    if sankranti_within_12h(jd):
        v.veto("sankranti", "within 12 hours of the Sun's sign ingress")
    if stop():
        return v

    # The four limbs, at the instant (D1 default) or at the vaara's sunrise.
    if o.limb_reference == "sunrise":
        ref_sun, ref_moon = _sun_moon(ctx.jd(vedic_day, ls._hhmm_to_mins(view["sunrise"])))
    else:
        ref_sun, ref_moon = sun, moon
    limbs = muhurat.panchanga_from_longitudes(ref_sun, ref_moon)
    star = utils.NAKSHATRAS[limbs.nakshatra_index - 1]
    pada = int((ref_moon % _NAK_SPAN) // _PADA_SPAN) % 4 + 1
    t = limbs.tithi_index
    tp = (t - 1) % 15 + 1                 # tithi within its paksha
    shukla = t <= 15
    v.limbs.update({"tithi": limbs.tithi, "tithi_index": t, "nakshatra": star,
                    "pada": pada, "yoga": limbs.yoga, "karana": limbs.karana})

    # Tithi (D2, D4, D6).
    if t == 30:
        v.veto("amavasya", "Amavasya (new moon)")
    elif tp in _RIKTA:
        if o.rikta == "veto":
            v.veto("rikta_tithi", limbs.tithi, disagreement="D2")
        else:
            v.adjust("rikta_tithi", -10, limbs.tithi, disagreement="D2")
    purnima_vetoed = (o.purnima == "veto"
                      or (o.purnima == "profile" and o.profile == "sinhala"))
    if t == 15 and purnima_vetoed:
        v.veto("purnima", "Purnima (Poya)", disagreement="D4")
    ashtami_navami = o.ashtami_navami if o.ashtami_navami != "profile" else (
        "veto" if o.profile == "tamil" else "penalty")
    if tp == 8:
        if ashtami_navami == "veto":
            v.veto("ashtami", limbs.tithi, disagreement="D6")
        else:
            v.adjust("ashtami", -10, limbs.tithi, disagreement="D6")
    if tp == 9 and ashtami_navami == "veto" and o.rikta != "veto":
        v.veto("navami", limbs.tithi, disagreement="D6")
    if _DAGDHA[vara] == tp:
        v.veto("dagdha_tithi", f"{limbs.tithi} on a {_VARA_NAMES[vara]}")
    if _HUTASHANA[vara] == tp:
        v.veto("hutashana", f"{limbs.tithi} on a {_VARA_NAMES[vara]}")
    if tp == 1:
        v.adjust("pratipada", -5, limbs.tithi)
    if shukla:
        v.adjust("shukla_paksha", 8 if o.profile == "tamil" else 5, "Shukla paksha")
    if stop():
        return v

    # The lunar month of the INSTANT, with the instant's own tithi, whatever D1
    # reads the four limbs at: Adhika masa for every profile, Chaturmas (D20) for
    # the north. Both begin at an instant, and a month is not one of the limbs.
    now = muhurat.tithi_index_from_longitudes(sun, moon)
    masa, adhika = ctx.masa(vedic_day, now, jd, civil)
    v.limbs["lunar_month"] = MASA_NAMES[masa - 1]
    if adhika:
        v.veto("adhika_masa", f"Adhika (intercalary) {MASA_NAMES[masa - 1]}")
    if (o.profile == "north"
            and in_chaturmas(masa, now, ctx.sunrise_tithi(vedic_day, view["sunrise"]),
                             o.chaturmas_end)):
        v.veto("chaturmas", f"Chaturmas: {MASA_NAMES[masa - 1]} {muhurat.get_tithi_name(now)}",
               disagreement="D20" if masa == _KARTIKA and now > 10 else None)
    if stop():
        return v

    # Nakshatra (D7).
    if star in WEDDING_STARS:
        if (star, pada) in _GANDANTA_PADAS:
            v.veto("gandanta_pada", f"{star} pada {pada}")
        v.adjust("nakshatra", 10 if star in _STHIRA_STARS else 5, f"{star} pada {pada}")
    elif star in _MODERATE_STARS and o.moderate_nakshatras == "allow":
        v.limbs["moderate_nakshatra"] = star                         # D7 variant: no bonus
    else:
        v.veto("nakshatra", f"{star} is not a wedding nakshatra",
               disagreement="D7" if star in _MODERATE_STARS else None)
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
        ref_moon_sign = utils.SIGNS[int(ref_moon // 30) % 12]
        if o.vishti == "all" or ref_moon_sign in _BHADRA_ON_EARTH:
            v.veto("vishti", f"Vishti (Bhadra), Moon in {ref_moon_sign}", disagreement="D10")
    elif limbs.karana in _FIXED_KARANAS_VETOED:
        v.veto("fixed_karana", limbs.karana)
    if stop():
        return v

    # Combustion of Venus and Jupiter (D8 buffer).
    for graha in ("Venus", "Jupiter"):
        combust, sep = combustion(jd, graha)
        if combust:
            v.veto("combust", f"{graha} combust ({sep:.2f} deg from the Sun)")
        elif any(combustion(jd + k, graha)[0]
                 for k in range(-o.combustion_buffer_days, o.combustion_buffer_days + 1)
                 if k):
            v.veto("combust_buffer", f"{graha} combust within "
                   f"{o.combustion_buffer_days} days", disagreement="D8")
    if stop():
        return v

    # The couple: tara bala and chandra bala of each partner (D16, D17).
    transit_star = muhurat.nakshatra_index_from_longitude(moon)
    for who, p in ctx.partners:
        tara = tara_of(transit_star, utils.NAKSHATRAS.index(p.nakshatra) + 1)
        house = chandra_house(moon_sign, p.moon_sign)
        v.limbs[f"{who}_tara"] = tara
        v.limbs[f"{who}_chandra_house"] = house
        if tara in _TARA_VETO:
            v.veto("tara_bala", f"{who}: {tara}")
        elif tara == "Janma":
            if o.janma_tara == "veto":
                v.veto("tara_bala", f"{who}: Janma", disagreement="D16")
            else:
                v.adjust("janma_tara", -10, f"{who}: Janma", disagreement="D16")
        else:
            v.adjust("tara_bala", 5 if tara in _TARA_PLUS5 else 3, f"{who}: {tara}")
        if house in (4, 8, 12):
            v.veto("chandra_bala", f"{who}: Moon in the {house}th from the natal Moon")
        elif house in (2, 5, 9):
            if o.chandra_259 == "paksha" and shukla:
                v.adjust("chandra_bala", 3, f"{who}: house {house} in Shukla paksha",
                         disagreement="D17")
        else:
            v.adjust("chandra_bala", 3, f"{who}: house {house}")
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
    label = ls._label_at(vmins, view.get("auspicious_muhurtas", []))
    if label == "Abhijit Muhurta":
        v.adjust("abhijit", 5, "Abhijit muhurta")
    if o.profile == "north":
        if label == "Godhuli Muhurtha":
            v.adjust("godhuli", 5, "Godhuli (use with caution)")
        if vmins >= _after_sunrise(view, view["sunset"]):
            v.adjust("time_preference", 5, "evening or night lagna")
    else:
        lo, hi = _PREFERRED_HOURS[o.profile]
        if lo <= minute < hi:
            v.adjust("time_preference", 5, "morning muhurta")

    _lagna_rules(ctx, v, jd, vara, limbs, stop)
    return v


def _lagna_rules(ctx: _Context, v: Verdict, jd: float, vara: int,
                 limbs: muhurat.InstantPanchanga, stop) -> None:
    """Panchaka-rahita, then the lagna family (sign class, gandanta, houses,
    ashtama lagna)."""
    o = ctx.opts
    lagna_sign, lagna_lord, asc = ls.compute_lagna_at_jd(jd, ctx.venue.lat, ctx.venue.lon)
    deg = asc % 30.0
    nav = ls._navamsa_sign(asc)
    v.limbs.update({"lagna": lagna_sign, "lagna_degree": round(deg, 4), "navamsa": nav})

    # Panchaka-rahita (D12), from this instant's own limbs and lagna.
    pk = panchaka.panchaka_from_limbs(limbs.tithi_index, vara, limbs.nakshatra_index,
                                      utils.SIGNS.index(lagna_sign) + 1)
    v.limbs["panchaka"] = pk["name"]
    if not pk["is_free"] and o.panchaka != "off":
        rule = o.panchaka if o.panchaka != "profile" else (
            "penalty" if o.profile == "sinhala" else "veto_mrityu_roga")
        if rule == "veto_mrityu_roga" and pk["name"] in ("Mrityu", "Roga"):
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
        v.veto("lagna_class", f"{lagna_sign} lagna and {nav} navamsa both avoided",
               lagna=True, disagreement="D18/D19")
    else:
        v.adjust("lagna_class", _CLASS_DELTA[best],
                 f"{lagna_sign} ({rasi_cls}), navamsa {nav} ({nav_cls})")
    if nav == lagna_sign:
        v.adjust("vargottama", 8, f"Vargottama {nav}")
    if utils.check_gandanta(lagna_sign, deg)[0]:
        v.veto("lagna_gandanta", f"{lagna_sign} {deg:.2f} deg", lagna=True)

    # House conditions of the event chart, whole sign from the lagna.
    li = utils.SIGNS.index(lagna_sign)
    house = {g: (int(utils.graha_sidereal_longitude(jd, g) // 30) - li) % 12 + 1
             for g in _MALEFICS + _BENEFICS}
    v.limbs["houses"] = house

    def malefics_in(h: int) -> list[str]:
        return [g for g in _MALEFICS if house[g] == h]

    for h in (7, 8):
        if malefics_in(h):
            v.veto(f"malefic_in_{h}", ", ".join(malefics_in(h)), lagna=True)
        # The Moon in the 8th is its own veto below; it is not double-counted.
        benefics = [g for g in _BENEFICS if house[g] == h and not (g == "Moon" and h == 8)]
        if benefics:
            if o.house_rule == "strict":                                   # D15 variant
                v.veto(f"benefic_in_{h}", ", ".join(benefics), lagna=True, disagreement="D15")
            else:
                v.adjust(f"benefic_in_{h}", -10, ", ".join(benefics), disagreement="D15")
    if house["Venus"] == 6:
        v.veto("venus_in_6", "Venus in the 6th (Bhrigu shatka)", lagna=True)
    if house["Moon"] in (6, 8, 12):
        v.veto("moon_in_dusthana", f"Moon in the {house['Moon']}th", lagna=True)
    if house["Moon"] == 1:
        v.adjust("moon_in_lagna", -5, "Moon in the lagna", disagreement="D15")
    if malefics_in(1):
        v.veto("malefic_in_lagna", ", ".join(malefics_in(1)), lagna=True)
    if malefics_in(12) and malefics_in(2):
        v.veto("papa_kartari", "malefics in the 12th and the 2nd", lagna=True)
    if malefics_in(6) and malefics_in(8):
        v.veto("papa_kartari_7th", "malefics in the 6th and the 8th", lagna=True)
    if house["Jupiter"] in (1, 5, 7, 9) or house["Venus"] in (1, 7):
        v.adjust("benefic_on_lagna", 10, "Jupiter or Venus in or aspecting the lagna")
    if lagna_lord in _BENEFICS and house[lagna_lord] in (1, 4, 5, 7, 9, 10):
        v.adjust("lagna_lord", 5, f"{lagna_lord} in the {ls._ordinal(house[lagna_lord])}")

    # Ashtama lagna: the 8th sign from either partner's natal Moon or lagna.
    for who, p in ctx.partners:
        for natal in (p.moon_sign, p.lagna_sign):
            if natal is not None and (li - utils.SIGNS.index(natal)) % 12 + 1 == 8:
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
    """Band, core score, a core of 12 minutes or more, Shukla paksha (tamil),
    then the earlier date and time -- which also makes the order total."""
    return (
        -_BAND_ORDER[w["band"]],
        -w["core_score"],
        -(w["core_minutes"] >= 12),
        -(opts.profile == "tamil" and w["shukla"]),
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
        samples = [(m, _guard(ctx, d, m, ctx.base(d, m)))
                   for m in _refined_minutes(ctx, d, lo, hi, step)]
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
        "rules_not_applied": [dict(r) for r in RULES_NOT_APPLIED],
    }
