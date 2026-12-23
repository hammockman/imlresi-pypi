# Changelog

## 0.0.52 (2026-12-24)

### Added

- `Trace.content_hash()` and `imlresi.trace.content_hash()`: a hash of the
  measurement itself (instrument, drill time to the second, drill and feed
  data in hundredths). Unlike `hash()`, it's the same whatever the file
  format and doesn't change between imlresi versions. It equals resi-db's
  `traces.content_hash` (checked on 1,142 traces of every stored format), and
  HQP's pipeline can use it to tell whether a trace has been processed.
- `ResiResultSet.to_duckdb()` keeps `RadialMOEMethod` (some `.Resi` files
  have it from app 4.5.8 on). Databases without the column get it. Results that differ only in
  it aren't duplicates, but one stored without a value matches any: importing
  the same file into an older database again still skips it, and leaves the
  stored value empty.
- `imlresi.__version__`, the installed package's version (#7).
- `Trace.process_using_resiapi(..., api="v2")` and
  `ResiResultSet.load_traces(..., api="v2")` use ResiAPI's v2 API
  (`/v2/predict`, ResiAPI 1.8 on). `/predict` stays the default.
  - `api_uri` is the server's base URL; its `/v2/predict` or `/predict` also
    works.
  - The ctrlset goes in the request's `sData` under the names the server's
    FQResi has, which imlresi asks for once per server at `/v2/controls`.
    `TreeClass` and `MOEmodel` count as one control. `fixCoef` is dropped,
    and any other control the server's FQResi doesn't have raises
    `ValueError` before anything is sent.
  - v2 adds no values of its own, and there is no default `WebSite`: FQResi 4
    and 5.7 fail without one, so send it in the ctrlset. `/predict` sets
    `"HQP"`. When FQResi fails with `WebSite` left at its default, the
    `ResiAPIError` says so.
  - The reply is flattened to `/predict`'s layout, so `get_*()` and
    `load_traces` read it as before. The parts only v2 has (sources,
    provenance, `RPMCoef`'s source, FQResi's warnings) are under
    `reply["v2"]`, and FQResi's own fields win over the copied provenance.
    v2's 400 and 422 errors come back as a `ResiAPIError` listing the
    problems.
  - Checked end to end by the ResiAPI session: all 9,235 HQP 2025-26 traces
    through ResiAPI 1.8.0 v2, on FQResi HQP_2021_FROZEN, gave the same
    replies as live /predict (8080), field by field.
- `process_using_resiapi` raises `ValueError` for a ctrlset with only one of
  `RPMCoef.a` and `RPMCoef.b`, on v1 and v2.

- `ResiResultSet.load()` reports `.Resi` packages that hold traces from more
  than one instrument (`ResiCode`). FQResi's upload takes slope, intercept,
  Resource and RPMCoef for every trace from the first trace's instrument,
  and the web app's Rerun writes one slope and intercept to every row. So in
  such a package, rows from the other instruments may carry the wrong
  calibration, and their densities and MOE with it. Nothing is changed:
  each row keeps its own stored `ResiCode`, `rSlope`, `rIntcpt` and
  `Resource`, so the stored results still reproduce.
  - A `MixedInstrumentWarning` (exported) names the instruments with their
    row counts and the calibration pattern.
  - `ResiResultSet.package_info[path]` gives `instruments` (`ResiCode` to
    rows, in order of first appearance) and `calibration_pattern`:
    `uniform-uncalibrated` (1/0 on every row), `uniform` (one other value
    on every row: the suspect case), `per-instrument` or `mixed`. Its
    `rerun` gives the package-level rerun state (`rSlope`, `rIntcpt`,
    `reRunMethod`) when the web app saved one.
  - `ResiResult.calibration_source` is `uncalibrated`, `first-instrument`
    (another instrument's row with the first instrument's slope and
    intercept) or `own-or-unknown`. `first-instrument` can also mean two
    instruments share a value, such as a generic 8.3/200, so check the row
    against an instrument table (ResiIDcodes) before correcting it. imlresi
    doesn't ship that table.
- A `calibration` argument for `ResiResult.recompute_corr_trace()`,
  `recompute_den_trace()`, `recompute_cum_den_trace()`,
  `Trace.process_using_resiapi()` and `ResiResultSet.load_traces()`
  processes each trace with its own instrument's calibration. It takes a
  mapping from `ResiCode` to `rSlope`, `rIntcpt`, `Resource` and `RPMCoef`,
  or a function `(resi_code, obj)` that returns one, for choosing by app
  version or equation type. imlresi holds no instrument data.
  - Recomputing uses the mapping's values instead of the stored ones. The
    result itself isn't changed.
  - The API request carries them, and ResiAPI uses them instead of its own
    lookup. They replace the default ctrlset's `Resource`. A ctrlset passed
    in that disagrees with them raises `ValueError`.
  - `rSlope` and `rIntcpt` must be given together (`ValueError`
    otherwise). ResiAPI uses a request's `RPMCoef` from 1.7.0 on; when an
    older server's reply shows it used the instrument's own instead,
    `process_using_resiapi` warns. ResiAPI refuses a `Resource` it doesn't
    know, which comes back as `ResiAPIError`.
  - An instrument missing from a mapping keeps its own calibration, with a
    warning. An `RPMCoef` passed directly to `recompute_*` overrides the
    mapping's.

### Changed

- The default ctrlset of `Trace.process_using_resiapi()` sends `MOEmodel`
  as well as `TreeClass` (both `Density`). `MOEmodel` is FQResi's name for
  `TreeClass` since 2024. The frozen 2021 API knows only `TreeClass`, and
  ResiAPI 1.5 leads with `MOEmodel`; both accept the pair.
- `get_descriptor()` treats `TreeClass` and `MOEmodel` as the same field, as
  it does `DOB` and `DBHOB`. A `.Resi` file in the 5.6.0 layout (which has
  `MOEmodel`) used to lose its model in `to_duckdb()`, which asks for
  `TreeClass`.

- `Trace.process_using_resiapi()` sends a trace whose feed profile is up to
  `feed_tolerance` (default 2) samples longer or shorter than drill, with feed
  trimmed or padded with its last value at the far end, and a warning, instead
  of raising `ResiAPIError`. About 1 in 2,000 IML `.pdc` files (firmware
  1.78-1.83) differ by 1 or 2 samples; ResiAPI takes them either way, and only
  its feed-force results see the change. `feed_tolerance=0` keeps the old
  refusal, `None` matches any length. The trace itself is unchanged.
- `Trace.read()` warns when feed and drill differ in length.
- Binary `.rgp` files (firmware up to 1.32) are split into drill and feed by
  the header's feed flag and sample count, instead of by how much data there
  is. Undamaged files read as before: 6,436 field traces give the same
  result. In damaged ones, data past the header's count used to end up in
  `drill` and is now left out, and in a file cut short part-way through the
  feed data, that part is now in `feed` instead of `drill`. Both warn. The
  `hash()` of such a trace changes.
- Binary `.rgp` files from instruments with electronics 2.04 2.00 2.00
  (firmware 1.32) read correctly. Their header has two strings ("TIMBER",
  "1.02 ") that older instruments leave empty, and that `read_bin` read as part
  of a fixed-length block, so the drill and feed data started 11 bytes out and
  came back as noise (and comments were lost). Older files read as before:
  all 8,822 field traces give the same result.
- Binary `.rgp` and PD-Tools `.txt` traces: the header's maximum drill and
  feed amplitudes (`max_drill_amplitude`, `max_feed_amplitude`, and
  `ampMaxDrill`, `ampMaxFeed` in `to_json()`) were the wrong way round, and
  now match the drill and feed data, as in IML's own JSON. This changes
  `hash()` for every binary and txt trace where the two differ (32,239 binary
  and 3,654 txt traces in one database), and so the ResiAPI request for them,
  but nothing else: ResiAPI doesn't use them. PD-Tools' JSON conversions of
  binary traces have them the wrong way round in the file itself, and are
  read as they are.

## 0.0.51 (2026-12-01)

### Fixed

- `ResiResultSet.load()` reads `.Resi` files whose resTraces and feedTraces
  elements are `list(trace = <vector>)` and `list(feedTrace = <vector>)`,
  instead of raising `TypeError`. Any other named list raises `ValueError`.
- Elements without a name in an otherwise named trace list are read by
  position when the other names agree with the rows, instead of left out.

## 0.0.50 (2026-12-01)

### Check tables merged by 0.0.49 and earlier

- **Tables holding a FileName more than once.** `to_deltalake(mode='merge')`
  of one result overwrote every row of its FileName.

### Fixed

- `to_deltalake(mode='merge')` by default (`merge_key=None`) matches on
  FileName as before, and on FileName, ResiCode and SampleDate when a
  FileName being merged repeats in the data or the table.
- A merge drops rows identical in every column, and raises `ValueError`,
  writing nothing, when its key doesn't tell the remaining rows apart (e.g.
  one trace with two different results). This also applies to the first
  merge, which creates the table, and to an explicit `merge_key`. Otherwise
  an explicit `merge_key` is used as given: it still updates every table
  row it matches, so pass None rather than 'FileName' for the new default.

## 0.0.49 (2026-12-01)

### Check data read by 0.0.48 and earlier

- **Packages that repeat a FileName.** Rows of a `.Resi` file sharing a
  FileName could get another row's drill, feed, ring positions and density
  arrays, and each got the ring and board rows of all of them. Writing such
  a set lost all but one of the rows' arrays.

### Fixed

- `ResiResultSet.load()` gives each row of a repeated FileName its own
  arrays, ring and board rows, and RSdf row. What can't be attributed to
  one row is left out, with a warning.
- `to_dotresi()` writes every row's arrays when a FileName repeats.
- `Trace.read()` reads a text export without a feed profile as an empty
  feed instead of raising `ValueError`.

## 0.0.48 (2026-11-08)

### Fixed

- `Trace.read()` on an empty file (e.g. a failed copy) raises
  `ValueError: ... empty file, not a trace` instead of `IndexError`. Any
  other file it doesn't recognise and that is too short for a PD-Tools 1.22
  text export raises `ValueError: ... not a trace file imlresi reads`.

## 0.0.47 (2026-10-30)

### Check data written by 0.0.46 and earlier

- **Recomputed densities.** Densities from `recompute_den_trace()` in
  0.0.46 and earlier (and anything stored from them) differ from the app's: by ~0.3% for traces not drilled at
  2500 rpm (wrong default RPM coefficient), and by up to ~1.2% for
  NonLinear-baseline files from app 5.0–5.4. Densities written by the web
  app itself are unaffected. `.Resi` files written by this library may hold
  such recomputed `denTraces` (they are no longer written).

### Added

- `Trace.process_using_resiapi()` and `ResiResultSet.load_traces()` take
  `auth`, the API server's login (a `(name, key)` pair or any requests
  auth), sent only to an `https://` server.

### Fixed

- `imlresi[delta]` installed pyarrow 26, which needs numpy 2, alongside
  imlresi's numpy 1 and failed on import; the extra now caps `pyarrow <26`.
- `recompute_den_trace()` with the NonLinear baseline used FQResi's current
  correction for every app version. Files from app 5.0–5.4 (and
  4.5.4–4.5.x) were made with the earlier void-volume correction; the
  library now follows the app version, and matches app 5.0.0 densities
  exactly (it was ~1.2% off). Eglobulus used the wrong sigmoid offset
  (6 instead of 7.5).
- Density recomputation used RPM coefficients a=-0.8, b=1 when a file
  doesn't store them (4.2.4 files never do); FQResi uses -0.786, 1 for
  every instrument but one. Traces measured at other than 2500 rpm were
  ~0.3% off; they are now exact.
- Density recomputation for app 5.0–5.4 files used the standardisation
  FQResi adopted for app 5.5 (it matters at other than 2000 mm/min and
  2500 rpm); those files now use the earlier formulas. An unknown Resource
  is no longer standardised as RadiataPine (FQResi leaves it as is from
  5.5). The Ln equation's mean now covers exactly FQResi's samples. Checked
  against FQResi's own R code (`tools/fqresi_reference.py`).
- `to_dotresi` and `save_traces_to_dotresi` filled in missing `denTraces`
  and `cumDenTraces` with the library's own recomputation, which then read
  back as the app's. For raw traces saved without API results, the inputs
  were placeholders (diameter = trace length, no baseline correction,
  slope 1), so those densities were meaningless. Only densities from the
  app or the API are written now; recompute them with
  `recompute_den_trace()`. Density stored as text by the app is written
  back as numbers.
- Paths: relative `Files/...` and `Tables/...` paths were always taken to
  mean the Fabric lakehouse (`/lakehouse/default/...`), even outside Fabric;
  now only when the mount exists and no such local path does. `abfss://`
  URIs that aren't OneLake were silently rewritten to a wrong lakehouse path;
  they now raise `ValueError`. `to_dotresi` resolves paths the same way as
  reading does, so `Files/x.Resi` names the same file in both.
- `to_deltalake` used Spark whenever a session was active, even when
  given `storage_options` (which Spark ignores) or when delta-rs was
  wanted; the new `engine` argument chooses, and `storage_options` imply
  delta-rs. A schema-merging Spark merge set
  `spark.databricks.delta.schema.autoMerge.enabled` for the rest of the
  session; it now uses the merge's own schema evolution.
- Reading a `.Resi` file had no size limits, so a file of a few hundred
  bytes could make it allocate gigabytes, either as a compression bomb or
  as a compact R sequence (`1:2e9`, stored as just its ends). Data beyond
  `imlresi.dotresi.MAX_RESI_BYTES` (1 GiB once decompressed; real files
  reach ~160 MB) now raises `ValueError`.
- `Trace.get_tilt()` raised `KeyError` for binary `.rgp` and PD-Tools text
  traces, which record no tilt; it returns None, as it already did when
  tilt was off. `get_bark_thickness()`, `get_cambial_boundaries()` and
  `get_wood_only()` failed with `TypeError`/`AttributeError` before API
  processing; like the other result getters, they now warn and return None.

### Changed

- Logging goes through the standard `logging` module (loggers
  `imlresi.trace`, `imlresi.dotresi`) instead of loguru, so applications'
  logging configuration applies; loguru is no longer a dependency.
  Unconfigured, warnings still reach stderr.

## 0.0.46 (2026-10-30)

### Check data written by 0.0.45 and earlier

- **FeedSpeed units.** `.Resi` files, DuckDB databases and Delta tables
  written by `save_traces_to_dotresi` stored FeedSpeed in cm/min (e.g. 200)
  instead of the mm/min the web app uses (2000). The density
  standardisation assumes mm/min, so recomputed density for those traces is
  off. Multiply FeedSpeed by 10 for rows written from raw traces by this
  library; files written by the web app itself are fine.
- **DOB.** Loading a web-app `.Resi` file replaced DOB with the (usually NA)
  DBHOB column, so anything exported from it (`.Resi`, DuckDB, Delta) has no
  DOB. Re-export from the original `.Resi` files.
- **SampleDate.** Traces saved with `save_traces_to_dotresi` lost their time
  of day (00:00:00), and month-first dates such as `10/27/2020` from web-app
  files could be read day-first.
- **`Trace.hash()` of binary and text traces changes.** `to_json()` of a
  binary `.rgp` or PD-Tools text trace wrote `depthMsmt` and `deviceLength`
  in mm where IML's JSON uses cm (154.3 instead of 15.43); they are now in
  cm. Settings these formats lack (`depthPresel`, `feedOn`, ...) are written
  as 0 again, as before February 2026, instead of null. Both change the JSON,
  and so `Trace.hash()`, of every binary and text trace. JSON `.rgp` and
  `.pdc` traces are unaffected. Nothing in FQResi or the Resi API reads the
  two depth fields, so no results were affected by the wrong values.
- **Anything hashing the API request** (e.g. an `md5` of `trace._inp`)
  changes for every trace: besides the above, `process_using_resiapi` now
  sends only the trace's file name, not its full local path.

### Fixed

- `.Resi` writing used invented column layouts: the "4.8.0" one lacked
  DOB, Version, EqnType, MOEmodel, RadialMOEMethod, CheckStatus and
  AdjustRecord (losing EqnType turns an "Ln" calibration into "Linear"),
  and the "4.2.4" one added columns real 4.2.4 files don't have. Layouts
  are now taken from real web-app files ('4.2.4', '4.5.1', '5.6.0'; '4.8.0'
  is an alias of '5.6.0'). A file loaded and written back keeps its own
  layout and every unchanged value exactly; `to_dotresi` and
  `change_instrument_id` no longer convert files unless asked to.
- A trace with no feed data (R `list(NULL)`) loaded as a one-sample NaN
  feed trace.
- Delta merge or append through a `DeltaTable`, a `file://` URI or a remote
  URI could overwrite the whole table; so could a failed table lookup on
  Spark. Creating a new table never replaces what is already there.
- `to_duckdb`/`from_duckdb`: `table_prefix` could inject SQL; it must now be a
  plain identifier. A failed insert rolls back. `ResiFile` holds the `.Resi`
  path; missing RPMCoef and RadialPositionPct are no longer invented;
  EqnType and Version are stored; a result is only skipped as a duplicate if
  every processing setting matches.
- `change_instrument_id` left the old ID in ringData.
- `save_traces_to_dotresi(append=True)` duplicated traces already in the
  file; TreeID came from the trace's comment instead of its ID.
- `recompute_*` failed or returned NaN for NA descriptors.
- `Trace.get_bark_thickness()` exit bark included the entry bark.
- `Trace`, `ResiResult` and `ResiResultSet` can be copied and pickled
  (multiprocessing, Spark).
- A mistyped `Trace.get_*()` raises `AttributeError` after processing
  instead of returning None.
- Reading: `.pdc` locations under a non-UTF-8 locale (Windows), PD-Tools
  text exports in cp1252, binary traces with trailing bytes, and
  unsupported files raise `ValueError` instead of failing an `assert`.
- `process_using_resiapi` sends only the trace's file name, and accepts a
  `Path`.

### Added

- Extras: `delta`, `spark`, `plot`.
- `traces2resi` command.
