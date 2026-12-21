"""The Kaitai Struct reader for binary .rgp files against the hand-written one"""
from pathlib import Path

import pytest

from imlresi import trace

kaitaistruct = pytest.importorskip('kaitaistruct')
from imlresi.kaitai import ImlRgpBin, read_bin  # noqa: E402

DATA = Path(__file__).parent / 'data'
DAMAGED = '6-131-nofeed-withtrailingrubbish.rgp'


def is_binary(p):
    with open(p, 'rb') as f:
        return f.read(1) == b'\x12'


BINARY = [p for p in sorted([*DATA.glob('*.rgp'), *(DATA / 'corpus').rglob('*.rgp')]) if is_binary(p)]


@pytest.mark.parametrize('path', [p for p in BINARY if p.name != DAMAGED], ids=lambda p: p.name)
def test_same_as_the_hand_written_reader(path):
    assert read_bin(path) == trace.read_bin(path)


def test_there_are_files_with_and_without_feed():
    assert {bool(read_bin(p)['feed']) for p in BINARY} == {True, False}


def test_trailing_rubbish_stays_out_of_the_profile():
    got, old = read_bin(DATA / DAMAGED), trace.read_bin(DATA / DAMAGED)
    assert len(got['drill']) == got['settings']['drill_depth'] * got['settings']['samples_per_mm'] == 2380
    assert len(old['drill']) == 11935
    assert got['drill'] == old['drill'][:2380]
    assert len(ImlRgpBin.from_file(str(DATA / DAMAGED)).trailing) == 2 * (11935 - 2380) + 1


@pytest.mark.parametrize('size', [0, 1, 19, 100, 300, 800, 6881])
def test_truncated_file_raises(size, tmp_path):
    p = tmp_path / 'short.rgp'
    p.write_bytes((DATA / '1-131-withfeed.rgp').read_bytes()[:size])
    with pytest.raises(EOFError):
        read_bin(p)


def test_other_formats_are_refused():
    with pytest.raises(kaitaistruct.ValidationNotEqualError):
        read_bin(DATA / '1-131-withfeed-json.rgp')
