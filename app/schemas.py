from datetime import date, datetime, time
from typing import Annotated, ClassVar, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    model_serializer,
    model_validator,
)

from bphs_core import event_clock
from bphs_core import porondam as porondam_core
from bphs_core import utils as core_utils
from bphs_core.lagna_shuddhi import ActivityCategory


def _validate_iso_date(value: str) -> str:
    # Reject malformed dates at the schema boundary so bad input is a clean 422
    # (Pydantic validation error) rather than a 500 from datetime.strptime inside
    # an endpoint handler. Kept as a str (not coerced to date) so downstream
    # consumers that expect the original "%Y-%m-%d" string stay untouched.
    datetime.strptime(value, "%Y-%m-%d")
    return value


# An ISO "YYYY-MM-DD" date carried on the wire as a string, validated on input.
IsoDateStr = Annotated[str, AfterValidator(_validate_iso_date)]

# The dasha systems the timeline builder actually computes; see get_dasha_timeline.
DashaSystem = Literal["vimshottari", "yogini"]

# The supported birth-date span, MEASURED against the shipped Swiss Ephemeris
# data files rather than taken from the label on them.
#
# Upstream describes seas_18/semo_18/sepl_18 as covering "AD 1800-2400"
# (EPHEMERIS_LICENSE.md), and this bound used to be a YEAR range that took that
# literally: 1800..2400, i.e. everything through 2400-12-31. The files stop
# earlier. Measured with bphs_core.utils.probe_ephemeris_source() at one-day
# steps, the last day the seven visible grahas answer from the data files is
# 2400-01-10; on 2400-01-11 every one of them returns FLG_MOSEPH.
#
# That does not fail — it ANSWERS. swisseph silently substitutes its built-in
# Moshier analytical ephemeris when the data runs out and still returns a full,
# plausible result, so the whole tail of the advertised range was being served
# at HTTP 200 off the fallback engine with nothing saying so. Measured on
# /v1/chart, spying on every swe.calc_ut a served request makes: 2400-01-10 was
# 15/15 calls on Swiss data, 2400-01-11 was 12/15 on Moshier, and 2400-06-01
# through 2400-12-31 were 15/15 on Moshier. For a determinism-first engine that
# is the wrong thing to advertise, so the bound is the measured one.
#
# THE ONE-DAY MARGIN AT EACH END IS DELIBERATE. These bound a local DATE, while
# the ephemeris is queried at a UTC INSTANT, and timezone_offset_hours spans
# [-12, +14] — so a single local date covers UTC instants from (D-1 10:00) to
# (D+1 11:59:59). A date bound sitting exactly on the file boundary therefore
# still admits requests that land past it: measured, 2400-01-10 23:59:59 at
# tz=-12 was 12/15 Moshier, and the old lower bound leaked the same way
# (1800-01-01 00:00:00 at tz=+14 was 12/15 Moshier). Pulling in one day at each
# end makes every admissible (birth_time, timezone_offset_hours) combination
# inside the range Swiss-backed; tests/test_birth_date_ephemeris_range.py
# re-measures that property, and pins the file boundary as tight, on every run
# against real data.
#
# Outside this span a birth_date would otherwise reach swe.julday() unguarded
# downstream (bphs_core/chart.py, lagna_shuddhi.py, muhurat.py, transits.py) —
# at best an ephemeris result computed on the fallback and reported as if it
# were not, at worst a native-level fault in the single-worker container (year
# 9999 raises an uncaught swisseph.Error deep in the pyjhora call chain).
# Reject it at the schema boundary as a clean 422 instead.
MIN_EPHEMERIS_DATE = date(1800, 1, 2)
MAX_EPHEMERIS_DATE = date(2400, 1, 9)

# ---------------------------------------------------------------------------
# The SCANNED-DAY span: the same files, a different question asked of them.
#
# The span above is the right bound for a POINT lookup — birth_date and at_date
# read the instant they name, so a one-day margin for the timezone span is all
# they need. An electional scanned day is not a point lookup. Measured per limb
# over 702 probes (117 scanned days across three synodic months plus a spread
# over a year, x 6 timezone corners), recording how far each drik entry point
# compute_muhurat_for_day calls reaches from the scanned date's 00:00 UT:
#
#     drik.lunar_month (via _is_adhik_maasa)  +31.834 d   -2025.746 d
#     drik.yogam                              +24.859 d       -0.083 d
#     drik.nakshatra / varjyam / amrita_gadiya
#       / panchaka_rahitha                     +2.543 d       -1.398 d
#     drik.tithi / karana                      +1.998 d       -0.083 d
#
# drik.yogam, drik.nakshatra, drik.varjyam and drik.amrita_gadiya are no longer
# called: the panchanga end times and the nakshatra span behind Varjyam and
# Amrita Gadiya are solved by bisection (bphs_core.muhurat._solve_crossing),
# measured reaching -1.283 d / +2.2 d -- inside the rows above.
#
# drik.panchaka_rahitha is no longer called either (since the panchaka limb
# became per-instant segments, bphs_core/panchaka.py). Re-measured on base
# c58b160 with spies on BOTH swe.calc_ut and swe.houses_ex (432 probes: lat
# -60/0/60 x 6 timezone corners x 24 dates), it read calc_ut from -1.799 d to
# +2.385 d and houses_ex from -131.581 d to +1.999 d: its rising-sign search
# walked back up to ~4.4 months. That reach was invisible to a calc_ut spy, and
# it never bore on the bound -- an ascendant reads no ephemeris data file, so
# a house call is not answered from the fallback at any date. The segments that
# replace it read only inside the Vedic day: over 792 probes (lat -60/0/60 x 6
# timezone corners x 44 dates, 1800-01-02 and 2399-12-01 among them) both spies
# stayed within -0.381 d / +1.885 d, inside the tithi/karana row above.
#
# drik.lunar_month is no longer called either: away from the sunrise its search
# could miss the new moon and extrapolate, which gave a wrong month. The Adhika
# flag now reads the two new moons that bracket the date's local noon, solved by
# bisection (bphs_core.muhurat.lunation). They are still the furthest reads of a
# scanned day, so they set the ceiling below.
#
# WHY THERE IS A CEILING AT ALL, AND WHAT IT IS. Whether the amanta month that
# contains the scanned day is intercalary needs the new moons bracketing it. Each
# is searched for within 1.5 d of where the mean motion puts it, and that is at
# most one mean lunation (29.531 d) from the date's local noon, which lies between
# 0.083 d before (tz +14) and 1.000 d after (tz -12) the date's 00:00 UT. So the
# reach is bounded by construction, whatever the date: -31.114 d to +32.031 d.
# Measured over every date of 1800-01-02..1806-07-29 and of
# 2398-12-01..2399-12-01, at 8 timezone corners: -31.089 d to +32.027 d.
#
# THE DERIVATION. The shipped Sun/Moon data was bisected against the files
# actually present: it answers from JD 2378496.4998 (1799-12-31 23:59 UT) to
# JD 2597651.3531 (2400-01-10 20:28 UT). A scanned day of 2399-12-01 has its
# 00:00 UT at JD 2597610.5, leaving a budget of 40.853 d before the data ends,
# against the 32.031 d ceiling: a margin of 8.822 d. The electional scans spend
# one day of it, or two where a sunrise falls within minutes of midnight, because
# they compute the days either side of the ones they are asked for.
#
# WHAT THIS COSTS, STATED RATHER THAN DISCOVERED LATER: 39 days at the top of
# the range. A scan may no longer be requested for 2399-12-02..2400-01-09, which
# it could before — and which it answered at HTTP 200 with up to 303 of its
# ~2800 ephemeris calls taken from the Moshier fallback at Julian Days the
# shipped files DO cover, with nothing in the response saying so. Refusing a
# request the service was answering wrongly is the fix, not the regression.
#
# THE LOWER BOUND IS DELIBERATELY NOT NARROWED. The search for the new moon
# before the scanned day leaves the files too: from 1800-01-02 to 1800-01-25 it
# reads dates of late 1799. Bounding that away would cost 24 days of served range
# and buy nothing. The question that decides it is not "does the search leave the
# files" (it does) but "does the engine STAY on the fallback afterwards", as it
# does for a read past the END of the files. Measured, it does not: over 40 dates
# from 1800-01-02 at 4 timezone corners, not one read of a date the files
# cover was answered from the fallback, and a lookup after a FULL low-edge day
# compute is Swiss too. The stickiness _is_eclipse_day had to restore around is
# not symmetric, so no restore was added here and no bound was moved.
# That asymmetry is the evidence for a decision NOT to change something, so it
# is pinned rather than left as a remark:
# tests/test_muhurat_edge_probe_engine.py::
#   test_adhik_maasa_probe_leaves_the_scanned_day_on_swiss_data.
# See also tests/test_scanned_day_ephemeris_reach.py.
# ---------------------------------------------------------------------------
MIN_SCANNED_DATE = MIN_EPHEMERIS_DATE
MAX_SCANNED_DATE = date(2399, 12, 1)


# WHY the two spans need two REASONS, not just two pairs of dates. For a point
# lookup the span really is "what the files cover". For a scanned day it is not:
# the files cover a good deal more than MAX_SCANNED_DATE, and a caller told that
# 2399-12-15 is outside "the span the data files cover" would reasonably conclude
# the service was wrong, because the data for that day plainly exists. What is
# outside the files is what the scan READS AROUND that day. The reason travels
# with the bound so the 422 and the OpenAPI text can never explain a scanned-day
# refusal in point-lookup terms.
_POINT_SPAN_REASON = (
    "the span the shipped Swiss Ephemeris data files actually cover for every "
    "supported timezone offset; outside it the answer would come from the "
    "Moshier fallback"
)
_SCAN_SPAN_REASON = (
    "the span an electional scan can compute ENTIRELY on the shipped Swiss "
    "Ephemeris data. It is narrower than the range those files cover, because a "
    "scanned day is not a point lookup: determining the lunar month of "
    "one day reads up to ~32 days beyond it, so a day close to the end of the "
    "data would be answered partly from the Moshier fallback"
)


def _out_of_span_message(field_name: str, lo: date, hi: date, reason: str) -> str:
    """The 422 body for any date outside the span that binds *field_name*.

    Named per field rather than hardcoded to "birth_date", because every date
    the caller can send is bounded and a message naming the wrong field is worse
    than a vague one. The span AND its reason are parameters rather than module
    constants because the scanned-day fields are bound more tightly than the
    point-lookup fields, and a 422 quoting the wrong one of the two would send
    the caller looking for a bug in its own request.
    """
    return (
        f"{field_name} must be between {lo.isoformat()} and "
        f"{hi.isoformat()} ({reason})"
    )


def _openapi_description(what: str, lo: date, hi: date, reason: str) -> str:
    """The served contract as /openapi.json advertises it.

    Advertising a range wider than the data covers is what these bounds exist
    to stop, so the description is generated from the constants and can never
    drift from the validator. It carries the same per-span reason as the 422, so
    a caller reading the schema and a caller reading a refusal are told the same
    thing about why the range ends where it does.
    """
    return f"{what}, {lo.isoformat()} to {hi.isoformat()} inclusive — {reason}."


def _validate_ephemeris_date(value: date) -> date:
    if not (MIN_EPHEMERIS_DATE <= value <= MAX_EPHEMERIS_DATE):
        raise ValueError(
            _out_of_span_message(
                "birth_date", MIN_EPHEMERIS_DATE, MAX_EPHEMERIS_DATE,
                _POINT_SPAN_REASON,
            )
        )
    return value


def _bounded_date(
    field_name: str,
    what: str,
    lo: date = MIN_EPHEMERIS_DATE,
    hi: date = MAX_EPHEMERIS_DATE,
    reason: str = _POINT_SPAN_REASON,
):
    """``Annotated[date, ...]`` bounded to the given span."""
    def _check(value: date) -> date:
        if not (lo <= value <= hi):
            raise ValueError(_out_of_span_message(field_name, lo, hi, reason))
        return value

    return Annotated[
        date,
        AfterValidator(_check),
        Field(description=_openapi_description(what, lo, hi, reason)),
    ]


def _bounded_iso_date_str(
    field_name: str,
    what: str,
    lo: date = MIN_EPHEMERIS_DATE,
    hi: date = MAX_EPHEMERIS_DATE,
    reason: str = _POINT_SPAN_REASON,
):
    """``Annotated[str, ...]``: an ISO date string INSIDE the given span.

    Layered on IsoDateStr rather than replacing it, so a malformed value still
    fails the shape check first and the field stays a ``str`` on the wire —
    every one of these is handed straight to ``datetime.strptime`` downstream
    (app/main.py) and coercing it to a ``date`` here would be a silent
    request-shape change, not a bound.
    """
    def _check(value: str) -> str:
        parsed = datetime.strptime(value, "%Y-%m-%d").date()
        if not (lo <= parsed <= hi):
            raise ValueError(_out_of_span_message(field_name, lo, hi, reason))
        return value

    return Annotated[
        IsoDateStr,
        AfterValidator(_check),
        Field(description=_openapi_description(what, lo, hi, reason)),
    ]


# A birth date carried on the wire as a date, bounded to the ephemeris range
# supported by the shipped Swiss Ephemeris data files. The description is part
# of the served contract: it is what /openapi.json advertises, and advertising
# a range wider than the data covers is what this bound exists to stop.
BoundedBirthDate = Annotated[
    date,
    AfterValidator(_validate_ephemeris_date),
    Field(
        description=_openapi_description(
            "Birth date", MIN_EPHEMERIS_DATE, MAX_EPHEMERIS_DATE,
            _POINT_SPAN_REASON,
        )
    ),
]

# ---------------------------------------------------------------------------
# The NON-birth date inputs, bounded to the SAME measured span.
#
# birth_date was bounded first (see above) because it was the one that faulted
# loudest. It was never the only date on the wire: NINE further IsoDateStr
# fields (at_date, from_date, to_date, and THREE start_date/end_date pairs) and
# one optional `date` carried no range check at all — TEN in all. Measured on the
# commit that introduced these constants, with the real Swiss files present and
# a spy on every swe.calc_ut a served request makes:
#
#   /v1/transits at_date=9999-01-01   ->  500, UNCAUGHT swisseph.Error
#   /v1/transits at_date=0001-01-01   ->  500, UNCAUGHT swisseph.Error
#   /v1/transits at_date=2400-06-01   ->  200, 10/25 calls on MOSHIER
#   /v1/transits at_date=2500-01-01   ->  200, 71/86 calls on MOSHIER
#   /v1/muhurat  2400-06-01           ->  200, 1450/6353 calls on MOSHIER
#   lagna-shuddhi 2400-06-01          ->  200, 1650/6553 calls on MOSHIER
#   family        2400-06-01          ->  200, 3300/13106 calls on MOSHIER
#   /v1/compat   reference_date=9999  ->  500, UNCAUGHT OverflowError
#
# The 500s are the fault birth_date's guard was written to stop, reached through
# a different field. The 200s are the silent-Moshier tail, reached through a
# different field. Same span, same reason, same refusal.
#
# NOT every one of these fields consults the ephemeris at the bounded date, and
# the bound is not claimed to be an accuracy fix for the ones that do not:
# measured, /v1/dashas answers from arithmetic projected off the natal Moon: on a
# SERVABLE pair (birth 2390-06-15, from_date 2395-01-01 — late enough that the
# birth-relative MAX_DASHA_DAYS cap stays satisfied) to_date at 2400-01-09,
# 2450-01-01 and 2500-01-01 all served 200 with the swe.calc_ut count pinned at
# exactly 15, the natal chart, though the last runs ~100 years past the span.
# (A normal birth cannot show this: birth 1950-06-15 with to_date 2999-12-31 is
# refused 422 by the cap having made ZERO calls, so no such request is servable
# and the count there is 0, not 15.) /v1/compat's reference_date likewise drives
# no calls: 30 — its two natal charts — at 2026-05-26, 2400-01-09, 2500-01-01
# and 3000-01-01 alike. Those two
# are bounded to close the OverflowError and to keep one span across the served
# contract, not because a Moshier answer was measured behind them. The cost is
# real and deliberate: a late-born chart can no longer request a dasha timeline
# past MAX_EPHEMERIS_DATE, which it could before (measured: birth 2390-06-15,
# to_date 2500-01-01 was a 200). Serving a period dated past the span this
# service declares it covers is the inconsistency being removed.
# ---------------------------------------------------------------------------
BoundedAtDate = _bounded_iso_date_str("at_date", "Transit date")
BoundedFromDate = _bounded_iso_date_str("from_date", "Timeline start date")
BoundedToDate = _bounded_iso_date_str("to_date", "Timeline end date")
# The three electional start_date/end_date pairs take the SCANNED-DAY span, not
# the point-lookup span above: a scanned day reaches up to 32.03 d past itself,
# so the same date bound that is correct for birth_date lets an accepted scan run
# off the end of the shipped files. Both ends of the range are bound, not just
# end_date — the scan iterates every day from start_date to end_date inclusive
# (app/main.py's muhurat handler, and scan_lagna_shuddhi / the family scan in
# bphs_core/lagna_shuddhi.py), so start_date is itself a scanned day.
BoundedScanStartDate = _bounded_iso_date_str(
    "start_date", "Scan range start date", MIN_SCANNED_DATE, MAX_SCANNED_DATE,
    _SCAN_SPAN_REASON,
)
BoundedScanEndDate = _bounded_iso_date_str(
    "end_date", "Scan range end date", MIN_SCANNED_DATE, MAX_SCANNED_DATE,
    _SCAN_SPAN_REASON,
)
BoundedReferenceDate = _bounded_date("reference_date", "Reference date")


def _validate_local_clock_time(value: time) -> time:
    # States the constraint, never the submitted value.
    if value.tzinfo is not None:
        raise ValueError(
            "birth_time must be a local clock time (for example 06:30:00) with "
            "no UTC offset or zone suffix, and not a number of seconds; the "
            "offset from UTC is carried by timezone_offset_hours"
        )
    return value


# A birth time carried on the wire as a clock time WITHOUT a zone.
#
# A bare `time` also accepts "10:30:00+05:30", "10:30:00Z" and a number (read
# as seconds past midnight in UTC), and hands the engine a zone-aware value it
# has no use for -- the offset from UTC travels in timezone_offset_hours.
# Measured with a bare `time` on every person-like model: /v1/dashas and
# /v1/compat compared the zone-aware birth instant with zone-free dates and
# answered 500, while every other route dropped the zone without a word, so
# "10:30:00Z" and "10:30:00+05:30" -- two instants five and a half hours apart
# -- were served one and the same chart. The zone is refused rather than
# stripped: stripping is that second behaviour made official.
#
# Every person-like model types its birth_time with this, never a bare `time`;
# tests/test_birth_time_local_clock.py walks the models the routes declare and
# reddens on any clock-time field that accepts a zone.
LocalBirthTime = Annotated[
    time,
    AfterValidator(_validate_local_clock_time),
    Field(
        description=(
            "Local clock time of birth, HH:MM[:SS[.ffffff]], with no UTC offset "
            "or zone suffix. The offset from UTC is given separately in "
            "timezone_offset_hours."
        )
    ),
]


_CONVENTIONS_FIELD = "conventions"


class RefusesConventionsSelector(BaseModel):
    """Refuses a ``conventions`` key on any request model that does not declare it.

    Every request model here ignores unknown keys, so without this an endpoint
    that does not serve the selector would DROP it and answer under the declared
    conventions -- a caller asking for the mean node would be handed the true node
    with nothing to say so. Every request body model inherits it (every
    person-shaped model through BoundedPersonFields, and the two whose top level
    is not a person -- FamilyLagnaShuddhiRequest and CompatRequest -- directly),
    and only a model that DECLARES the field (ChartRequest, DashaRequest) gets
    past it.
    tests/test_position_conventions.py::test_every_request_model_outside_the_serving_routes_refuses_the_selector
    derives the set of request models from the application's own routes, so a new
    route or model that would drop the key reds there.
    """

    @model_validator(mode="before")
    @classmethod
    def _refuse_conventions_where_not_served(cls, data):
        if (isinstance(data, dict) and _CONVENTIONS_FIELD in data
                and _CONVENTIONS_FIELD not in cls.model_fields):
            raise ValueError(
                "'conventions' is accepted only by POST /v1/chart and POST /v1/dashas; "
                "this request is computed under the declared conventions (true node, "
                "geometric positions) and would otherwise ignore it"
            )
        return data


class BoundedPersonFields(RefusesConventionsSelector):
    """Shared, bounded name / birth_place / birth_date fields for every
    person-like request model (PersonalDataIn, FamilyMember, ...).

    Theme-K (forensic review): FamilyMember previously redefined these three
    fields from scratch instead of inheriting them, and in doing so silently
    dropped PersonalDataIn's string-length bounds and picked up no birth_date
    guard at all -- a request/log-inflation vector plus an unguarded
    out-of-range ephemeris year. Centralizing the guards here means any new
    person-like model gets them by construction; a future field can't drop
    a guard by copy-paste omission.
    """
    # Bounded so an oversized free-text field can't be used to inflate request
    # size / log volume. name and place are display-only labels here; the
    # computation keys off the date/time/coordinates.
    name: str = Field(min_length=1, max_length=120)
    birth_date: BoundedBirthDate
    birth_place: str = Field(min_length=1, max_length=200)


# The position-conventions selector. The enums are the engine's own
# (bphs_core.utils.NODE_MODELS / POSITION_TYPES, asserted equal by
# tests/test_position_conventions.py::test_the_wire_enums_are_the_engines_enums),
# and the defaults are the engine's declarations, so the wire cannot offer a
# convention the engine does not compute or default to one it does not declare.
NodeModel = Literal["true", "mean"]
PositionType = Literal["geometric", "apparent"]


class PositionConventionsIn(BaseModel):
    """Per-request astronomical conventions for ``POST /v1/chart`` and
    ``POST /v1/dashas``.

    Both members are optional; an omitted member takes the declared default.
    Closed enums with unknown keys forbidden: a misspelt value or key is a 422,
    never a silently applied default.
    """
    model_config = ConfigDict(extra="forbid")

    node_model: NodeModel = Field(
        default=core_utils.DECLARED_CONVENTIONS.node_model,
        description=(
            "Lunar node model for Rahu (Ketu is always Rahu + 180 deg). 'true': the "
            "osculating node (default). 'mean': the mean node. The two differ by up "
            "to 1.98 deg."
        ),
    )
    position_type: PositionType = Field(
        default=core_utils.DECLARED_CONVENTIONS.position_type,
        description=(
            "'geometric' (default): where each graha is at the instant, with no "
            "light-time, aberration or deflection correction (Swiss Ephemeris "
            "FLG_TRUEPOS; flag word 65810). 'apparent': where it is seen -- "
            "light-time, aberration and gravitational deflection applied (flag word "
            "65794); up to about 1 arcmin from geometric. Neither applies nutation: "
            "sidereal longitudes are measured from the mean equinox of date."
        ),
    )


class PositionConventionsOut(BaseModel):
    """The conventions a chart's numbers were computed under, echoed back."""
    node_model: NodeModel
    position_type: PositionType
    # The Swiss Ephemeris flag word every graha position was requested with.
    position_flags: int


class PersonalDataIn(BoundedPersonFields):
    birth_time: LocalBirthTime
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    timezone_offset_hours: float = Field(ge=-12, le=14, allow_inf_nan=False)


class ChartRequest(PersonalDataIn):
    conventions: PositionConventionsIn | None = Field(
        default=None,
        description=(
            "Optional astronomical conventions for this chart alone. Omitted (or "
            "null): the declared conventions, and the response carries no "
            "'conventions' key -- exactly the response served before this field "
            "existed. Present (even {}): the response echoes the effective "
            "conventions under 'conventions'."
        ),
    )


class DashaRequest(PersonalDataIn):
    from_date: BoundedFromDate
    to_date: BoundedToDate
    conventions: PositionConventionsIn | None = Field(
        default=None,
        description=(
            "Optional astronomical conventions for the natal Moon every period is "
            "projected from. position_type moves the Moon (apparent: light-time and "
            "aberration, under 1 arcsec) and so every boundary; node_model moves no "
            "boundary -- no dasha served here reads a node's position -- and is "
            "accepted and echoed so the selector means the same on every route that "
            "serves it. Omitted (or null): the declared conventions, and the response "
            "is the bare list of periods served before this field existed. Present "
            "(even {}): the response is an object, {'periods': [...], 'conventions': "
            "{...}}, echoing the conventions the timeline was computed under."
        ),
    )
    # Only these two dasha systems are computed (get_dasha_timeline). Restricting
    # the element type to a Literal rejects unknown values at the boundary instead
    # of silently dropping them (an unknown system would otherwise be ignored,
    # yielding a confusingly partial timeline). The length bound stops a huge list
    # forcing repeated scans. An empty list is still accepted (explicit "no
    # systems" → empty timeline) to preserve the existing contract.
    systems: list[DashaSystem] = Field(default_factory=lambda: ["vimshottari"], max_length=2)


class TransitRequest(PersonalDataIn):
    at_date: BoundedAtDate


# --- Chart ---

class PlanetPlacement(BaseModel):
    planet: str
    sign: str
    degrees: float
    nakshatra: str
    dignity: str
    house: int
    conjunctions: list[str]
    aspects: list[str]
    is_retrograde: bool
    is_gandanta: bool = False
    gandanta_proximity_degrees: float | None = None
    is_combust: bool = False
    combust_proximity_degrees: float | None = None
    chalit_house: int | None = None      # secondary Bhava-Chalit (Placidus cusp) house
    pada_lord: str | None = None


class RashiDrishtiPlanet(BaseModel):
    planet: str
    sign: str
    aspects_signs: list[str] = []
    aspects_planets: list[str] = []


class RashiDrishti(BaseModel):
    # Classical sign -> [aspected signs] map (full 12-sign matrix).
    sign_table: dict[str, list[str]] = {}
    # Per-planet view: which signs/planets each planet casts rashi drishti onto.
    per_planet: list[RashiDrishtiPlanet] = []


class ChartResponse(BaseModel):
    lagna: str
    lagna_lord: str
    # Lagna-derived Yoga Karaka planet (the single planet ruling both a kendra and
    # a trikona for this lagna). "" when the lagna has no single Yoga Karaka.
    yoga_karaka: str = ""
    ayanamsa_value: float
    # The cusp system used for the secondary Bhava-Chalit houses.
    # 'placidus' is normal; 'equatorial' means Placidus failed (e.g. at high
    # latitudes) and the equatorial fallback was used instead. Consumers that
    # display or interpret chalit_cusps should check this field — the cusp
    # values are only geometrically valid under the system that produced them.
    house_system: str = "placidus"
    bhava_chalit_cusps: list[float] = []   # 12 sidereal cusp longitudes (Bhava-Chalit)
    # Additive: Jaimini sign aspects (deterministic).
    rashi_drishti: RashiDrishti | None = None
    rasi: list[PlanetPlacement]
    hora: list[PlanetPlacement]          # D2 — wealth/resources
    drekkana: list[PlanetPlacement]      # D3 — siblings/vitality
    saptamsa: list[PlanetPlacement]      # D7 — children/creative output
    navamsa: list[PlanetPlacement]       # D9
    decamsa: list[PlanetPlacement]       # D10
    dwadasamsa: list[PlanetPlacement]    # D12 — parents/lineage
    shodasamsa: list[PlanetPlacement]    # D16 — vehicles/comforts (Kalamsa)
    chaturvimsa: list[PlanetPlacement]   # D24
    trimshamsa: list[PlanetPlacement]    # D30
    shashtyamsa: list[PlanetPlacement]   # D60
    # Additive: the conventions the numbers above were computed under. Present
    # exactly when the request carried a 'conventions' selector; omitted from the
    # body otherwise (see _omit_an_absent_echo), so a request without the selector
    # is answered byte for byte as before the selector existed.
    conventions: PositionConventionsOut | None = None

    @model_serializer(mode="wrap")
    def _omit_an_absent_echo(self, handler):
        data = handler(self)
        if self.conventions is None:
            data.pop(_CONVENTIONS_FIELD, None)
        return data


# --- Strength ---

class ShadbalaItem(BaseModel):
    planet: str
    sthana_bala: float
    dig_bala: float
    kaala_bala: float
    cheshta_bala: float
    naisargika_bala: float
    drik_bala: float
    total_bala: float
    minimum_bala: float
    is_below_minimum: bool


class BhavabalaItem(BaseModel):
    house_number: int
    bala_total: float
    bhava_adhipathi_bala: float
    bhava_drik: float
    rank: str


class VimshopakaItem(BaseModel):
    total: float                       # 0-20
    grade: str                         # very weak | weak | good | excellent
    contributions: dict[str, float]    # {varga_label (D1..D60): points}


class StrengthResponse(BaseModel):
    shadbala: list[ShadbalaItem]
    bhavabala: list[BhavabalaItem]
    ashtakavarga: dict
    # Additive: Vimshopaka Bala (Dashavarga, 0-20) keyed by planet name.
    vimshopaka: dict[str, VimshopakaItem] = {}


# --- Dashas ---

class DashaPeriodOut(BaseModel):
    lord: str
    level: str
    system: str
    start_date: datetime
    end_date: datetime
    duration_years: float


class DashaTimelineWithConventions(BaseModel):
    """The ``/v1/dashas`` answer to a request that carried a ``conventions``
    selector: the same periods the bare-list answer would carry under those
    conventions, plus the conventions they were computed under. A request
    without the selector keeps the bare list, byte for byte."""
    periods: list[DashaPeriodOut]
    conventions: PositionConventionsOut


# --- Yogas ---

class YogaOut(BaseModel):
    name: str
    description: str
    planets_involved: list[str]
    houses_involved: list[int]
    strength: str
    is_viparita_raja: bool = False
    activating_lords: list[str] = []


# --- Transits ---

class TransitPlanetPlacement(BaseModel):
    planet: str
    sign: str
    degrees: float
    nakshatra: str
    house_from_lagna: int | None = None     # house from natal lagna (all 9 planets)
    # Gochara signals — present for the seven grahas, null for Rahu/Ketu.
    house_from_moon: int | None = None
    favourable: bool | None = None
    bindu_score: int | None = None


class GocharaVedha(BaseModel):
    blocked_planet: str
    blocking_planet: str
    blocked_house: int       # favourable house from the Moon (1-12)
    vedha_house: int         # obstructing house from the Moon (1-12)
    neutralised: bool        # True: favourable result obstructed; False: exempt pair, result stands


class TransitResponse(BaseModel):
    planets: list[TransitPlanetPlacement]
    sade_sati_active: bool
    sade_sati_phase: str | None = None
    saturn_vedha_blocked: bool
    jupiter_vedha_blocked: bool
    gochara_vedha: list[GocharaVedha] = []
    chandrashtama: bool = False              # transit Moon 8th from natal Moon
    dhaiya_active: bool = False              # transit Saturn 4th/8th from natal Moon
    dhaiya_phase: str | None = None


# --- Special points ---

class JaiminiKaraka(BaseModel):
    abbr: str
    name: str
    planet: str
    degree: float
    domain: str


class InduLagnaOut(BaseModel):
    sign: str
    house_from_lagna: int
    occupants: list[str] = []
    lord: str
    lord_dignity: str
    lord_house: int


class SphutaOut(BaseModel):
    longitude: float
    sign: str
    navamsa_sign: str
    sign_parity: str               # odd | even
    navamsa_parity: str            # odd | even
    strength: str                  # strong | middling | weak
    sign_lord: str
    sign_lord_dignity: str


class SpecialPointsResponse(BaseModel):
    arudha_lagna: str
    upapada: str
    atmakaraka: str
    karakamsa: str
    jaimini_karakas: list[JaiminiKaraka] = []
    # Additive: wealth ascendant + fertility points.
    indu_lagna: InduLagnaOut | None = None
    beeja_sphuta: SphutaOut | None = None
    kshetra_sphuta: SphutaOut | None = None


# --- Profile (Phase 2) ---

class ProfileResponse(BaseModel):
    avkahada: dict               # Varna, Yoni, Gana, Vasya, Nadi
    kalsarp: dict                # present, name, partial, rahu_house
    sade_sati_lifetime: list     # [{phase, start, end}, ...]
    numerology: dict             # {radical, destiny, name}
    favourable: dict             # lucky_number, lucky_metal, lucky_stone, lucky_color, good_years
    janma_nakshatra: dict        # deity, symbol, ruling_planet, tattva, purushartha, pada
    mangal_dosha: dict           # present, cancellation, mars_house (BPHS 80.47, from the lagna)
    # The quarterly scan step used for sade_sati_lifetime: period boundaries
    # carry ±precision_days imprecision. Defaulted so clients that parsed this
    # response before the field was added still deserialise correctly.
    precision_days: int = 91


# --- Meta ---

class SourceInfo(BaseModel):
    license: str = "AGPL-3.0"
    source_url: str
    commit: str
    ephemeris_license: str = "Swiss Ephemeris AGPL-3.0 (data/ephe/)"
    # Which engine actually produced this deployment's numbers. swisseph does
    # not raise when its data files are absent -- it substitutes its built-in
    # Moshier analytical ephemeris and returns a plausible result -- so a
    # consumer cannot infer the engine from a successful call. These two fields
    # carry the retflag-derived answer (bphs_core.utils.probe_ephemeris_source)
    # to a caller that can act on it. No default: an omitted value would be
    # indistinguishable from a genuine "yes", which is the whole class of bug
    # this exists to close.
    ephe_loaded: bool
    ephemeris_source: str  # "swiss" | "moshier"
    # Which sidereal mode (ayanamsa) is actually in force on the serving thread,
    # plus the live ayanamsa value computed at ``ayanamsa_epoch`` (J2000)
    # through ``bphs_core.utils.probe_sidereal_mode`` (sharing
    # ``bphs_core.utils.ayanamsa_at_jd`` with the chart path). ``ephe_loaded``
    # proves only Swiss-vs-Moshier; a thread reverted to swisseph's built-in
    # Fagan/Bradley default (~0.883 deg off Lahiri at J2000) still reports
    # ``ephe_loaded: true``. No defaults: omitting any field must fail schema
    # validation rather than certifying an unverified sidereal frame.
    sidereal_mode: str  # "lahiri" | "fagan_bradley" | "unknown"
    ayanamsa_epoch: str  # "J2000"
    ayanamsa_deg: float = Field(..., allow_inf_nan=False)


# --- Muhurat ---

def _known_zone(value: str | None) -> str | None:
    if value is not None and not event_clock.is_known_zone(value):
        # States the constraint, never the submitted value.
        raise ValueError("event_timezone must be an IANA time zone name")
    return value


class EventPlaceFields(BaseModel):
    """Where the event is held, kept separate from where anyone was born.

    A muhurat's sunrise, Rahu Kala, chogadiya and rising sign belong to the
    event's place, and its clock times to the event's zone on each scanned date
    (bphs_core.event_clock). All three fields are given together or not at all;
    without them a scan uses the person's own coordinates and fixed offset, as
    it always has.

    Latitude limit for muhurat scans: the request schema accepts ``[-90, 90]``,
    but daily muhurat and lagna-shuddhi computations require both a real
    sunrise/sunset day frame and a complete twelve-sign rising table, which
    exists only strictly equatorward of the polar circles
    (``|latitude| < 90 - true obliquity`` across the civil/Vedic day, ~66.56 deg
    in 2026). Dates reaching the polar circle fail closed with HTTP 422
    ``muhurat_limb_error`` (``limb="sunrise"``/``"sunset"`` on polar day/night
    dates, or ``limb="panchaka"`` naming the polar-circle rising-sign edge on
    dates with a real sunrise/sunset). Equatorward of it the panchaka segments
    read the ascendant only inside the Vedic day, so the sub-circle band where
    the library's backward rising-sign search used to fail (66.56 deg on
    2026-03-20) is served.
    """
    event_latitude: float | None = Field(None, ge=-90, le=90, allow_inf_nan=False)
    event_longitude: float | None = Field(None, ge=-180, le=180, allow_inf_nan=False)
    event_timezone: Annotated[
        str | None, Field(min_length=1, max_length=64), AfterValidator(_known_zone)
    ] = None

    @model_validator(mode="after")
    def _event_place_is_whole(self):
        given = [
            v is not None
            for v in (self.event_latitude, self.event_longitude, self.event_timezone)
        ]
        if any(given) and not all(given):
            raise ValueError(
                "event_latitude, event_longitude and event_timezone are given "
                "together or not at all"
            )
        return self

    def event_coordinates(self, latitude: float, longitude: float) -> tuple[float, float]:
        """The event's coordinates, or the given fallback when none were sent."""
        if self.event_timezone is None:
            return latitude, longitude
        return self.event_latitude, self.event_longitude


class MuhurtRequest(BoundedPersonFields, EventPlaceFields):
    # Inherits the bounded name / birth_place and the ephemeris-range-checked
    # birth_date from BoundedPersonFields (see PersonalDataIn / FamilyMember), so
    # this model can no longer accept an oversized name (request/log-inflation) or
    # an out-of-range birth year that would reach the ephemeris unguarded. The
    # fields below are muhurat-specific.
    birth_time: LocalBirthTime
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    timezone_offset_hours: float = Field(ge=-12, le=14, allow_inf_nan=False)
    start_date: BoundedScanStartDate
    end_date: BoundedScanEndDate


class TimeWindow(BaseModel):
    start: str           # HH:MM (inclusive)
    # end is EXCLUSIVE: the first minute outside the qualifying window.
    # band_end is the last qualifying minute; +1 gives this exclusive boundary.
    end: str = Field(description="HH:MM exclusive end — first minute outside the window (band_end + 1)")
    label: str | None = None


class PanchakaAtInstant(BaseModel):
    """Panchaka-rahita at one instant (bphs_core/panchaka.py).

    ``remainder`` is (tithi 1-30 + vaara 1-7 from Sunday, sunrise to sunrise
    + nakshatra 1-27 + lagna 1-12) mod 9, every limb taken at the instant.
    1 Mrityu, 2 Agni, 4 Raja, 6 Chora and 8 Roga are panchakas; 0, 3, 5 and 7
    are free ("Shubha"). ``is_free`` follows from the remainder alone; the
    remainder-to-name mapping is the commonly published one and differs
    between sources, the free and not-free sets do not. Recorded as a factor:
    it is not a veto and carries no scoring weight.
    """
    remainder: int = Field(ge=0, le=8)
    name: Literal["Mrityu", "Agni", "Raja", "Chora", "Roga", "Shubha"]
    is_free: bool


class PanchakaSegment(PanchakaAtInstant):
    """One stretch of a Vedic day with a single panchaka remainder.

    ``[start_jd, end_jd)`` in UTC Julian Days. A day's segments tile its Vedic
    day exactly, from sunrise to the next sunrise, and change at every lagna,
    tithi and nakshatra boundary that changes the remainder.
    """
    start_jd: float
    end_jd: float


class MemberPanchaka(BaseModel):
    """One family member's panchaka at a joint instant (the lagna, and so the
    panchaka, belongs to that member's place)."""
    name: str
    panchaka: PanchakaAtInstant


class LagnaShuddhiAlternative(BaseModel):
    instant: str                         # "YYYY-MM-DD HH:MM"
    score: float
    score_100: int
    band: Literal["Excellent", "Good", "Fair", "Avoid"]
    window: TimeWindow | None = None     # present for solo; None for family
    # The panchaka at this instant: set by the solo scan.
    panchaka: PanchakaAtInstant | None = None
    # Each member's panchaka at this instant, in member order: set by the
    # family scan, where the lagna differs by member.
    member_panchaka: list[MemberPanchaka] | None = None


class PanchangaInfo(BaseModel):
    # The tithi and karana NAMES are recommendation-affecting (the scorer reads
    # the tithi for rikta/Amavasya and the karana for the Bhadra/Vishti veto), so
    # since 2026-08-17 this service raises rather than serving them as None. They
    # stay nullable for wire compatibility, not because null is produced here.
    tithi: str | None = None
    # End-times may be None: they are display-only refinements (zero reads in the
    # scan pipeline), so they degrade — the day is marked degraded and the limb
    # names itself in DayMuhurat.degraded_limbs — when the pyjhora call raises or
    # returns an out-of-range index.
    tithi_end: str | None = None
    # nakshatra/yogam are now computed DIRECTLY from sidereal longitudes, so in
    # practice always populated; kept nullable for the tithi/karana-failure paths.
    nakshatra: str | None = None
    nakshatra_end: str | None = None
    yogam: str | None = None
    yogam_end: str | None = None
    karana: str | None = None
    karana_end: str | None = None
    vaara: str


class PersonalBalam(BaseModel):
    tara_bala: str
    chandra_bala: str


class DayMuhurat(BaseModel):
    date: str            # YYYY-MM-DD
    sunrise: str
    sunset: str
    moonrise: str | None = None
    moonset: str | None = None
    panchanga: PanchangaInfo
    auspicious_muhurtas: list[TimeWindow]
    chogadiya: list[TimeWindow]
    inauspicious_periods: list[TimeWindow]
    amrita_periods: list[TimeWindow]
    # Panchaka-rahita across the Vedic day: segments tiling sunrise to the next
    # sunrise, cut wherever the remainder changes. Panchaka belongs to the
    # INSTANT, so there is no day-level verdict (the ``panchaka_free`` bool
    # this replaced was one reading at local noon). At or beyond the polar
    # circles (|latitude| >= 90 - true obliquity) the rising-sign sequence the
    # segments are cut from does not exist, so the day frame raises
    # ``MuhurtaLimbError(limb="panchaka")`` up front with a named polar-circle
    # message; any other failure to compute the segments raises too.
    panchaka_segments: list[PanchakaSegment]
    personal_balam: PersonalBalam | None = None
    all_muhurtas: list[TimeWindow]
    # The two veto flags below stay nullable on the wire, but are always
    # answered by this service: since the failure-mode decision of 2026-08-17 an
    # unverifiable veto raises rather than resolving to null (a null that the
    # consumer must remember to read as 'veto' is the same silent-drop shape as
    # an omitted window). ``None`` remains legal so a payload from any other
    # producer still parses, and the consumer-side fail-closed gate that treats
    # it as a veto is unchanged.
    is_eclipse_day: bool | None = None
    is_adhik_maasa: bool | None = None
    # True when the absolute-veto (Rahu/Yama/Gulika) computation failed → every
    # candidate instant for this day fails closed (the veto is unverifiable).
    # Always False from this service — those three limbs raise instead — but
    # retained on the wire, and still honoured by the scorer, for the same
    # reason as the nullable flags above.
    hard_gate_failed: bool = False
    # True when any SUPPLEMENTARY limb degraded. Derived from degraded_limbs, so
    # it can never disagree with the detail. Recommendation-affecting limbs do
    # not appear here at all: they raise, and the request fails.
    degraded: bool = False
    # Which supplementary limbs degraded, by served-field name (e.g.
    # "moonrise", "panchanga.tithi_end", "all_muhurtas",
    # "personal_balam.tara_bala"). Additive: a consumer seeing degraded=True can
    # tell WHAT it lost instead of having to diff the payload.
    degraded_limbs: list[str] = []


class MuhurtResponse(BaseModel):
    days: list[DayMuhurat]


# --- Lagna Shuddhi (electional muhurat) ---

class LagnaShuddhiRequest(BoundedPersonFields, EventPlaceFields):
    # Inherits the bounded name / birth_place / ephemeris-range birth_date from
    # BoundedPersonFields (see MuhurtRequest); the fields below are scan-specific.
    birth_time: LocalBirthTime
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    timezone_offset_hours: float = Field(ge=-12, le=14, allow_inf_nan=False)
    start_date: BoundedScanStartDate
    end_date: BoundedScanEndDate
    activity_category: ActivityCategory = "generic"
    # Lower-bounded: a sub-minute step over a 365-day range is a denial-of-service
    # vector (~31M inner-loop iterations). 60s is the default scan granularity.
    step_seconds: int = Field(60, ge=60)


class ScoreFactor(BaseModel):
    """One salient classical contributor to a sample's quality (for display)."""
    name: str
    impact: Literal["positive", "negative"]
    detail: str


class LagnaShuddhiSample(BaseModel):
    instant: str                    # YYYY-MM-DD HH:MM (local time)
    lagna_sign: str
    lagna_lord: str
    lagna_lord_house: int           # whole-sign house from lagna (0 = unknown)
    lagna_lord_dignity: str
    hora_lord: str
    chogadiya_label: str | None
    in_rahu_kala: bool
    in_yamaganda: bool
    in_gulika: bool
    in_durmuhurtam: bool
    in_varjyam: bool
    in_auspicious_muhurta: str | None   # name of muhurta if inside one
    score: float                    # 0..1
    # --- Muhurta factors (defaults keep older payloads parseable) ---
    tara_bala: str = "Unknown"
    chandra_bala: str = "Neutral"
    tithi: str | None = None
    yoga: str | None = None
    # Panchaka-rahita at this instant: always served by this service, a factor
    # and not a veto. Defaulted, like the factors above, so an older payload
    # still parses.
    panchaka: PanchakaAtInstant | None = None
    panchanga_suitable: bool = True
    # True when the day's absolute-veto (Rahu/Yama/Gulika) computation failed —
    # carried for the clearance prose (reported as 'could not be computed').
    hard_gate_failed: bool = False
    event_navamsha: str | None = None       # D9 sign of the rising lagna at the instant
    event_navamsha_suitable: bool = False
    # --- Quality band (additive; defaults keep older payloads parseable) ---
    score_100: int = 0                       # round(score * 100) — display scale
    band: Literal["Excellent", "Good", "Fair", "Avoid"] = "Fair"
    factors: list[ScoreFactor] = []          # salient classical contributors


class LagnaShuddhiResponse(BaseModel):
    best_instant: LagnaShuddhiSample | None
    best_window: TimeWindow | None          # tolerance band around best_instant
    top_samples: list[LagnaShuddhiSample]   # up to 20 best-scored samples
    clearance_summary: str | None = None    # plain-English why-this-window summary
    alternatives: list[LagnaShuddhiAlternative] = []


# --- Family (multi-person) Lagna Shuddhi ---

class FamilyMember(BoundedPersonFields):
    # latitude/longitude/timezone_offset_hours are intentionally redefined
    # here (not inherited from PersonalDataIn) -- see tests/test_coord_bounds.py
    # TestFamilyCoordBounds. name/birth_place/birth_date now come from
    # BoundedPersonFields so this model can no longer drop those bounds the
    # way it previously did (FR-MED-23 / FR-LOW-2).
    birth_time: LocalBirthTime
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    timezone_offset_hours: float = Field(ge=-12, le=14, allow_inf_nan=False)


class FamilyLagnaShuddhiRequest(RefusesConventionsSelector, EventPlaceFields):
    members: list[FamilyMember]
    start_date: BoundedScanStartDate
    end_date: BoundedScanEndDate
    activity_category: ActivityCategory = "generic"
    # See LagnaShuddhiRequest.step_seconds — lower bound guards against DoS.
    step_seconds: int = Field(60, ge=60)


class FamilyMemberSample(LagnaShuddhiSample):
    # tara_bala / chandra_bala and the other muhurta factors are inherited from
    # LagnaShuddhiSample now that single-chart scoring computes them too.
    name: str


class FamilyLagnaShuddhiResponse(BaseModel):
    instant: str | None                         # "YYYY-MM-DD HH:MM" (local: the event zone, else member[0]'s offset) | None
    best_window: TimeWindow | None              # tolerance band around instant
    score: float                                # joint min-score across members
    score_100: int = 0                          # round(score * 100) — display scale
    band: Literal["Excellent", "Good", "Fair", "Avoid"] = "Fair"   # weakest member governs
    per_member: list[FamilyMemberSample]        # per-member detail at the chosen instant
    consensus_quality: Literal["strict", "best_effort"]
    compromised_members: list[str]              # names of members with bad balam (best_effort only)
    clearance_summary: str | None = None        # plain-English why-this-window summary
    alternatives: list[LagnaShuddhiAlternative] = []


# --- Async scan jobs (CR-4: additive submit/poll variant for the scan-class
# endpoints above) ---

JobStatusLiteral = Literal["pending", "running", "done", "error"]


class JobSubmitted(BaseModel):
    """Returned immediately by a scan's async submit endpoint."""
    job_id: str
    status: JobStatusLiteral = "pending"


class LagnaShuddhiJobStatus(BaseModel):
    job_id: str
    status: JobStatusLiteral
    # Populated only once status == "done"; None while pending/running/error.
    result: LagnaShuddhiResponse | None = None
    # Populated only once status == "error"; the underlying exception's message.
    error: str | None = None


class FamilyLagnaShuddhiJobStatus(BaseModel):
    job_id: str
    status: JobStatusLiteral
    result: FamilyLagnaShuddhiResponse | None = None
    error: str | None = None


# --- Compatibility ---

_COMPAT_ORDER = (
    "Ashtakoota is scored for an ORDERED pair: person_a is the GROOM (boy) and "
    "person_b is the BRIDE (girl). Varna, Vasya, Gana and Yoni koota score "
    "differently when the two are swapped (Yoni for two animal pairs), so send "
    "them in this order."
)


class CompatRequest(RefusesConventionsSelector):
    person_a: PersonalDataIn = Field(
        description="The GROOM (boy). " + _COMPAT_ORDER)
    person_b: PersonalDataIn = Field(
        description="The BRIDE (girl). " + _COMPAT_ORDER)
    # The TENTH date input, and the one the IsoDateStr sweep missed: it is a
    # `date`, so it never matched that grep. Unbounded it reached
    # compute_dasha_overlaps, where `window_start + timedelta(days=25*365.25)`
    # runs past year 9999 and raised an uncaught OverflowError (a raw 500).
    # Optional, and stays optional — `None` still means "today".
    reference_date: BoundedReferenceDate | None = None


class KutaScore(BaseModel):
    name: str
    score: float
    max_score: float
    interpretation: str


class MangalDoshaResult(BaseModel):
    """Mangal dosha by BPHS ch. 80 vv. 47-49: ``has_dosha`` is Mars in the
    1st, 4th, 7th, 8th or 12th from the lagna; ``cancellation`` names the
    natural benefic that aspects or joins Mars, or the partner's matching
    yoga, or is empty. The verses grade nothing, so no severity is served."""
    has_dosha: bool
    cancellation: str


class DashaOverlap(BaseModel):
    start_date: str   # YYYY-MM-DD
    end_date: str     # YYYY-MM-DD
    person_a_lord: str
    person_b_lord: str
    quality: Literal["favorable", "neutral", "challenging"]


class CompatResponse(BaseModel):
    total_score: float
    max_score: float
    kutas: list[KutaScore]
    mangal_dosha_a: MangalDoshaResult
    mangal_dosha_b: MangalDoshaResult
    nakshatra_compatibility: str
    dasha_overlaps: list[DashaOverlap]
    composite_strength_notes: str


# --- Star-based compatibility: Tamil porutham (10) and Sinhala porondam (20) ---
#
# The closed enums below are DERIVED from the engine (bphs_core.porondam), so
# the wire cannot offer a variant the engine does not compute, nor a nakshatra
# or weekday it does not know.  A misspelt name is a 422, never a default.

NakshatraName = Literal[tuple(core_utils.NAKSHATRAS)]  # type: ignore[valid-type]
WeekdayName = Literal[porondam_core.WEEKDAYS]  # type: ignore[valid-type]
TamilVariantName = Literal[tuple(  # type: ignore[valid-type]
    v.value for v in porondam_core.variants_for(porondam_core.TAMIL))]
SinhalaVariantName = Literal[tuple(  # type: ignore[valid-type]
    v.value for v in porondam_core.variants_for(porondam_core.SINHALA))]
StarMatchGrade = Literal["uttama", "madhyama", "adhama", "not_assessed"]


def _variant_doc(system: str) -> str:
    lines = [f"{v.value}: {porondam_core.VARIANT_DESCRIPTIONS[v]}"
             for v in porondam_core.variants_for(system)]
    return (
        "Regional readings to apply instead of the reconciled default, by name. "
        "Empty (the default) serves the reconciled rule set. A variant of the other "
        "system, an unknown name, or two variants that answer the same question are "
        "refused with a 422. " + " | ".join(lines)
    )


class StarPositionIn(RefusesConventionsSelector):
    """A Moon star and pada read from a family record, instead of a birth."""
    model_config = ConfigDict(extra="forbid")

    nakshatra: NakshatraName
    pada: int = Field(ge=1, le=4, strict=True)
    birth_weekday: WeekdayName | None = Field(
        default=None,
        description=(
            "The weekday of the birth, the day running from sunrise to sunrise. "
            "Only the Sinhala Dina point reads it; without it (for either partner) "
            "Dina is served as not assessed."
        ),
    )


class StarMatchPersonIn(RefusesConventionsSelector):
    """Exactly one of ``birth`` (the Moon, its star, pada and the birth weekday
    are computed) or ``star`` (given directly)."""
    model_config = ConfigDict(extra="forbid")

    birth: PersonalDataIn | None = None
    star: StarPositionIn | None = None

    @model_validator(mode="after")
    def _exactly_one_form(self):
        if (self.birth is None) == (self.star is None):
            raise ValueError("give exactly one of 'birth' or 'star' for each partner")
        return self


_STAR_MATCH_ROLES = (
    "The pair is ORDERED and named: every count runs from the bride's star to the "
    "groom's, and most points change when the two are swapped."
)


class _StarMatchRequest(RefusesConventionsSelector):
    model_config = ConfigDict(extra="forbid")

    bride: StarMatchPersonIn = Field(description="The BRIDE. " + _STAR_MATCH_ROLES)
    groom: StarMatchPersonIn = Field(description="The GROOM. " + _STAR_MATCH_ROLES)

    SYSTEM: ClassVar[str]

    @model_validator(mode="after")
    def _variants_are_compatible(self):
        porondam_core.check_variants(self.SYSTEM, self.variants)
        return self


class PoruthamRequest(_StarMatchRequest):
    SYSTEM: ClassVar[str] = porondam_core.TAMIL
    variants: list[TamilVariantName] = Field(
        default_factory=list, max_length=len(porondam_core.variants_for(porondam_core.TAMIL)),
        description=_variant_doc(porondam_core.TAMIL))


class PorondamRequest(_StarMatchRequest):
    SYSTEM: ClassVar[str] = porondam_core.SINHALA
    variants: list[SinhalaVariantName] = Field(
        default_factory=list, max_length=len(porondam_core.variants_for(porondam_core.SINHALA)),
        description=_variant_doc(porondam_core.SINHALA))


class StarPositionOut(BaseModel):
    nakshatra: str
    nakshatra_number: int
    pada: int
    sign: str
    # True within one arc-minute of a star, pada or sign boundary: another
    # ayanamsa or a slightly different birth time could move the Moon across it.
    near_boundary: bool
    birth_weekday: WeekdayName | None


class StarMatchOut(BaseModel):
    key: str
    number: int
    name: str
    grade: StarMatchGrade
    # True for uttama or madhyama, False for adhama, null when not assessed.
    present: bool | None
    # True when this couple falls in a cell the sources grade differently or
    # leave ungraded; the served grade is the reconciled default.
    contested_cell: bool
    notes: list[str]


class StarMatchCounts(BaseModel):
    """Counts over the points assessed; a point not assessed is in none of them."""
    assessed: int
    not_assessed: int
    uttama: int
    madhyama: int
    adhama: int
    present: int


class ExceptionConditionOut(BaseModel):
    condition: str
    # null: the condition cannot be computed from the two stars.
    holds: bool | None


class StarMatchExceptionOut(BaseModel):
    """A classical exception (cancellation), REPORTED and never applied: it never
    changes a grade.  ``fault_present`` says whether a match it concerns is absent."""
    id: str
    applies_to: list[str]
    fault_present: bool
    conditions: list[ExceptionConditionOut]


class _StarMatchResponse(BaseModel):
    variants: list[str]
    bride: StarPositionOut
    groom: StarPositionOut
    star_count: int
    reverse_star_count: int
    sign_count: int
    matches: list[StarMatchOut]
    counts: StarMatchCounts
    exceptions: list[StarMatchExceptionOut]
    flags: list[str]


class PoruthamResponse(_StarMatchResponse):
    """The ten poruthams.  No verdict: the passing count is not decided."""
    # Dinam, Ganam, Yoni or Rasi graded adhama.
    principal_absent: list[str]
    # Nadi as an extra reported line, never counted among the ten.
    nadi: StarMatchOut


class PorondamResponse(_StarMatchResponse):
    """The twenty porondam.  No verdict: the passing count is not decided."""
    star_count_28: int
    ayusha_difference: int


# ---------------------------------------------------------------------------
# Wedding (vivaha) muhurta -- one venue, two partners (bphs_core/vivaha.py)
# ---------------------------------------------------------------------------

SignName = Literal[
    "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
    "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces",
]
_HHMM = r"^([01]\d|2[0-3]):[0-5]\d$"


class VivahaPartner(RefusesConventionsSelector):
    """One partner, by birth star and natal Moon sign (no birth data needed).
    Both partners may have the same role; the response then names them
    ``bride_1`` and ``bride_2`` (or ``groom_1`` and ``groom_2``) in request order.
    The star must lie in the sign; the natal lagna is optional and, when given,
    adds the ashtama-lagna check from it."""
    role: Literal["bride", "groom"]
    birth_nakshatra: NakshatraName
    moon_sign: SignName
    lagna_sign: SignName | None = None


class VivahaHours(RefusesConventionsSelector):
    """Allowed clock hours at the venue, [start, end). ``end`` may be 24:00."""
    start: str = Field(pattern=_HHMM)
    end: str = Field(pattern=r"^(([01]\d|2[0-3]):[0-5]\d|24:00)$")


class VivahaVariants(RefusesConventionsSelector):
    """Every rule the sources disagree on, by its disagreement id. ``profile`` (and
    null for the buffer) is the profile's documented default; each other value is a
    named reading. The response's ``selectors`` names the reading in force."""
    limb_reference: Literal["instant", "sunrise"] = Field(
        "instant", description="D1: panchanga limbs at the instant, or at sunrise")
    rikta: Literal["profile", "veto", "penalty"] = Field(
        "profile", description="D2: Rikta tithis")
    solar_months: Literal[
        "profile", "north", "tamil", "north_open_libra", "kona", "kona_open_gemini",
    ] = Field(
        "profile",
        description=("D3: the closed solar months. north: Cancer to Libra, Sagittarius, Pisces; "
                     "north_open_libra: the same with Libra open; tamil: Cancer, Virgo, "
                     "Sagittarius; kona: Gemini, Virgo, Sagittarius, Pisces; kona_open_gemini: "
                     "the same with Gemini open"))
    purnima: Literal["profile", "veto", "allow"] = Field(
        "profile", description="D4: Purnima (vetoed by the sinhala profile)")
    tuesday: Literal["profile", "veto", "penalty"] = Field(
        "profile", description="D5: Tuesday")
    ashtami_navami: Literal["profile", "veto", "penalty"] = Field(
        "profile", description="D6: Ashtami/Navami (vetoed by the tamil profiles)")
    moderate_nakshatras: Literal["veto", "allow", "allow_seven"] = Field(
        "veto", description=("D7: allow admits Ashwini, Chitra, Shravana and Dhanishta; "
                             "allow_seven also Punarvasu, Pushya and Shatabhisha"))
    combustion_buffer_days: int | None = Field(
        None, ge=0, le=15,
        description=("D8: days either side of Venus/Jupiter combustion; null is the profile's "
                     "(3 for north, 0 otherwise)"))
    eclipse_vedha: Literal["penalty", "veto", "off"] = Field(
        "penalty", description="D9: an eclipse within 3 days")
    vishti: Literal["all", "residence"] = Field(
        "all", description="D10: veto all Vishti, or only Bhadra on earth")
    guard_minutes: int = Field(
        2, ge=0, le=10,
        description=("D11: minutes of real time either side of every veto that it also "
                     "vetoes. With 0 a served minute may touch a veto, never overlap one"))
    panchaka: Literal["profile", "veto_mrityu_roga", "penalty", "off", "veto_solar_mrityu"] = Field(
        "profile",
        description=("D12: panchaka. veto_solar_mrityu is the northern reckoning by the Sun's "
                     "degree, which bars Mrityu alone; the others weigh panchaka-rahita"))
    allowed_hours: VivahaHours | None = Field(
        None, description="D13: allowed clock hours (profile default when absent)")
    house_rule: Literal["profile", "relaxed", "strict", "eighth_empty"] = Field(
        "profile", description=("D15: benefics in the 7th/8th: both penalised, both vetoed, or "
                                "only the 8th vetoed"))
    janma_tara: Literal["profile", "penalty", "veto", "veto_groom"] = Field(
        "profile", description=("D16: Janma tara; veto_groom bars it for the groom, but for the "
                                "10th star"))
    chandra_259: Literal["paksha", "neutral"] = Field(
        "paksha", description="D17: chandra bala 2/5/9")
    dhanu_lagna: Literal["whole", "first_half"] = Field(
        "whole", description="D18: Sagittarius lagna class")
    lagna_list: Literal["standard", "alternate"] = Field(
        "standard", description="D19: which best-lagna list applies")
    chaturmas_end: Literal["dwadashi_sunrise", "ekadashi_sunrise", "ekadashi_instant"] = Field(
        "dwadashi_sunrise",
        description=("D20 (north profile): Chaturmas ends at the first sunrise in Kartika "
                     "Shukla Dwadashi or later, at the first in Ekadashi or later, or at "
                     "the instant Ekadashi begins"))
    durmuhurtam_saturday: Literal["both", "first_two", "third"] = Field(
        "both",
        description=("D21: Saturday's Durmuhurtam is the first two of the day's fifteen "
                     "muhurtas, or the third (the one the day panel serves), or both"))
    weekday_tithi: Literal["profile", "veto", "veto_unless_benefic", "penalty"] = Field(
        "profile", description=("D22: the Dagdha and Hutashana doshas; veto_unless_benefic lets "
                                "Jupiter, Venus or Mercury in an angle or trine cancel them"))
    day_windows: Literal["profile", "veto", "score_gulika", "penalty"] = Field(
        "profile", description=("D23: Rahu kalam, Yamagandam, Gulika kalam, Durmuhurtam and "
                                "Varjyam: vetoed, vetoed but for Gulika, or penalised"))
    combustion: Literal["profile", "orb", "rising_setting", "penalty", "narrow_orb"] = Field(
        "profile", description=("D24: Venus or Jupiter near the Sun: vetoed within an orb, vetoed "
                                "between the star's own setting and rising at the venue, "
                                "penalised within the orb, or vetoed within a narrower one "
                                "(6.5 degrees for Venus)"))
    adhika_masa: Literal["profile", "veto", "penalty"] = Field(
        "profile", description="D25: the extra (Adhika) lunar month")
    partner_bala: Literal["profile", "both", "either", "moon_8th_only"] = Field(
        "profile", description=("D26: each partner needs both tara and chandra bala, or either, or "
                                "a good tara and a Moon outside the 8th"))
    tara_repeats: Literal["profile", "all", "first_only"] = Field(
        "profile", description=("D27: the bad taras are vetoed in all three cycles of nine stars, "
                                "or in the first and penalised after"))
    malefics_in_8: Literal["profile", "all", "mars_nodes_scored", "mars_rahu", "mars_only"] = Field(
        "profile", description=("D28: which malefics in the 8th veto: all; Mars, with Rahu and "
                                "Ketu penalised; Mars and Rahu; Mars alone"))
    kartari: Literal["profile", "any", "any_unless_benefic", "directional", "penalty"] = Field(
        "profile", description=("D29: malefics either side of the lagna or the 7th: always vetoed; "
                                "vetoed unless a benefic cancels; vetoed only where the 12th's "
                                "moves forward and the 2nd's backward; or penalised"))
    lagna_faults: Literal["profile", "standard", "extended"] = Field(
        "profile", description=("D30: extended also vetoes Saturn in the 12th, Mars in the 10th, "
                                "Venus in the 3rd, the lagna lord in the 6th or 8th and the Moon "
                                "in the lagna"))
    fault_exceptions: Literal["profile", "off", "on"] = Field(
        "profile", description=("D31: a weakened Mars in the 8th, Venus in the 6th or Moon in the "
                                "6th/8th/12th, and an ashtama lagna of friendly lords, are "
                                "penalised instead of vetoed"))
    lagna_sign: Literal["profile", "veto", "penalty"] = Field(
        "profile", description="D32: a lagna and navamsa both in the avoided class")
    navamsa_rule: Literal["profile", "class", "verse_84"] = Field(
        "profile", description=("D33: verse_84 vetoes every navamsa but Gemini, Virgo, Libra, "
                                "Sagittarius and Pisces"))
    malefic_in_lagna: Literal["profile", "veto", "penalty"] = Field(
        "profile", description="D34: a malefic in the lagna")


class VivahaMuhurtaRequest(RefusesConventionsSelector):
    """A wedding muhurta scan: one venue (coordinates and IANA zone), a range of
    the venue's civil dates, and both partners."""
    venue_latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    venue_longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    venue_timezone: Annotated[str, Field(min_length=1, max_length=64), AfterValidator(_known_zone)]
    start_date: BoundedScanStartDate
    end_date: BoundedScanEndDate
    partners: list[VivahaPartner] = Field(min_length=2, max_length=2)
    profile: Literal["sinhala", "tamil", "tamil_jaffna", "north"] = Field(
        "sinhala", description=("The tradition. tamil is Tamil Nadu practice, tamil_jaffna the "
                                "Jaffna almanac's, north the North Indian"))
    variants: VivahaVariants = Field(default_factory=VivahaVariants)
    step_seconds: int = Field(
        60, ge=60, le=3600, multiple_of=60,
        description=("Sampling step, in whole minutes up to an hour. The first and "
                     "the last allowed minute are always sampled. Every minute "
                     "between the samples either side of a sample that clears the "
                     "panchanga is evaluated, so served window edges are "
                     "minute-exact at any step."))


class VivahaAdjustment(BaseModel):
    rule: str
    delta: int
    detail: str
    disagreement: str | None = None


class VivahaWindow(BaseModel):
    """Consecutive clean minutes of one venue date sharing one rasi lagna, none
    scoring below 50. Times are venue clock HH:MM; ``end`` and ``core_end`` are
    exclusive, and ``24:00`` when the window reaches the end of the date."""
    date: str
    start: str
    end: str
    core_start: str
    core_end: str
    core_minutes: int
    lagna: str
    navamsa: str
    core_score: int
    min_score: int
    band: Literal["Excellent", "Good", "Fair"]
    adjustments: list[VivahaAdjustment]
    limbs: dict[str, str | int]


class VivahaReason(BaseModel):
    rule: str
    minutes: int


class VivahaUncleanDate(BaseModel):
    """A date whose panchanga passes at some minute but whose lagna never does."""
    date: str
    status: Literal["panchanga_pure_lagna_not_clean"]
    band_cap: Literal["Fair"]
    panchanga_pure_minutes: int
    reasons: list[VivahaReason]
    nearest_clean_dates: list[str]


class VivahaRuleNotApplied(BaseModel):
    rule: str
    reason: str


class VivahaDisputedRule(BaseModel):
    """A point the profile's own sources leave open: the reading in force, the other
    values its selector takes, and why it is open."""
    rule: str
    disagreement: str | None = Field(
        description="the disagreement id of its variant; null for a rule no variant moves")
    selector: str | None
    in_force: str | int | list[int]
    alternatives: list[str]
    reason: str


class VivahaMuhurtaResponse(BaseModel):
    windows: list[VivahaWindow]
    clean_window_count: int
    lagna_not_clean_dates: list[VivahaUncleanDate]
    profile: Literal["sinhala", "tamil", "tamil_jaffna", "north"]
    selectors: dict[str, str | int | bool | list[int]]
    disputed_rules: list[VivahaDisputedRule]
    rules_not_applied: list[VivahaRuleNotApplied]
