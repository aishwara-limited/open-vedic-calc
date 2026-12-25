# Open Vedic Calc

A generic, stateless HTTP service for Vedic astrology (BPHS) calculations.

Computes planetary positions, divisional charts, Shadbala, Bhavabala, Ashtakavarga,
dasha periods, yogas, transits, and special points from birth data.

**License:** AGPL-3.0. Full source available at this repository.

## Self-hosting

```bash
uv sync --frozen        # the exact set in uv.lock, on the interpreter in .python-version
uv run --frozen uvicorn app.main:app --host 0.0.0.0 --port 8000
```

`--frozen` is not incidental, and neither is the interpreter. A universal
`uv.lock` can fork on the interpreter, and this one did at Python 3.11 while
`requires-python` still admitted 3.10 — `numpy` resolved to 2.2.6 below it and
2.4.6 at or above, `timezonefinder` to 8.2.0 and 8.2.5 — and wherever the lock
forks, "the locked set" does not name a single set of versions until the
interpreter is fixed. Even without a fork, the interpreter decides which wheels
and marker-gated packages install, so a base-image tag edit changes what
installs while `pyproject.toml` and `uv.lock` stay byte-identical. That is why
`.python-version` exists, why `requires-python` is exactly `>=` that interpreter,
and why the images, CI and the command above all read it instead of each naming
a version of their own.

Neither package that forked is reached by the compute path as the code stands,
which was measured rather than assumed — with the instrument proven live first,
then counted across every route this service serves and the full test suite:
numpy is called exactly twice, both times at import, building one constant
lookup table inside a dependency — a table measured identical on both sides of
that fork.
So the pin is here to install the set these values were recorded against, not to
guard numpy arithmetic. A floating `pip install -e .` resolves whatever is newest
today instead — measured, that differed from the shipped image on 13 packages
that actually ship.

Developing on it? Add the test extras and run the suite the way CI runs it:

```bash
uv sync --frozen --extra dev
uv run --frozen pytest tests/ -q
uv run --frozen pytest ci/tests/ -q
```

Set the following environment variables:

```
CALC_SERVICE_TOKEN=<any secret>
PUBLIC_SOURCE_URL=https://github.com/aishwara-limited/open-vedic-calc
```

`PUBLIC_SOURCE_URL` is the AGPL-3.0 source offer `GET /source` publishes — where
the Corresponding Source for *your* running instance can be obtained. It is
**optional**: leave it unset and the service serves the built-in default shown
above. Set it when you run a fork or a mirror, so the offer names source a
recipient of your instance can actually fetch.

It must not be blank. An empty, whitespace-only, or non-URL value makes the
service **refuse to start**, in every environment, rather than answer `/source`
with an offer that leads nowhere — a recipient following a blank or broken offer
gets nothing where the license promises code, which is worse than a container
that fails loudly at boot.

Swiss Ephemeris data files: **nothing to do if you run the Docker images.**
`Dockerfile` and `Dockerfile.test` fetch and checksum-verify them during the
build and bake them into `/app/data/ephe`. Do not mount a volume over that
path — it shadows the baked files, and swisseph responds by silently computing
on its built-in Moshier fallback rather than raising.

Running from a source checkout instead (`uvicorn app.main:app`)? Fetch them once:

```
python ci/fetch_swiss_ephemeris.py
```

See `EPHEMERIS_LICENSE.md`.

## Astronomical conventions

Two engines can both be defensible and still disagree, because Vedic astrology has
genuine methodological choices. This service makes them explicitly, so a number
that differs from another tool can be explained rather than guessed at:

| Choice | This service | Where it is set |
|---|---|---|
| Ayanamsa | **Lahiri** (Chitrapaksha) | `bphs_core/utils.py` |
| Lunar nodes (Rahu / Ketu) | **True (osculating) node**; Ketu = Rahu + 180°. A `/chart` or `/dashas` request may ask for the mean node instead ([below](#chart-choosing-the-position-conventions)) | `bphs_core/utils.py`, `LUNAR_NODE_MODEL` |
| Planetary position frame | **Geometric** (`FLG_TRUEPOS`), sidereal, geocentric — flag word `65810`. A `/chart` or `/dashas` request may ask for apparent positions instead ([below](#chart-choosing-the-position-conventions)) | `bphs_core/utils.py`, `POSITION_FLAGS` |
| Primary house frame | **Whole-sign**, counted from the lagna sign | `bphs_core/chart.py` |
| Bhava-Chalit cusps | Sidereal **Placidus**, supplementary only | `chalit_cusps` in the chart response |
| Ascendant and cusps | Computed directly from the Swiss Ephemeris sidereal house call, not from the chart library, in the **same frame as the planets**: nutation in longitude and the mean ayanamsa both removed — flag word `HOUSE_FLAGS` | `bphs_core/utils.py`, `sidereal_houses` |
| Sunrise / sunset | **Disc centre at the true (geometric) horizon** — the classical Hindu convention; `rsmi` words `897` / `898` | `bphs_core/utils.py`, `RISE_FLAGS` / `SET_FLAGS` |
| Ephemeris | Swiss Ephemeris data files; served date range **1800-01-02 … 2400-01-09**, narrowing to **… 2399-12-01** for the electional scan fields | baked into the images; bound in `app/schemas.py` |

That range is the **measured** span of the shipped data files, not the
"AD 1800–2400" label on them. The files stop answering on 2400-01-11, and
swisseph does not error when they do — it silently substitutes its built-in
Moshier ephemeris and returns a plausible result anyway. Rather than serve the
tail off the fallback at HTTP 200 with nothing saying so, dates outside the
measured span are refused with a 422. The bound holds one further day of margin
at each end because a local date spans UTC instants a day either side once
`timezone_offset_hours` is applied. See `EPHEMERIS_LICENSE.md` for the
measurement.

**Every** date a caller can send is bounded — all ten beyond `birth_date` — but
they are bounded by **two** spans, not one, because a *point lookup* and a
*scanned day* ask different amounts of the same files.

**Point-lookup fields — 1800-01-02 … 2400-01-09.** `at_date` (`/v1/transits`),
`from_date` / `to_date` (`/v1/dashas`), and the optional `reference_date` on
`/v1/compat`. These read the instant they name, so the span above — the data,
plus a day of timezone margin at each end — is exactly right for them. Measured,
a transit request reads at most 0.583 d past `at_date`, which is just the
timezone offset.

**Scanned-day fields — 1800-01-02 … 2399-12-01.** The `start_date` / `end_date`
pairs on `/v1/muhurat`, `/v1/muhurat/lagna-shuddhi` and
`/v1/muhurat/family-lagna-shuddhi` (including their `/async` submit forms). A
scanned day is **not** a point lookup: deciding whether its lunar month is
intercalary needs the new moons bracketing it, so computing one day reads up to
**~32 days around it**: 32.031 d forward at most, by the way the new moon is
searched for, and 32.027 d measured. Bounding these to the point-lookup span
therefore let an accepted scan run off the end of the data: at 2400-01-09, 53 of
64 (day, timezone) combinations read past the end of the files and 35 lost
accuracy on days the files *do* cover, at HTTP 200. The upper bound is pulled in
by 39 days so the whole of that reach still lands inside the data. The **lower**
bound is not pulled in, deliberately — the backward search also leaves the files,
but swisseph's fallback is measured *not* to persist in that direction, so
narrowing there would cost range (24 days) and buy nothing. A lagna-shuddhi
scan computes one neighbouring day beyond each end of its request (an instant is
scored against the sunrise-to-sunrise day that contains it, and night windows
reach the next date), so it reads one day further each way; measured, that stays
clean at both bounds and every timezone corner.

Two of these fields used to fault rather than answer — `at_date=9999-01-01`
raised an uncaught `swisseph.Error` and `reference_date=9999-01-01` an uncaught
`OverflowError`, both surfacing as a bare 500 — and the muhurat scan range used
to serve dates past the files at 200 off the fallback. All are 422 now. Each 422
names the offending field, both bounds, **and which of the two spans it is
quoting**, because "outside the range the data files cover" is a true reason for
a point lookup and a misleading one for a scanned day, whose refused dates are
themselves covered by the files.

Two caveats worth knowing, both measured:

- `from_date` / `to_date` and `reference_date` drive **no** ephemeris lookups —
  dasha timelines are projected arithmetically from the natal Moon. Measured on
  a servable request (birth 2390-06-15, `from_date` 2395-01-01), `to_date` at
  2400-01-09, 2450-01-01 and 2500-01-01 all answered 200 with the same 15
  ephemeris calls, the natal chart, though the last runs a century past the
  span. They are bounded for the crash and to keep the point-lookup fields on one
  consistent span, not because a fallback answer was measured behind them (they
  drive none). The cost is that a
  late-born chart can no longer request a timeline running past 2400-01-09.
- Several limbs legitimately look outside the scanned day — the eclipse veto must
  find the *next* eclipse, and the Adhika-Maasa check reads the bracketing new
  moons — so reading past the data at the very
  edge of the range was once unavoidable. Reading past it is not itself the
  defect; no data exists there. The defect is that swisseph *keeps* the fallback
  afterwards, so a later lookup at a date the files **do** cover answers
  analytically too, and that happens *inside* a single library call where no
  restore can intercept it. Two things close it, and they are different in kind:
  `_is_eclipse_day` restores the ephemeris state on the way out, and the
  scanned-day fields are now bounded so the searches have nothing to run off in
  the first place. Measured after both: the low end loses no accuracy (zero
  in-span fallback across 58 dates sampled 1800-01-02…1801-07-14, despite most of
  those scans' calls answering from the fallback at dates with no data); the
  interior is clean, including multi-day range scans at every timezone; and the
  end-of-range residue is **gone for every date the service accepts** — the walk
  over the last accepted days finds zero in-span fallback at every timezone
  corner, where the same walk at 2400-01-09 lost 122–226 calls per request.
  One attribution correction, since the earlier text carried it: the residue was
  **not** principally the *tithi* search. Measured per limb, `drik.tithi` has the
  **smallest** out-of-day reach (+1.998 d); the two that actually reached the end
  of the data were `drik.lunar_month` (+31.834 d) and `drik.yogam` (+24.859 d).
  Neither is called any more: the engine solves the new moons and the limb ends
  itself, and only the new moons still reach that far.

The node model is the choice most likely to explain a visible discrepancy.
Measured over 1800–2400 at one-day steps against the real Swiss data files, the
true and mean nodes differ by up to **1.98°**, and place Rahu in a different
nakshatra pada on **28.85%** of days, a different nakshatra on 7.19%, and a
different rasi on 3.20%. So if your Rahu is a degree or two from what this
service returns, a mean-node engine is the first thing to check.

That model is pinned deliberately rather than inherited from a dependency
default, and the service refuses to start if its dependency stops honouring it —
see `bphs_core/utils.py` and `tests/test_lunar_node_model.py`.

The **position-flag word** is pinned the same way. Every longitude here is a
*geometric* position (`FLG_TRUEPOS`): the graha's true place on the ecliptic,
without the light-time, aberration and deflection corrections that give an *apparent*
position. Measured over 1800–2400 at one-day steps against the real Swiss data
files, the two frames differ by up to **60.68″** (Mercury, at a superior
conjunction; ~60.81″ at a finer instant) — small next to the
node model, but enough to move a placement across a pada boundary. If your chart
sits within a minute of arc of this service's, an apparent-position engine is the
thing to check. The word is declared as `POSITION_FLAGS` in `bphs_core/utils.py`
and the service refuses to start if the dependency ever builds a different one;
`tests/test_position_flags.py` is the contract.

That guard has fired in anger once. `pyjhora` 4.8.7 changed the word it builds
from `66386` to `65810` — dropping `FLG_NOGDEFL` and `FLG_NONUT` — and the
service refused to start until the change was reviewed and the declaration
re-derived. No served longitude moved: swisseph applies both flags of its own
accord under `FLG_TRUEPOS` and `FLG_SIDEREAL` respectively, so the two words are
the same computation (measured bit-identical across 72 graha-epoch pairs under
both ephemeris runtimes). Every golden in this repository stayed green through
it, which is precisely why the declaration exists.

The **sunrise/sunset convention** is pinned the same way. Every panchanga and
electional limb — tithi, nakshatra, yoga, karana, the thirty muhurtas and the
muhurat/lagna-shuddhi scan — is anchored to the day boundary, and this service
defines that boundary as the Sun's disc **centre** at the **true, unrefracted
horizon** (the classical *madhya-bimba* Surya-Siddhanta convention), not the upper
limb at the apparent, refracted horizon a secular almanac reports. That choice is
a settled decision, not an open question: the disc-centre, unrefracted convention
is the one the Siddhantic tithi arithmetic assumes, while the civil upper-limb
alternative remains a defensible convention a secular almanac uses. Measured at
Colombo on 2024-03-20, the two conventions place sunrise **147.99 s** apart, so a
quietly refracted engine would shift every day-boundary computation. The words are
declared as `RISE_FLAGS` / `SET_FLAGS` in `bphs_core/utils.py`, distinct from the
ephemeris frame above, and the service refuses to start if the dependency ever
builds a different one; `tests/test_rise_set_flags.py` is the contract.

## API

The API contract is defined in `app/schemas.py` (request/response models) and the
endpoint table below. `/docs` and `/openapi.json` are intentionally disabled at
runtime (unauthenticated introspection endpoints were a security risk) — there is
no served or committed OpenAPI document; read `app/schemas.py` for the exact
shapes.

Endpoints under `/v1/`:

| POST | `/chart` | Full chart: D1–D60, lagna, ayanamsa |
| POST | `/strength` | Shadbala, Bhavabala, Ashtakavarga |
| POST | `/dashas` | Vimshottari / Yogini / Char dasha periods |
| POST | `/yogas` | All 284 yogas incl. Viparita Raja |
| POST | `/transits` | Saturn/Jupiter gochara, Sade Sati, Vedha |
| POST | `/special-points` | Arudha, Upapada, Atmakaraka, Karakamsa |
| POST | `/compat` | Ashtakoota (36 points), Mangal dosha, dasha overlaps |
| POST | `/compat/porutham` | Tamil ten poruthams: per-match grades and counts, no verdict |
| POST | `/compat/porondam` | Sinhala twenty porondam: per-match grades and counts, no verdict |
| GET | `/source` | License, source URL, running commit, live ephemeris (`ephe_loaded`, `ephemeris_source`, `ephemeris_license`), live sidereal mode and J2000 ayanamsa (`sidereal_mode`, `ayanamsa_epoch`, `ayanamsa_deg`) |

### Chart: choosing the position conventions

`/chart` serves every graha under the conventions declared above — the true
node and geometric positions. A request may name the other member of either
pair for that chart alone, with the optional `conventions` object:

```json
{"name": "...", "birth_date": "1952-06-20", "birth_time": "12:00:00", "...": "...",
 "conventions": {"node_model": "mean", "position_type": "apparent"}}
```

| Field | Values | Default |
|---|---|---|
| `node_model` | `"true"` — the osculating node; `"mean"` — the mean node. Ketu is always Rahu + 180°. | `"true"` |
| `position_type` | `"geometric"` — flag word `65810` (`FLG_SWIEPH\|FLG_TRUEPOS\|FLG_SPEED\|FLG_SIDEREAL`), no light-time, aberration or deflection; `"apparent"` — flag word `65794`, the same word without `FLG_TRUEPOS`, so the ephemeris applies light-time, annual aberration and gravitational deflection | `"geometric"` |

- **Without the selector** (the key omitted, or `null`) the response is exactly
  what it was before the selector existed, byte for byte, and carries no
  `conventions` key.
- **With the selector** (even `{}`), the response adds
  `"conventions": {"node_model": ..., "position_type": ..., "position_flags": ...}`
  — the conventions the numbers were actually computed under, with the Swiss
  Ephemeris flag word the positions were requested with.
- **Validation is closed.** Any other value, any other key inside `conventions`
  (a misspelling is not ignored), or a non-object is a `422`. The selector is
  served by `/chart` and `/dashas` only ([below](#dashas-the-same-selector)).
  Sending `conventions` anywhere else is a `422` — on every other `POST /v1/`
  route (`/strength`, `/yogas`, `/special-points`, `/profile`, `/transits`,
  `/compat`, `/muhurat`, `/muhurat/lagna-shuddhi`,
  `/muhurat/family-lagna-shuddhi` and both `/async` submit forms), at the top
  level of the body and on any person inside it (a `/compat` person, a family
  member) — because those routes compute under the declared conventions and
  would otherwise drop the key silently. **That includes `"conventions": null`:**
  on the two routes that accept the field, `null` means "no selector" and is
  answered as if the key were absent; on every other route the key itself is
  refused, whatever its value, so `null` is a `422` there too.
- **"Apparent" here is apparent in the sidereal frame.** Swiss Ephemeris applies
  no nutation to a sidereal position — the zodiac is measured from the mean
  equinox of date — so `apparent` and `geometric` differ by exactly light-time,
  aberration and deflection: up to about 61″ for Mercury (at a superior
  conjunction), ~20.5″ for the Sun,
  under 1″ for the Moon, nothing for the mean node. Both stay in the frame the
  ascendant and cusps are served in.

**What moves and what cannot.** Everything in the response that reads a graha
longitude follows the selector, consistently: each graha's sign, degrees,
nakshatra, pada lord, dignity, retrogression (from the same call's speed),
whole-sign and Bhava-Chalit house, conjunctions and aspects, combustion,
gandanta, every divisional chart, and the per-planet rashi drishti. Nothing that
reads no graha longitude can move: the lagna and its lord, the yoga karaka, the
ayanamsa, the house system, the Bhava-Chalit cusps and the rashi drishti sign
table. Rahu and Ketu are served retrograde under either node model.

#### Dashas: the same selector

`/dashas` accepts the same `conventions` object, with the same values, defaults
and validation. Every period it serves — each Vimshottari mahadasha and
antardasha, each Yogini dasha — is projected arithmetically from **one** number,
the natal Moon's sidereal longitude: the Moon's nakshatra picks the first lord,
and the fraction of that nakshatra already traversed at birth is the fraction of
the first dasha already elapsed. So:

- **`position_type` moves every boundary.** The apparent Moon is where it is
  *seen* — light-time and aberration applied, under 1″ from the geometric Moon,
  and always behind it. A Moon `d` degrees further on has elapsed
  `d / (360/27) × Y` more of a first dasha of `Y` years, so every boundary of
  that system moves by the same interval. Measured on the real Swiss data for a
  synthetic 1950-06-15 06:00 (UTC+5:30) birth: the apparent Moon is **0.6761″**
  behind the geometric one, 97.7% of the way through Rohini, so the Moon
  mahadasha — and every Vimshottari boundary after it — falls **+4445.1 s**
  (1 h 14 min) **later**, and every Yogini boundary (Siddha, 7 years) **+3111.6 s**
  later. The shift is that large only because a nakshatra is 48000″ and a
  dasha is years long; it can still move a boundary across a calendar date.
- **Near a nakshatra boundary the first lord itself changes.** The rule above
  holds while both Moons are in the same nakshatra. The apparent Moon lags the
  geometric one by **0.66–0.76″** (measured over the served span at one-day
  steps), so a birth within about **0.7″** — roughly a second of time — after
  the Moon enters a nakshatra puts the geometric Moon in the new nakshatra and
  the apparent Moon still in the old one. The **first** dasha lord then differs
  between the two conventions: the default timeline opens with the new
  nakshatra's lord, barely begun, while the `apparent` timeline opens with the
  previous lord, all but finished, and hands over to the default timeline's
  first lord as its second mahadasha (the first Yogini dasha changes the same
  way). Each timeline still follows its own
  Moon exactly — every later boundary is that Moon's arithmetic — but the
  shift between the two is no longer `d / (360/27) × Y` for a single `Y`: it
  is the unfinished remainder of the previous lord's years plus the elapsed
  part of the next lord's, two different `Y`s. Measured on the real Swiss data
  at a synthetic place (latitude 10, longitude 20, UTC):
  1975-03-03 13:22:24 UTC — geometric Moon in Anuradha (Saturn), apparent in
  Vishakha (Jupiter); 2003-03-03 06:03:33 UTC — Purva Bhadrapada (Jupiter)
  against Shatabhisha (Rahu); 2031-03-04 00:53:17 UTC — Punarvasu (Jupiter)
  against Ardra (Rahu).
- **`node_model` moves nothing on this route, and is accepted anyway.** No
  dasha served here reads a node's *position* — Rahu and Ketu appear only as
  dasha lords — and the node model does not move the Moon, so the mean-node and
  true-node timelines are identical to the microsecond. It is accepted and
  echoed so that one selector means the same thing on every route that serves
  it, rather than being a `422` on one route and accepted on the other.
- **Without the selector** (omitted, or `null`) the response is the bare JSON
  **list** of periods, exactly as before, byte for byte.
- **With the selector** (even `{}`) the response is an **object** carrying the
  same periods and the echo, because a list has nowhere to put one:

  ```json
  {"periods": [{"lord": "Moon", "level": "mahadasha", "system": "vimshottari", "...": "..."}],
   "conventions": {"node_model": "true", "position_type": "apparent", "position_flags": 65794}}
  ```

  The shape follows the request alone — a caller that never sends
  `conventions` never sees the object.

### Muhurat: the event's place and zone

A muhurat is a time for an event, so its sunrise, Rahu Kala, chogadiya and
rising sign belong to where the event is held, and its clock times to that
place's zone **on each scanned date** — London is UTC+1 in July and UTC+0 in
December, so no single fixed offset is right for a July birth chart and a
December event at once.

`/v1/muhurat`, `/v1/muhurat/lagna-shuddhi` and
`/v1/muhurat/family-lagna-shuddhi` (and their `/async` forms) take three
optional fields, given together or not at all (422 otherwise):
`event_latitude`, `event_longitude` and `event_timezone`, an IANA zone name
(`Europe/London`, matched without regard to case; the tz database's older alias
names such as `GB` and `US/Eastern` are accepted; an unknown name, or
`Factory`, which is the zone of no place, is a 422). They are kept separate from
the person: the person's own coordinates and `timezone_offset_hours` still place
the birth moment and the natal Moon.

With them:

- every scanned date is computed at the event's place, on the UTC offset in
  force on that date (the offset at local noon), from the tz database in the
  locked `tzdata` package, never the host's own copy. Each zone's full history
  is read, and its continuing rule is applied past the last transition the data
  lists, so a date in 1850 or in 2399 is on the clock its zone's rules give it;
- a date whose local noon the zone skipped or repeated has no offset to choose
  (`Pacific/Apia` skipped 2011-12-30; in `America/New_York` noon ran twice on
  1883-11-18). It is a 422 `muhurat_limb_error` naming the limb `utc_offset`,
  and an `/async` job for it ends in `error` with a message naming that limb.
  The electional scans also read the day either side of the request, so a
  request for 2011-12-31 at `Pacific/Apia` is refused the same way, naming
  2011-12-30;
- the electional scans score an instant before sunrise in the vaara that began
  at the previous sunrise, whose windows were computed on that earlier date's
  offset. Their minute axis is absolute time, so across a night-time clock
  change such an instant is still matched against those windows, and counted
  from that sunrise, in real elapsed time;
- on a clock-change day no wall time is scored that does not exist, that names
  two different instants, or that lies on the other side of the change from the
  day's own offset (`bphs_core/event_clock.py`);
- in the family scan every member is scored at that one place and zone, so one
  wall time is one absolute instant for the whole group, while each member's
  natal Moon still comes from their own birth chart.

Without them a request behaves as it always has: the person's coordinates and
one fixed offset for every date.

On `/v1/muhurat` a day panel runs from its own sunrise to the next sunrise and
is read wholly on its own date's offset. So the panel of the day **before** a
clock change shows that night's windows **after** the change on the old offset:
an hour off the wall clock, and able to name a time that does not exist. For
London, the 2026-03-28 panel lists a window starting at 01:30 and ends at 05:48
for a sunrise the wall clock shows as 06:48; the 2026-10-24 panel ends at 07:47
for a 06:47 sunrise. The panel of the change day itself starts at a sunrise
after the change and holds no window before it.

### Muhurat: panchaka-rahita, per instant

Panchaka-rahita belongs to an instant, not to a day. Add the tithi (1–30 from
Shukla Prathama), the vaara (1–7 from Sunday; the vaara runs from sunrise to the
next sunrise), the nakshatra (1–27 from Ashwini) and the lagna (1–12 from Mesha)
in force at the instant, and divide by nine: remainder 1 is Mrityu panchaka, 2
Agni, 4 Raja, 6 Chora and 8 Roga; 0, 3, 5 and 7 are free (`Shubha`). The lagna
is the sidereal ascendant computed exactly as the chart computes it — and so is
the `lagna_sign` every scored instant of the electional scans serves, so an
instant's panchaka, its own `lagna_sign` and the chart cast for that instant
name the same lagna. This is the
remainder rule of the muhurta literature as daily panchanga tables publish it
(commonly attributed to Muhurta Chintamani; the attribution is not verified
against a printed text). Sources differ on which name goes with which
remainder; none consulted differs on which remainders are free.

- Every `/v1/muhurat` day serves `panchaka_segments`: its Vedic day, sunrise to
  the next sunrise, cut wherever the remainder changes, as
  `{start_jd, end_jd, remainder, name, is_free}` with `[start_jd, end_jd)` in
  UTC Julian Days. The segments tile the day exactly.
- The electional scans put `panchaka` (`{remainder, name, is_free}`) on every
  scored instant — `best_instant`, `top_samples`, each solo alternative, each
  family member — and `member_panchaka` on each family alternative.
- It is recorded, not applied: no activity vetoes on it and it moves no score.
- The vaara, and so the panchaka, turns at this module's sunrise: the centre of
  the Sun's disc on the true horizon, with no refraction (the declared sunrise
  convention above). That is about four minutes after the refracted upper-limb
  sunrise many printed panchangas use (New Delhi, 2026-12-16: 07:10:55 against
  07:06:42), so for those few minutes around sunrise the vaara here, and the
  panchaka with it, is still the previous day's where such a table has already
  moved on.
- A day whose segments cannot be computed or do not tile it, and an instant no
  segment covers, fail with `422` `muhurat_limb_error` (`limb: "panchaka"`).
  Nothing defaults to free.

The engine computes this itself; it does not use the library's
`panchaka_rahitha`, whose formula adds one to an already 1-based tithi, nor its
rising-sign table, whose backward search was measured landing days to months
from the real sign entry.

### Wedding (vivaha) muhurta (`/v1/muhurat/vivaha`)

A wedding is held at one venue for two people, so this scan takes one venue
(`venue_latitude`, `venue_longitude`, `venue_timezone`, an IANA zone) and both
partners, each by `birth_nakshatra` and natal `moon_sign` (the star must lie in
the sign, or 422), with an optional natal `lagna_sign`, and a `role` of `bride`
or `groom`. Each partner's limbs carry the role in their names (`bride_tara`);
two partners of one role are numbered in request order (`bride_1_tara`,
`bride_2_tara`). No birth data is needed. It steps through every minute of the
profile's allowed clock hours on each of the venue's civil dates
`start_date`..`end_date` (the scanned-day span and the
`MAX_LAGNA_SHUDDHI_DAYS` cap apply) and applies the wedding rules as **vetoes**.
The list below is the strictest reading; "What each tradition vetoes" says which of
them a profile only scores, and why:

- the eleven wedding nakshatras (Rohini, Mrigashira, Magha, Uttara Phalguni,
  Hasta, Swati, Anuradha, Mula, Uttara Ashadha, Uttara Bhadrapada, Revati),
  with Magha pada 1, Mula pada 1 and Revati pada 4 excluded;
- Amavasya, the Rikta tithis (4, 9, 14), the Dagdha and Hutashana
  weekday-tithi doshas, Tuesday;
- Vishti, Shakuni, Chatushpada and Naga karanas; Vyatipata, Vaidhriti,
  Vishkumbha, Atiganda, Shula, Ganda and Vyaghata yogas;
- Rahu kalam, Yamagandam, Gulika kalam, Durmuhurtam and Varjyam. For a Saturday
  the sources place Durmuhurtam either at the first two of the day's fifteen
  muhurtas or at the third, the one the `/v1/muhurat` day panel serves:
  `durmuhurtam_saturday` (D21) selects `both` (default, the strictest),
  `first_two` or `third`;
- Venus within 10 degrees of the Sun (8 if retrograde) or Jupiter within 11, or, for
  the `north` profile, the days either star is not seen at the venue at all;
- the forbidden solar months of the profile, 12 hours either side of a
  sankranti, and an Adhika month, read at the instant (it begins and ends at a
  new moon, whatever the hour) whatever `limb_reference` is. The two new moons
  that bracket the instant are solved from the ephemeris, and the Sun's sign at
  each names the month;
- every venue date that the visible phase of an eclipse touches. The phase runs
  from the first contact to the last while the Moon or the Sun is up at the
  venue (for the Moon, the penumbral contacts), so an eclipse that crosses
  midnight vetoes both dates, not only the date of its maximum;
- for the `north` profile, Chaturmas: from the instant Ashadha Shukla Ekadashi
  (Devshayani) begins until Kartika's bright fortnight opens the season again,
  read from the amanta lunar month of the instant (Pitru paksha lies inside it).
  The sources differ on where it ends, so `chaturmas_end` (D20) selects the
  reading: `dwadashi_sunrise` (default, the strictest) opens at the first sunrise
  at which Dwadashi, the day of Tulsi vivah, has begun; `ekadashi_sunrise` at the
  first sunrise at which Ekadashi (Prabodhini) has; `ekadashi_instant` at the
  instant Ekadashi begins, which can be the afternoon of a day still named
  Dashami;
- the lagna: a rasi lagna and navamsa that are BOTH in the avoided class
  (Aries, Leo, Scorpio, Capricorn, Aquarius; Gemini, Virgo and Libra are best),
  the water-to-fire lagna gandanta, a malefic in the lagna, 7th or 8th, Venus in
  the 6th, the Moon in the 6th, 8th or 12th, papa kartari of the lagna or the
  7th, and an event lagna 8th from either partner's natal Moon or natal lagna;
- for **each** partner: a Vipat, Pratyak or Naidhana tara, and the Moon in the
  4th, 8th or 12th from the natal Moon.

A minute is served whole, so it must be clear of every veto from the second it
opens to the second it closes: a veto that begins or ends inside the minute
vetoes it, under its own rule. Every veto, whatever its rule, is then widened by
the guard band (`guard_minutes`, 2 by default): a minute that comes within that
many minutes of a vetoed instant is vetoed under the same rule, marked `D11`. The
band is counted in real time, not on the clock face. It crosses sunrise (a minute
of the previous vaara is vetoed by a window that opens at the next sunrise),
civil midnight, the edge of the allowed hours and a change of the venue's clock
(the instants before the change are not offered, and still guard the ones after
it). `guard_minutes: 0` is allowed and means no margin beyond the rule: a served
minute can touch a veto and never overlaps one. The one resolution limit is a
veto shorter than a minute that lies wholly inside one minute.

`step_seconds` (default 60, whole minutes up to 3600) is a sampling step, not a
resolution. The allowed hours are sampled at their first minute, every step after
it, and at their last minute, so a step longer than the hours still answers.
Around every sample that clears the panchanga, the scan evaluates each minute out
to the neighbouring samples, so every served window and core begins and ends on a
minute-exact veto boundary at any step. A coarse step can miss a window that lies
wholly between two samples; it never serves a vetoed minute.

An instant that clears every veto is scored from 50 by the bonuses and
penalties of the rule set (weekday, paksha, star tier, tara and chandra bala,
lagna class, Vargottama, benefic placements, panchaka-rahita, Abhijit, the
profile's time preference). Consecutive clean minutes that each score 50 or more
and share a rasi lagna form a window; its core is the longest run of a best-class
navamsa. Bands: Excellent (80+, no penalty larger than 5), Good (65+), Fair
(50+); a minute below 50 is not offered, so it ends the window it would have
belonged to. `band`, `core_score` and `adjustments` are those of the core's
midpoint, and `min_score` is the lowest score of any minute in the window. The
stated lagna is read at the start of each minute, and a lagna change is not a
veto and carries no guard, so the sign can turn within the last minute of a
window. A window belongs to one venue date: one that reaches midnight ends at
`24:00`, and what follows it is a window of the next date. The response holds the
top three dates, at most two windows each,
at least 60 minutes apart, ranked by band, core score, a core of 12 minutes or
more, Shukla paksha (the two tamil profiles) and then the earlier date and time. A date
with no window whose panchanga passes at some minute, and whose every such
minute fails a lagna rule, is listed under `lagna_not_clean_dates` with status
`panchanga_pure_lagna_not_clean` and the lagna rules that failed, capped at Fair
and never offered as a window. A date where the lagna passes at some minute but
no window bands Fair or better is not listed there.

#### What each tradition vetoes

`profile` is `sinhala` (default), `tamil` (Tamil Nadu practice), `tamil_jaffna`
(a Jaffna almanac's) or `north`. **veto** means the minute is never offered;
**score** means it is offered and ranked lower, with the reason in `adjustments`.
A cell in *italics* is still open: the tradition's own sources disagree or are
silent, the reading is the one this engine already had, and the response lists it in
`disputed_rules` with the reason. The table and that list are one table in the code,
`bphs_core/vivaha_sources.py`. The sources were read as search extracts, not as opened
pages, and "no source was found" does not mean that none exists. How many points a
scored rule costs is this engine's own choice: no source gives a number.

<!-- wedding rules: begin -->
| Rule (variant field) | `north` | `tamil` | `tamil_jaffna` | `sinhala` |
|---|---|---|---|---|
| Closed solar months (`solar_months`) | *Cancer to Libra, Sagittarius, Pisces* [1][2] | Cancer, Virgo, Sagittarius [6] | the same; Gemini, Leo and Pisces middling [5] | *Gemini, Virgo, Sagittarius, Pisces* [9][17] |
| Extra lunar month (`adhika_masa`) | veto [1][2] | *veto* [6] | *veto* [5] | *veto* [9] |
| Chaturmas (`chaturmas_end`) | *veto, to the first sunrise of Kartika Shukla Dwadashi* [2] | not used | not used | not used |
| Twelve hours either side of a sankranti | veto [4] | *veto* | *veto* [5] | *veto* |
| A date with a visible eclipse | veto [4] | veto [7] | *veto* | *veto* |
| The three days either side of an eclipse (`eclipse_vedha`) | *score* [4] | *score* [7] | *score* | *score* |
| Tuesday (`tuesday`) | *score* [2][10] | veto [6][7][8] | veto [5] | *veto* [9][12] |
| New moon | veto [2] | veto [6][7] | *veto* | veto [12] |
| Full moon (`purnima`) | *not barred* [2][10] | *not barred* [7] | *not barred* | veto [12] |
| Rikta tithis (4th, 9th, 14th) (`rikta`) | *score* [2][4][10] | *veto* [6][7][16] | *veto* [5] | *veto* [9][12][13] |
| 8th tithi (Ashtami); the 9th where Rikta is only scored (`ashtami_navami`) | *score* [2][10] | veto [6] | *veto* | *score* [12] |
| Dagdha and Hutashana (weekday with tithi) (`weekday_tithi`) | *score* [2] | *veto* | *veto* | *veto* [13] |
| Rahu kalam, Yamagandam, Gulika, Durmuhurtam, Varjyam (`day_windows`) | score [2] | veto [6][7][8] | veto, Gulika score [5] | *veto* |
| Saturday's Durmuhurtam (`durmuhurtam_saturday`) | *the first three of the day's fifteen muhurtas* | *the first three of the day's fifteen muhurtas* | *the first three of the day's fifteen muhurtas* | *the first three of the day's fifteen muhurtas* |
| Clock hours searched (`allowed_hours`) | the whole day | *04:30 to 19:00* | *04:30 to 19:00* | *04:30 to 19:00* |
| The Moon's star (`moderate_nakshatras`) | veto outside the eleven [2] | *veto outside the eleven* [16] | veto outside the eleven [5] | *veto outside the eleven* [9][13] |
| Magha and Mula pada 1, Revati pada 4 | veto [4] | *veto* | *veto* | veto [12][13] |
| Vyatipata, Vaidhriti and five more yogas | *veto* [2] | *veto* | *veto* | *veto* [9] |
| Vishti (Bhadra) karana (`vishti`) | veto [2][4] | *veto* | *veto* | veto [13] |
| Shakuni, Chatushpada and Naga karanas | veto [2] | *veto* | *veto* | *veto* |
| Venus or Jupiter near the Sun (`combustion`) | *veto while the star is set* [2][3] | *veto within the orb* [15][16] | score [5] | *veto within the orb* [9] |
| Days either side of that (`combustion_buffer_days`) | veto, 3 days [2] | not used | not used | not used |
| Star and Moon of each partner (`partner_bala`) | *one of the two is enough* [2] | star veto; Moon veto in the 8th, score in the 4th and 12th [7][8] | the same [5] | *both veto* |
| The bad stars counted again (2nd and 3rd nine) (`tara_repeats`) | *veto* | *veto* [7] | score [5] | *veto* |
| A partner's own birth star (`janma_tara`) | *score* | *score* [7][8] | *veto for the groom but for the 10th, score for the bride* [5] | *score* |
| Panchaka (`panchaka`) | *Mrityu by the Sun's degree, veto* [1][2][4] | Mrityu and Roga by the lagna, veto [7][8][10] | *the same* | *score* |
| Lagna and navamsa both in the avoided class (`lagna_sign`) | score [2][10] | *veto* [7][8] | *veto* | *veto* [12] |
| The navamsa alone (`navamsa_rule`) | *not barred* [1][2] | not used | not used | *not barred* [14] |
| The water-to-fire edge of the lagna | veto [4] | *veto* | *veto* | *veto* |
| Malefic in the lagna (`malefic_in_lagna`) | veto [1][10] | veto [7] | *veto* [5] | *veto* |
| Malefic in the 7th | veto [1][10] | veto [6][7] | *veto* | veto [12] |
| Malefics in the 8th (`malefics_in_8`) | *Mars veto; Rahu and Ketu score; the Sun and Saturn free* [1][11] | all veto [6][7] | all veto [5] | all veto [12][14] |
| Benefic in the 7th (`house_rule`) | veto [1][10] | *score* [6][7] | *score* [5] | *score* [12] |
| Benefic in the 8th (`house_rule`) | veto [1] | veto [6][7] | veto [5] | *score* [12] |
| Kartari: malefics on both sides of the lagna or the 7th (`kartari`) | *veto when they close in on the lagna, uncancelled; else score* [1][4][10] | *any veto* | score [5] | *any veto* |
| Venus in the 6th, Moon in the 6th, 8th or 12th | veto [1][10] | *veto* | *veto* | *veto* |
| Saturn 12th, Mars 10th, Venus 3rd, lagna lord 6th or 8th, Moon in the lagna (`lagna_faults`) | veto [1] | not used | not used | not used |
| Lagna 8th from a partner's natal Moon or lagna | veto [1][2] | *veto* | *veto* | *veto* |
| A weakened planet, or friendly lords, excuses a fault (`fault_exceptions`) | yes [1] | not used | not used | not used |

Sources:

- [1] Muhurta Chintamani: marriage chapter, verses 13, 44, 46-47, 55, 67, 73-74 and 84-91 ([edition 1](https://archive.org/details/muhurta-chintamani-hindi), [edition 2](https://archive.org/details/UCCy_muhurta-chintamani-of-rama-daivajnya-with-commentary-by-pyarelal-mishra-chhannul)).
- [2] Drik Panchang: its rules and its yearly list ([rules](https://www.drikpanchang.com/shubh-dates/info/choosing-auspicious-marriage-date.html), [yogas](https://www.drikpanchang.com/panchang/yoga/prohibited-marriage-yoga.html), [rising signs](https://www.drikpanchang.com/shubh-dates/sanskara/marriage/vivaha-muhurat-dates.html), [yearly list](https://www.drikpanchang.com/shubh-dates/shubh-marriage-dates-with-muhurat.html?year=2027)).
- [3] Asta tables: Drik Panchang on the setting and rising of the two stars ([Venus](https://www.drikpanchang.com/planet/asta/shukra-asta-date-time.html), [Jupiter](https://www.drikpanchang.com/planet/asta/guru-asta-date-time.html)).
- [4] Future Samachar: a Hindi astrology magazine ([1](https://www.futuresamachar.com/hi/marriage-muhurata-1527), [2](https://www.futuresamachar.com/hi/auspicious-muhurt-for-marriage-1197)).
- [5] Raghunatha Iyer almanac: the Vakya almanac of Kokuvil, Jaffna, for 2023-24, printed pages 25, 78 and 79 ([Noolaham library](https://www.noolaham.org/wiki/index.php/சோபகிருது_வருஷ_வாக்கிய_பஞ்சாங்கம்_2023-2024)).
- [6] nithramatrimony: a Tamil matrimony site ([wedding times](https://nithramatrimony.net/horoscope/thirumana-suba-muhurtham-kurikka-therinthu-kolla-vendiyavai)).
- [7] mronlineastro: a Tamil astrology site ([Tamil](https://mronlineastro.com/weddingdatefixing2), [English](https://mronlineastro.com/en/wedding-date-fixing)).
- [8] Dinakaran: a Tamil newspaper ([1](https://m.dinakaran.com/article/news-detail/545524), [2](https://www.dinakaran.com/good-time-to-confirm-marriage-bond/)).
- [9] Divaina: a Sinhala newspaper, on the kona months; the wedding days of its weekly column are in `tests/goldens/vivaha_published_days.json` ([103299](https://www.divaina.lk/nakatha/103299), [11107](https://www.divaina.lk/extras/11107), [122101](https://www.divaina.lk/nakatha/122101)).
- [10] Raman: B. V. Raman, *Muhurtha* ([scan](https://archive.org/details/in.ernet.dli.2015.128092), [web copy](https://astrologerjolly.tripod.com/muhurtha.htm)).
- [11] Brihat Samhita: 103.8 ([translation](https://www.wisdomlib.org/hinduism/book/brihat-samhita/d/doc229367.html)).
- [12] Sithmalaya: a Sinhala magazine, on the time of a wedding ([article](https://www.sithmalyaya.com/article/wedding/other/56)).
- [13] Daily Mirror: a Sri Lankan newspaper ([stars](https://www.dailymirror.lk/jyotisha-news/Significance-of-Nakshatra-in-Marriage-Muhurta/312-206681), [ten faults](https://www.dailymirror.lk/print/jyotisha-news/Dasa-Maha-Dosha-that-spell-failure-or-doom/312-195271)).
- [14] Daily News: a Sri Lankan newspaper ([article](https://dailynews.lk/2024/05/17/features/543136/muhurtha-or-auspicious-time-for-marriage-part-2/)).
- [15] Kanyasasi: a Tamil astrology site, on the setting of Venus ([article](https://kanyasasi.com/index.php/articles/87-sukra-asthamanam)).
- [16] tamildot: a Tamil calendar of muhurtham days, which may not be meant for weddings alone ([calendar](https://calendar.tamildot.com/subha-muhurtham-dates)).
- [17] Dinamina: a Sinhala newspaper ([archive](https://archives1.dinamina.lk/2017/09/06/%E0%B7%80%E0%B7%92%E0%B7%81%E0%B7%9A%E0%B7%82%E0%B7%8F%E0%B6%82%E0%B6%9C/40482)).
<!-- wedding rules: end -->

**The 2nd house from the lagna** is a rule not applied. [6] and [7] want it clean with
the 7th and the 8th, and [12] wants no malefic in it; here a planet there neither bars
nor lowers a minute. `rules_not_applied` says so (`second_house_empty`).

**Libra** is the one place where a publisher's rules page and its own yearly list
disagree: [2] excludes it, and the list opens it once Chaturmas ends. The published
rule is the default; `solar_months: north_open_libra` follows the list.

**The star's own setting** (`combustion: rising_setting`). Venus or Jupiter is seen
when it rises before the Sun, or sets after it, with the Sun far enough below the
horizon: 6.3 degrees for Venus (5.5 while it closes on the Sun as an evening star),
9.5 before sunrise and 7.7 after sunset for Jupiter. Between its last and first
appearance it is set (Asta), at that venue. The values reproduce all twenty-nine
published events found on the pages of [3], in seven cities. **The venue matters.**
Far from the equator the star can stay lost for months: [3] has Venus set at Berlin
from 17 April to 22 October 2027, and at New Delhi from 21 July to 9 September. Farther
north still, there are days on which the star does not cross the horizon. Where it stays
below, it is not seen and the day is one of its Asta. Where it stays above, there is no
setting or rising to judge by, and that day alone is closed as `combust`. Neither fails
the search. A
request that wants a fixed distance from the Sun instead asks for
`combustion: narrow_orb` (6.5 degrees for Venus, 11 for Jupiter) or `orb`.

`tests/goldens/vivaha_published_days.json` holds published wedding days of each
tradition, with their sources. Each is offered by its profile, at a stated minute,
or its rejecting rules are named, and a test holds both.

`disputed_rules` lists every open cell of the request's profile: the `rule`, its
`disagreement` id and `selector`, the reading `in_force`, the `alternatives` and the
`reason`. A rule that no variant moves has `null` for its `disagreement` and `selector`,
and no alternatives. One rule can be listed twice, under two disagreements. `selectors` names the reading in force under every id, never `profile`.

Every point where the
sources disagree is an explicit field of `variants`, named by its disagreement
id in the response's `selectors`: `limb_reference` (D1, the tithi, nakshatra,
pada, Moon sign, yoga, karana, partner Tara/Chandra bala and 4-limb panchaka's
tithi and nakshatra at the instant or at sunrise, to the second and not to the
minute the sunrise is printed as; the lunar month, the ghati either side of a
tithi junction, and the event lagna chart are always those of the instant), `rikta` (D2),
`solar_months` (D3), `purnima` (D4), `tuesday` (D5), `ashtami_navami` (D6),
`moderate_nakshatras` (D7), `combustion_buffer_days` (D8), `eclipse_vedha`
(D9), `vishti` (D10), `guard_minutes` (D11), `panchaka` (D12), `allowed_hours`
(D13), `house_rule` (D15), `janma_tara` (D16), `chandra_259` (D17),
`dhanu_lagna` (D18), `lagna_list` (D19), `chaturmas_end` (D20, `north` only),
`durmuhurtam_saturday` (D21), `weekday_tithi` (D22), `day_windows` (D23),
`combustion` (D24), `adhika_masa` (D25), `partner_bala` (D26), `tara_repeats` (D27),
`malefics_in_8` (D28), `kartari` (D29), `lagna_faults` (D30), `fault_exceptions`
(D31), `lagna_sign` (D32), `navamsa_rule` (D33) and `malefic_in_lagna` (D34). D14 concerns only the printed Sinhala names of two
tithis and changes no verdict. Rules this scan does not apply are listed in every
response's `rules_not_applied`. A venue and date with no sunrise-to-sunrise day
is the 422 `muhurat_limb_error` of the other muhurat scans. So is a date whose
guard band reaches one: where the sunrise falls within minutes of midnight, the
band of the date's first or last minute lies in the day of the second date before
or of the date after, and that day is computed too. The error names the date that
has no day.

### Compatibility (`/v1/compat`)

Ashtakoota is scored for an **ordered** pair: `person_a` is the **groom** (boy)
and `person_b` is the **bride** (girl). Varna, Vasya and Gana give a different
score when the two are swapped, and so does Yoni for two animal pairs (horse
with deer, buffalo with lion), so a caller must send the pair in that order;
the request shape is unchanged and the field descriptions in `app/schemas.py`
say the same.

BPHS does not define the koota tables. The scheme and its 36 points follow the
marriage chapter (Vivaha-prakarana) of Muhurta Chintamani. The Vasya, Yoni and
Gana point tables are the ones saravali.de publishes (the address redirects to
saravali.github.io: `astrology/koota_vashya.html`, `koota_yoni.html` and
`koota_gana.html`), bride on the rows and groom on the columns as the pages
label them; the Vasya table is also the `vashya_map` of Maitreya 8, the program
that site documents. They are typed into `bphs_core/compat.py` from those
publications, never read from a library. PyJHora 4.8.7 carries arrays labelled
as that site's, but its Vasya array differs from the page in 14 of the 25
cells and its Yoni array in two (a horse bride with a deer groom, a lion bride
with a buffalo groom); where they differ, the page is served. Published tables
differ cell by cell, so a score that differs from another calculator's by a
point or two in one of these kootas is a table choice, not an error. The vasya
group follows the Moon's sign and, in Sagittarius (0-15 deg nara, 15-30 deg
chatushpada) and Capricorn (0-15 deg chatushpada, 15-30 deg jalachara), the
half of the sign it occupies: the site's page gives the Capricorn split, and
Maitreya 8's `getVashya` gives both. Classical nadi-dosha cancellations are not
applied. `tests/test_ashtakoota_classical_tables.py` pins every table cell and
every nakshatra pada by hand.

Mangal dosha (in `/v1/compat` for each partner, and in `/v1/profile` for one
chart) follows BPHS ch. 80 vv. 47-49 alone. The dosha is present when Mars is
in the 1st, 4th, 7th, 8th or 12th house counted from the lagna (v. 47); the 2nd
house of the southern verse is not used, and nothing is counted from the Moon.
It is cancelled when a natural benefic of BPHS 3.11 (Jupiter, Venus, the waxing
Moon, or Mercury when no malefic shares his sign) joins Mars or casts its aspect
on him (v. 47), or when the partner's chart carries the same uncancelled yoga
(vv. 48-49). The verses grade nothing, so no severity is served, and the
popular cancellations (Mars in Aries, Scorpio or Capricorn; an Aries or Scorpio
lagna or Moon; Mars in the 2nd in Gemini or Virgo) are not applied.
`tests/test_mangal_dosha_bphs.py` pins every house against every benefic.

### Star matching: porutham (`/v1/compat/porutham`) and porondam (`/v1/compat/porondam`)

Two star-based marriage-compatibility systems, computed from the Moon's
nakshatra, pada and sign of each partner: the Tamil ten (pathu porutham) at
`/v1/compat/porutham` and the Sinhala twenty (visi porondam) at
`/v1/compat/porondam`. They are not the Ashtakoota of `/v1/compat` and share
none of its point tables: the Vasya table here, for one, is the sign-to-sign
table of these systems, not the Ashtakoota vasya groups.

**Request.** The pair is ordered and the roles are named: `bride` and `groom`,
each given in exactly one of two forms —

- `{"birth": {...}}`, the same person fields `/v1/chart` takes. The Moon is the
  chart's own (its unrounded sidereal longitude, Lahiri), and the birth weekday
  is the sunrise-to-sunrise vaara at the birthplace (this service's sunrise:
  disc centre, no refraction). Where the Sun does not rise that day the
  weekday is `null`.
- `{"star": {"nakshatra": "Rohini", "pada": 2, "birth_weekday": "Monday"}}`,
  for a star and pada known from a family record; `birth_weekday` is optional.

A request naming neither role (`person_a`/`person_b`), a person in both forms or
neither, an unknown key, or a pada outside 1-4 is a `422`. Every count runs
from the bride: the star count `c` (the same star is 1), the reverse count and
the sign count `r`, all inclusive. Boundaries are half-open — a Moon exactly on
a star, pada or sign boundary belongs to the later one — and a Moon within one
arc-minute of any of them is served with `near_boundary: true`.

**Response.** Per match: `key`, `number`, `name`, `grade` (`uttama`,
`madhyama`, `adhama` or `not_assessed`), `present` (`true` for uttama or
madhyama, `null` when not assessed), `contested_cell` and `notes`; then the
counts over the points assessed (`assessed`, `not_assessed`, `uttama`,
`madhyama`, `adhama`, `present`). **No verdict is served**: how many matches a
couple needs is not settled, so the response carries grades and counts and
nothing that says "good", "acceptable" or "not recommended".

- The Tamil ten are Dinam, Ganam, Mahendram, Stree Deergham, Yoni, Rasi, Rasi
  Athipathi, Vasiyam, Rajju and Vedhai. `principal_absent` lists any of Dinam,
  Ganam, Yoni or Rasi graded adhama, and `nadi` is an extra reported line that
  is never counted among the ten.
- The Sinhala twenty run Nakath to Graha. Dina (19) needs both birth weekdays
  and is otherwise not assessed; Graha (20) has no computable rule and is
  always not assessed, so `assessed` is 18, or 19 with both weekdays.
  `star_count_28` and `ayusha_difference` are the Ayusha inputs (the 28-star
  circle, with Abhijit between Uttara Ashadha and Shravana).

**Exceptions are reported, never applied.** Each classical cancellation
(`T-X2`..`T-X8`, `S-X1`..`S-X8`) is served with the matches it concerns
(`applies_to`), whether one of them is absent (`fault_present`), and each of
its conditions with `holds`: `true`, `false`, or `null` when the condition
needs more than the two stars (chart strength, the Graha point). An exception
never turns an absent match into a present one.

**The rules and their variants.** The rules are a reconciliation of two
independent rule specifications, each re-checked against its sources (B. V.
Raman's *Muhurtha* as tabulated, the Sinhala Wikipedia article on porondam, a
Lankadeepa column on Ayusha, Tamil- and Sinhala-language pages). Where sources
disagree the reconciled reading is the default, and every other reading is a
named variant the caller selects in `variants` — never a silent branch. The
variant names and the rule each applies are in the field description in
`app/schemas.py`; a variant of the other system, an unknown name, or two
variants that answer the same question (for example `V-RASI-R` with
`V-RASI-B`) is a `422`. `contested_cell: true` marks a couple whose cell the
sources grade differently or leave ungraded (four Pakshi cells, six Bhuta
cells, mixed kiri/hara Vruksha and any Revati couple, an Ayusha difference of
0, four Linga pairs, the Nakath same star with the bride's pada earlier, and
Yoni pairs whose default animal-only grade differs from the gendered Yoni
reading selected by `V-YONI-SEX`).

`tests/test_porondam_golden.py` pins thirty couples on which both input
specifications and the reconciliation agree, plus thirty-two contested couples
per variant; `tests/test_porondam_rules.py` pins every table, rule, variant and
edge case (the same star, padas, two-sign stars, boundary degrees).

### Errors

Request-validation failures return `422` with `{"detail": [...]}` (the standard
FastAPI shape). Two engine-compute failures have their own structured shapes. When a
muhurat/electional limb that decides *which* time can be recommended cannot be
computed for the requested date/place, the engine raises rather than fabricating
a day frame, and the synchronous routes surface that as a `422` naming the limb:

```json
{"detail": {"code": "muhurat_limb_error", "limb": "sunrise",
            "target_date": "2026-05-26", "message": "..."}}
```

The stable `code` is the field to branch on; `limb` names what failed. This is
returned instead of an opaque `500`, and never as a `200` with an empty or
partial result. On the async scan-job endpoints the same failure is reported in
the job's `error` field on poll, not as an HTTP error on submit.

Two polar-latitude limits produce `muhurat_limb_error` deterministically:

- **Polar day / polar night (`limb: "sunrise"` or `"sunset"`):** on dates where
  the Sun neither rises nor sets at the event latitude (or on the following
  date, whose sunrise closes the Vedic day), no day frame exists and the
  request is refused immediately.
- **At or beyond the polar circles (`limb: "panchaka"`):** where
  `|latitude| >= 90° - true obliquity` (~66.56° in 2026; ~66.53° in 1800 to
  ~66.61° in 2399, symmetric across North and South) at any point across the
  combined civil and Vedic day span, even on dates outside the solstice
  polar-day/night windows that still have a real sunrise and sunset, a cap of
  the ecliptic never sets and the opposite cap never rises. Because the eastern
  horizon no longer traverses all twelve signs in order, the rising-sign
  (*udaya lagna*) sequence the panchaka-rahita segments are cut from does not
  exist (the sign rising times of Surya Siddhanta III.41–45, corrected by the
  ascensional difference of II.61–62, Burgess 1860 — verse numbers from an
  online rendering of Burgess, not checked against a printed edition). The
  engine detects this edge up front in the day
  frame and returns `422` `muhurat_limb_error` naming `limb: "panchaka"` and the
  polar-circle rising-sign limit. Equatorward of it the day is served: the
  panchaka segments read the ascendant only inside the Vedic day, so the narrow
  sub-circle band where the library's backward rising-sign search used to fail
  (`66.56°` on `2026-03-20`: it searched back into days when that latitude lay
  beyond the circle) is now served, with signs rising in under a second there.

The second is a birth with no classical Shadbala. Tribhaga, hora and vara bala
(BPHS 27.12-13) are counted from sunrise and sunset, so where the Sun neither
rises nor sets around the birth (polar day or night) `/strength`, and the
Bhavabala note of `/compat`, return a `422` rather than a number:

```json
{"detail": {"code": "strength_undefined", "message": "..."}}
```

Three further answers are worth knowing as a caller:

- `birth_time` is a **local clock time** (`HH:MM[:SS[.ffffff]]`). A value that
  carries a zone — `10:30:00+05:30`, `10:30:00Z` — or a bare number is refused
  with a `422`; the offset from UTC is given in `timezone_offset_hours`.
- A scan job is polled on the route of the scan that created it. Its id on the
  other scan's job route is a `404`, the same as an id that was never issued.
- A wrong `X-Calc-Service-Token` is a `401` whatever bytes it holds.

### Strength

`/strength` computes Shadbala and Bhavabala itself (`bphs_core/strength.py`),
by Brihat Parashara Hora Shastra chapter 27 in R. Santhanam's translation
wherever BPHS gives a rule or a number, and by the Surya Siddhanta (Burgess)
where BPHS is silent: the ahargana behind the year and month lords, the mean
longitudes and sighroccas of the cheshta kendra, and the victor of a planetary
war. Each verse is cited beside the code that applies it. One rule of the
chapter is not applied: BPHS 27.30-31, which adds or takes a rupa for the
grahas occupying a bhava and gives 15 virupas by the rising type of its sign.
Bhavabala is served as the three components named below. All six components
are served in rupas (virupas / 60); every sub-bala but drik and yuddha is held
inside its classical range by reducing each arc past six signs before dividing
by three. `minimum_bala` is the required Shadbala of BPHS 27.32-33.
`bhava_adhipathi_bala` is the full Shadbala of the house lord, `bhava_drik` the
bhava drishti bala (BPHS 27.29), and `bala_total` adds the bhava digbala
(BPHS 27.28) to both.

`vimshopaka` is the Dashavarga Vimshopaka Bala of BPHS ch. 7 vv. 20-27
(`bphs_core/vimshopaka.py`). In each of the ten vargas a graha in its own sign
scores 20; otherwise it scores by its compound relationship with the lord of
that varga sign (BPHS 3.55-58: the natural relationship combined with the
temporary one read from the rasi chart) — 18, 15, 10, 7 or 5 for a great
friend, friend, neutral, enemy or great enemy. There is no separate step for
exaltation or debilitation. Each varga contributes its weight times that score
over 20, and the weights total 20. `grade` serves the four bands of BPHS
7.26-27 (below 5, 5-10, 10-15, 15 and over) as `very weak`, `weak`, `good` and
`excellent`.

`ashtakavarga` carries the Bhinnashtakavarga and Sarvashtakavarga by the
benefic places of BPHS ch. 66, which `bindu_score` in `/v1/transits` also
reads. Four rows of that chapter differ from the variant table many printed
tables and programs carry: the Moon's places from the Moon, Mars and Jupiter
(vv. 46-48) and Venus's from Mars (vv. 56-58). The totals per graha are the
same in both, so the difference shows only sign by sign.

### Dignity

The `dignity` of each rasi-chart placement honours the degree arcs of BPHS
3.49-54 (`get_rasi_dignity` in `bphs_core/utils.py`): moolatrikona holds only
its arc — the Sun Leo 0-20, the Moon Taurus 3-30, Mars Aries 0-12, Mercury
Virgo 15-20, Jupiter Sagittarius 0-10, Venus Libra 0-15, Saturn Aquarius 0-20
— and the rest of the sign is the graha's own sign; the Moon is exalted only in
Taurus 0-3 and Mercury only in Virgo 0-15. Every other exaltation and
debilitation holds the whole sign. The divisional charts are judged by sign
alone (`get_planet_dignity`), as BPHS 27.2-4 judges each varga. The lagna
lord's dignity in the muhurat scan reads the same arcs.
