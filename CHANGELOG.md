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

### Unchanged

- A `/v1/chart` request without `conventions` is answered byte for byte as
  before (pinned per ephemeris runtime by
  `tests/goldens/chart_default_conventions.json`).

### Changed

- `conventions` sent to any route that does not serve it is now a `422`
  instead of being silently dropped: every `POST /v1/` route other than
  `/v1/chart` — `/v1/strength`, `/v1/yogas`, `/v1/special-points`,
  `/v1/profile`, `/v1/dashas`, `/v1/transits`, `/v1/compat`, `/v1/muhurat`,
  `/v1/muhurat/lagna-shuddhi`, `/v1/muhurat/family-lagna-shuddhi` and both
  `/async` submit forms — at the top level of the body and on any person
  inside it (a `/v1/compat` person, a family member). No request without that
  key is affected.
