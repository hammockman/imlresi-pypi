"""Per-instrument calibration supplied by the caller.

imlresi holds no instrument data. Where a trace should be processed with its
own instrument's calibration, rather than the one stored with it (FQResi
gives every trace of an upload the first trace's instrument's), the caller
passes ``calibration``: either a mapping

    {'PD400-0609': {'rSlope': 7.0, 'rIntcpt': 230.0},
     'PD400-0893': {'rSlope': 10.785, 'rIntcpt': 157.0, 'RPMCoef': (-0.786, 1.0)}}

or a callable ``calibration(resi_code, obj)`` returning such a dict, or None
for none, where obj is the ResiResult or Trace. A callable can choose by app
version or EqnType, since slope and intercept mean different things for
Linear and Ln equations and changed at app version 5: imlresi doesn't choose.

Keys: rSlope and rIntcpt (both or neither), Resource, and RPMCoef as (a, b),
{'a': a, 'b': b} or a alone (b = 1).

ResiAPI uses a request's RPMCoef from 1.7.0 on (earlier servers use the
instrument's own, with a warning from imlresi), and accepts only the
Resource values it knows (a refusal comes back as ResiAPIError): imlresi
passes these on unchecked.
"""
import warnings
from collections.abc import Mapping

CALIBRATION_KEYS = frozenset({'rSlope', 'rIntcpt', 'RPMCoef', 'Resource'})


def rpm_coef_pair(v):
    """RPMCoef as an (a, b) pair of floats."""
    if isinstance(v, Mapping):
        return float(v['a']), float(v['b'])
    if isinstance(v, (int, float)):
        return float(v), 1.0
    a, b = v
    return float(a), float(b)


def calibration_for(calibration, resi_code, obj=None):
    """The calibration overrides for one instrument, or None.

    A mapping that lacks the instrument gives None, with a warning: the
    trace is then processed with its stored (or, by ResiAPI, looked-up)
    calibration.
    """
    if calibration is None:
        return None
    code = '' if resi_code is None else str(resi_code).strip()
    if callable(calibration):
        cal = calibration(code, obj)
    elif isinstance(calibration, Mapping):
        cal = calibration.get(code)
        if cal is None:
            warnings.warn(f"no calibration given for instrument '{code}': using the trace's own")
    else:
        raise TypeError(f"calibration must be a mapping or a callable, not {type(calibration).__name__}")
    if cal is None:
        return None
    unknown = set(cal) - CALIBRATION_KEYS
    if unknown:
        raise ValueError(f"calibration for '{code}' has keys imlresi doesn't use: {sorted(unknown)} "
                         f"(expected some of {sorted(CALIBRATION_KEYS)})")
    if (cal.get('rSlope') is None) != (cal.get('rIntcpt') is None):
        raise ValueError(f"calibration for '{code}' gives one of rSlope and rIntcpt without the other: "
                         "a slope and intercept only make sense as a pair")
    cal = dict(cal)
    if cal.get('RPMCoef') is not None:
        cal['RPMCoef'] = rpm_coef_pair(cal['RPMCoef'])
    return cal


def as_request_fields(cal):
    """Calibration overrides as ResiAPI request fields."""
    fields = {k: v for k, v in cal.items() if k != 'RPMCoef' and v is not None}
    if cal.get('RPMCoef') is not None:
        fields['RPMCoef.a'], fields['RPMCoef.b'] = cal['RPMCoef']
    return fields
