"""Delta Lake merges of results that share a FileName."""
import pandas as pd
import pytest

deltalake = pytest.importorskip('deltalake')
from deltalake import DeltaTable

from imlresi.dotresi import ResiResult, ResiResultSet

A1 = ('a', 'PD1', '2026-01-01', 'first')
A2 = ('a', 'PD1', '2026-01-02', 'second')
B = ('b', 'PD1', '2026-01-01', 'b')


@pytest.fixture(scope='module')
def spark_session(tmp_path_factory):
    pytest.importorskip('pyspark')
    delta = pytest.importorskip('delta')
    from pyspark.sql import SparkSession
    try:
        s = delta.configure_spark_with_delta_pip(
            SparkSession.builder.master('local[1]').appName('repeats')
            .config('spark.sql.warehouse.dir', str(tmp_path_factory.mktemp('wh')))
            .config('spark.sql.extensions', 'io.delta.sql.DeltaSparkSessionExtension')
            .config('spark.sql.catalog.spark_catalog',
                    'org.apache.spark.sql.delta.catalog.DeltaCatalog')).getOrCreate()
    except Exception as e:
        pytest.skip(f'no Spark: {e}')
    yield s
    s.stop()


@pytest.fixture(params=['deltalake', 'spark'])
def merge(request, tmp_path):
    path = tmp_path / 't'
    kw = {'engine': 'deltalake'}
    if request.param == 'spark':
        kw = {'spark': request.getfixturevalue('spark_session')}

    def run(*rows, **extra):
        rs = ResiResultSet()
        for f, inst, date, tree in rows:
            rs.results.append(ResiResult(f, descriptors={
                'FileName': f, 'ResiCode': inst, 'TreeID': tree,
                'SampleDate': pd.Timestamp(date) if date else None}))
        return rs.to_deltalake(path, **{**kw, **extra})

    def rows():
        t = DeltaTable(str(path)).to_pyarrow_table().to_pydict()
        low = {k.lower(): v for k, v in t.items()}
        return sorted(zip(low['filename'], low['treeid']))
    run.rows = rows
    run.version = lambda: DeltaTable(str(path)).version()
    run.path = path
    return run


@pytest.mark.parametrize('lower', [False, True])
def test_repeats_merge_each_into_its_own_row(merge, lower):
    kw = {'lowercase_columns': lower}
    merge(A1, A2, B, **kw)
    res = merge(A1[:3] + ('FIRST',), A2[:3] + ('SECOND',), ('a', 'PD2', '2026-01-01', 'other'), **kw)
    assert (res.num_inserted, res.num_updated) == (1, 2)
    assert merge.rows() == [('a', 'FIRST'), ('a', 'SECOND'), ('a', 'other'), ('b', 'b')]


def test_repeats_new_to_table_with_one_row(merge):
    merge(A1)
    merge(A1[:3] + ('FIRST',), A2)
    assert merge.rows() == [('a', 'FIRST'), ('a', 'second')]


def test_one_row_does_not_overwrite_every_row_of_its_name(merge):
    merge(A1, A2)
    merge(A1[:3] + ('NEW',))
    assert merge.rows() == [('a', 'NEW'), ('a', 'second')]


def test_unique_names_still_match_on_name_alone(merge):
    merge(A1, B)
    res = merge(('a', 'PD9', '2026-05-05', 'changed'))
    assert (res.num_inserted, res.num_updated) == (0, 1)
    assert merge.rows() == [('a', 'changed'), ('b', 'b')]


def test_missing_date_matches_itself(merge):
    rows = (('a', 'PD1', None, 'none'), A2)
    merge(*rows)
    merge(('a', 'PD1', None, 'NONE'), A2)
    assert merge.rows() == [('a', 'NONE'), ('a', 'second')]


def test_identical_rows_are_merged_once(merge):
    assert merge(A1, A1).num_inserted == 1
    merge(A1, A1)
    assert merge.rows() == [('a', 'first')]


@pytest.mark.parametrize('existing', [False, True])
def test_undecidable_source_writes_nothing(merge, existing):
    if existing:
        merge(B)
    with pytest.raises(ValueError, match='nothing was written'):
        merge(A1, A1[:3] + ('other',))
    if existing:
        assert merge.version() == 0
    else:
        assert not merge.path.exists()


def test_undecidable_target_writes_nothing(merge):
    merge(A1, A1[:3] + ('other',), mode='append')
    with pytest.raises(ValueError, match='nothing was written'):
        merge(A1[:3] + ('NEW',))
    assert merge.version() == 0
    merge(B)   # other names are unaffected


def test_explicit_key_is_used_as_given(merge):
    merge(A1, A2, merge_key=['FileName', 'TreeID'])
    with pytest.raises(ValueError, match='nothing was written'):
        merge(A1, A2, merge_key='FileName')
    assert merge.version() == 0
    merge(A1[:3] + ('NEW',), merge_key='FileName')
    assert merge.rows() == [('a', 'NEW'), ('a', 'NEW')]


def test_append_keeps_identical_rows(merge):
    assert merge(A1, A1, mode='append').num_inserted == 2
