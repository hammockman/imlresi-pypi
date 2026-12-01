""".Resi packages holding several traces of one FileName."""
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import rdata
from rdata.conversion.to_r import DEFAULT_CLASS_MAP

from imlresi import ResiResultSet
from imlresi.dotresi import (DataTable, RNamedList, datatable_constructor, parse_rds,
                             rnamedlist_constructor, split_by_copy)

DATA = Path(__file__).parent / 'data'
NAMES = ['a.rgp', 'b.rgp', 'a.rgp', 'a.rgp']


def arrays(offset):
    return [np.arange(5 + i, dtype=float) + offset + 100 * i for i in range(len(NAMES))]


def rows_table(names, counts, **extra):
    """counts[i] rows for df row i, RingPosition telling which row they're of"""
    rows = [{'FileName': n, 'TreeID': 'T', 'ResiCode': 'PD400-1', 'Radius': 'Entry', 'RingFromPith': float(j + 1),
             'RingPosition': float(100 * i + j)}
            for i, (n, c) in enumerate(zip(names, counts)) for j in range(c)]
    return pd.DataFrame(rows)


def write(path, names=NAMES, ring_counts=(2, 1, 3, 2), **lists):
    df = pd.DataFrame({'FileName': names, 'TreeID': [f'T{i}' for i in range(len(names))],
                       'ResiCode': 'PD400-1', 'RPM': 2500.0, 'FeedSpeed': 1500.0})
    data = {'df': DataTable(df), 'ringData': DataTable(rows_table(names, ring_counts)),
            'version': np.array(['Version 4.2.4'])}
    data.update(lists)
    rdata.write_rds(str(path), data, constructor_dict={
        DataTable: datatable_constructor, RNamedList: rnamedlist_constructor, **DEFAULT_CLASS_MAP})
    return path


def load(path):
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        warnings.filterwarnings('ignore', module='rdata')
        return ResiResultSet(path)


def list_names(path, key):
    o = parse_rds(path).object
    sub = o.value[[str(n) for n in rdata.conversion.convert(o.attributes)['names']].index(key)]
    return [str(n) for n in rdata.conversion.convert(sub.attributes)['names']], sub.value


def same(got, want):
    assert len(got) == len(want)
    for g, w in zip(got, want):
        np.testing.assert_array_equal(g, w)


def full(**kw):
    return dict(resTraces=RNamedList(NAMES, arrays(0)), feedTraces=RNamedList(NAMES, arrays(1)),
                rPos=RNamedList(NAMES, arrays(2)), denTraces=RNamedList(NAMES, arrays(3)),
                cumDenTraces=RNamedList(NAMES, arrays(4)), **kw)


def test_each_row_gets_its_own_arrays(tmp_path):
    rs = ResiResultSet(write(tmp_path / 'a.Resi', **full()))
    for k, off in (('drill', 0), ('feed', 1), ('rPos', 2), ('den_trace', 3), ('cum_den_trace', 4)):
        same([getattr(r, k) for r in rs], arrays(off))


def test_corr_traces(tmp_path):
    p = write(tmp_path / 'a.Resi', resTraces=RNamedList(NAMES, arrays(0)), corrTraces=RNamedList(NAMES, arrays(5)))
    same([r.corr_trace for r in ResiResultSet(p)], arrays(5))


def test_unnamed_lists_go_by_position(tmp_path):
    p = write(tmp_path / 'a.Resi', resTraces=RNamedList(NAMES, arrays(0)), feedTraces=arrays(1), rPos=arrays(2))
    rs = load(p)
    same([r.feed for r in rs], arrays(1))
    same([r.rPos for r in rs], arrays(2))


def test_names_that_are_not_file_names_go_by_position(tmp_path):
    p = write(tmp_path / 'a.Resi', resTraces=RNamedList(NAMES, arrays(0)), rPos=RNamedList(['Entry'] * 4, arrays(2)))
    same([r.rPos for r in load(p)], arrays(2))


def test_reordered_list_goes_by_name_and_copy(tmp_path):
    a = arrays(0)
    p = write(tmp_path / 'a.Resi', resTraces=RNamedList(['b.rgp', 'a.rgp', 'a.rgp', 'a.rgp'], [a[1], a[0], a[2], a[3]]))
    same([r.drill for r in load(p)], a)


@pytest.mark.parametrize('names', [['a.rgp', 'b.rgp', 'a.rgp'], ['a.rgp', 'b.rgp']])
def test_undecidable_arrays_are_left_out_with_a_warning(tmp_path, names):
    p = write(tmp_path / 'a.Resi', resTraces=RNamedList(names, arrays(0)[:len(names)]))
    with pytest.warns(UserWarning, match="can't tell which"):
        rs = ResiResultSet(p)
    assert [r.drill is None for r in rs] == [True, False, True, True]
    np.testing.assert_array_equal(rs[1].drill, arrays(0)[1])


def test_rings_stay_with_their_copy(tmp_path):
    # rows 2 and 3 are neighbours of one name, so their runs touch
    rs = load(write(tmp_path / 'a.Resi', resTraces=RNamedList(NAMES, arrays(0))))
    assert [[x['RingPosition'] for x in r.ring_data] for r in rs] == [[0, 1], [100], [200, 201, 202], [300, 301]]


def test_undecidable_rings_are_left_out_with_a_warning(tmp_path):
    p = write(tmp_path / 'a.Resi', ring_counts=(2, 1, 3, 0), resTraces=RNamedList(NAMES, arrays(0)))
    with pytest.warns(UserWarning, match="can't tell which"):
        rs = ResiResultSet(p)
    assert [len(r.ring_data) for r in rs] == [0, 1, 0, 0]


def test_boards_and_rs_rows_stay_with_their_copy(tmp_path):
    names = ['a.rgp', 'b.rgp', 'a.rgp']
    board = pd.DataFrame({'FileName': ['a.rgp', 'a.rgp', 'b.rgp', 'a.rgp'], 'TreeID': 'T', 'MeanMOE': [1., 2., 3., 4.]})
    rsdf = pd.DataFrame({'FileName': names, 'TreeID': 'T', 'LogMOE': [1., 2., 3.]})
    rs = load(write(tmp_path / 'a.Resi', names=names, ring_counts=(1, 1, 1),
                    resTraces=RNamedList(names, arrays(0)[:3]), boardMOE=DataTable(board), RSdf=DataTable(rsdf)))
    assert [[b['MeanMOE'] for b in r.board_moe] for r in rs] == [[1, 2], [3], [4]]
    assert [r.rs_row['LogMOE'] for r in rs] == [1, 2, 3]


def test_split_by_copy_both_radii():
    keys = [(r, p) for _ in range(2) for r in ('Entry', 'Exit') for p in (1, 2)]
    assert split_by_copy(['a'] * 8, {'a': 2}, keys) == {'a': [[0, 1, 2, 3], [4, 5, 6, 7]]}
    assert split_by_copy(['a'] * 8, {'a': 3}, keys) == {'a': None}


@pytest.mark.parametrize('version', [None, '4.2.4', '4.5.1', '5.6.0'])
def test_round_trip_keeps_every_copy(tmp_path, version):
    first = ResiResultSet(write(tmp_path / 'a.Resi', **full()))
    out = tmp_path / 'b.Resi'
    first.to_dotresi(out, overwrite=True, format_version=version)
    for key, off in (('resTraces', 0), ('feedTraces', 1), ('rPos', 2), ('denTraces', 3), ('cumDenTraces', 4)):
        names, values = list_names(out, key)
        assert names == NAMES
        same([rdata.conversion.convert(v) for v in values], arrays(off))
    again = ResiResultSet(out)
    for k in ('drill', 'feed', 'rPos', 'den_trace', 'cum_den_trace'):
        same([getattr(r, k) for r in again], [getattr(r, k) for r in first])
    assert [[x['RingPosition'] for x in r.ring_data] for r in again] == \
        [[x['RingPosition'] for x in r.ring_data] for r in first]


def test_round_trip_with_a_missing_array(tmp_path):
    rs = ResiResultSet(write(tmp_path / 'a.Resi', **full()))
    rs[2].feed = None
    out = tmp_path / 'b.Resi'
    rs.to_dotresi(out, overwrite=True)
    again = load_quietly(out)
    same([r.feed for r in again], [arrays(1)[0], arrays(1)[1], [], arrays(1)[3]])


def load_quietly(path):
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        return ResiResultSet(path)


def test_unique_names_still_written_as_before(tmp_path):
    rs = load_quietly(DATA / '2_FWPA_4.8.0.Resi')
    out = tmp_path / 'b.Resi'
    rs.to_dotresi(out, overwrite=True)
    assert list_names(out, 'resTraces')[0] == [r.FileName for r in rs]
    same([r.drill for r in load_quietly(out)], [r.drill for r in rs])
