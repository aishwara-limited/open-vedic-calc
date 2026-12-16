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
import subprocess
import sys
import textwrap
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
    assert body["ayanamsa_deg"] == round(utils.LAHIRI_J2000_AYANAMSA_DEG, 9)
    assert abs(body["ayanamsa_deg"] - utils.LAHIRI_J2000_AYANAMSA_DEG) <= 1e-8
    assert abs(body["ayanamsa_deg"] - utils.FAGAN_BRADLEY_J2000_AYANAMSA_DEG) > 0.88


def test_probe_rounds_ayanamsa_deg_to_exact_9_decimals() -> None:
    """``probe_sidereal_mode`` pins exact 9-decimal rounding on the returned float.

    At J2000 the raw swisseph float (``23.8570923254552``) differs from its
    9-decimal rounded value (``23.857092325``) at the 10th decimal place, so
    exact float equality goes RED if ``round(ayanamsa_deg, 9)`` is dropped.
    """
    raw = utils.ayanamsa_at_jd(utils.AYANAMSA_PROBE_JD)
    expected = round(raw, 9)
    assert raw != expected, (
        "precondition failed: raw J2000 ayanamsa already equals its 9-decimal "
        "rounding, so exact-rounding coverage would be vacuous"
    )
    mode, deg = utils.probe_sidereal_mode()
    assert mode == "lahiri"
    assert deg == expected
    assert deg == 23.857092325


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


_PRODUCTION_PACKAGES = ("bphs_core", "app")
_BOUNDARY_FILE = pathlib.Path("bphs_core") / "utils.py"
_FORBIDDEN_AYANAMSA_CALLS = {
    "get_ayanamsa_value",
    "get_ayanamsa",
    "get_ayanamsa_ut",
    "get_ayanamsa_ex",
    "get_ayanamsa_ex_ut",
}


def _direct_ayanamsa_calls(tree: ast.AST) -> list[int]:
    """Line numbers of direct ayanamsa calls (``obj.fn(...)`` or bare ``fn(...)``)
    or bare from-imports of forbidden ayanamsa helpers."""
    lines: list[int] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn = node.func
            name = (
                fn.attr
                if isinstance(fn, ast.Attribute)
                else (fn.id if isinstance(fn, ast.Name) else None)
            )
            if name in _FORBIDDEN_AYANAMSA_CALLS:
                lines.append(node.lineno)
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name in _FORBIDDEN_AYANAMSA_CALLS:
                    lines.append(node.lineno)
    return sorted(set(lines))


def _canonical_ayanamsa_calls(tree: ast.AST) -> list[int]:
    lines: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        name = (
            fn.attr
            if isinstance(fn, ast.Attribute)
            else (fn.id if isinstance(fn, ast.Name) else None)
        )
        if name == "ayanamsa_at_jd":
            lines.append(node.lineno)
    return lines


def test_chart_and_probe_share_single_canonical_ayanamsa_helper() -> None:
    """Only ``bphs_core/utils.py`` may call direct library ayanamsa entry points.

    Sweeps every ``.py`` module across ``bphs_core/`` and ``app/`` (mirroring
    ``tests/test_graha_body_ids.py::TestNoRawBodyIdCallsOutsideBoundary``) and
    forbids both ``obj.fn(...)`` (``ast.Attribute``) and bare ``fn(...)``
    (``ast.Name``) calls — plus bare from-imports — for ``get_ayanamsa_value``,
    ``get_ayanamsa``, ``get_ayanamsa_ut``, ``get_ayanamsa_ex``, and
    ``get_ayanamsa_ex_ut`` outside ``bphs_core/utils.py``.
    """
    scanned = 0
    boundary_calls = 0
    offenders: list[str] = []
    canonical_counts: dict[str, int] = {}

    for package in _PRODUCTION_PACKAGES:
        pkg_dir = _REPO_ROOT / package
        assert pkg_dir.is_dir(), f"production package {package} not found"
        for py in sorted(pkg_dir.rglob("*.py")):
            rel = py.relative_to(_REPO_ROOT)
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(rel))
            scanned += 1
            hits = _direct_ayanamsa_calls(tree)
            if rel == _BOUNDARY_FILE:
                boundary_calls = len(hits)
            elif hits:
                offenders.append(f"{rel.as_posix()}:{','.join(map(str, hits))}")
            canonical_counts[rel.as_posix()] = len(_canonical_ayanamsa_calls(tree))

    assert scanned >= 15, f"only {scanned} files scanned — wrong root?"
    assert boundary_calls >= 1, (
        "the detector found no direct ayanamsa call even inside "
        "bphs_core/utils.py — the guard is no longer detecting anything"
    )
    assert not offenders, (
        "direct ayanamsa calls outside the sanctioned boundary "
        f"(bphs_core/utils.py): {offenders}. Route every ayanamsa read through "
        "utils.ayanamsa_at_jd(jd)."
    )
    assert canonical_counts.get("bphs_core/chart.py", 0) >= 1, (
        "bphs_core/chart.py does not call utils.ayanamsa_at_jd"
    )
    # The electional scan reads no ayanamsa of its own any more: its lagna is
    # the chart's ascendant, from the sidereal house call (nutation out), not
    # a tropical ascendant less the mean ayanamsa. Pinned here because this
    # test used to REQUIRE an ayanamsa read in that module.
    ls_tree = ast.parse(
        (_REPO_ROOT / "bphs_core" / "lagna_shuddhi.py").read_text(encoding="utf-8"))
    house_calls = [
        n for n in ast.walk(ls_tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
        and n.func.attr == "sidereal_houses"
    ]
    assert canonical_counts.get("bphs_core/lagna_shuddhi.py", 0) == 0
    assert len(house_calls) >= 1, "the scan's lagna is not read from utils.sidereal_houses"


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


def test_probe_accepts_lowercase_library_default_mode() -> None:
    """``drik.set_ayanamsa_mode('lahiri')`` writes lowercase ``'lahiri'`` to ``_DEFAULT_AYANAMSA_MODE``.

    Pins the ``.upper()`` normalization in ``probe_sidereal_mode`` so removing it
    turns this test RED rather than silently breaking lowercase library config.
    """
    def run_lowercase_default() -> tuple[str, float]:
        mode_ok, _ = utils.probe_sidereal_mode()
        assert mode_ok == "lahiri"
        drik.set_ayanamsa_mode("lahiri")
        try:
            assert jhora_const._DEFAULT_AYANAMSA_MODE == "lahiri", (
                "precondition failed: expected lowercase 'lahiri' on "
                f"_DEFAULT_AYANAMSA_MODE, got {jhora_const._DEFAULT_AYANAMSA_MODE!r}"
            )
            return utils.probe_sidereal_mode()
        finally:
            drik.set_ayanamsa_mode("LAHIRI")

    before, (mode, deg) = _on_fresh_thread(run_lowercase_default)
    assert before is False
    assert mode == "lahiri", (
        f"probe_sidereal_mode failed to normalize lowercase 'lahiri', got {mode!r}"
    )
    assert deg == round(utils.LAHIRI_J2000_AYANAMSA_DEG, 9)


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


@pytest.mark.parametrize("bad_modes", [None, ["LAHIRI"], "LAHIRI", 123])
def test_apply_sidereal_mode_refuses_non_dict_modes_map(
    monkeypatch: pytest.MonkeyPatch,
    bad_modes: Any,
) -> None:
    """Non-dict ``available_ayanamsa_modes`` must raise fail-closed ``RuntimeError``, never ``AttributeError``."""
    monkeypatch.setattr(jhora_const, "available_ayanamsa_modes", bad_modes)
    with pytest.raises(RuntimeError, match="LAHIRI"):
        utils.apply_sidereal_mode()


def test_apply_sidereal_mode_refuses_deleted_modes_attribute(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Removing ``available_ayanamsa_modes`` altogether must raise ``RuntimeError``."""
    monkeypatch.delattr(jhora_const, "available_ayanamsa_modes")
    with pytest.raises(RuntimeError, match="LAHIRI"):
        utils.apply_sidereal_mode()


def test_importing_the_package_is_what_validates_the_sidereal_mode() -> None:
    """Import ``bphs_core`` into a fresh interpreter whose ``LAHIRI`` mapping is corrupted.

    Mirrors ``tests/test_lunar_node_model.py::test_importing_the_package_is_what_pins_the_model``:
    in-process, ``bphs_core.utils`` has already imported, so only a fresh
    subprocess proves the module-level ``apply_sidereal_mode()`` call executes
    at package import time.
    """
    probe = textwrap.dedent(
        """
        import swisseph as swe
        from jhora import const

        const.available_ayanamsa_modes["LAHIRI"] = swe.SIDM_FAGAN_BRADLEY
        try:
            import bphs_core  # noqa: F401  -- the import under test
        except RuntimeError as exc:
            print(f"RESULT RAISED {exc}")
        else:
            print("RESULT IMPORTED_WITHOUT_ERROR")
        """
    )
    completed = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=_REPO_ROOT,
        capture_output=True,
        timeout=300,
    )
    stdout = completed.stdout.decode("utf-8")
    stderr = completed.stderr.decode("utf-8")
    assert completed.returncode == 0, (
        f"probe interpreter failed:\nstdout:\n{stdout}\n"
        f"stderr:\n{stderr}"
    )
    results = [line for line in stdout.splitlines() if line.startswith("RESULT ")]
    assert results, f"probe produced no RESULT line:\nstdout:\n{stdout}"
    outcome = results[-1]
    assert outcome.startswith("RESULT RAISED ") and "LAHIRI" in outcome, (
        "importing bphs_core did not execute apply_sidereal_mode() and fail closed "
        f"when jhora.const.available_ayanamsa_modes['LAHIRI'] was corrupted: {outcome!r}"
    )


# ---------------------------------------------------------------------------
# 5. Public README endpoint table stays aligned with SourceInfo
# ---------------------------------------------------------------------------


def test_readme_source_endpoint_row_lists_live_ephemeris_and_sidereal_fields() -> None:
    """``README.md``'s ``GET /source`` table row must document live ephemeris and sidereal fields."""
    readme = (_REPO_ROOT / "README.md").read_text(encoding="utf-8")
    source_rows = [
        line for line in readme.splitlines()
        if line.startswith("| GET |") and "`/source`" in line
    ]
    assert len(source_rows) == 1, f"expected 1 GET /source row in README.md, found {source_rows!r}"
    row = source_rows[0]
    for token in (
        "ephe_loaded",
        "ephemeris_source",
        "sidereal_mode",
        "ayanamsa_epoch",
        "ayanamsa_deg",
    ):
        assert token in row, (
            f"README.md GET /source row omits required SourceInfo field {token!r}: {row!r}"
        )
