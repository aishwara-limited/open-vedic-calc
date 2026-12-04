"""Live sidereal-mode proof on ``/source`` and its canonical probe.

WHY THIS MODULE EXISTS
----------------------
``pyswisseph`` keeps the sidereal/ayanamsa mode THREAD-local (see the rationale
above ``_THREAD_EPHEMERIS_STATE`` in ``bphs_core/utils.py``). A thread whose
sidereal mode was never applied — or whose thread-local state was reset by
``swe.close()`` or an unintended ``swe.set_sid_mode`` call — silently computes
on swisseph's built-in Fagan/Bradley default (~24.740300 deg at J2000) instead
of Lahiri (~23.857092 deg at J2000): a 0.883208 deg (~53 arcmin) error that
shifts nakshatra padas and sign cusps without raising any exception.

``ephe_loaded`` / ``ephemeris_source`` on ``/source`` prove only Swiss versus
Moshier ephemeris data; a deployment whose serving thread fell back to
Fagan/Bradley still reports ``ephe_loaded: true`` and ``ephemeris_source:
"swiss"``. Extending ``/source`` (``app/schemas.py::SourceInfo``,
``app/main.py::source``) with ``sidereal_mode``, ``ayanamsa_epoch``, and
``ayanamsa_deg`` — computed live on the serving thread through the same
canonical ayanamsa read ``Chart._compute`` uses (``bphs_core/utils.py::ayanamsa_at_jd``)
— gives a deploy gate a live, unforgeable signal it can fail closed on.

All tests here hold under BOTH ephemeris runtimes (Swiss data files and the
Moshier fallback), because ayanamsa computation at J2000 is analytical and
bit-identical across both runtimes.
"""
from __future__ import annotations

import ast
import math
import pathlib
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
import swisseph as swe
from fastapi.testclient import TestClient
from jhora import const as jhora_const
from jhora.panchanga import drik
from pydantic import ValidationError

from app import main
from app.main import app
from app.schemas import SourceInfo
from bphs_core import utils

_REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
_HEADERS = {"X-Calc-Service-Token": "test"}


def _thread_is_initialised() -> bool:
    return bool(getattr(utils._THREAD_EPHEMERIS_STATE, "initialised", False))


def _on_fresh_thread(fn: Callable[[], Any]) -> tuple[bool, Any]:
    """Run ``fn`` on a brand-new ``threading.Thread`` and return ``(was_init, result)``."""
    box: dict[str, Any] = {}

    def target() -> None:
        try:
            box["before"] = _thread_is_initialised()
            box["result"] = fn()
        except BaseException as exc:
            box["error"] = exc

    thread = threading.Thread(target=target)
    thread.start()
    thread.join()
    if "error" in box:
        raise box["error"]
    return box["before"], box["result"]


def _on_unused_pool_worker(fn: Callable[[], Any]) -> tuple[bool, Any]:
    """Run ``fn`` as the first task of a fresh single-worker pool."""
    def task() -> tuple[bool, Any]:
        return _thread_is_initialised(), fn()

    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(task).result()


# ---------------------------------------------------------------------------
# 1. Wire-contract schema on SourceInfo
# ---------------------------------------------------------------------------


def test_source_info_wire_contract_schema() -> None:
    """The new sidereal fields are required, typed, and preserve existing fields."""
    schema = SourceInfo.model_json_schema()
    props = schema["properties"]
    required = set(schema["required"])

    assert required == {
        "source_url",
        "commit",
        "ephe_loaded",
        "ephemeris_source",
        "sidereal_mode",
        "ayanamsa_epoch",
        "ayanamsa_deg",
    }
    assert set(props) == required | {"license", "ephemeris_license"}
    assert props["sidereal_mode"]["type"] == "string"
    assert props["ayanamsa_epoch"]["type"] == "string"
    assert props["ayanamsa_deg"]["type"] == "number"


@pytest.mark.parametrize("missing_field", ["sidereal_mode", "ayanamsa_epoch", "ayanamsa_deg"])
def test_source_info_rejects_omitted_sidereal_fields(missing_field: str) -> None:
    """None of the new sidereal fields carries a silent default."""
    payload: dict[str, Any] = {
        "source_url": "https://example.com",
        "commit": "abc1234",
        "ephe_loaded": True,
        "ephemeris_source": "swiss",
        "sidereal_mode": "lahiri",
        "ayanamsa_epoch": "J2000",
        "ayanamsa_deg": 23.857092325,
    }
    del payload[missing_field]
    with pytest.raises(ValidationError):
        SourceInfo(**payload)


@pytest.mark.parametrize("bad_deg", [float("nan"), float("inf"), float("-inf")])
def test_source_info_rejects_non_finite_ayanamsa_deg(bad_deg: float) -> None:
    """Non-finite floats must never cross the HTTP boundary."""
    with pytest.raises(ValidationError):
        SourceInfo(
            source_url="https://example.com",
            commit="abc1234",
            ephe_loaded=True,
            ephemeris_source="swiss",
            sidereal_mode="lahiri",
            ayanamsa_epoch="J2000",
            ayanamsa_deg=bad_deg,
        )


# ---------------------------------------------------------------------------
# 2. Real engine live /source response & canonical path sharing
# ---------------------------------------------------------------------------


def test_source_endpoint_reports_live_lahiri_at_j2000() -> None:
    """Real engine: ``/source`` reports Lahiri and the live J2000 ayanamsa."""
    client = TestClient(app)
    resp = client.get("/source", headers=_HEADERS)
    assert resp.status_code == 200
    body = resp.json()

    assert body["sidereal_mode"] == "lahiri"
    assert body["ayanamsa_epoch"] == "J2000"
    assert isinstance(body["ayanamsa_deg"], float)
    assert math.isfinite(body["ayanamsa_deg"])
    assert abs(body["ayanamsa_deg"] - utils.LAHIRI_J2000_AYANAMSA_DEG) <= 1e-8
    assert abs(body["ayanamsa_deg"] - utils.FAGAN_BRADLEY_J2000_AYANAMSA_DEG) > 0.88


def test_source_calls_canonical_probe_live_per_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``/source`` must read from ``utils.probe_sidereal_mode`` on each request."""
    calls: list[float] = []
    real_get_ayanamsa = drik.get_ayanamsa_value

    def spy_get_ayanamsa(jd: float) -> float:
        calls.append(jd)
        return real_get_ayanamsa(jd)

    monkeypatch.setattr(drik, "get_ayanamsa_value", spy_get_ayanamsa)

    client = TestClient(app)
    r1 = client.get("/source", headers=_HEADERS)
    r2 = client.get("/source", headers=_HEADERS)
    assert r1.status_code == 200 and r2.status_code == 200
    assert calls == [utils.AYANAMSA_PROBE_JD, utils.AYANAMSA_PROBE_JD], (
        f"expected two live canonical ayanamsa reads at J2000 ({utils.AYANAMSA_PROBE_JD}), "
        f"observed {calls!r}"
    )


@pytest.mark.parametrize(
    ("mode", "deg"),
    [
        ("lahiri", 23.857092325),
        ("fagan_bradley", 24.740299966),
        ("unknown", 22.407123456),
    ],
)
def test_source_reflects_canonical_probe_output(
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    deg: float,
) -> None:
    """``app/main.py::source`` must pass through what ``probe_sidereal_mode`` returns."""
    monkeypatch.setattr(utils, "probe_sidereal_mode", lambda: (mode, deg))
    client = TestClient(app)
    body = client.get("/source", headers=_HEADERS).json()
    assert body["sidereal_mode"] == mode
    assert body["ayanamsa_epoch"] == utils.AYANAMSA_PROBE_EPOCH
    assert body["ayanamsa_deg"] == deg


def test_chart_and_probe_share_single_canonical_ayanamsa_helper() -> None:
    """``Chart._compute`` and ``compute_lagna_at_jd`` must route through ``utils.ayanamsa_at_jd``.

    AST-checked so neither module can quietly reintroduce a separate direct
    ``drik.get_ayanamsa_value`` call outside ``bphs_core/utils.py``.
    """
    for rel in ("bphs_core/chart.py", "bphs_core/lagna_shuddhi.py"):
        tree = ast.parse((_REPO_ROOT / rel).read_text(encoding="utf-8"), filename=rel)
        direct_drik_calls = [
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get_ayanamsa_value"
        ]
        canonical_calls = [
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "ayanamsa_at_jd"
        ]
        assert direct_drik_calls == [], (
            f"{rel} calls get_ayanamsa_value directly at lines {direct_drik_calls} "
            "instead of sharing utils.ayanamsa_at_jd"
        )
        assert len(canonical_calls) >= 1, (
            f"{rel} does not call utils.ayanamsa_at_jd"
        )


# ---------------------------------------------------------------------------
# 3. Uninitialised threads, swisseph default, and serving-thread drift
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("runner_name", ["fresh_thread", "unused_pool_worker"])
def test_source_on_uninitialised_thread_reports_lahiri(runner_name: str) -> None:
    """A brand-new worker thread that never computed still serves Lahiri on ``/source``."""
    runner = _on_fresh_thread if runner_name == "fresh_thread" else _on_unused_pool_worker
    before, info = runner(main.source)
    assert before is False, "thread was already initialised; probe coverage would be vacuous"
    assert info.sidereal_mode == "lahiri"
    assert info.ayanamsa_epoch == "J2000"
    assert abs(info.ayanamsa_deg - utils.LAHIRI_J2000_AYANAMSA_DEG) <= 1e-8


def test_source_exposes_fagan_bradley_when_thread_init_omits_sidereal_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When thread initialisation fails to set Lahiri, ``/source`` must NOT claim Lahiri.

    Simulates the exact thread-local bug: the main thread has configured
    ``jhora_const._DEFAULT_AYANAMSA_MODE == 'LAHIRI'``, while a fresh serving
    thread sets only the ephemeris path and leaves swisseph on its unconfigured
    Fagan/Bradley default.
    """
    monkeypatch.setattr(utils, "_apply_ephemeris_state", lambda: swe.set_ephe_path(utils.EPHE_PATH))

    before, info = _on_fresh_thread(main.source)
    assert before is False
    assert jhora_const._DEFAULT_AYANAMSA_MODE.upper() == "LAHIRI"
    assert info.sidereal_mode == "fagan_bradley", (
        f"expected 'fagan_bradley' on an unconfigured thread, got {info.sidereal_mode!r}"
    )
    assert abs(info.ayanamsa_deg - utils.FAGAN_BRADLEY_J2000_AYANAMSA_DEG) <= 1e-6
    assert abs(info.ayanamsa_deg - utils.LAHIRI_J2000_AYANAMSA_DEG) > 0.88


def test_source_exposes_serving_thread_drift_after_swe_close() -> None:
    """If an already-initialised serving thread resets via ``swe.close()``, ``/source`` catches it.

    ``swe.close()`` resets the calling thread's sidereal mode to Fagan/Bradley
    while leaving ``_THREAD_EPHEMERIS_STATE.initialised`` True and the process
    global ``jhora_const._DEFAULT_AYANAMSA_MODE`` at ``'LAHIRI'``. Because
    ``probe_sidereal_mode`` observes the live thread rather than re-applying
    ``set_ayanamsa_mode`` inside its body, it must surface the drift.
    """
    def run_drifted_worker() -> SourceInfo:
        # First initialise the thread normally (healthy state).
        healthy = main.source()
        assert healthy.sidereal_mode == "lahiri"
        # Now simulate thread-local drift on the serving thread.
        swe.close()
        return main.source()

    before, drifted = _on_fresh_thread(run_drifted_worker)
    assert before is False
    assert drifted.sidereal_mode == "fagan_bradley", (
        f"serving thread drifted to Fagan/Bradley after swe.close(), but /source "
        f"reported {drifted.sidereal_mode!r}"
    )
    assert abs(drifted.ayanamsa_deg - utils.FAGAN_BRADLEY_J2000_AYANAMSA_DEG) <= 1e-6


@pytest.mark.parametrize(
    ("mode_label", "sid_mode_id"),
    [
        ("Krishnamurti", swe.SIDM_KRISHNAMURTI),
        ("Raman", swe.SIDM_RAMAN),
        ("True Citra", swe.SIDM_TRUE_CITRA),
        ("Lahiri ICRC", swe.SIDM_LAHIRI_ICRC),
    ],
)
def test_source_exposes_serving_thread_mismatch_against_configured_mode(
    mode_label: str,
    sid_mode_id: int,
) -> None:
    """When the serving thread is on another sidereal mode, ``/source`` reports non-Lahiri."""
    def run_mismatched_worker() -> tuple[SourceInfo, float]:
        healthy = main.source()
        assert healthy.sidereal_mode == "lahiri"
        swe.set_sid_mode(sid_mode_id)
        expected_deg = round(float(swe.get_ayanamsa(utils.AYANAMSA_PROBE_JD)), 9)
        return main.source(), expected_deg

    before, (drifted, expected_deg) = _on_fresh_thread(run_mismatched_worker)
    assert before is False
    assert drifted.sidereal_mode == "unknown", (
        f"serving thread switched to {mode_label} (id={sid_mode_id}), "
        f"but /source reported sidereal_mode={drifted.sidereal_mode!r}"
    )
    assert drifted.ayanamsa_deg == pytest.approx(expected_deg, abs=1e-9)
    assert abs(drifted.ayanamsa_deg - utils.LAHIRI_J2000_AYANAMSA_DEG) > utils.SIDEREAL_MODE_TOLERANCE_DEG


def test_probe_fails_closed_when_library_default_global_disagrees_with_serving_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If ``jhora.const._DEFAULT_AYANAMSA_MODE`` drifts while ``swed`` stays Lahiri, do not claim Lahiri."""
    def run_global_mismatch() -> tuple[str, float]:
        # Initialise thread to Lahiri first so swed is on Lahiri.
        mode_ok, _ = utils.probe_sidereal_mode()
        assert mode_ok == "lahiri"
        monkeypatch.setattr(jhora_const, "_DEFAULT_AYANAMSA_MODE", "RAMAN")
        return utils.probe_sidereal_mode()

    before, (mode, deg) = _on_fresh_thread(run_global_mismatch)
    assert before is False
    assert mode == "unknown", (
        f"global _DEFAULT_AYANAMSA_MODE drifted to 'RAMAN' but probe reported {mode!r}"
    )
    assert abs(deg - utils.LAHIRI_J2000_AYANAMSA_DEG) <= 1e-8


def test_tolerance_rejects_every_non_lahiri_predefined_swisseph_mode() -> None:
    """Prove ``SIDEREAL_MODE_TOLERANCE_DEG`` separates Lahiri from every other ``SIDM_*`` mode."""
    def sweep_all_modes() -> list[tuple[str, str, float]]:
        utils.probe_sidereal_mode()  # initialise thread
        failures: list[tuple[str, str, float]] = []
        for name in sorted(dir(swe)):
            if not name.startswith("SIDM_") or name in ("SIDM_LAHIRI", "SIDM_USER"):
                continue
            swe.set_sid_mode(getattr(swe, name))
            mode, deg = utils.probe_sidereal_mode()
            delta = abs(deg - utils.LAHIRI_J2000_AYANAMSA_DEG)
            if mode == "lahiri" or delta <= utils.SIDEREAL_MODE_TOLERANCE_DEG:
                failures.append((name, mode, delta))
        return failures

    before, failures = _on_fresh_thread(sweep_all_modes)
    assert before is False
    assert failures == [], (
        f"predefined non-Lahiri swisseph mode(s) passed the Lahiri probe: {failures!r}"
    )


# ---------------------------------------------------------------------------
# 4. Import-time declaration tripwire on pyjhora's mode mapping
# ---------------------------------------------------------------------------


def test_apply_sidereal_mode_refuses_remapped_library_entry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If an upstream library update remaps ``LAHIRI`` away from ``SIDM_LAHIRI``, fail at import."""
    remapped = dict(jhora_const.available_ayanamsa_modes)
    remapped["LAHIRI"] = swe.SIDM_FAGAN_BRADLEY
    monkeypatch.setattr(jhora_const, "available_ayanamsa_modes", remapped)
    with pytest.raises(RuntimeError, match="LAHIRI"):
        utils.apply_sidereal_mode()


def test_apply_sidereal_mode_refuses_missing_library_entry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If an upstream library update drops ``LAHIRI`` from its mode map, fail at import."""
    stripped = {k: v for k, v in jhora_const.available_ayanamsa_modes.items() if k != "LAHIRI"}
    monkeypatch.setattr(jhora_const, "available_ayanamsa_modes", stripped)
    with pytest.raises(RuntimeError, match="LAHIRI"):
        utils.apply_sidereal_mode()
