"""Per-limb failure-mode contract for ``compute_muhurat_for_day``.

Project decision, 2026-08-17: **a limb failure that can change WHICH time is
recommended must RAISE (fail loud); only genuinely supplementary limbs may
degrade, and then only behind an explicit per-limb flag.**

The module used to answer every limb failure the same way — a log line plus a
default, a dropped window, or a ``None`` — so a day assembled from a broken
frame was indistinguishable on the wire from a day assembled from a good one.
Two properties close that, and this file is their contract:

* Every limb whose failure moves the recommendation raises
  :class:`~bphs_core.muhurat.MuhurtaLimbError`, which names the limb.
* Every remaining limb degrades **visibly**: the served field falls back to its
  documented sentinel, the limb's own name is appended to ``degraded_limbs``,
  and the summary ``degraded`` flag is derived from that list, so the two can
  never disagree.

Why the split is drawn where it is — measured against the scan pipeline, not
assumed. ``bphs_core/lagna_shuddhi.py`` builds the entire candidate-minute set
for a day from ``auspicious_muhurtas`` + the favourable ``chogadiya`` windows
(``_candidate_minutes``); it hard-excludes on the Rahu/Yamaganda/Gulika windows
and, per activity, on Durmuhurtam/Varjyam, the Vishti karana, the eclipse flag
and the adhika-maasa flag; it scores on the tithi/yoga and derives the hora lord
and vaara from the served ``sunrise``/``date``. (The tithi, karana and yoga it
reads are evaluated at the candidate instant, not taken from the day's names;
the day's tithi/karana NAMES still raise because they ARE the served day
panchanga.) A limb feeding any of those decides which minute is recommended, and a dropped window or a ``None`` there does not make
the engine cautious — it silently deletes a veto or a candidate. The limbs with
**zero** reads anywhere in the scan pipeline (moonrise, moonset, the four
end-times, the amrita windows, the 30-muhurta table, the personal balam strings)
are the ones that may degrade. (The wedding scan reads the 30-muhurta table for
Saturday's Durmuhurtam, and raises for itself when it is empty: pinned in
tests/test_vivaha_edges.py.)

``TestEveryDrikLimbIsClassified`` is the guard on the split itself: it discovers
the ``drik`` entry points by PARSING the module (not grepping it), requires each
one to carry a recorded classification, and drives each to failure to confirm
the recorded outcome is the one that actually happens. A limb added later
without a classification fails here rather than shipping silent.
"""
import ast
import datetime as dt
import hashlib
import json
import logging
import pathlib

import pytest
import swisseph as swe

from bphs_core import eclipses, panchaka, utils
from bphs_core import muhurat as m

PLACE = utils.make_place("Sample City", 7.0, 80.0, 5.5)
TARGET = dt.date(2026, 5, 26)

# A latitude/date where the Sun neither rises nor sets. See
# TestDayFrameSentinelIsNotAClock for what the library returns here.
POLAR_PLACE = utils.make_place("Polar Sample", 78.0, 15.0, 1.0)
POLAR_DATE = dt.date(2026, 6, 21)


def _raise(*_a, **_k):
    raise RuntimeError("ephemeris unavailable")


# Several ``drik`` entry points call one another INTERNALLY — re-measured on the
# pinned pyjhora 4.8.7: the body of ``drik.karana`` calls ``drik.tithi``. (The
# body of ``drik.varjyam`` calls ``drik.nakshatra``, but this module calls
# neither any more: the nakshatra span, the Varjyam and Amrita windows and every
# panchanga end time are solved from the ephemeris here, and their failure
# modes are pinned by TestSolvedLimbsFailClosed below.) The relationship is unchanged
# from 4.8.6. It is recorded as a caller/callee pair rather than as a location in
# the vendored file, because on that bump the relationship held while the
# locations moved — so the pair is what survives a bump, and the pair is what is
# re-read on the next one. A permanently
# patched function therefore does not simulate "this limb failed"; it simulates
# "the library is broken", and the failure surfaces on a DIFFERENT limb than the
# one under test (patching ``karana``'s internal ``tithi`` to raise forever
# fails the tithi NAME, which raises, before the karana is reached).
#
# ``compute_muhurat_for_day`` calls each limb exactly once, in the order the
# module documents, so sabotaging only the FIRST call targets precisely the limb
# that owns it and leaves every later internal call intact.

def _fail_first(real):
    """Raise on the first call, delegate to *real* thereafter."""
    calls = {"n": 0}

    def wrapped(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("ephemeris unavailable")
        return real(*a, **k)

    return wrapped


def _stub_first(real, value):
    """Return *value* on the first call, delegate to *real* thereafter."""
    calls = {"n": 0}

    def wrapped(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            return value
        return real(*a, **k)

    return wrapped


def _patch_first_failure(monkeypatch, attr):
    monkeypatch.setattr(m.drik, attr, _fail_first(getattr(m.drik, attr)))


def _fail_nth(real, n):
    """Raise on the *n*-th call (1-based), delegate to *real* otherwise."""
    calls = {"n": 0}

    def wrapped(*a, **k):
        calls["n"] += 1
        if calls["n"] == n:
            raise RuntimeError("ephemeris unavailable")
        return real(*a, **k)

    return wrapped


RAISE = "raise"
DEGRADE = "degrade"

# The recorded classification, keyed by the ``drik`` entry point the limb calls.
#
#   RAISE   -> (RAISE, <MuhurtaLimbError.limb>)
#   DEGRADE -> (DEGRADE, <token appended to degraded_limbs>)
LIMB_CLASSIFICATION: dict[str, tuple[str, str]] = {
    # --- the day frame: everything else is measured from it ---
    "sunrise": (RAISE, "sunrise"),
    "sunset": (RAISE, "sunset"),
    # --- primary panchanga limbs the scorer reads by NAME ---
    "tithi": (RAISE, "tithi"),
    "karana": (RAISE, "karana"),
    # --- candidate-window sources: _candidate_minutes is built from these ---
    # (Vijaya Muhurtha is derived directly from the required sunrise/sunset day
    # frame as the 11th of the 15 day muhurtas, so it has no separate drik call.)
    "abhijit_muhurta": (RAISE, "abhijit_muhurta"),
    "brahma_muhurtha": (RAISE, "brahma_muhurtha"),
    "godhuli_muhurtha": (RAISE, "godhuli_muhurtha"),
    "nishita_muhurtha": (RAISE, "nishita_muhurtha"),
    "gauri_choghadiya": (RAISE, "chogadiya"),
    # --- absolute classical vetoes ---
    "raahu_kaalam": (RAISE, "rahu_kaalam"),
    "yamaganda_kaalam": (RAISE, "yamaganda_kaalam"),
    "gulikai_kaalam": (RAISE, "gulikai_kaalam"),
    # --- per-activity vetoes: a dropped window silently clears the veto ---
    "durmuhurtam": (RAISE, "durmuhurtam"),
    # --- supplementary: zero reads in the lagna-shuddhi pipeline ---
    "moonrise": (DEGRADE, "moonrise"),
    "moonset": (DEGRADE, "moonset"),
    "muhurthas": (DEGRADE, "all_muhurtas"),
}

# The limbs this module SOLVES from the ephemeris or delegates to dedicated
# modules rather than calling ``drik`` directly (so the AST sweep above cannot
# see them). The panchaka segments are solved in bphs_core/panchaka.py: their
# failure RAISES with limb "panchaka", pinned in tests/test_panchaka.py and in
# ``TestUnverifiableVetoesRaise`` below. The eclipse check delegates to
# bphs_core/eclipses.py (``visible_between``): its failure RAISES with limb
# "eclipse", pinned in the same class. So is the Adhika flag, read from the two
# new moons round the date's noon (``lunation``): its failure RAISES with limb
# "adhik_maasa", pinned in the same class. ``compute_muhurat_for_day``
# calls ``_limb_end_hours`` once per panchanga end time, in this order, and
# ``_nakshatra_spans_for_day`` (via ``nakshatra_span``) for the Vedic day's
# Varjyam and Amrita windows.
SOLVED_END_TIMES = (
    "panchanga.tithi_end", "panchanga.nakshatra_end",
    "panchanga.yogam_end", "panchanga.karana_end",
)

# ``drik`` attributes the module touches that are not limb computations: the
# Place type used in annotations and the ayanamsa setter. Asserted to be present
# below, so a stale exclusion cannot quietly shrink the swept set.
NON_LIMB_DRIK_ATTRS = {"Place", "set_ayanamsa_mode"}


def _drik_attrs_used() -> set[str]:
    """Every ``drik.<attr>`` the muhurat module references, by PARSING it.

    A regex over the source would be defeated by the attribute names that appear
    inside this module's (extensive) comments and docstrings; the AST sees only
    real attribute accesses.
    """
    tree = ast.parse(pathlib.Path(m.__file__).read_text(encoding="utf-8"))
    return {
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "drik"
    }


# ---------------------------------------------------------------------------
# The classification is complete, and it is the one that actually happens
# ---------------------------------------------------------------------------

class TestEveryDrikLimbIsClassified:
    def test_exclusions_are_real(self):
        """A name excluded from the sweep must actually be used by the module."""
        used = _drik_attrs_used()
        assert NON_LIMB_DRIK_ATTRS <= used, (
            f"stale exclusion(s): {NON_LIMB_DRIK_ATTRS - used}"
        )

    def test_every_limb_carries_a_classification(self):
        """A new ``drik`` limb with no recorded failure mode fails here.

        Floors what it compared: 'no unclassified limbs' is vacuously true of an
        empty discovery.
        """
        used = _drik_attrs_used() - NON_LIMB_DRIK_ATTRS
        # 16 since panchaka moved to bphs_core/panchaka.py, Adhika moved to
        # lunar_month_at, and eclipse visibility moved to bphs_core/eclipses.py.
        assert len(used) >= 16, f"AST discovery found only {len(used)} limbs"
        assert used == set(LIMB_CLASSIFICATION), (
            f"unclassified: {used - set(LIMB_CLASSIFICATION)}; "
            f"stale: {set(LIMB_CLASSIFICATION) - used}"
        )

    @pytest.mark.parametrize(
        "attr", sorted(k for k, v in LIMB_CLASSIFICATION.items() if v[0] == RAISE)
    )
    def test_recommendation_affecting_limb_raises(self, monkeypatch, attr):
        expected_limb = LIMB_CLASSIFICATION[attr][1]
        _patch_first_failure(monkeypatch, attr)
        with pytest.raises(m.MuhurtaLimbError) as exc:
            m.compute_muhurat_for_day(PLACE, TARGET)
        assert exc.value.limb == expected_limb
        # The message must name the limb — a caller reading only str(exc) has to
        # be able to tell WHICH limb failed.
        assert expected_limb in str(exc.value)
        # The original failure is preserved for diagnosis, never discarded.
        assert isinstance(exc.value.__cause__, RuntimeError)

    @pytest.mark.parametrize(
        "attr", sorted(k for k, v in LIMB_CLASSIFICATION.items() if v[0] == DEGRADE)
    )
    def test_supplementary_limb_degrades_with_an_explicit_flag(
        self, monkeypatch, attr
    ):
        expected_token = LIMB_CLASSIFICATION[attr][1]
        _patch_first_failure(monkeypatch, attr)
        out = m.compute_muhurat_for_day(PLACE, TARGET)
        assert out["degraded"] is True
        assert expected_token in out["degraded_limbs"], (
            f"{attr} degraded without naming itself: {out['degraded_limbs']}"
        )


class TestSolvedLimbsFailClosed:
    """The limbs solved from the ephemeris carry the same classification as
    the ``drik`` limbs they replaced: the Varjyam veto RAISES, each panchanga
    end time DEGRADES naming itself."""

    def test_the_nakshatra_span_raises_as_the_varjyam_limb(self, monkeypatch):
        monkeypatch.setattr(m, "nakshatra_span", _fail_first(m.nakshatra_span))
        with pytest.raises(m.MuhurtaLimbError) as exc:
            m.compute_muhurat_for_day(PLACE, TARGET)
        assert exc.value.limb == "varjyam"
        assert isinstance(exc.value.__cause__, RuntimeError)

    @pytest.mark.parametrize("n", range(1, len(SOLVED_END_TIMES) + 1))
    def test_each_solved_end_time_degrades_naming_itself(self, monkeypatch, n):
        monkeypatch.setattr(m, "_limb_end_hours", _fail_nth(m._limb_end_hours, n))
        out = m.compute_muhurat_for_day(PLACE, TARGET)
        token = SOLVED_END_TIMES[n - 1]
        assert out["degraded_limbs"] == [token]
        assert out["panchanga"][token.split(".")[1]] is None
        # The names are untouched.
        for name in ("tithi", "nakshatra", "yogam", "karana"):
            assert out["panchanga"][name]

    def test_an_unsolvable_bracket_raises_rather_than_guessing(self):
        """A bracket that does not hold the crossing is refused, never bisected
        into a plausible-looking instant."""
        with pytest.raises(ValueError, match="no crossing"):
            m._solve_crossing(lambda jd: 10.0, 20.0, 2461000.0, 2461001.0)


# ---------------------------------------------------------------------------
# The day frame
# ---------------------------------------------------------------------------

class TestDayFrameSentinelIsNotAClock:
    """A no-rise/no-set day must not be served as a clock time.

    ``drik.sunrise``/``sunset`` do NOT raise where the Sun neither rises nor
    sets — they return a large negative sentinel (measured across |lat| 67..89 x
    3 longitudes x 10 dates: 372 of 600 samples out of range, every one in
    [-59073516.0, -59064996.0]; the other 228 were real events). ``fh % 24``
    turns that sentinel into a plausible wall-clock string, so the pre-decision
    code served Svalbard 2026-06-21 as sunrise 13:00 / sunset 13:00 with
    ``degraded: False``, ``hard_gate_failed: False``, 30 muhurtas, 16 chogadiya
    windows and three zero-width absolute-veto windows — a complete, clean-
    looking recommendation built on a frame that does not exist.

    The exception handler could never have caught it: nothing raised.
    """

    def test_polar_day_raises_naming_the_edge(self):
        with pytest.raises(m.MuhurtaLimbError) as exc:
            m.compute_muhurat_for_day(POLAR_PLACE, POLAR_DATE)
        assert exc.value.limb == "sunrise"
        # The edge is named, so the failure is diagnosable rather than generic.
        assert "rise" in str(exc.value).lower()

    def test_ordinary_day_is_unaffected(self):
        """The bound must not reject legitimate events.

        Measured over 5980 rise/set samples (lat -66..66 step 6, 5 longitudes,
        13 dates): min 0.0033 h, max 26.0241 h, none outside [0, 48). Events
        after local midnight legitimately exceed 24, which is why the bound is
        one full wrap wide and not [0, 24).
        """
        out = m.compute_muhurat_for_day(PLACE, TARGET)
        assert out["degraded"] is False
        assert out["degraded_limbs"] == []
        assert len(out["sunrise"]) == 5 and len(out["sunset"]) == 5

    def test_out_of_range_sunrise_hours_raise(self, monkeypatch):
        """The sentinel is rejected by VALUE, not by which function produced it."""
        real = m.drik.sunrise
        monkeypatch.setattr(m.drik, "sunrise", _stub_first(real, [-59069099.0, "", 0.0]))
        with pytest.raises(m.MuhurtaLimbError) as exc:
            m.compute_muhurat_for_day(PLACE, TARGET)
        assert exc.value.limb == "sunrise"

    def test_out_of_range_next_sunrise_hours_raise(self, monkeypatch):
        """A polar sentinel on tomorrow's sunrise (``jd + 1``, which closes
        the Vedic day for Varjyam/Amrita and Tuesday's night Durmuhurtam) must
        fail closed as the ``sunrise`` limb rather than silently serving 0
        Varjyam and 0 Amrita windows."""
        real = m.drik.sunrise
        expected_jd = m.swe.julday(TARGET.year, TARGET.month, TARGET.day, 12.0)
        expected_next_jd = expected_jd + 1.0
        seen: list[float] = []
        stubbed = False

        def stub_next_sunrise(jd_arg, *a, **k):
            nonlocal stubbed
            seen.append(jd_arg)
            if not stubbed and jd_arg == expected_next_jd:
                stubbed = True
                return [-59069099.0, "", 0.0]
            return real(jd_arg, *a, **k)

        monkeypatch.setattr(m.drik, "sunrise", stub_next_sunrise)
        with pytest.raises(m.MuhurtaLimbError) as exc:
            m.compute_muhurat_for_day(PLACE, TARGET)
        assert stubbed is True
        assert seen == [expected_jd, expected_next_jd]
        assert exc.value.limb == "sunrise"
        assert isinstance(exc.value.__cause__, ValueError)

    def test_out_of_range_moon_hours_degrade(self, monkeypatch):
        """The same sentinel on a supplementary limb degrades instead."""
        real = m.drik.moonrise
        monkeypatch.setattr(m.drik, "moonrise", _stub_first(real, [-59069099.0, "", 0.0]))
        out = m.compute_muhurat_for_day(PLACE, TARGET)
        assert out["moonrise"] is None
        assert "moonrise" in out["degraded_limbs"]


# ---------------------------------------------------------------------------
# Value vs end-time: one call, two failure modes
# ---------------------------------------------------------------------------

class TestValueAndEndTimeAreClassifiedSeparately:
    """``drik.tithi``/``karana`` yield both a NAME and an END TIME.

    The name is a primary limb of the recommendation (the scorer reads the tithi
    name for rikta/amavasya and the karana name for the Vishti veto); the end
    time has zero reads anywhere in the pipeline. So the same call carries two
    different failure modes, and they are handled separately rather than both
    collapsing to a degraded day.
    """

    def test_tithi_end_alone_degrades(self, monkeypatch):
        # The end cannot be solved: the NAME survives.
        monkeypatch.setattr(m, "_limb_end_hours", _fail_nth(m._limb_end_hours, 1))
        out = m.compute_muhurat_for_day(PLACE, TARGET)
        assert out["panchanga"]["tithi"] is not None
        assert out["panchanga"]["tithi_end"] is None
        assert "panchanga.tithi_end" in out["degraded_limbs"]

    def test_karana_end_alone_degrades(self, monkeypatch):
        monkeypatch.setattr(m, "_limb_end_hours", _fail_nth(m._limb_end_hours, 4))
        out = m.compute_muhurat_for_day(PLACE, TARGET)
        assert out["panchanga"]["karana"] is not None
        assert out["panchanga"]["karana_end"] is None
        assert "panchanga.karana_end" in out["degraded_limbs"]

    def test_tithi_name_failure_raises(self, monkeypatch):
        """An out-of-range index is a NAME failure, not an end-time failure."""
        monkeypatch.setattr(m.drik, "tithi", _stub_first(m.drik.tithi, (99, 0.0, 7.5)))
        with pytest.raises(m.MuhurtaLimbError) as exc:
            m.compute_muhurat_for_day(PLACE, TARGET)
        assert exc.value.limb == "tithi"

    def test_nakshatra_name_survives_an_end_time_failure(self, monkeypatch):
        """The nakshatra/yoga NAMES come from the longitudes, and their end
        times are solved separately, so only the end-times can degrade."""
        real = m._limb_end_hours
        monkeypatch.setattr(m, "_limb_end_hours", _fail_nth(_fail_nth(real, 2), 3))
        out = m.compute_muhurat_for_day(PLACE, TARGET)
        assert out["panchanga"]["nakshatra"] in utils.NAKSHATRAS
        assert out["panchanga"]["yogam"] in m.YOGAS
        assert out["panchanga"]["nakshatra_end"] is None
        assert out["panchanga"]["yogam_end"] is None
        assert {"panchanga.nakshatra_end", "panchanga.yogam_end"} <= set(
            out["degraded_limbs"]
        )


# ---------------------------------------------------------------------------
# Personal balam: 'Unknown' stays, but stops being silent
# ---------------------------------------------------------------------------

class TestPersonalBalamDegradesExplicitly:
    """'Unknown' is a VISIBLE degradation downstream (penalty + band cap at
    Fair), so the limb keeps degrading — but it used to do so with no log line
    and no flag at all, which is the half this decision changes."""

    def test_bad_birth_nakshatra_names_the_limb(self):
        out = m.compute_muhurat_for_day(
            PLACE, TARGET,
            birth_nakshatra="NotANakshatra", birth_moon_sign="Taurus",
        )
        assert out["personal_balam"]["tara_bala"] == "Unknown"
        assert "personal_balam.tara_bala" in out["degraded_limbs"]
        assert out["degraded"] is True

    def test_bad_birth_moon_sign_names_the_limb(self):
        out = m.compute_muhurat_for_day(
            PLACE, TARGET,
            birth_nakshatra="Rohini", birth_moon_sign="NotASign",
        )
        assert out["personal_balam"]["chandra_bala"] == "Unknown"
        assert "personal_balam.chandra_bala" in out["degraded_limbs"]


# ---------------------------------------------------------------------------
# The summary flag and the per-limb list cannot disagree
# ---------------------------------------------------------------------------

class TestDegradedFlagIsDerived:
    def test_clean_day_has_neither(self):
        out = m.compute_muhurat_for_day(PLACE, TARGET)
        assert out["degraded"] is False
        assert out["degraded_limbs"] == []

    @pytest.mark.parametrize(
        "attr", sorted(k for k, v in LIMB_CLASSIFICATION.items() if v[0] == DEGRADE)
    )
    def test_flag_equals_list_emptiness(self, monkeypatch, attr):
        """``degraded`` is DERIVED from ``degraded_limbs`` — a limb that sets one
        without the other cannot exist."""
        _patch_first_failure(monkeypatch, attr)
        out = m.compute_muhurat_for_day(PLACE, TARGET)
        assert out["degraded"] == bool(out["degraded_limbs"])

    @pytest.mark.parametrize("n", range(1, len(SOLVED_END_TIMES) + 1))
    def test_flag_equals_list_emptiness_for_a_solved_end(self, monkeypatch, n):
        monkeypatch.setattr(m, "_limb_end_hours", _fail_nth(m._limb_end_hours, n))
        out = m.compute_muhurat_for_day(PLACE, TARGET)
        assert out["degraded"] is True
        assert out["degraded_limbs"] == [SOLVED_END_TIMES[n - 1]]

    def test_limbs_are_reported_once_each(self, monkeypatch):
        _patch_first_failure(monkeypatch, "moonrise")
        _patch_first_failure(monkeypatch, "moonset")
        out = m.compute_muhurat_for_day(PLACE, TARGET)
        limbs = out["degraded_limbs"]
        assert sorted(limbs) == sorted(set(limbs))
        assert {"moonrise", "moonset"} <= set(limbs)


# ---------------------------------------------------------------------------
# The vetoes that used to resolve to None now cannot
# ---------------------------------------------------------------------------

class TestUnverifiableVetoesRaise:
    """``is_eclipse_day`` / ``is_adhik_maasa`` (and the ``panchaka_free`` flag
    since replaced by per-instant panchaka segments) used to carry ``None`` for
    'could not be computed'. Downstream, ``None`` vetoes — which
    means an unverifiable limb silently DELETED candidate days from the scan
    while the response looked well formed. The flags stay nullable on the wire
    (the consumer-side fail-closed guard is still the right behaviour for a
    payload that carries one), but this producer no longer emits ``None``."""

    @pytest.mark.parametrize("finder", ["next_solar_eclipse", "next_lunar_eclipse"])
    def test_eclipse_finder_failure_raises(self, monkeypatch, finder):
        _patch_first_failure(monkeypatch, finder)
        with pytest.raises(m.MuhurtaLimbError) as exc:
            m.compute_muhurat_for_day(PLACE, TARGET)
        assert exc.value.limb == "eclipse"
        assert "eclipse" in str(exc.value)
        assert isinstance(exc.value.__cause__, RuntimeError)

    def test_eclipse_visible_between_failure_raises(self, monkeypatch):
        monkeypatch.setattr(eclipses, "visible_between", _raise)
        with pytest.raises(m.MuhurtaLimbError) as exc:
            m.compute_muhurat_for_day(PLACE, TARGET)
        assert exc.value.limb == "eclipse"
        assert isinstance(exc.value.__cause__, RuntimeError)

    def test_adhik_maasa_failure_raises(self, monkeypatch):
        monkeypatch.setattr(m, "lunation", _fail_first(m.lunation))
        with pytest.raises(m.MuhurtaLimbError) as exc:
            m.compute_muhurat_for_day(PLACE, TARGET)
        assert exc.value.limb == "adhik_maasa"

    def test_panchaka_failure_raises(self, monkeypatch):
        """The panchaka segments read the lagna through utils.sidereal_houses;
        a failure there (after the polar probe has passed) raises the limb."""
        real = utils.sidereal_houses
        calls = {"n": 0}

        def fail_after_the_polar_probe(*a, **k):
            calls["n"] += 1
            if calls["n"] > len(m._RISING_SIGN_PROBE_FRACTIONS):
                raise RuntimeError("ephemeris unavailable")
            return real(*a, **k)

        monkeypatch.setattr(utils, "sidereal_houses", fail_after_the_polar_probe)
        with pytest.raises(m.MuhurtaLimbError) as exc:
            m.compute_muhurat_for_day(PLACE, TARGET)
        assert exc.value.limb == "panchaka"
        assert isinstance(exc.value.__cause__, RuntimeError)

    def test_clean_day_resolves_every_veto_to_a_bool(self):
        out = m.compute_muhurat_for_day(PLACE, TARGET)
        assert out["is_eclipse_day"] in (True, False)
        assert out["is_adhik_maasa"] in (True, False)
        assert "panchaka_free" not in out
        assert out["panchaka_segments"]


# ---------------------------------------------------------------------------
# The error type itself
# ---------------------------------------------------------------------------

class TestMuhurtaLimbError:
    def test_carries_the_limb_and_the_date(self):
        err = m.MuhurtaLimbError("sunrise", dt.date(2026, 5, 26), "hint text")
        assert err.limb == "sunrise"
        assert "sunrise" in str(err)
        assert "2026-05-26" in str(err)
        assert "hint text" in str(err)

    def test_is_not_swallowed_by_a_bare_handler_upstream(self, monkeypatch):
        """A limb that raises must not be re-wrapped by a later guard into a
        degraded day — the raise has to leave the function."""
        _patch_first_failure(monkeypatch, "raahu_kaalam")
        with pytest.raises(m.MuhurtaLimbError):
            m.compute_muhurat_for_day(PLACE, TARGET)


class TestGuardsDoNotAbsorbALimbError:
    """The guards themselves, exercised directly.

    Both context managers re-raise a ``MuhurtaLimbError`` untouched. That is the
    property that makes 'this limb raises' true END TO END rather than true only
    until some enclosing guard catches it: a ``_degradable`` block that absorbed
    one would silently convert a recommendation-affecting failure back into a
    degraded day, which is the exact shape this decision removes.
    """

    def test_degradable_does_not_absorb_a_limb_error(self):
        limbs: list[str] = []
        with pytest.raises(m.MuhurtaLimbError):
            with m._degradable("some.field", limbs, "some_event"):
                raise m.MuhurtaLimbError("inner", TARGET)
        assert limbs == []

    def test_degradable_records_an_ordinary_failure(self):
        limbs: list[str] = []
        with m._degradable("some.field", limbs, "some_event"):
            raise RuntimeError("ordinary failure")
        assert limbs == ["some.field"]

    def test_degradable_records_each_field_once(self):
        """A limb guarded twice (e.g. a retry) reports once, so the list stays a
        set of names rather than a failure count."""
        limbs: list[str] = []
        for _ in range(3):
            with m._degradable("some.field", limbs, "some_event"):
                raise RuntimeError("ordinary failure")
        assert limbs == ["some.field"]

    def test_require_does_not_rewrap_a_limb_error(self):
        """An inner limb keeps its own identity — the outer guard must not
        relabel it and hide which limb actually failed."""
        inner = m.MuhurtaLimbError("inner", TARGET)
        with pytest.raises(m.MuhurtaLimbError) as exc:
            with m._require("outer", TARGET, "outer_event"):
                raise inner
        assert exc.value is inner
        assert exc.value.limb == "inner"

    def test_require_message_without_a_hint(self):
        with pytest.raises(m.MuhurtaLimbError) as exc:
            with m._require("outer", TARGET, "outer_event"):
                raise RuntimeError("boom")
        assert exc.value.hint == ""
        assert "outer" in str(exc.value)


class TestTheEndpointSurfacesTheFailure:
    """End to end: a recommendation-affecting limb failure must not be servable
    as a well-formed day.

    The point of raising is what the CALLER sees. A limb error is surfaced by
    the synchronous route as a structured 422 naming the failed limb (register
    #285) rather than being rendered into a 200 carrying a partial day, and
    rather than an opaque 500 the caller cannot attribute to a limb — 'an empty
    field a consumer cannot distinguish from a real answer is worse than a 500'
    is this repo's own standing rule, and this is the case it was written for.
    The route envelope itself is pinned in tests/test_muhurat_limb_error_route.py;
    this case proves the real engine raise reaches that envelope end to end.
    """

    def _request(self):
        from tests.conftest import SAMPLE_A
        return {**SAMPLE_A, "start_date": "2026-05-26", "end_date": "2026-05-26"}

    def test_clean_day_serves_200_with_the_new_field(self):
        from tests.test_coverage import client
        r = client.post("/v1/muhurat", json=self._request())
        assert r.status_code == 200
        day = r.json()["days"][0]
        assert day["degraded"] is False
        assert day["degraded_limbs"] == []

    def test_limb_failure_is_not_served_as_a_200(self, monkeypatch):
        from bphs_core import muhurat as mod
        from tests.test_coverage import client
        _patch_first_failure(monkeypatch, "gauri_choghadiya")
        assert mod.drik is m.drik  # one shared module object, so the patch applies
        # gauri_choghadiya feeds the chogadiya windows — a recommendation-
        # affecting limb — so it RAISES MuhurtaLimbError, which the route surfaces
        # as a structured 422 naming the limb (register #285): never a 200 with a
        # partial day, never an opaque 500.
        r = client.post("/v1/muhurat", json=self._request())
        assert r.status_code == 422, r.text
        body = r.json()
        assert "days" not in body  # not served as a well-formed day
        detail = body["detail"]
        assert detail["code"] == "muhurat_limb_error"
        assert detail["limb"] == "chogadiya"


class TestEventHoursValidator:
    def test_accepts_a_legitimate_event(self):
        assert m._event_hours(6.5) == 6.5
        # After local midnight — legitimately past 24 (measured max 26.0241).
        assert m._event_hours(25.5) == 25.5

    @pytest.mark.parametrize("bad", [-59069099.0, -0.5, 48.0, 96.0, float("nan")])
    def test_rejects_out_of_band_values(self, bad):
        with pytest.raises(ValueError):
            m._event_hours(bad)

    @pytest.mark.parametrize("bad", ["06:00", None, True, [6.0]])
    def test_rejects_non_numeric(self, bad):
        """``True`` is rejected explicitly: bool is a subclass of int, so a
        stray flag would otherwise validate as hour 1."""
        with pytest.raises(TypeError):
            m._event_hours(bad)


# ---------------------------------------------------------------------------
# The polar-circle rising-sign edge (panchaka limb, both hemispheres)
# ---------------------------------------------------------------------------

# Measured with the single-threaded polar sweep across latitudes +-60..+-89,
# three longitudes and 16 dates covering 2026 (plus full 365-day daily scans at
# +66.8 and -66.8 and 40-step bisections across 1800..2399):
#   python -u .claude/tmp/polar_sweep.py
#
# Classical rising-sign times (Surya Siddhanta III.41-45, corrected by the
# ascensional difference of II.61-62, sin(cara) = tan(delta) * tan(phi); verse
# numbers not checked against a printed edition) exist for the whole ecliptic
# (|delta| <= eps) iff |phi| < 90 - eps. At and beyond the true polar circle
# (66.532689 deg on 1800-01-02, 66.561592 deg on 2026-03-20, 66.611196 deg on
# 2399-12-01), a cap of the ecliptic never sets and the opposite cap never
# rises: the eastern horizon no longer traverses all twelve signs in order, so
# the rising-sign sequence the panchaka segments are cut from does not exist.
# On days outside the solstice polar-day/night windows (332 of 365 days at
# +-66.8 in 2026), sunrise and sunset exist and the day frame used to run every
# limb before failing late in the panchaka limb with an opaque swisseph.Error
# from the Placidus ascendant.
_POLAR_EDGE_TABLE: tuple[tuple[float, dt.date, str], ...] = (
    # Equatorward of the polar circle (both hemispheres + equator): served.
    (0.0, dt.date(2026, 3, 20), "ok"),
    (60.0, dt.date(2026, 3, 20), "ok"),
    (-60.0, dt.date(2026, 3, 20), "ok"),
    (65.0, dt.date(2026, 3, 20), "ok"),
    (-65.0, dt.date(2026, 3, 20), "ok"),
    # At/beyond the polar circle on days with real sunrise/sunset: early named
    # panchaka edge (both hemispheres, winter/equinox/autumn dates).
    (66.57, dt.date(2026, 3, 20), "panchaka_polar"),
    (-66.57, dt.date(2026, 3, 20), "panchaka_polar"),
    (66.8, dt.date(2026, 1, 15), "panchaka_polar"),
    (66.8, dt.date(2026, 3, 20), "panchaka_polar"),
    (-66.8, dt.date(2026, 7, 15), "panchaka_polar"),
    (-66.8, dt.date(2026, 9, 22), "panchaka_polar"),
    (70.0, dt.date(2026, 3, 20), "panchaka_polar"),
    (-70.0, dt.date(2026, 9, 22), "panchaka_polar"),
    (78.0, dt.date(2026, 3, 20), "panchaka_polar"),
    (-78.0, dt.date(2026, 9, 22), "panchaka_polar"),
    # Polar day and polar night around the solstices: sunrise day frame still
    # raises first (both hemispheres).
    (66.8, dt.date(2026, 6, 21), "sunrise"),
    (66.8, dt.date(2026, 12, 21), "sunrise"),
    (-66.8, dt.date(2026, 6, 21), "sunrise"),
    (-66.8, dt.date(2026, 12, 21), "sunrise"),
    (78.0, dt.date(2026, 6, 21), "sunrise"),
    (-78.0, dt.date(2026, 12, 21), "sunrise"),
)

# Intra-day lunar nutation crossings in both hemispheres where local noon
# sits strictly equatorward of the polar circle (|lat| < 90 - true_eps(noon)),
# yet 90 - true_eps crosses |lat| elsewhere inside the combined civil/Vedic day
# span [min(midnight_utc, jd_rise_utc), max(midnight_utc + 1.0, jd_next_rise_utc)].
# Measured with python -u .claude/tmp/nutation_probe.py (and verified identical
# under both Moshier and Swiss runtimes): includes morning crossings, evening
# crossings, mid-day circle peaks (noon above both poleward endpoints), and
# dates where each individual probe fraction in (0.0, 0.25, 0.5, 0.75, 1.0) is
# the sole failing instant.
_NUTATION_CROSSING_CASES: tuple[tuple[str, float, dt.date], ...] = (
    # Morning crossings (circle rising across the day):
    ("morning_start_north", 66.561588, dt.date(2026, 3, 20)),
    ("morning_start_south", -66.561588, dt.date(2026, 3, 20)),
    ("morning_sunrise_north", 66.561590, dt.date(2026, 3, 20)),
    ("morning_sunrise_south", -66.561590, dt.date(2026, 3, 20)),
    # Interior circle troughs (obliquity peaks): both endpoints and noon pass,
    # while a single interior probe fraction fails.
    ("interior_q1_north", 66.56195140, dt.date(2026, 8, 3)),
    ("interior_q1_south", -66.56195140, dt.date(2026, 8, 3)),
    ("interior_mid_north", 66.56231948, dt.date(2026, 12, 29)),
    ("interior_mid_south", -66.56199018, dt.date(2026, 6, 8)),
    ("interior_q3_north", 66.56158228, dt.date(2026, 3, 18)),
    ("interior_q3_south", -66.56158227, dt.date(2026, 3, 18)),
    # Evening crossings (circle falling across the day):
    ("evening_end_north", 66.561629, dt.date(2026, 3, 28)),
    ("evening_end_south", -66.561629, dt.date(2026, 3, 28)),
    ("evening_loop_north", 66.561635, dt.date(2026, 3, 28)),
    ("evening_loop_south", -66.561635, dt.date(2026, 3, 28)),
    # Mid-day circle peaks: noon sits at a local maximum of 90 - true_eps above
    # both poleward endpoints (morning and evening both fail while noon passes).
    ("midday_peak_north", 66.5616605, dt.date(2026, 3, 25)),
    ("midday_peak_south", -66.5616605, dt.date(2026, 3, 25)),
)

# Canonical JSON SHA-256 of the served DayMuhurat payload, excluding the
# internal VARJYAM_HOURS_KEY and the panchaka keys (_PANCHAKA_WIRE_KEYS).
# Originally captured over every wire key on untouched base 27dfd08 and
# verified byte-identical under both Swiss data files and Moshier fallback.
# Re-captured without the panchaka keys on base c58b160 when the day-level
# ``panchaka_free`` bool was replaced by ``panchaka_segments``: the full-wire
# hashes there still equalled the 27dfd08 ones, and the hashes below are the
# same payload minus ``panchaka_free`` -- so every OTHER served field is pinned
# unchanged across that replacement.
_PANCHAKA_WIRE_KEYS = frozenset({"panchaka_free", "panchaka_segments"})
_BASE_WIRE_SHA256: dict[tuple[float, float, float, dt.date], str] = {
    (60.0, 15.0, 1.0, dt.date(2026, 3, 20)): (
        "9f0ad2809b205753b6508ae21571ed8234214e8b07143432d09be9649a366ab7"
    ),
    (0.0, 0.0, 0.0, dt.date(2026, 3, 20)): (
        "5b1cd6a6c275b6ed69d3978a10874bf5287ac59cd4271a9850a936379ca6d150"
    ),
}


class TestPolarCircleRisingSignEdge:
    """At and beyond the polar circle (``|lat| >= 90 - true_obliquity``), the
    rising-sign sequence behind the panchaka-rahita segments does not exist.

    Detection runs up front in the day frame (immediately after sunrise/sunset)
    from the engine's own geometry (``utils.sidereal_houses(..., b"P")``) —
    never from a hard-coded latitude constant — keeping ``MuhurtaLimbError``
    and the ``panchaka`` limb name intact while naming the edge honestly and
    skipping every expensive limb.
    """

    @pytest.mark.parametrize("lat,target_date,expected", _POLAR_EDGE_TABLE)
    def test_measured_edge_table_both_hemispheres(self, lat, target_date, expected):
        place = utils.make_place(f"Edge_{lat}", lat, 15.0, 1.0)
        if expected == "ok":
            out = m.compute_muhurat_for_day(place, target_date)
            assert out["panchaka_segments"]
            assert out["degraded"] is False
        elif expected == "sunrise":
            with pytest.raises(m.MuhurtaLimbError) as exc:
                m.compute_muhurat_for_day(place, target_date)
            assert exc.value.limb == "sunrise"
            assert "polar day/night" in str(exc.value).lower()
        elif expected == "panchaka_polar":
            with pytest.raises(m.MuhurtaLimbError) as exc:
                m.compute_muhurat_for_day(place, target_date)
            assert exc.value.limb == "panchaka"
            assert exc.value.hint == m._POLAR_RISING_SIGN_HINT
            msg = str(exc.value).lower()
            assert "polar circle" in msg
            assert "rising-sign" in msg
            assert isinstance(exc.value.__cause__, ValueError)
            assert isinstance(exc.value.__cause__.__cause__, swe.Error)
        else:
            pytest.fail(f"unexpected table expectation: {expected!r}")

    @pytest.mark.parametrize(
        "target_date",
        [dt.date(1800, 1, 2), dt.date(2026, 3, 20), dt.date(2399, 12, 1)],
    )
    @pytest.mark.parametrize("sign", [1.0, -1.0])
    def test_probe_matches_true_obliquity_polar_circle_across_served_span(
        self, target_date, sign
    ):
        """Derive ``90 - true_obliquity`` at test time and prove the guard flips
        at that exact geometric circle (not a hard-coded constant) in both
        hemispheres across the entire served scan span."""
        midnight_utc = swe.julday(target_date.year, target_date.month, target_date.day, 0.0)
        jd_rise_utc = midnight_utc + 0.25
        jd_next_rise_utc = midnight_utc + 1.25
        circles = [
            90.0 - swe.calc_ut(midnight_utc + frac * 1.25, swe.ECL_NUT)[0][0]
            for frac in (0.0, 0.25, 0.5, 0.75, 1.0)
        ]

        inside = utils.make_place("Inside", sign * (min(circles) - 1e-4), 15.0, 1.0)
        m._require_rising_sign_table(midnight_utc, jd_rise_utc, jd_next_rise_utc, inside)

        outside = utils.make_place("Outside", sign * (max(circles) + 1e-4), 15.0, 1.0)
        with pytest.raises(ValueError, match="polar circle") as exc:
            m._require_rising_sign_table(midnight_utc, jd_rise_utc, jd_next_rise_utc, outside)
        assert "rising-sign" in str(exc.value).lower()
        assert isinstance(exc.value.__cause__, swe.Error)

    @pytest.mark.parametrize("sign", [1.0, -1.0])
    def test_require_rising_sign_table_enforces_both_civil_and_vedic_span_bounds(
        self, sign
    ):
        """Span bounds take ``min(midnight_utc, jd_rise_utc)`` and
        ``max(midnight_utc + 1.0, jd_next_rise_utc)`` so neither an earlier
        Vedic start nor a later civil midnight can escape the probe."""
        # Case 1: jd_rise_utc < midnight_utc on a morning-rising nutation day
        # (2026-03-20): circle(jd_rise_utc) < |lat| < circle(midnight_utc).
        mid_morn = swe.julday(2026, 3, 20, -1.0)
        early_rise = mid_morn - 0.25
        c_early = 90.0 - swe.calc_ut(early_rise, swe.ECL_NUT)[0][0]
        c_mid = 90.0 - swe.calc_ut(mid_morn, swe.ECL_NUT)[0][0]
        assert c_early < c_mid
        place_early = utils.make_place("EarlyRise", sign * 0.5 * (c_early + c_mid), 15.0, 1.0)
        with pytest.raises(ValueError, match="polar circle"):
            m._require_rising_sign_table(mid_morn, early_rise, mid_morn + 1.25, place_early)

        # Case 2: jd_next_rise_utc < midnight_utc + 1.0 on an evening-falling
        # nutation day (2026-03-28): circle(midnight_utc + 1.0) < |lat| <
        # circle(jd_next_rise_utc).
        mid_eve = swe.julday(2026, 3, 28, -1.0)
        early_next_rise = mid_eve + 0.75
        c_nrise = 90.0 - swe.calc_ut(early_next_rise, swe.ECL_NUT)[0][0]
        c_end_civil = 90.0 - swe.calc_ut(mid_eve + 1.0, swe.ECL_NUT)[0][0]
        assert c_end_civil < c_nrise
        place_civil = utils.make_place("CivilEnd", sign * 0.5 * (c_end_civil + c_nrise), 15.0, 1.0)
        with pytest.raises(ValueError, match="polar circle"):
            m._require_rising_sign_table(mid_eve, mid_eve + 0.25, early_next_rise, place_civil)

    @pytest.mark.parametrize(
        "case_id,lat,target_date",
        _NUTATION_CROSSING_CASES,
        ids=[c[0] for c in _NUTATION_CROSSING_CASES],
    )
    def test_nutation_crossings_raise_polar_panchaka_early_in_both_hemispheres(
        self, monkeypatch, caplog, case_id, lat, target_date
    ):
        """Lunar nutation in obliquity moves ``90 - true_obliquity`` across a
        latitude within a single civil/Vedic day. Morning crossings, evening
        crossings, mid-day peaks (noon above both poleward endpoints), and
        interior obliquity peaks must all be caught up front by the day-frame
        guard before any expensive limb runs, in both hemispheres."""
        called: list[str] = []
        for attr in (
            "tithi",
            "karana",
            "gauri_choghadiya",
            "raahu_kaalam",
            "next_solar_eclipse",
        ):
            def _forbid(*_a, _name=attr, **_k):
                called.append(_name)
                raise AssertionError(f"expensive limb {_name} ran past polar guard")

            monkeypatch.setattr(m.drik, attr, _forbid)

        def _forbid_panchaka(*_a, **_k):
            called.append("panchaka_segments")
            raise AssertionError("expensive limb panchaka_segments ran past polar guard")

        monkeypatch.setattr(panchaka, "segments_between", _forbid_panchaka)

        def _forbid_lunation(*_a, **_k):
            called.append("lunation")
            raise AssertionError("the Adhika flag's new moons were solved past polar guard")

        monkeypatch.setattr(m, "lunation", _forbid_lunation)

        place = utils.make_place(case_id, lat, 15.0, 1.0)
        with caplog.at_level(logging.ERROR, logger="bphs_core.muhurat"):
            with pytest.raises(m.MuhurtaLimbError) as exc:
                m.compute_muhurat_for_day(place, target_date)

        assert exc.value.limb == "panchaka"
        assert exc.value.hint == m._POLAR_RISING_SIGN_HINT
        assert isinstance(exc.value.__cause__, ValueError)
        assert isinstance(exc.value.__cause__.__cause__, swe.Error)
        assert called == []
        assert any(
            "muhurat_panchaka_polar_circle" in rec.message for rec in caplog.records
        )

    @pytest.mark.parametrize(
        "lat,target_date",
        [
            (66.561590, dt.date(2026, 3, 20)),
            (66.561635, dt.date(2026, 3, 28)),
            (66.5616605, dt.date(2026, 3, 25)),
            (-66.5616605, dt.date(2026, 3, 25)),
        ],
    )
    def test_nutation_crossings_unpatched_end_to_end(self, lat, target_date):
        """Unpatched end-to-end check on morning, evening, and mid-day-peak
        nutation crossings: must raise the named polar-circle rising-sign edge
        rather than failing late in the panchaka segments with the generic
        hint."""
        place = utils.make_place("NutationUnpatched", lat, 15.0, 1.0)
        with pytest.raises(m.MuhurtaLimbError) as exc:
            m.compute_muhurat_for_day(place, target_date)
        assert exc.value.limb == "panchaka"
        assert exc.value.hint == m._POLAR_RISING_SIGN_HINT
        assert isinstance(exc.value.__cause__, ValueError)
        assert isinstance(exc.value.__cause__.__cause__, swe.Error)

    @pytest.mark.parametrize(
        "lat,target_date",
        [(66.8, dt.date(2026, 1, 15)), (-66.8, dt.date(2026, 7, 15))],
    )
    def test_polar_panchaka_raises_early_before_expensive_limbs_and_logs(
        self, monkeypatch, caplog, lat, target_date
    ):
        """Once sunrise/sunset pass at a polar-circle latitude, the guard must
        stop immediately — zero calls to tithi, karana, chogadiya, Rahu Kala,
        the panchaka segments, eclipse or Adhika Maasa — and log its named event."""
        called: list[str] = []
        for attr in (
            "tithi",
            "karana",
            "gauri_choghadiya",
            "raahu_kaalam",
            "next_solar_eclipse",
        ):
            def _forbid(*_a, _name=attr, **_k):
                called.append(_name)
                raise AssertionError(f"expensive limb {_name} ran past polar guard")

            monkeypatch.setattr(m.drik, attr, _forbid)

        def _forbid_panchaka(*_a, **_k):
            called.append("panchaka_segments")
            raise AssertionError("expensive limb panchaka_segments ran past polar guard")

        monkeypatch.setattr(panchaka, "segments_between", _forbid_panchaka)

        def _forbid_lunation(*_a, **_k):
            called.append("lunation")
            raise AssertionError("the Adhika flag's new moons were solved past polar guard")

        monkeypatch.setattr(m, "lunation", _forbid_lunation)

        place = utils.make_place("PolarEarly", lat, 15.0, 1.0)
        with caplog.at_level(logging.ERROR, logger="bphs_core.muhurat"):
            with pytest.raises(m.MuhurtaLimbError) as exc:
                m.compute_muhurat_for_day(place, target_date)

        assert exc.value.limb == "panchaka"
        assert exc.value.hint == m._POLAR_RISING_SIGN_HINT
        assert called == []
        assert any(
            "muhurat_panchaka_polar_circle" in rec.message for rec in caplog.records
        )

    def test_probe_uses_utc_jd_not_local_jd(self, monkeypatch):
        """``utils.sidereal_houses`` expects UTC JDs across the full combined
        civil/Vedic day span ``[min(midnight_utc, jd_rise_utc),
        max(midnight_utc + 1.0, jd_next_rise_utc)]``, not local pyjhora JDs."""
        seen_jds: list[float] = []
        real = utils.sidereal_houses

        def _spy(jd_u, lat, lon, hsys):
            seen_jds.append(jd_u)
            return real(jd_u, lat, lon, hsys)

        monkeypatch.setattr(utils, "sidereal_houses", _spy)
        place = utils.make_place("TzCheck", 60.0, 80.0, 5.5)
        target = dt.date(2026, 3, 20)
        jd_local = swe.julday(2026, 3, 20, 12.0)
        sr_h = m._event_hours(m.drik.sunrise(jd_local, place)[0])
        nsr_h = m._event_hours(m.drik.sunrise(jd_local + 1.0, place)[0])
        midnight_utc = swe.julday(2026, 3, 20, 12.0 - 5.5) - 0.5
        jd_rise_utc = m._local_hours_to_utc_jd(target, sr_h, 5.5)
        jd_next_rise_utc = m._local_hours_to_utc_jd(
            target + dt.timedelta(days=1), nsr_h, 5.5,
        )
        span_start = min(midnight_utc, jd_rise_utc)
        span_end = max(midnight_utc + 1.0, jd_next_rise_utc)
        expected = [
            pytest.approx(span_start + frac * (span_end - span_start), abs=1e-9)
            for frac in (0.0, 0.25, 0.5, 0.75, 1.0)
        ]

        m.compute_muhurat_for_day(place, target)
        # The probe's five calls come first; the panchaka segments then read
        # the ascendant through the same helper, only inside the Vedic day.
        assert seen_jds[:5] == expected
        assert all(jd_rise_utc <= jd <= jd_next_rise_utc for jd in seen_jds[5:])
        assert len(seen_jds) > 5

    def test_unexpected_house_error_is_not_mislabelled_as_polar_circle(self, monkeypatch):
        """A non-``swisseph.Error`` raised by ``utils.sidereal_houses`` must not
        be swallowed into a polar-circle message."""
        def _boom(*_a, **_k):
            raise RuntimeError("unexpected house failure")

        monkeypatch.setattr(utils, "sidereal_houses", _boom)
        with pytest.raises(RuntimeError, match="unexpected house failure"):
            m.compute_muhurat_for_day(PLACE, TARGET)

    @pytest.mark.parametrize(
        "lat,lon,tz,target_date",
        list(_BASE_WIRE_SHA256.keys()),
    )
    def test_served_latitudes_are_byte_for_byte_unchanged_against_base_capture(
        self, lat, lon, tz, target_date
    ):
        """Latitudes the engine already serves (60 N and 0) produce the exact
        same served wire payload byte-for-byte as the untouched base capture."""
        place = utils.make_place("Served", lat, lon, tz)
        out = m.compute_muhurat_for_day(place, target_date)
        wire = {
            k: v for k, v in out.items()
            if k != m.VARJYAM_HOURS_KEY and k not in _PANCHAKA_WIRE_KEYS
        }
        raw = json.dumps(wire, sort_keys=True, separators=(",", ":")).encode("utf-8")
        assert hashlib.sha256(raw).hexdigest() == _BASE_WIRE_SHA256[(lat, lon, tz, target_date)]

    @pytest.mark.parametrize(
        "place,target_date",
        [
            (PLACE, TARGET),
            (utils.make_place("North60", 60.0, 15.0, 1.0), dt.date(2026, 3, 20)),
        ],
    )
    def test_monkeypatched_library_failure_at_normal_latitude_keeps_generic_error(
        self, monkeypatch, place, target_date
    ):
        """At a latitude inside the polar circle, a failure inside the panchaka
        segments still surfaces the generic panchaka error, not the
        polar-circle message."""
        def _boom(*_a, **_k):
            raise RuntimeError("ephemeris unavailable")

        monkeypatch.setattr(panchaka, "_limb_key", _boom)
        with pytest.raises(m.MuhurtaLimbError) as exc:
            m.compute_muhurat_for_day(place, target_date)
        assert exc.value.limb == "panchaka"
        assert exc.value.hint == panchaka._HINT
        assert "polar circle" not in str(exc.value).lower()
        assert isinstance(exc.value.__cause__, RuntimeError)
