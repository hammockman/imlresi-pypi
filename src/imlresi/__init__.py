from importlib.metadata import PackageNotFoundError, version

from .trace import Trace, ResiAPIError
from .dotresi import ResiResult, ResiResultSet, save_traces_to_dotresi, DeltaMergeResult, change_instrument_id, MixedInstrumentWarning

try:
    __version__ = version("imlresi")
except PackageNotFoundError:  # run from a source tree that isn't installed
    __version__ = "unknown"

__all__ = ["Trace", "ResiAPIError", "ResiResult", "ResiResultSet", "save_traces_to_dotresi", "DeltaMergeResult", "change_instrument_id", "MixedInstrumentWarning"]
