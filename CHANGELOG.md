# Changelog

Notable changes to the HTTP API and to the numbers it serves. The API is
versioned by path (`/v1/`); an entry here never describes a breaking change to
`/v1` — those get a new path.

## Unreleased

### Removed — BREAKING

- **`panchaka_free` is removed from every day of `POST /v1/muhurat`**, in
  place, with no compatibility field. This is a deliberate exception to the
  path-versioning rule above, decided for this change: the value was wrong far
  more often than right, and keeping it under any name would keep serving it.
  A caller that reads it must stop; a caller that only tolerates its absence
  needs no change. Measured on the code removed, against the classical rule
  evaluated at local noon, it was wrong on 164 of 260 samples (five latitudes
  from the equator to 60° N, 52 weekly dates in 2026). Three causes stacked:
  - the library formula behind it adds one to a tithi index that is already
    1-based, so its remainder was always the rule's plus one (the verdict flips
    in 8 of the 9 remainder classes, and the named panchaka is always wrong);
  - its rising-sign table came from a backward search that measured from
    minutes to 136 days away from the real sign entry, matched by hour of day
    only, with about four minutes a day covered by no interval and served as
    free;
  - panchaka-rahita is a property of an **instant**, not of a day: one noon
    reading differed from the rule at 45–48% of daytime minutes, and every day
    sampled held both free and not-free windows.

### Added

- `POST /v1/compat/porutham` (the Tamil ten poruthams) and
  `POST /v1/compat/porondam` (the Sinhala twenty porondam): star-based marriage
  compatibility for a named `bride` and `groom`, each given as a birth or as a
  nakshatra and pada. Each match is graded `uttama`, `madhyama`, `adhama` or
  `not_assessed`, with counts over the points assessed; **no verdict** is
  served. Classical exceptions are reported with whether their conditions hold,
  never applied. Regional readings are selected by name in `variants` (closed
  enums; a variant of the other system or two conflicting variants is a
  `422`). See the README section "Star matching".

- **`POST /v1/muhurat/vivaha`**: a wedding muhurta scan for a couple at one
  venue. Both partners are given by birth star and natal Moon sign; the scan
  steps through every minute of the profile's allowed hours, applies the
  wedding rules as vetoes (wedding nakshatras and gandanta padas, Rikta,
  Amavasya, Tuesday, Vishti and the fixed karanas, Vyatipata and Vaidhriti,
  Rahu kalam, Yamagandam, Gulika, Durmuhurtam and Varjyam, Venus or Jupiter
  combust, every date the visible phase of an eclipse touches, an Adhika month
  at the instant, Chaturmas for the north profile, the lagna's sign class with
  its navamsa, the event-chart house conditions, ashtama lagna, and each
  partner's tara and chandra bala), widens every veto by a guard band in real
  time, and ranks the clean same-lagna windows, whose edges are minute-exact at
  any `step_seconds` and whose every minute scores 50 or more. A window that
  reaches the end of the date ends at `24:00`. Each disagreement between sources
  is an explicit request field with a documented default. See the README.

- **The wedding rules of `/v1/muhurat/vivaha` follow each tradition's own sources.**
  The README's table names the source of every rule. The `north` profile now only
  scores Tuesday, the Rikta tithis, the weekday-tithi doshas and the day's windows;
  asks for one of star and Moon for each partner; closes Venus and Jupiter by their
  own setting and rising at the venue; bars Mrityu panchaka by the Sun's degree; and
  reads the classical house rules whole: the 7th empty, no benefic or lagna lord in
  the 8th, five further lagna faults, and the text's own exceptions. The `sinhala`
  closed months are the four kona months, so Cancer opens and Gemini and Pisces
  close. The `tamil` profile keeps the 8th empty of benefics and lets the 4th and
  12th Moon lower the score. A new profile, `tamil_jaffna`, follows a Jaffna
  almanac. What the sources leave open keeps its earlier reading, is a named variant
  (thirteen new selectors, D22 to D34, and new values of D2, D3, D5, D7, D8, D12, D15
  and D16) and is listed in the new response field `disputed_rules`. That
  list is every open cell of the README's table, both printed from
  `bphs_core/vivaha_sources.py`; a rule that no variant moves is listed with a null
  `disagreement` and `selector`. A rule on the 2nd house, which two Tamil sources and one
  Sinhala source state, is named in `rules_not_applied`. Far from the equator, a day on
  which Venus or Jupiter does not cross the horizon is closed on its own instead of
  failing the search. The response's
  `selectors` names the reading in force, never `profile`.

- Every day of `POST /v1/muhurat` carries `panchaka_segments`: the Vedic day
  from sunrise to the next sunrise, cut wherever the panchaka remainder
  changes (at every lagna, tithi and nakshatra boundary). Each segment is
  `{"start_jd": <float>, "end_jd": <float>, "remainder": 0-8, "name": <str>,
  "is_free": <bool>}`, half-open `[start_jd, end_jd)` in **UTC** Julian Days;
  the segments tile the day exactly. `name` is one of `Mrityu` (1), `Agni`
  (2), `Raja` (4), `Chora` (6), `Roga` (8), or `Shubha` for the free
  remainders 0, 3, 5 and 7. The remainder is (tithi 1–30 + vaara 1–7 from
  Sunday, sunrise to sunrise + nakshatra 1–27 + lagna 1–12) mod 9, every limb
  taken at the instant; the lagna is the sidereal ascendant computed the way
  the chart computes it (as is every scan's `lagna_sign`, below). The vaara
  turns at this service's sunrise (disc centre, true horizon, no refraction),
  about four minutes after a refracted upper-limb sunrise. Segment boundaries
  are bisected to 8.64 ms. The remainder-to-name mapping is the commonly
  published one and differs between sources; `is_free` does not.
- `POST /v1/muhurat/lagna-shuddhi`: `best_instant` and every entry of
  `top_samples` carry `panchaka` — `{"remainder", "name", "is_free"}` at that
  instant — and every alternative carries the same object as `panchaka`.
- `POST /v1/muhurat/family-lagna-shuddhi`: every `per_member` entry carries
  that member's `panchaka`, and every alternative carries `member_panchaka`,
  `[{"name": <member>, "panchaka": {...}}, ...]` in member order (the lagna,
  and so the panchaka, depends on the member's place). Its `panchaka` is
  `null`. The `/async` forms of both scans serve the same shapes.
- Panchaka is **recorded, not applied**: it vetoes no instant and moves no
  score. A day whose segments cannot be computed, or do not tile the day, and
  an instant no segment covers, fail with `422` `muhurat_limb_error`
  (`limb: "panchaka"`) — never a default of free.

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

- **The `marriage` activity of the lagna-shuddhi scans now prefers a Gemini,
  Virgo or Libra navamsa lagna**, not a fixed-sign one. The wedding texts list
  those three as the best wedding lagnas and Leo, Scorpio and Aquarius among
  the ones to avoid, so the old fixed-sign preference rewarded two avoided
  signs. A fixed-sign navamsa now earns the marriage bonus only by Vargottama
  or, for Taurus, the benefic-lord fallback. **Served answers move, and not
  always up.** At Colombo for 19 to 25 April 2027 and a person born under Rohini,
  the best instant goes from 22 April 04:45 (Pisces lagna, Scorpio navamsa,
  Kshema tara, 0.93, `Excellent`) to 23 April 14:39 (Leo lagna, Leo navamsa,
  Pratyak tara, 0.92, `Fair`): the ranking is by score, and a bad tara caps the
  band. Over 26 one-week scans of 2027 (every second week) for the same person,
  9 answers moved: the navamsa served was one of the three best on 9 weeks
  instead of 5 and one to avoid on 6 instead of 13, and the bands went from 25
  `Excellent` and 1 `Fair` to 24 `Excellent` and 2 `Good`.

- **A lagna-shuddhi scan now sees a Varjyam that began two dates before.** On a
  clock far from the Sun a date's sunrise can fall late in the evening, and the
  last Varjyam of the Vedic day it ends can run past midnight. A scan that began
  on the next date never computed that day, so `in_varjyam` was false inside the
  window: at 23.81° N 90.41° E on UTC, 2027-04-10 from 00:00 to 00:41. The day is
  now computed when its Varjyam can reach the first requested date, and one that
  has no day frame is the usual `422`. Nothing else moves: at eleven places on
  their own clocks (34° S to 66.5° N), read at every third minute of a year, every
  instant is in the same windows as before.

- **`is_adhik_maasa` no longer depends on the clock or the sunrise.** The two new
  moons that bracket the date's local noon are now solved from the ephemeris. The
  library call behind the flag guessed them from the sunrise, looked two days
  either side, and extrapolated when a new moon lay further out. On a clock six
  hours from the Sun, a new moon close to a sankranti then took the wrong sign, in
  both directions: at 0° 92° W on UTC-12 the flag was false on 1869-04-28 to 05-01,
  inside Adhika Vaishakha, and at 45° N 88° W on UTC-12 it was true on 2199-10-30
  and on 1 to 3 November, inside a regular Ashvin. The electional scans that bar an
  Adhika month move with it. At ten cities on their own clocks no date from 1800
  to 2399 was found to change.

- The electional scans (`/v1/muhurat/lagna-shuddhi`,
  `/v1/muhurat/family-lagna-shuddhi` and their `/async` forms) take each
  instant's `lagna_sign`, `lagna_lord` and event navamsa from the **chart's**
  ascendant — the sidereal house call `/v1/chart` uses — instead of the
  tropical ascendant less the mean ayanamsa, which kept the nutation in
  longitude in (5.4 to 14.8 arcsec over 2026-27, measured every 6 h at three
  sites on the Swiss data; up to about 19 arcsec of either sign in other
  years). The engine now has one ascendant convention: every ascendant it
  computes (the chart, shadbala, the scans and the panchaka segments) comes
  from the same sidereal house call, so an instant's lagna, its panchaka and
  the chart for the same instant always agree. The two ascendants differ by the
  nutation in longitude, so a scored instant can change only within about a
  second of a lagna sign entry or of an event-navamsa (3°20′) boundary.
  Measured over 60 days at five sites, solo and family scans (784,557 scored
  instants): 493 instants moved, every one within 1.2 s of such a boundary.
  **Served results can move with them.** A served best instant, top sample,
  alternative or window edge that sat on such a minute can now come one
  minute later or one minute earlier, depending on the sign of the nutation
  in longitude: later while it is positive, as it is through 2033, and
  earlier while it is negative, from mid-2034 to late 2043 (measured: it
  first turns negative between April and August 2034, and positive again
  between July and November 2043). Or the move can give way to another
  candidate. At 0° N 75° W, for example, the 2026-12-01 marriage and travel scans served 02:49 as lagna
  Libra; the chart at 02:49 is Virgo, and both scans now serve 02:50, Libra,
  as the chart does. The 2027-01-16 business scan there moved from 02:41 to
  02:42: at 02:41 the old ascendant put the event navamsa in Scorpio, while
  the chart's navamsa lagna is Libra. Each such move is a correction: the
  new value agrees with `/v1/chart` at that instant (its lagna, and the
  lagna of its navamsa chart), and the old one did not. A caller that
  replays stored scans will see these one-minute differences.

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
