"""Files whose trace elements are list(trace = <vector>) (FQResi issue 27)."""
import numpy as np
import pandas as pd
import pytest
import rdata
from rdata.conversion.to_r import DEFAULT_CLASS_MAP

from imlresi import ResiResultSet
from imlresi.dotresi import (DataTable, RNamedList, datatable_constructor, parse_rds,
                             rnamedlist_constructor)

NAMES = ['a.rgp', 'b.rgp', 'c.rgp']
DRILL = [np.arange(4.) + 10 * i for i in range(3)]
FEED = [np.arange(4.) + 100 + 10 * i for i in range(3)]


def load(path, names=NAMES, **lists):
    df = pd.DataFrame({'FileName': names, 'TreeID': 'T', 'ResiCode': 'PD400-1', 'RPM': 2500.0, 'FeedSpeed': 1500.0})
    rdata.write_rds(str(path), {'df': DataTable(df), 'version': np.array(['Version 4.2.4']), **lists},
                    constructor_dict={DataTable: datatable_constructor, RNamedList: rnamedlist_constructor,
                                      **DEFAULT_CLASS_MAP})
    return ResiResultSet(path)


def wrap(name, arrays):
    return [{name: a} for a in arrays]


def same(got, want):
    assert len(got) == len(want)
    for g, w in zip(got, want):
        np.testing.assert_array_equal(g, w)


@pytest.mark.parametrize('names', [NAMES, ['a.rgp', 'b.rgp', 'a.rgp']])
@pytest.mark.parametrize('outer', [lambda n, v: v, RNamedList])
def test_wrapped(tmp_path, names, outer):
    rs = load(tmp_path / 'a.Resi', names, resTraces=outer(names, wrap('trace', DRILL)),
              feedTraces=outer(names, wrap('feedTrace', FEED)))
    same([r.drill for r in rs], DRILL)
    same([r.feed for r in rs], FEED)


def test_mixed(tmp_path):
    rs = load(tmp_path / 'a.Resi', resTraces=[DRILL[0], {'trace': DRILL[1]}, [{'trace': DRILL[2]}]])
    same([r.drill for r in rs], DRILL)


def test_picked_by_name(tmp_path):
    both = [{'sData': 'x', 'feedTrace': f, 'trace': d} for d, f in zip(DRILL, FEED)]
    rs = load(tmp_path / 'a.Resi', resTraces=both, feedTraces=both)
    same([r.drill for r in rs], DRILL)
    same([r.feed for r in rs], FEED)


def test_null_feed(tmp_path):
    rs = load(tmp_path / 'a.Resi', resTraces=wrap('trace', DRILL), feedTraces=wrap('feedTrace', [None] * 3))
    assert [r.feed for r in rs] == [None] * 3


@pytest.mark.parametrize('lists', [
    {'resTraces': wrap('feedTrace', FEED)},
    {'feedTraces': wrap('trace', DRILL)},
    {'resTraces': DRILL, 'rPos': wrap('trace', DRILL)},
])
def test_other_names_refused(tmp_path, lists):
    with pytest.raises(ValueError, match='named list'):
        load(tmp_path / 'a.Resi', **lists)


def test_written_as_plain_vectors(tmp_path):
    rs = load(tmp_path / 'a.Resi', resTraces=wrap('trace', DRILL), feedTraces=wrap('feedTrace', FEED))
    rs.to_dotresi(tmp_path / 'b.Resi')
    back = rdata.conversion.convert(parse_rds(tmp_path / 'b.Resi'))
    for key in ('resTraces', 'feedTraces'):
        assert not any(isinstance(v, dict) for v in back[key].values())
    same([r.drill for r in ResiResultSet(tmp_path / 'b.Resi')], DRILL)


@pytest.mark.parametrize('blank', [[1], [1, 2], [0, 1, 2]])
def test_partly_named_list_goes_by_position(tmp_path, blank):
    names = ['' if i in blank else n for i, n in enumerate(NAMES)]
    feed = [f if i in blank else {'feedTrace': f} for i, f in enumerate(FEED)]
    rs = load(tmp_path / 'a.Resi', resTraces=RNamedList(NAMES, DRILL), feedTraces=RNamedList(names, feed))
    same([r.feed for r in rs], FEED)


def test_partly_named_list_in_another_order(tmp_path):
    # position disagrees with the names: only the named elements are known
    rs = load(tmp_path / 'a.Resi', resTraces=DRILL, feedTraces=RNamedList(['b.rgp', '', ''], FEED))
    assert rs.results[0].feed is None and rs.results[2].feed is None
    np.testing.assert_array_equal(rs.results[1].feed, FEED[0])
