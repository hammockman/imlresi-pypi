""".Resi packages holding traces from more than one instrument (ResiCode)."""
import warnings

import numpy as np
import pandas as pd
import pytest
import rdata
from rdata.conversion.to_r import DEFAULT_CLASS_MAP

from imlresi import MixedInstrumentWarning, ResiResultSet
from imlresi.dotresi import DataTable, datatable_constructor

A, B = 'PD400-0893', 'PD400-0609'


def write(path, codes, cals, **extra):
    n = len(codes)
    df = pd.DataFrame({
        'FileName': [f't{i}.rgp' for i in range(n)], 'TreeID': [f'T{i}' for i in range(n)],
        'ResiCode': codes, 'RPM': 2500.0, 'FeedSpeed': 2000.0,
        'rSlope': [float(c[0]) for c in cals], 'rIntcpt': [float(c[1]) for c in cals],
    })
    data = {'df': DataTable(df), 'version': np.array(['Version 4.2.4']),
            'resTraces': {f't{i}.rgp': np.arange(10, dtype=float) + i for i in range(n)}}
    data.update(extra)
    rdata.write_rds(str(path), data, constructor_dict={DataTable: datatable_constructor, **DEFAULT_CLASS_MAP})
    return path


def load(path):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        rs = ResiResultSet(path)
    return rs, [w for w in caught if issubclass(w.category, MixedInstrumentWarning)]


def test_single_instrument_no_warning(tmp_path):
    p = write(tmp_path / 'one.Resi', [A, A, A], [(7, 230)] * 3)
    rs, caught = load(p)
    assert not caught
    info = rs.package_info[str(p)]
    assert info['instruments'] == {A: 3}
    assert info['calibration_pattern'] == 'uniform'
    assert info['rerun'] == {}
    assert {r.calibration_source for r in rs} == {'own-or-unknown'}


def test_first_instrument_calibration_on_every_row(tmp_path):
    # FQResi's upload: every row gets the first trace's instrument's values
    p = write(tmp_path / 'mixed.Resi', [A, A, B, B, B], [(10.785, 157)] * 5)
    rs, caught = load(p)
    assert len(caught) == 1
    msg = str(caught[0].message)
    assert f'{A} x2' in msg and f'{B} x3' in msg and '3 rows' in msg
    info = rs.package_info[str(p)]
    assert info['instruments'] == {A: 2, B: 3}
    assert list(info['instruments']) == [A, B]
    assert info['calibration_pattern'] == 'uniform'
    assert [r.calibration_source for r in rs] == ['own-or-unknown'] * 2 + ['first-instrument'] * 3
    # stored values are kept as they are
    assert [r.ResiCode for r in rs] == [A, A, B, B, B]
    assert {r.rSlope for r in rs} == {10.785}
    assert {r.rIntcpt for r in rs} == {157.0}


def test_per_instrument_calibration(tmp_path):
    p = write(tmp_path / 'own.Resi', [A, B, A, B], [(10.785, 157), (7, 230)] * 2)
    rs, caught = load(p)
    assert len(caught) == 1 and 'its own' in str(caught[0].message)
    assert rs.package_info[str(p)]['calibration_pattern'] == 'per-instrument'
    assert {r.calibration_source for r in rs} == {'own-or-unknown'}


def test_uncalibrated(tmp_path):
    p = write(tmp_path / 'raw.Resi', [A, B], [(1, 0)] * 2)
    rs, caught = load(p)
    assert len(caught) == 1 and 'uncalibrated' in str(caught[0].message)
    assert rs.package_info[str(p)]['calibration_pattern'] == 'uniform-uncalibrated'
    assert {r.calibration_source for r in rs} == {'uncalibrated'}


def test_mixed_within_an_instrument(tmp_path):
    p = write(tmp_path / 'mix.Resi', [A, A, B], [(10.785, 157), (8.3, 200), (10.785, 157)])
    rs, caught = load(p)
    assert len(caught) == 1
    assert rs.package_info[str(p)]['calibration_pattern'] == 'mixed'
    assert [r.calibration_source for r in rs] == ['own-or-unknown', 'own-or-unknown', 'first-instrument']


def test_package_level_rerun_state(tmp_path):
    p = write(tmp_path / 'rerun.Resi', [A, A], [(8.3, 200)] * 2,
              rSlope=np.array([8.3]), rIntcpt=np.array([200.0]), reRunMethod=np.array(['All']))
    rs, _ = load(p)
    assert rs.package_info[str(p)]['rerun'] == {'rSlope': 8.3, 'rIntcpt': 200.0, 'reRunMethod': 'All'}


def test_write_back_keeps_per_row_instrument_and_calibration(tmp_path):
    p = write(tmp_path / 'mixed.Resi', [A, B], [(10.785, 157), (7, 230)])
    rs, _ = load(p)
    out = tmp_path / 'out.Resi'
    rs.to_dotresi(out)
    back, caught = load(out)
    assert len(caught) == 1
    assert [(r.ResiCode, r.rSlope, r.rIntcpt) for r in back] == [(A, 10.785, 157.0), (B, 7.0, 230.0)]


@pytest.mark.parametrize('blank', [None, np.nan])
def test_missing_resicode_counts_as_its_own_instrument(tmp_path, blank):
    p = write(tmp_path / 'blank.Resi', [A, blank], [(7, 230)] * 2)
    rs, caught = load(p)
    assert rs.package_info[str(p)]['instruments'] == {A: 1, '': 1}
    assert len(caught) == 1 and '(blank) x1' in str(caught[0].message)
