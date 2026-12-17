# imlresi
Tools for dealing with [IML-Resi PowerDrill](https://www.iml-service.com/product/iml-powerdrill/) data using python.

**THIS PACKAGE IS UNOFFICAL AND HAS BEEN DEVELOPED INDEPENDENT OF IML**

Current limitations:

1. Focus is on actual measurements made by the tool rather than meta-info.
1. Poor support for data generated in PD-Tools (e.g. "assessments").


## Install

https://pypi.org/project/imlresi/

```sh
pip install imlresi
```

Optional extras:

| extra | for |
|---|---|
| `imlresi[delta]` | Delta Lake export with the pure-Python delta-rs engine |
| `imlresi[spark]` | Delta Lake export through PySpark (e.g. Microsoft Fabric notebooks) |
| `imlresi[plot]` | `Trace.plot()` |
| `imlresi[test]` | running the test suite |


## Use

### Traces

`Trace` reads a single measurement in any of IML's formats: binary `.rgp`
(firmware up to 1.32), JSON `.rgp` (later firmware), `.pdc` (IML's iPad
app) and the two PD-Tools text exports.

```python
from imlresi import Trace

tr = Trace()
tr.read('trace.rgp')
tr.drill, tr.feed            # drill and feed amplitude profiles
tr.get_drilltime()           # instrument clock time
tr.get_latlon()              # from a .pdc location stamp
tr.to_json()                 # as IML's JSON trace format
tr.hash()                    # md5 of to_json(), e.g. as a database key
```

`Trace.process_using_resiapi(uri)` sends the trace to a Resi API server and
keeps the result, which is then available as e.g. `tr.get_ubdia()`. A server
that wants a login gets it with `auth=(name, key)` (only over `https://`):

```python
tr.process_using_resiapi("https://resiapi.aliente.ch/predict",
                         auth=(os.environ["RESI_API_USER"], os.environ["RESI_API_KEY"]))
```

`api="v2"` uses ResiAPI's v2 API (`/v2/predict`, ResiAPI 1.8 on) instead,
with the server's base URL. The ctrlset goes to FQResi under the names the
server's FQResi has, and a control it doesn't have raises `ValueError`. v2
adds no values of its own, so send a `WebSite` in the ctrlset (FQResi 4 and
5.7 need one; `/predict` sets `"HQP"`). The reply comes back in `/predict`'s
layout, with the parts only v2 has under `res["v2"]`.

```python
tr.process_using_resiapi("https://host", api="v2",
                         ctrlset={"WebSite": "HQP", "Resource": "RadiataPine", "MOEmodel": "Density"})
```

### .Resi files

A `.Resi` file is the project file of the FWPA web app: an R list saved with
`saveRDS()`, holding a summary table (`df`) plus the traces and results for
each measurement.

```python
from imlresi import ResiResultSet, save_traces_to_dotresi, change_instrument_id

rs = ResiResultSet('project.Resi')
for r in rs:
    r.FileName, r.TreeID, r.DOB, r.drill
    r.recompute_den_trace()  # recompute the density profile

rs.to_dotresi('copy.Resi')

# build a .Resi file from raw traces, e.g. to upload to the web app
save_traces_to_dotresi([tr], 'new.Resi')

change_instrument_id('project.Resi', 'PD500-0755', output_filepath='fixed.Resi')
```

#### Several instruments in one file

A `.Resi` file can hold traces from several instruments (`ResiCode`), but the
web app gives every trace of an upload the calibration (slope, intercept,
Resource, RPMCoef) of the first trace's instrument. Loading such a file warns
(`MixedInstrumentWarning`). `rs.package_info[path]` gives its instruments and
calibration pattern, and `r.calibration_source` says, for each row, whether it
has the first instrument's slope and intercept. The stored values aren't
changed.

To process traces with each instrument's own calibration, pass
`calibration`, a mapping from `ResiCode` to `rSlope`, `rIntcpt`, `Resource`
and `RPMCoef`, to the `recompute_*` methods, `process_using_resiapi` or
`load_traces`. imlresi holds no instrument data. Give `rSlope` and
`rIntcpt` together. ResiAPI uses `RPMCoef` from 1.7.0 on (imlresi warns
when an older server ignored it) and refuses a `Resource` it doesn't know. For a choice by app version
or equation type, pass a function `(resi_code, obj) -> dict or None` instead:

```python
cal = {'PD400-0609': {'rSlope': 7.0, 'rIntcpt': 230.0}}
r.recompute_den_trace(calibration=cal)
tr.process_using_resiapi(uri, calibration=cal)
```

The same conversion from the command line:

```sh
traces2resi *.rgp -o new.Resi
```

### Databases

```python
rs.to_duckdb('resi.duckdb')                      # traces, results, rings, boards tables
rs = ResiResultSet.from_duckdb('resi.duckdb')

rs.to_deltalake('Tables/resi', mode='merge')     # needs imlresi[delta] or imlresi[spark]
```

`to_deltalake` uses PySpark when a Spark session is active and delta-rs
otherwise; pass `engine='deltalake'` or `engine='spark'` to choose, and
`storage_options` imply delta-rs. Merging never replaces an existing table;
only `mode='overwrite'` does.


## Units

FeedSpeed is stored in mm/min in `.Resi` files, DuckDB and Delta tables, as
the web app does. Traces report it in cm/min (`Trace.get_feedspeed()`). See
[CHANGELOG.md](CHANGELOG.md) about data written by 0.0.45 and earlier.


## Development

```sh
pip install -e '.[test,spark]'
pytest
```

The Spark tests need a JDK and are skipped without PySpark.
