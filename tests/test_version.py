from importlib.metadata import version

import imlresi


def test_version():
    assert imlresi.__version__ == version('imlresi')
