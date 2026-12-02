"""Vijaya Muhurtha, Kshaya-nakshatra Varjyam/Amrita coverage, and the settled
karana 59/60 documentation contract.

THE RULES THESE TESTS STATE
---------------------------
* Vijaya Muhurtha is the 11th of the 15 daytime muhurtas (sunrise to sunset,
  10/15 to 11/15 of the daytime), as published by daily panchangas (Drik
  Panchang). There is no night Vijaya Muhurtha; the library's
  ``drik.vijaya_muhurtha`` returned noon/midnight +/- 1 ghati, duplicating
  Abhijit and Nishita.
* Every Varjyam and Amrita Gadiya window whose START instant falls in a day's
  Vedic span ``[sunrise(D), sunrise(D+1))`` is served on day D -- including
  windows belonging to a Kshaya nakshatra (a fast star that contains no local
  noon, or no sunrise). Using the half-open sunrise-to-next-sunrise partition
  guarantees every window is served on exactly one day (zero dropped, zero
  duplicated across adjacent days, including across DST transitions). A Vedic
  day therefore serves 0..3 Varjyam windows (3 when Mula's two windows plus
  Purva Ashadha's window all start within one ~24 h vaara near perigee) and
  0..2 Amrita Gadiya windows.
* Fixed karanas 58..60 stay Shakuni, Chatushpada, Naga (current panchanga
  practice, settled 2026-11-26), with Surya Siddhanta II.67's differing order
  (Shakuni, Naga, Chatushpada) documented beside it.

Every astronomical expectation below is computed independently from
``swe.calc_ut`` and ``swe.rise_trans``, never through ``bphs_core``'s panchanga
or muhurat helpers. All coordinates are public cities; no birth data.
"""
from __future__ import annotations

import datetime as dt

import pytest
import swisseph as swe

from bphs_core import lagna_shuddhi as ls
from bphs_core import muhurat, utils

COLOMBO = (6.9271, 79.8612, 5.5)
LONDON_GMT = (51.5074, -0.1278, 0.0)
LONDON_BST = (51.5074, -0.1278, 1.0)
REYKJAVIK = (64.15, -21.94, 0.0)

_FLAGS = swe.FLG_SWIEPH | swe.FLG_SIDEREAL | swe.FLG_TRUEPOS
_SPAN = 360.0 / 27.0
_TOL_MIN = 1.5

_CLASSICAL_VARJYAM_GHATIS = (
    (50,), (24,), (30,), (40,), (14,), (21,), (30,), (20,), (32,),
    (30,), (20,), (18,), (21,), (20,), (14,), (14,), (10,), (14,),
    (20, 56), (24,), (20,), (10,), (10,), (18,), (16,), (24,), (30,),
)
_CLASSICAL_AMRITA_GHATIS = (
    42, 48, 54, 52, 38, 35, 54, 44, 56,
    54, 44, 42, 45, 44, 38, 38, 34, 38,
    44, 48, 44, 34, 34, 42, 40, 48, 54,
)


# --------------------------------------------------------------------------- #
# Independent reference (direct swisseph, never bphs_core.muhurat)             #
# --------------------------------------------------------------------------- #

def _moon(jd_ut: float) -> float:
    utils.probe_ephemeris_source()
    swe.set_sid_mode(swe.SIDM_LAHIRI)
    return swe.calc_ut(jd_ut, swe.MOON, _FLAGS)[0][0] % 360.0


def _cross(target: float, lo: float, hi: float) -> float:
    def side(j: float) -> float:
        return (_moon(j) - target + 180.0) % 360.0 - 180.0
    assert side(lo) < 0.0 <= side(hi)
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if side(mid) < 0.0 else (lo, mid)
    return hi


def _midnight_ut(day: dt.date, tz: float) -> float:
    return swe.julday(day.year, day.month, day.day, 0.0) - tz / 24.0


def _sun_event_ut(day: dt.date, place: tuple[float, float, float], flag: int) -> float:
    lat, lon, tz = place
    utils.probe_ephemeris_source()
    _, tret = swe.rise_trans(
        _midnight_ut(day, tz), swe.SUN,
        flag | swe.BIT_HINDU_RISING, (lon, lat, 0.0),
    )
    return tret[0]


def _ref_star_span_at(jd_ut: float) -> tuple[int, float, float]:
    idx = int(_moon(jd_ut) // _SPAN) % 27
    entry = _cross(idx * _SPAN, jd_ut - 1.5, jd_ut)
    leave = _cross(((idx + 1) * _SPAN) % 360.0, jd_ut, jd_ut + 1.5)
    return idx + 1, entry, leave


def _ref_windows_in_span(
    t_start: float, t_end: float,
) -> tuple[list[tuple[int, float, float]], list[tuple[int, float, float]]]:
    """All (star, w_start_jd, w_end_jd) for Varjyam and Amrita whose start
    instant falls in [t_start, t_end), computed independently."""
    star, entry, leave = _ref_star_span_at(t_start)
    spans = [(star, entry, leave)]
    while leave < t_end:
        star = (star % 27) + 1
        entry = leave
        leave = _cross((star * _SPAN) % 360.0, entry, entry + 1.5)
        spans.append((star, entry, leave))

    varjyam: list[tuple[int, float, float]] = []
    amrita: list[tuple[int, float, float]] = []
    for st, en, ex in spans:
        ghati = (ex - en) / 60.0
        for g in _CLASSICAL_VARJYAM_GHATIS[st - 1]:
            ws = en + g * ghati
            if t_start <= ws < t_end:
                varjyam.append((st, ws, en + (g + 4) * ghati))
        ga = _CLASSICAL_AMRITA_GHATIS[st - 1]
        ws = en + ga * ghati
        if t_start <= ws < t_end:
            amrita.append((st, ws, en + (ga + 4) * ghati))
    return varjyam, amrita


def _mins(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[3:5])


def _clock_diff(served: str, hours: float) -> float:
    return abs((_mins(served) - hours * 60.0 + 720.0) % 1440.0 - 720.0)


def _served(day: dt.date, place: tuple[float, float, float]) -> dict:
    return muhurat.compute_muhurat_for_day(utils.make_place("p", *place), day)


def _varjyam(out: dict) -> list[dict]:
    return [w for w in out["inauspicious_periods"] if "Varjyam" in w["label"]]


# --------------------------------------------------------------------------- #
# 1. Vijaya Muhurtha: 11th day muhurta only, no Night Vijaya                   #
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize(
    "day,place",
    [
        (dt.date(2026, 1, 2), COLOMBO),
        (dt.date(2026, 5, 26), COLOMBO),
        (dt.date(2026, 6, 21), LONDON_BST),    # long summer day (~16.6 h)
        (dt.date(2026, 12, 21), LONDON_GMT),   # short winter day (~7.8 h)
    ],
    ids=["colombo-jan", "colombo-may", "london-summer", "london-winter"],
)
def test_vijaya_muhurta_is_the_11th_day_muhurta_not_abhijit(day, place):
    out = _served(day, place)
    vijaya = [w for w in out["auspicious_muhurtas"] if "Vijaya" in w["label"]]
    assert [w["label"] for w in vijaya] == ["Vijaya Muhurtha"]

    # Independent calculation: 11th of 15 day muhurtas -> [10/15, 11/15] of day.
    mid = _midnight_ut(day, place[2])
    rise = _sun_event_ut(day, place, swe.CALC_RISE)
    sset = _sun_event_ut(day, place, swe.CALC_SET)
    day_len = sset - rise
    want_s = (rise + day_len * 10 / 15 - mid) * 24.0
    want_e = (rise + day_len * 11 / 15 - mid) * 24.0
    assert _clock_diff(vijaya[0]["start"], want_s) <= _TOL_MIN
    assert _clock_diff(vijaya[0]["end"], want_e) <= _TOL_MIN

    # Matches the served 11th day muhurta (0-based index 10) in all_muhurtas.
    m11 = out["all_muhurtas"][10]
    assert (vijaya[0]["start"], vijaya[0]["end"]) == (m11["start"], m11["end"])

    # Distinct from Abhijit (8th day muhurta) and Nishita (midnight).
    by_label = {w["label"]: (w["start"], w["end"]) for w in out["auspicious_muhurtas"]}
    if "Abhijit Muhurta" in by_label:
        assert by_label["Vijaya Muhurtha"] != by_label["Abhijit Muhurta"]
    assert by_label["Vijaya Muhurtha"] != by_label["Nishita Muhurtha"]


def test_no_night_vijaya_and_midnight_is_attributed_to_nishita():
    out = _served(dt.date(2026, 5, 26), COLOMBO)
    labels = [w["label"] for w in out["auspicious_muhurtas"]]
    assert "Vijaya Muhurtha (Night)" not in labels
    assert "Vijaya Muhurtha (Day)" not in labels
    assert "Vijaya Muhurtha" in labels

    scan = ls.scan_lagna_shuddhi(
        *COLOMBO, None, None, "2026-05-26", "2026-05-26",
        activity="generic", step_seconds=3600,
    )
    midnight_samples = [
        s for s in scan["top_samples"] if s["instant"] == "2026-05-26 00:00"
    ]
    assert len(midnight_samples) == 1
    assert midnight_samples[0]["in_auspicious_muhurta"] == "Nishita Muhurtha"


def test_vijaya_muhurta_is_served_on_wednesday_when_abhijit_is_omitted():
    out = _served(dt.date(2026, 12, 9), COLOMBO)  # Wednesday
    labels = [w["label"] for w in out["auspicious_muhurtas"]]
    assert "Abhijit Muhurta" not in labels
    assert "Vijaya Muhurtha" in labels
    vijaya = [w for w in out["auspicious_muhurtas"] if w["label"] == "Vijaya Muhurtha"][0]
    m11 = out["all_muhurtas"][10]
    assert (vijaya["start"], vijaya["end"]) == (m11["start"], m11["end"])
    durm = {
        (w["start"], w["end"])
        for w in out["inauspicious_periods"]
        if "Durmuhurt" in w["label"]
    }
    assert (vijaya["start"], vijaya["end"]) not in durm


def test_vijaya_muhurta_supplies_candidates_during_inauspicious_chogadiya(monkeypatch):
    """On 2026-01-02 (Colombo), the 11th day muhurta (14:10-14:57) lies inside
    Rog (Inauspicious) chogadiya (13:41-15:08), so ONLY Vijaya Muhurtha adds
    those afternoon minutes to the electional scan's candidate set."""
    calls = []
    real = ls._score_instant

    def spy(jd, *args, **kwargs):
        score, detail = real(jd, *args, **kwargs)
        calls.append((jd, score, detail))
        return score, detail

    monkeypatch.setattr(ls, "_score_instant", spy)
    ls.scan_lagna_shuddhi(
        *COLOMBO, None, None, "2026-01-02", "2026-01-02",
        activity="generic", step_seconds=600,
    )
    vijaya_hits = [
        detail for _, _, detail in calls
        if detail["in_auspicious_muhurta"] == "Vijaya Muhurtha"
    ]
    assert len(vijaya_hits) >= 4
    assert all(d["chogadiya_label"] == "Rog (Inauspicious)" for d in vijaya_hits)


# --------------------------------------------------------------------------- #
# 2. Kshaya nakshatra gap & Vedic-day Varjyam / Amrita partition               #
# --------------------------------------------------------------------------- #

def test_kshaya_no_noon_nakshatra_varjyam_and_amrita_are_served():
    """2026-01-06..07 (Colombo): Magha enters after noon on 01-06 (~12:18) and
    exits before noon on 01-07 (~11:57), so it contains NO local noon. On the
    noon-star-only engine its Varjyam and Amrita Gadiya were served on NO day."""
    d6, d7 = dt.date(2026, 1, 6), dt.date(2026, 1, 7)
    mid6 = _midnight_ut(d6, COLOMBO[2])
    # Premise: Magha (star 10) genuinely contains neither day's local noon.
    star_noon6, _, _ = _ref_star_span_at(mid6 + 0.5)
    star_noon7, _, _ = _ref_star_span_at(mid6 + 1.5)
    assert star_noon6 == 9 and star_noon7 == 11
    star_magha, en_m, ex_m = _ref_star_span_at(mid6 + 1.0)
    assert star_magha == 10
    assert mid6 + 0.5 < en_m < ex_m < mid6 + 1.5

    # Magha's Varjyam starts at ghati 30 (~00:07 on 01-07, before 01-07 sunrise)
    # -> belongs to 2026-01-06's Vedic day.
    # Magha's Amrita starts at ghati 54 (~09:35 on 01-07, after 01-07 sunrise)
    # -> belongs to 2026-01-07's Vedic day.
    gd = (ex_m - en_m) / 60.0
    magha_vj_s, magha_vj_e = en_m + 30 * gd, en_m + 34 * gd
    magha_am_s, magha_am_e = en_m + 54 * gd, en_m + 58 * gd

    out6 = _served(d6, COLOMBO)
    out7 = _served(d7, COLOMBO)

    vj6_hours = out6[muhurat.VARJYAM_HOURS_KEY]
    assert any(
        abs(s - (magha_vj_s - mid6) * 24.0) * 60.0 <= _TOL_MIN
        and abs(e - (magha_vj_e - mid6) * 24.0) * 60.0 <= _TOL_MIN
        for s, e in vj6_hours
    ), f"Magha Varjyam missing on 2026-01-06: {vj6_hours}"

    # Must NOT also appear on 2026-01-07.
    mid7 = _midnight_ut(d7, COLOMBO[2])
    vj7_hours = out7[muhurat.VARJYAM_HOURS_KEY]
    assert not any(
        abs(s - (magha_vj_s - mid7) * 24.0) * 60.0 <= 30.0
        for s, _ in vj7_hours
    ), f"Magha Varjyam duplicated on 2026-01-07: {vj7_hours}"

    # Magha's Amrita Gadiya must be served on 2026-01-07.
    am7 = out7["amrita_periods"]
    assert any(
        _clock_diff(w["start"], (magha_am_s - mid7) * 24.0) <= _TOL_MIN
        and _clock_diff(w["end"], (magha_am_e - mid7) * 24.0) <= _TOL_MIN
        for w in am7
    ), f"Magha Amrita missing on 2026-01-07: {am7}"


def test_surgery_scan_vetoes_no_noon_kshaya_nakshatra_varjyam(monkeypatch):
    """The electional scan must veto Magha's Varjyam on 2026-01-07 pre-dawn
    (~00:07-01:42) even though Magha contains no local noon."""
    d6 = dt.date(2026, 1, 6)
    mid6 = _midnight_ut(d6, COLOMBO[2])
    star_m, en_m, ex_m = _ref_star_span_at(mid6 + 1.0)
    assert star_m == 10
    gd = (ex_m - en_m) / 60.0
    vj_s, vj_e = en_m + 30 * gd, en_m + 34 * gd

    calls = []
    real = ls._score_instant

    def spy(jd, *args, **kwargs):
        score, detail = real(jd, *args, **kwargs)
        calls.append((jd, score, detail))
        return score, detail

    monkeypatch.setattr(ls, "_score_instant", spy)
    ls.scan_lagna_shuddhi(
        *COLOMBO, None, None, "2026-01-07", "2026-01-07",
        activity="surgery", step_seconds=300,
    )
    inside = 0
    for jd, score, detail in calls:
        if vj_s + 2 / 1440.0 <= jd <= vj_e - 2 / 1440.0:
            inside += 1
            assert detail["in_varjyam"] is True, jd
            assert score == 0.0 and detail["hard_excluded"], jd
    assert inside >= 5, "premise: Magha's Varjyam window was sampled"


def test_kshaya_no_sunrise_nakshatra_varjyam_and_amrita_are_served():
    """2026-01-29 (Colombo): Mrigashira enters after sunrise on 01-29 (~07:32)
    and leaves before sunrise on 01-30 (~05:30) -- a classical Kshaya nakshatra
    that contains NO sunrise. Both its Varjyam and its Amrita Gadiya fall inside
    2026-01-29's Vedic day and must be served."""
    d29, d30 = dt.date(2026, 1, 29), dt.date(2026, 1, 30)
    r29 = _sun_event_ut(d29, COLOMBO, swe.CALC_RISE)
    r30 = _sun_event_ut(d30, COLOMBO, swe.CALC_RISE)
    st_m, en_m, ex_m = _ref_star_span_at(0.5 * (r29 + r30))
    assert st_m == 5  # Mrigashira
    assert r29 < en_m < ex_m < r30  # premise: contains neither sunrise

    mid29 = _midnight_ut(d29, COLOMBO[2])
    gd = (ex_m - en_m) / 60.0
    vj_s, vj_e = en_m + 14 * gd, en_m + 18 * gd
    am_s, am_e = en_m + 38 * gd, en_m + 42 * gd

    out29 = _served(d29, COLOMBO)
    spans29 = muhurat._nakshatra_spans_for_day(r29, r30)
    assert [st for st, _, _ in spans29] == [4, 5, 6]
    assert any(
        abs(s - (vj_s - mid29) * 24.0) * 60.0 <= _TOL_MIN
        and abs(e - (vj_e - mid29) * 24.0) * 60.0 <= _TOL_MIN
        for s, e in out29[muhurat.VARJYAM_HOURS_KEY]
    )
    assert any(
        _clock_diff(w["start"], (am_s - mid29) * 24.0) <= _TOL_MIN
        and _clock_diff(w["end"], (am_e - mid29) * 24.0) <= _TOL_MIN
        for w in out29["amrita_periods"]
    )


def test_place_day_windows_handles_zero_and_three_varjyam_windows():
    """A zero-Varjyam day places cleanly (with empty tuple or omitted key), and
    a 3-Varjyam day places all three windows in order while rejecting a
    mismatched pair count."""
    base = {
        "date": "2030-06-16", "sunrise": "05:56",
        "auspicious_muhurtas": [], "chogadiya": [],
        "inauspicious_periods": [],
    }
    assert ls._place_day_windows(base, 0)["inauspicious_periods"] == []
    assert ls._place_day_windows(
        {**base, muhurat.VARJYAM_HOURS_KEY: ()}, 0
    )["inauspicious_periods"] == []

    three = {
        **base,
        "inauspicious_periods": [
            {"start": "06:36", "end": "08:01", "label": "Varjyam"},
            {"start": "19:23", "end": "20:49", "label": "Varjyam"},
            {"start": "05:27", "end": "06:53", "label": "Varjyam"},
        ],
        muhurat.VARJYAM_HOURS_KEY: ((6.60, 8.02), (19.39, 20.82), (29.46, 30.89)),
    }
    placed = [(s, e) for s, e, _ in ls._place_day_windows(three, 0)["inauspicious_periods"]]
    assert placed == [
        (396, 481),
        (1163, 1249),
        (1440 + 327, 1440 + 413),
    ]
    with pytest.raises(ValueError, match="Varjyam"):
        ls._place_day_windows({**three, muhurat.VARJYAM_HOURS_KEY: ((6.60, 8.02),)}, 0)


@pytest.mark.parametrize(
    "day,expected_count",
    [
        (dt.date(2026, 1, 14), 0),    # 0 Varjyam windows in this Vedic day
        (dt.date(2026, 5, 26), 1),    # 1 Varjyam window (Hasta)
        (dt.date(2027, 1, 6), 2),     # 2 Varjyam windows (Mula: 20 and 56 ghatis)
        (dt.date(2030, 6, 16), 3),    # 3 Varjyam windows (Mula 20 + Mula 56 + Purva Ashadha 24)
    ],
    ids=["zero", "one", "two-mula", "three-mula-plus-pa"],
)
def test_vedic_day_can_serve_zero_to_three_varjyam_windows(day, expected_count):
    out = _served(day, COLOMBO)
    r0 = _sun_event_ut(day, COLOMBO, swe.CALC_RISE)
    r1 = _sun_event_ut(day + dt.timedelta(days=1), COLOMBO, swe.CALC_RISE)
    ref_vj, _ = _ref_windows_in_span(r0, r1)
    assert len(ref_vj) == expected_count

    vj = _varjyam(out)
    hours = out[muhurat.VARJYAM_HOURS_KEY]
    assert len(vj) == len(hours) == expected_count
    mid = _midnight_ut(day, COLOMBO[2])
    for w, (hs, he), (_, rs, re_) in zip(vj, hours, ref_vj):
        assert w["label"] == "Varjyam"
        assert abs(hs - (rs - mid) * 24.0) * 60.0 <= _TOL_MIN
        assert abs(he - (re_ - mid) * 24.0) * 60.0 <= _TOL_MIN
        assert _clock_diff(w["start"], (rs - mid) * 24.0) <= _TOL_MIN
        assert _clock_diff(w["end"], (re_ - mid) * 24.0) <= _TOL_MIN


@pytest.mark.parametrize(
    "day,expected_count",
    [
        (dt.date(2026, 1, 9), 0),
        (dt.date(2026, 5, 26), 1),
        (dt.date(2026, 1, 7), 2),
    ],
    ids=["zero", "one", "two"],
)
def test_vedic_day_can_serve_zero_to_two_amrita_windows(day, expected_count):
    out = _served(day, COLOMBO)
    r0 = _sun_event_ut(day, COLOMBO, swe.CALC_RISE)
    r1 = _sun_event_ut(day + dt.timedelta(days=1), COLOMBO, swe.CALC_RISE)
    _, ref_am = _ref_windows_in_span(r0, r1)
    assert len(ref_am) == expected_count

    am = out["amrita_periods"]
    assert len(am) == expected_count
    mid = _midnight_ut(day, COLOMBO[2])
    for w, (_, rs, re_) in zip(am, ref_am):
        assert w["label"] == "Amrita Gadiya"
        assert _clock_diff(w["start"], (rs - mid) * 24.0) <= _TOL_MIN
        assert _clock_diff(w["end"], (re_ - mid) * 24.0) <= _TOL_MIN


def test_every_window_across_a_full_lunar_cycle_is_served_exactly_once():
    """Over 30 consecutive days (2026-01-01..2026-01-30, Colombo -- spanning
    both no-noon and no-sunrise Kshaya nakshatras plus a Mula passage), the
    union of served daily Varjyam and Amrita windows matches the continuous
    ephemeris window list 1-to-1: zero dropped, zero served twice."""
    start = dt.date(2026, 1, 1)
    n_days = 30
    t_start = _sun_event_ut(start, COLOMBO, swe.CALC_RISE)
    t_end = _sun_event_ut(start + dt.timedelta(days=n_days), COLOMBO, swe.CALC_RISE)
    ref_vj, ref_am = _ref_windows_in_span(t_start, t_end)

    served_vj_jds: list[tuple[dt.date, float, float]] = []
    served_am_items: list[tuple[dt.date, dict]] = []
    for k in range(n_days):
        day = start + dt.timedelta(days=k)
        out = _served(day, COLOMBO)
        mid = _midnight_ut(day, COLOMBO[2])
        r0 = _sun_event_ut(day, COLOMBO, swe.CALC_RISE)
        r1 = _sun_event_ut(day + dt.timedelta(days=1), COLOMBO, swe.CALC_RISE)
        vj_hours = out[muhurat.VARJYAM_HOURS_KEY]
        assert len(vj_hours) == len(_varjyam(out))
        for s_h, e_h in vj_hours:
            s_jd = mid + s_h / 24.0
            e_jd = mid + e_h / 24.0
            # Every window served on day D starts inside [R(D), R(D+1)).
            assert r0 - 1e-6 <= s_jd < r1 + 1e-6, (day, s_h)
            served_vj_jds.append((day, s_jd, e_jd))
        for w in out["amrita_periods"]:
            served_am_items.append((day, w))

    # Exact 1-to-1 match with continuous walk (no window dropped, none duplicated).
    assert len(served_vj_jds) == len(ref_vj)
    for (day, s_jd, e_jd), (_, rs, re_) in zip(served_vj_jds, ref_vj):
        assert abs(s_jd - rs) * 1440.0 <= _TOL_MIN, day
        assert abs(e_jd - re_) * 1440.0 <= _TOL_MIN, day
    # Strictly increasing starts with > 1 h separation -> zero adjacent-day duplicates.
    for i in range(len(served_vj_jds) - 1):
        assert (served_vj_jds[i + 1][1] - served_vj_jds[i][1]) * 24.0 > 1.0

    assert len(served_am_items) == len(ref_am)
    for (day, w), (_, rs, re_) in zip(served_am_items, ref_am):
        mid = _midnight_ut(day, COLOMBO[2])
        assert _clock_diff(w["start"], (rs - mid) * 24.0) <= _TOL_MIN, day
        assert _clock_diff(w["end"], (re_ - mid) * 24.0) <= _TOL_MIN, day


@pytest.mark.parametrize(
    "days_and_places",
    [
        # Spring forward (2026-03-29: GMT -> BST)
        [
            (dt.date(2026, 3, 28), LONDON_GMT),
            (dt.date(2026, 3, 29), LONDON_BST),
            (dt.date(2026, 3, 30), LONDON_BST),
        ],
        # Fall back (2026-10-25: BST -> GMT)
        [
            (dt.date(2026, 10, 24), LONDON_BST),
            (dt.date(2026, 10, 25), LONDON_GMT),
            (dt.date(2026, 10, 26), LONDON_GMT),
        ],
    ],
    ids=["spring-forward", "fall-back"],
)
def test_no_duplicate_or_gap_across_dst_clock_change(days_and_places):
    first_day, first_place = days_and_places[0]
    last_day, last_place = days_and_places[-1]
    t_start = _sun_event_ut(first_day, first_place, swe.CALC_RISE)
    t_end = _sun_event_ut(last_day + dt.timedelta(days=1), last_place, swe.CALC_RISE)
    ref_vj, ref_am = _ref_windows_in_span(t_start, t_end)

    served_vj = []
    served_am = []
    for day, place in days_and_places:
        out = _served(day, place)
        mid = _midnight_ut(day, place[2])
        for s_h, e_h in out[muhurat.VARJYAM_HOURS_KEY]:
            served_vj.append((mid + s_h / 24.0, mid + e_h / 24.0))
        for w in out["amrita_periods"]:
            served_am.append((day, place[2], w))

    assert len(served_vj) == len(ref_vj)
    for (s_jd, e_jd), (_, rs, re_) in zip(served_vj, ref_vj):
        assert abs(s_jd - rs) * 1440.0 <= _TOL_MIN
        assert abs(e_jd - re_) * 1440.0 <= _TOL_MIN
    assert len(served_am) == len(ref_am)
    for (day, tz, w), (_, rs, re_) in zip(served_am, ref_am):
        mid = _midnight_ut(day, tz)
        assert _clock_diff(w["start"], (rs - mid) * 24.0) <= _TOL_MIN
        assert _clock_diff(w["end"], (re_ - mid) * 24.0) <= _TOL_MIN


def test_boundary_window_start_is_half_open_no_double_serve():
    """A window whose start instant equals the shared boundary between day D
    and day D+1 is excluded from day D (< jd_end) and included on day D+1
    (>= jd_start)."""
    # Construct a synthetic star span [0.0, 60.0] (1 ghati = 1.0 JD) with a
    # window at ghati 10 (starts at 10.0, ends at 14.0).
    boundary = 10.0
    spans = ((1, 0.0, 60.0),)
    day_d = muhurat._star_windows_in_span(
        spans, ((10,),), 0.0, boundary, 0.0,
    )
    day_d1 = muhurat._star_windows_in_span(
        spans, ((10,),), boundary, 20.0, 0.0,
    )
    assert day_d == ()
    assert len(day_d1) == 1
    assert day_d1[0] == pytest.approx((10.0 * 24.0, 14.0 * 24.0))


def test_next_sunrise_boundary_serves_window_between_24h_and_later_next_sunrise():
    """The Vedic day closes at actual sunrise(D+1), NOT sunrise(D) + 24 h.

    At Reykjavik (64.15 N, -21.94, UTC+0) in November, sunrise moves later by
    ~3.4 min/day. On 2026-11-12, sunrise(11-12)+24 h is ~09:57 on 11-13 while
    sunrise(11-13) is ~10:00. Mula's second Varjyam (56 ghatis) opens at ~09:59
    -- strictly inside (sunrise(11-12)+24h, sunrise(11-13)). Using
    sunrise(D)+24h as the upper bound drops this window on BOTH days; using
    sunrise(D+1) serves it on 2026-11-12 and not on 2026-11-13.
    """
    d12 = dt.date(2026, 11, 12)
    d13 = dt.date(2026, 11, 13)
    d14 = dt.date(2026, 11, 14)
    r12 = _sun_event_ut(d12, REYKJAVIK, swe.CALC_RISE)
    r13 = _sun_event_ut(d13, REYKJAVIK, swe.CALC_RISE)
    r14 = _sun_event_ut(d14, REYKJAVIK, swe.CALC_RISE)
    assert r13 > r12 + 1.0  # premise: sunrise shifts later than +24 h

    ref_vj12, _ = _ref_windows_in_span(r12, r13)
    ref_vj13, _ = _ref_windows_in_span(r13, r14)
    gap_windows = [(st, ws, we) for st, ws, we in ref_vj12 if r12 + 1.0 < ws < r13]
    assert len(gap_windows) == 1
    gap_star, gap_ws, gap_we = gap_windows[0]
    assert gap_star == 19  # Mula

    out12 = _served(d12, REYKJAVIK)
    out13 = _served(d13, REYKJAVIK)
    mid12 = _midnight_ut(d12, REYKJAVIK[2])
    mid13 = _midnight_ut(d13, REYKJAVIK[2])

    vj12 = _varjyam(out12)
    hours12 = out12[muhurat.VARJYAM_HOURS_KEY]
    assert len(vj12) == len(hours12) == len(ref_vj12) == 2
    for w, (hs, he), (_, rs, re_) in zip(vj12, hours12, ref_vj12):
        assert abs(hs - (rs - mid12) * 24.0) * 60.0 <= _TOL_MIN
        assert abs(he - (re_ - mid12) * 24.0) * 60.0 <= _TOL_MIN
        assert _clock_diff(w["start"], (rs - mid12) * 24.0) <= _TOL_MIN
        assert _clock_diff(w["end"], (re_ - mid12) * 24.0) <= _TOL_MIN
    # Confirm the served gap window starts past sunrise(11-12)+24h and before sunrise(11-13).
    assert (r12 + 1.0 - mid12) * 24.0 < hours12[1][0] < (r13 - mid12) * 24.0
    assert abs(hours12[1][0] - (gap_ws - mid12) * 24.0) * 60.0 <= _TOL_MIN
    assert abs(hours12[1][1] - (gap_we - mid12) * 24.0) * 60.0 <= _TOL_MIN

    # And day 11-13 must NOT duplicate Mula's second Varjyam.
    vj13 = _varjyam(out13)
    hours13 = out13[muhurat.VARJYAM_HOURS_KEY]
    assert len(vj13) == len(hours13) == len(ref_vj13) == 1
    assert not any(
        abs(hs - (gap_ws - mid13) * 24.0) * 60.0 <= 30.0
        for hs, _ in hours13
    )


def test_next_sunrise_boundary_excludes_window_between_earlier_next_sunrise_and_24h():
    """Symmetric check when sunrise moves EARLIER than +24 h.

    At Reykjavik (64.15 N, -21.94, UTC+0) in April, sunrise moves earlier by
    ~3.5 min/day. On 2027-04-10, sunrise(04-11) is ~06:19 while
    sunrise(04-10)+24 h is ~06:22. Rohini's Amrita Gadiya (52 ghatis) opens at
    ~06:21 -- strictly inside [sunrise(04-11), sunrise(04-10)+24h). Using
    sunrise(D)+24h as the upper bound double-serves it on both days; using
    sunrise(D+1) serves it on 2027-04-11 alone.
    """
    d10 = dt.date(2027, 4, 10)
    d11 = dt.date(2027, 4, 11)
    d12 = dt.date(2027, 4, 12)
    r10 = _sun_event_ut(d10, REYKJAVIK, swe.CALC_RISE)
    r11 = _sun_event_ut(d11, REYKJAVIK, swe.CALC_RISE)
    r12 = _sun_event_ut(d12, REYKJAVIK, swe.CALC_RISE)
    assert r11 < r10 + 1.0  # premise: sunrise shifts earlier than +24 h

    _, ref_am10 = _ref_windows_in_span(r10, r11)
    _, ref_am11 = _ref_windows_in_span(r11, r12)
    overlap_windows = [(st, ws, we) for st, ws, we in ref_am11 if r11 <= ws < r10 + 1.0]
    assert len(overlap_windows) == 1
    assert overlap_windows[0][0] == 4  # Rohini

    out10 = _served(d10, REYKJAVIK)
    out11 = _served(d11, REYKJAVIK)
    mid10 = _midnight_ut(d10, REYKJAVIK[2])
    mid11 = _midnight_ut(d11, REYKJAVIK[2])

    am10 = out10["amrita_periods"]
    am11 = out11["amrita_periods"]
    assert len(am10) == len(ref_am10) == 1
    assert len(am11) == len(ref_am11) == 2
    for w, (_, rs, re_) in zip(am10, ref_am10):
        assert _clock_diff(w["start"], (rs - mid10) * 24.0) <= _TOL_MIN
        assert _clock_diff(w["end"], (re_ - mid10) * 24.0) <= _TOL_MIN
    for w, (_, rs, re_) in zip(am11, ref_am11):
        assert _clock_diff(w["start"], (rs - mid11) * 24.0) <= _TOL_MIN
        assert _clock_diff(w["end"], (re_ - mid11) * 24.0) <= _TOL_MIN


# --------------------------------------------------------------------------- #
# 3. Karana 59/60: current practice settled, Surya Siddhanta II.67 cited       #
# --------------------------------------------------------------------------- #

def test_fixed_karanas_58_to_60_follow_current_practice_and_cite_surya_siddhanta():
    assert muhurat.FIXED_KARANAS == {
        1: "Kimstughna",
        58: "Shakuni",
        59: "Chatushpada",
        60: "Naga",
    }
    assert muhurat.panchanga_from_longitudes(0.0, 345.0).karana == "Shakuni"
    assert muhurat.panchanga_from_longitudes(0.0, 351.0).karana == "Chatushpada"
    assert muhurat.panchanga_from_longitudes(0.0, 357.0).karana == "Naga"

    doc = muhurat.panchanga_from_longitudes.__doc__ or ""
    assert "Surya Siddhanta II.67" in doc
    assert "Shakuni, Chatushpada, Naga" in doc
    assert "open decision" not in doc.lower()
