"""Independent panchanga reference for the electional-scan tests.

Everything here is computed from the classical definitions and the ephemeris
DIRECTLY (``swe.calc_ut`` / ``swe.rise_trans``), never through ``bphs_core``'s
own panchanga helpers, so a test that compares the engine against these values
is comparing it against an outside statement of the rule rather than against
itself.

The definitions (Surya Siddhanta, ch. II "Spashtadhikara", vv. 64-69, Burgess
translation 1860; the same definitions every printed panchanga uses):

* tithi   -- the Moon-Sun elongation in 12-degree parts; 30 per lunar month.
* karana  -- the elongation in 6-degree parts (half a tithi); 60 per month.
  The first half of Shukla Prathama is the fixed Kimstughna; the seven movable
  karanas Bava .. Vishti then repeat eight times (karanas 2-57); the last three
  halves are fixed karanas. KARANA_NAMES_60 types those three in the order of
  current panchanga practice, Shakuni, Chatushpada, Naga -- the settled order
  the engine serves (decision of 2026-11-26) so served names match standard
  printed panchangas -- rather than the order of Surya Siddhanta II.67
  (Burgess 1860), which lists them Shakuni, Naga, Chatushpada.
* yoga    -- the SUM of the sidereal longitudes of Sun and Moon in parts of
  13 deg 20 min (800 arc-minutes); 27 yogas.
* vaara   -- the weekday runs from sunrise to the next sunrise (the panchanga
  convention, "udayad udayam vaarah"); the first kala-hora of a vaara belongs
  to its lord and the following ones descend in the Chaldean order Saturn,
  Jupiter, Mars, Sun, Venus, Mercury, Moon.

The NAME spellings below follow the engine's transliteration (they are the
served strings), but the tables are typed out here from the classical
sequence rather than imported, so a reorder in the engine reds the tests.
"""
from __future__ import annotations

import datetime as dt
import functools

import swisseph as swe

from bphs_core import utils

TITHI_NAMES_30 = [
    "Shukla Prathama", "Shukla Dwitiya", "Shukla Tritiya", "Shukla Chaturthi",
    "Shukla Panchami", "Shukla Shashthi", "Shukla Saptami", "Shukla Ashtami",
    "Shukla Navami", "Shukla Dashami", "Shukla Ekadashi", "Shukla Dwadashi",
    "Shukla Trayodashi", "Shukla Chaturdashi", "Shukla Purnima",
    "Krishna Prathama", "Krishna Dwitiya", "Krishna Tritiya", "Krishna Chaturthi",
    "Krishna Panchami", "Krishna Shashthi", "Krishna Saptami", "Krishna Ashtami",
    "Krishna Navami", "Krishna Dashami", "Krishna Ekadashi", "Krishna Dwadashi",
    "Krishna Trayodashi", "Krishna Chaturdashi", "Krishna Amavasya",
]

_MOVABLE_KARANAS = ["Bava", "Balava", "Kaulava", "Taitila", "Gara", "Vanija", "Vishti"]
KARANA_NAMES_60 = (
    ["Kimstughna"] + _MOVABLE_KARANAS * 8 + ["Shakuni", "Chatushpada", "Naga"]
)

YOGA_NAMES_27 = [
    "Vishkumbha", "Priti", "Ayushman", "Saubhagya", "Shobhana", "Atiganda",
    "Sukarma", "Dhriti", "Shula", "Ganda", "Vridhi", "Dhruva", "Vyaghata",
    "Harshana", "Vajra", "Siddhi", "Vyatipata", "Variyan", "Parigha",
    "Shiva", "Siddha", "Sadhya", "Shubha", "Shukla", "Brahma", "Indra",
    "Vaidhriti",
]

NAKSHATRA_SPAN = 360.0 / 27.0

CHALDEAN = ["Saturn", "Jupiter", "Mars", "Sun", "Venus", "Mercury", "Moon"]
WEEKDAY_LORDS = {  # Python weekday(): Monday == 0
    0: "Moon", 1: "Mars", 2: "Mercury", 3: "Jupiter", 4: "Venus",
    5: "Saturn", 6: "Sun",
}

# Within this many degrees of a bucket edge a comparison is skipped: the engine
# reads geometric (FLG_TRUEPOS) positions and this reference reads the library
# default, a convention gap of about 75 arc-seconds for the Moon. 0.05 degrees
# of elongation is about six minutes of time -- an order of magnitude wider than
# that gap and two orders narrower than the shortest limb.
EDGE_MARGIN_DEG = 0.05


def _ensure_state() -> None:
    # The ephemeris path and sidereal mode are THREAD-local in pyswisseph; a
    # decorated engine call applies the path for this thread before we read.
    utils.probe_ephemeris_source()
    swe.set_sid_mode(swe.SIDM_LAHIRI)


def _tropical(jd_ut: float, body: int) -> float:
    return swe.calc_ut(jd_ut, body)[0][0]


def elongation(jd_ut: float) -> float:
    _ensure_state()
    return (_tropical(jd_ut, swe.MOON) - _tropical(jd_ut, swe.SUN)) % 360.0


def sidereal_sum(jd_ut: float) -> float:
    _ensure_state()
    ayanamsa = swe.get_ayanamsa_ut(jd_ut)
    return (
        _tropical(jd_ut, swe.MOON) + _tropical(jd_ut, swe.SUN) - 2.0 * ayanamsa
    ) % 360.0


def _near_edge(value: float, span: float) -> bool:
    r = value % span
    return min(r, span - r) < EDGE_MARGIN_DEG


def tithi_at(jd_ut: float) -> str | None:
    """Tithi name at the instant, or None within EDGE_MARGIN_DEG of a change."""
    e = elongation(jd_ut)
    if _near_edge(e, 12.0):
        return None
    return TITHI_NAMES_30[int(e // 12.0)]


def karana_at(jd_ut: float) -> str | None:
    e = elongation(jd_ut)
    if _near_edge(e, 6.0):
        return None
    return KARANA_NAMES_60[int(e // 6.0)]


def yoga_at(jd_ut: float) -> str | None:
    s = sidereal_sum(jd_ut)
    if _near_edge(s, NAKSHATRA_SPAN):
        return None
    return YOGA_NAMES_27[int(s // NAKSHATRA_SPAN)]


def _sidereal_moon(jd_ut: float) -> float:
    _ensure_state()
    return (_tropical(jd_ut, swe.MOON) - swe.get_ayanamsa_ut(jd_ut)) % 360.0


def nakshatra_index(jd_ut: float) -> int:
    """0-based nakshatra of the Moon at the instant (no edge margin)."""
    return int(_sidereal_moon(jd_ut) // NAKSHATRA_SPAN)


def nakshatra_at(jd_ut: float) -> str | None:
    moon = _sidereal_moon(jd_ut)
    if _near_edge(moon, NAKSHATRA_SPAN):
        return None
    return utils.NAKSHATRAS[int(moon // NAKSHATRA_SPAN)]


def local_jd_ut(day: dt.date, minutes: float, tz: float) -> float:
    """UT Julian Day of local wall-clock *minutes* after midnight of *day*."""
    return swe.julday(day.year, day.month, day.day, minutes / 60.0 - tz)


def local_from_jd_ut(jd_ut: float, tz: float) -> tuple[dt.date, float]:
    """(local civil date, minutes after its local midnight) of a UT JD."""
    y, m, d, h = swe.revjul(jd_ut + tz / 24.0)
    minutes = h * 60.0
    day = dt.date(y, m, d)
    if minutes >= 1440.0 - 1e-6:  # a float hour of 24.0 is next midnight
        return day + dt.timedelta(days=1), 0.0
    return day, minutes


@functools.lru_cache(maxsize=None)
def sunrise_minutes(day: dt.date, lat: float, lon: float, tz: float) -> float:
    """Local sunrise of *day* in minutes after its local midnight.

    Hindu rising (centre of the disc on the true horizon, no refraction) --
    the convention the engine's panchanga is built on -- read straight from
    ``swe.rise_trans``.
    """
    _ensure_state()
    start = local_jd_ut(day, 0.0, tz)
    _, tret = swe.rise_trans(
        start, swe.SUN, swe.CALC_RISE | swe.BIT_HINDU_RISING, (lon, lat, 0.0),
    )
    return (tret[0] - start) * 1440.0


def vedic_day(day: dt.date, minutes: float, lat: float, lon: float,
              tz: float) -> tuple[dt.date, float]:
    """The vaara an instant belongs to, and the minutes since its sunrise.

    An instant before the civil date's sunrise still belongs to the vaara that
    began at the PREVIOUS sunrise.
    """
    rise = sunrise_minutes(day, lat, lon, tz)
    if minutes >= rise:
        return day, minutes - rise
    prev = day - dt.timedelta(days=1)
    return prev, minutes + 1440.0 - sunrise_minutes(prev, lat, lon, tz)


def hora_lord_at(day: dt.date, minutes: float, lat: float, lon: float,
                 tz: float) -> tuple[str, float]:
    """(kala-hora lord, minutes to the nearest hora boundary) at an instant.

    Equal sixty-minute horas counted from the vaara's sunrise, the 24th hora
    running on to the next sunrise.
    """
    vaara, elapsed = vedic_day(day, minutes, lat, lon, tz)
    n = min(int(elapsed // 60), 23)
    r = elapsed % 60.0
    lord = WEEKDAY_LORDS[vaara.weekday()]
    return CHALDEAN[(CHALDEAN.index(lord) + n) % 7], min(r, 60.0 - r)


# ---------------------------------------------------------------------------
# Panchaka (panchaka-rahita) -- the remainder rule, typed out from the source
# rather than imported from bphs_core.panchaka.
#
# Add the tithi (1-30 from Shukla Prathama), the vaara (1-7 from Sunday), the
# nakshatra (1-27 from Ashwini) and the lagna (1-12 from Mesha) in force at the
# instant, and divide by nine. Remainders 1, 2, 4, 6 and 8 are the five
# panchakas; 0, 3, 5 and 7 are free of them. The NAMES are the commonly
# published mapping (the remainder table attributed to Muhurta Chintamani,
# verse not verified against a printed text); the free/not-free sets do not
# depend on which name a source attaches to which remainder.
# ---------------------------------------------------------------------------

PANCHAKA_NOT_FREE = {1: "Mrityu", 2: "Agni", 4: "Raja", 6: "Chora", 8: "Roga"}
PANCHAKA_FREE_NAME = "Shubha"

# The panchaka reference reads the ephemeris in the frame the engine DECLARES
# (geometric sidereal positions, the ascendant from a sidereal house call), so
# it can be compared AT the limb edges instead of skipping them: an edge margin
# here used to hide exactly the instants where two frames disagree. The word
# is spelled out from swisseph's own constants rather than imported.
SIDEREAL_GEOMETRIC = swe.FLG_SWIEPH | swe.FLG_SIDEREAL | swe.FLG_TRUEPOS | swe.FLG_SPEED


def panchaka_name(remainder: int) -> str:
    return PANCHAKA_NOT_FREE.get(remainder, PANCHAKA_FREE_NAME)


def vara_number(vedic_day_date: dt.date) -> int:
    """1-7 counted from Sunday, for the vaara that begins on *vedic_day_date*."""
    return vedic_day_date.isoweekday() % 7 + 1


def sidereal_ascendant(jd_ut: float, lat: float, lon: float) -> float:
    """Sidereal (Lahiri) ascendant read straight from swisseph."""
    _ensure_state()
    return swe.houses_ex(jd_ut, lat, lon, b"P", swe.FLG_SIDEREAL)[1][0] % 360.0


def sidereal_ascendant_equal_house(jd_ut: float, lat: float, lon: float) -> float:
    """Sidereal (Lahiri) ascendant from swisseph's equal-house call: the one a
    chart takes beyond the polar circles, where the Placidus call raises. The
    ascendant does not depend on the house system; only whether the call
    succeeds does."""
    _ensure_state()
    return swe.houses_ex(jd_ut, lat, lon, b"E", swe.FLG_SIDEREAL)[1][0] % 360.0


# Sign entries are located to this bracket, 1e-9 day = 86.4 microseconds: a
# couple of float steps of a Julian Day near 2.46e6 (one step is 2**-31 day,
# 40 microseconds), and two orders finer than the engine's 8.64 ms.
SIGN_ENTRY_TOLERANCE_DAYS = 1e-9


def ascendant_sign_entries(jd_start: float, jd_end: float, lat: float,
                           lon: float) -> list[float]:
    """Every instant in (*jd_start*, *jd_end*) at which the sidereal ascendant
    (:func:`sidereal_ascendant`, the chart's convention) enters a new sign,
    each located by bisection to :data:`SIGN_ENTRY_TOLERANCE_DAYS` and
    returned as the bracket's upper end, the first instant read in the new
    sign. The walk steps two minutes at a time; away from the polar circles
    no sign rises in less than that."""
    def sign(jd: float) -> int:
        return int(sidereal_ascendant(jd, lat, lon) // 30.0)

    step = 2.0 / 1440.0
    entries: list[float] = []
    t, s = jd_start, sign(jd_start)
    while t < jd_end:
        nxt = min(t + step, jd_end)
        s_nxt = sign(nxt)
        if s_nxt != s:
            lo, hi = t, nxt
            while hi - lo > SIGN_ENTRY_TOLERANCE_DAYS:
                mid = 0.5 * (lo + hi)
                if not lo < mid < hi:     # no float left between them
                    break
                if sign(mid) == s:
                    lo = mid
                else:
                    hi = mid
            if hi < jd_end:
                entries.append(hi)
        t, s = nxt, s_nxt
    return entries


def sidereal_sun_moon(jd_ut: float) -> tuple[float, float]:
    """Geometric sidereal (Lahiri) Sun and Moon, read straight from swisseph."""
    _ensure_state()
    sun = swe.calc_ut(jd_ut, swe.SUN, SIDEREAL_GEOMETRIC)[0][0] % 360.0
    moon = swe.calc_ut(jd_ut, swe.MOON, SIDEREAL_GEOMETRIC)[0][0] % 360.0
    return sun, moon


def tithi_number(jd_ut: float) -> int:
    sun, moon = sidereal_sun_moon(jd_ut)
    return int(((moon - sun) % 360.0) // 12.0) + 1


def nakshatra_number(jd_ut: float) -> int:
    return int(sidereal_sun_moon(jd_ut)[1] // NAKSHATRA_SPAN) + 1


def vara_at(jd_ut: float, lat: float, lon: float, tz: float) -> int:
    """The Vedic vaara (1-7 from Sunday) whose sunrise-to-sunrise span holds
    the instant."""
    day, minutes = local_from_jd_ut(jd_ut, tz)
    return vara_number(vedic_day(day, minutes, lat, lon, tz)[0])


def panchaka_remainder_at(jd_ut: float, lat: float, lon: float, tz: float) -> int:
    """The panchaka remainder at an instant, limb edges included."""
    lagna = int(sidereal_ascendant(jd_ut, lat, lon) // 30.0) + 1
    return (tithi_number(jd_ut) + vara_at(jd_ut, lat, lon, tz)
            + nakshatra_number(jd_ut) + lagna) % 9
