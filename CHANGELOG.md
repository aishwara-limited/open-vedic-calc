# Changelog

Notable changes to the HTTP API and to the numbers it serves. The API is
versioned by path (`/v1/`); an entry here never describes a breaking change to
`/v1` — those get a new path.

## Unreleased

### Added

- `POST /v1/chart` accepts an optional `conventions` object choosing the
  astronomical conventions for that chart alone: `node_model` (`"true"` — the
  default — or `"mean"`) and `position_type` (`"geometric"` — the default, flag
  word `65810` — or `"apparent"`, flag word `65794`: light-time, aberration and
  deflection applied; no nutation, as for every sidereal position). When the
  request carries the object, the response echoes the effective conventions and
  the flag word under `conventions`. Unknown values and unknown keys are `422`.
  See the README, "Chart: choosing the position conventions".
- `POST /v1/dashas` accepts the same optional `conventions` object, with the
  same values, defaults and validation. `position_type` moves the natal Moon
  the timeline is projected from, and therefore every Vimshottari and Yogini
  boundary (measured on a synthetic 1950 birth: the apparent Moon 0.6761″
  behind the geometric one moves every Vimshottari boundary 4445.1 s later).
  Within about 0.7″ after the Moon enters a nakshatra the two Moons lie in
  different nakshatras, so the first dasha lord itself differs between the
  conventions (README, "Near a nakshatra boundary the first lord itself
  changes"). `node_model` moves no boundary — no dasha here reads a node's
  position — and is accepted and echoed so the selector means the same on both routes. When
  the request carries the object, the response is
  `{"periods": [...], "conventions": {...}}` instead of the bare list. See the
  README, "Dashas: the same selector".
- `GET /source` carries three new fields, always present and required in
  `app/schemas.py::SourceInfo`, computed live on the serving thread on every
  request by `bphs_core/utils.py::probe_sidereal_mode` (the same ayanamsa read
  the chart path uses):
  - `sidereal_mode` (string): `"lahiri"`, `"fagan_bradley"` or `"unknown"`.
    It is `"lahiri"` only when the value lies within 1e-5 deg of Lahiri and the
    declared mode is Lahiri. Anything else is not reported as Lahiri.
  - `ayanamsa_epoch` (string): `"J2000"` (JD 2451545.0).
  - `ayanamsa_deg` (number, finite, 9 decimals): the ayanamsa in force at that
    epoch; `23.857092325` on a healthy service.

  `ephe_loaded` tells the Swiss ephemeris from the Moshier fallback, but it
  cannot tell sidereal modes apart. A thread reverted to swisseph's
  Fagan/Bradley default is 0.883208 deg off Lahiri at J2000 and still reports
  `ephe_loaded: true`. The existing `/source` fields keep their meaning. A
  caller that requires the new fields must treat an older deployment, which
  omits them, as unverified.

### Unchanged

- A `/v1/chart` request without `conventions` is answered byte for byte as
  before (pinned per ephemeris runtime by
  `tests/goldens/chart_default_conventions.json`).
- A `/v1/dashas` request without `conventions` is answered byte for byte as
  before — the same bare list of periods (pinned per ephemeris runtime by
  `tests/goldens/dashas_default_conventions.json`).
- No `/v1` request or response changes with the new `/source` fields: every
  `/v1/*` route answers exactly as before. `/healthz` is unchanged.

### Changed

- `conventions` sent to any route that does not serve it is now a `422`
  instead of being silently dropped: every `POST /v1/` route other than
  `/v1/chart` and `/v1/dashas` — `/v1/strength`, `/v1/yogas`,
  `/v1/special-points`, `/v1/profile`, `/v1/transits`, `/v1/compat`, `/v1/muhurat`,
  `/v1/muhurat/lagna-shuddhi`, `/v1/muhurat/family-lagna-shuddhi` and both
  `/async` submit forms — at the top level of the body and on any person
  inside it (a `/v1/compat` person, a family member). No request without that
  key is affected. On those routes `"conventions": null` is a `422` as well —
  the key is refused whatever its value; only the two routes that accept the
  field read `null` as "no selector".
