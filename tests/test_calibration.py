"""Per-instrument calibration passed in by the caller."""
import warnings
from unittest.mock import patch

import numpy as np
import pytest

from imlresi import ResiResult, ResiResultSet, Trace
from imlresi.calibration import as_request_fields, calibration_for

A, B = 'PD400-0893', 'PD400-0609'
CAL = {A: {'rSlope': 10.785, 'rIntcpt': 157.0}, B: {'rSlope': 7.0, 'rIntcpt': 230.0}}
PDC = 'tests/data/2-178-withfeed.pdc'  # instrument PD500-0755


def result(code=B, **extra):
    d = {'ResiCode': code, 'rSlope': 10.785, 'rIntcpt': 157.0, 'FeedSpeed': 2000.0, 'RPM': 2500.0,
         'DOB': 20.0, 'BLCorrDen': 0.0, 'BaselineMethod': 'Linear', 'EqnType': 'Linear',
         'Version': 'Version 4.2.4'} | extra
    return ResiResult('t.rgp', d, drill=np.linspace(5, 50, 300))


# --- calibration_for ---

def test_mapping_and_rpm_coef_forms():
    assert calibration_for(CAL, B) == {'rSlope': 7.0, 'rIntcpt': 230.0}
    assert calibration_for({A: {'RPMCoef': -0.8}}, A) == {'RPMCoef': (-0.8, 1.0)}
    assert calibration_for({A: {'RPMCoef': {'a': -0.8, 'b': 0.9}}}, A) == {'RPMCoef': (-0.8, 0.9)}
    assert calibration_for({A: {'RPMCoef': [-0.8, 0.9]}}, f' {A} ') == {'RPMCoef': (-0.8, 0.9)}
    assert calibration_for(None, A) is None


def test_mapping_without_the_instrument_warns():
    with pytest.warns(UserWarning, match="no calibration given for instrument 'PD999-0001'"):
        assert calibration_for(CAL, 'PD999-0001') is None


def test_callable_gets_code_and_object():
    seen = []

    def pick(code, obj):
        seen.append((code, obj))
        return {'Resource': 'Eucalypt'} if code == A else None

    with warnings.catch_warnings():
        warnings.simplefilter('error')
        assert calibration_for(pick, A, 'x') == {'Resource': 'Eucalypt'}
        assert calibration_for(pick, B, 'y') is None
    assert seen == [(A, 'x'), (B, 'y')]


def test_unknown_keys_and_types_refused():
    with pytest.raises(ValueError, match='Slope'):
        calibration_for({A: {'Slope': 7.0}}, A)
    with pytest.raises(TypeError):
        calibration_for([A], A)


def test_request_fields():
    assert as_request_fields({'rSlope': 7.0, 'RPMCoef': (-0.8, 0.9), 'Resource': 'SouthernPine'}) == {
        'rSlope': 7.0, 'RPMCoef.a': -0.8, 'RPMCoef.b': 0.9, 'Resource': 'SouthernPine'}


# --- recompute ---

def test_den_trace_uses_the_instruments_calibration():
    r = result()
    corr = r.recompute_corr_trace()
    np.testing.assert_allclose(r.recompute_den_trace(), corr * 10.785 + 157.0)
    np.testing.assert_allclose(r.recompute_den_trace(calibration=CAL), corr * 7.0 + 230.0)
    # stored values untouched
    assert (r.rSlope, r.rIntcpt) == (10.785, 157.0)
    np.testing.assert_allclose(r.recompute_den_trace(), corr * 10.785 + 157.0)


def test_cum_den_trace_follows():
    r = result(EntryRadius=10.0)
    other = result(rSlope=7.0, rIntcpt=230.0, EntryRadius=10.0)
    np.testing.assert_allclose(r.recompute_cum_den_trace(calibration=CAL), other.recompute_cum_den_trace())


def test_rpm_coef_from_calibration_and_explicit_one_wins():
    r = result(RPM=3000.0)
    cal = {B: {'RPMCoef': (-0.5, 1.0)}}
    np.testing.assert_allclose(r.recompute_corr_trace(calibration=cal),
                               r.recompute_corr_trace(RPMCoef={'a': -0.5, 'b': 1.0}))
    assert not np.allclose(r.recompute_corr_trace(calibration=cal), r.recompute_corr_trace())
    np.testing.assert_allclose(r.recompute_corr_trace(RPMCoef={'a': -0.786, 'b': 1.0}, calibration=cal),
                               r.recompute_corr_trace())


def test_resource_from_calibration():
    r = result(Version='Version 5.6.0', Resource='RadiataPine', FeedSpeed=1500.0)
    other = result(Version='Version 5.6.0', Resource='HighDensityHardwood', FeedSpeed=1500.0)
    np.testing.assert_allclose(r.recompute_corr_trace(calibration={B: {'Resource': 'HighDensityHardwood'}}),
                               other.recompute_corr_trace())
    assert not np.allclose(other.recompute_corr_trace(), r.recompute_corr_trace())


def test_instrument_not_in_mapping_keeps_stored():
    r = result(code='PD999-0001')
    with pytest.warns(UserWarning, match='no calibration given'):
        np.testing.assert_allclose(r.recompute_den_trace(calibration=CAL), r.recompute_den_trace())


# --- ResiAPI ---

def post_payload(tr, reply=None, **kw):
    with patch('requests.post') as post:
        post.return_value.status_code = 200
        post.return_value.json.return_value = reply or {}
        tr.process_using_resiapi('https://api.example.com/resi', **kw)
        return post.call_args.kwargs['json']


def pdc():
    tr = Trace()
    tr.read(PDC)
    return tr


def test_api_request_carries_the_instruments_calibration():
    cal = {'PD500-0755': {'rSlope': 7.0, 'rIntcpt': 230.0, 'RPMCoef': (-0.8, 1.0), 'Resource': 'SouthernPine'}}
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        sent = post_payload(pdc(), {'resiapi.ver': '1.7.0'}, calibration=cal)
    assert (sent['rSlope'], sent['rIntcpt'], sent['RPMCoef.a'], sent['RPMCoef.b']) == (7.0, 230.0, -0.8, 1.0)
    assert sent['Resource'] == 'SouthernPine'  # replaces the default ctrlset's
    assert sent['RingMethod'] == 'Annual'


def test_api_request_without_calibration_sends_none():
    sent = post_payload(pdc())
    assert not {'rSlope', 'rIntcpt', 'RPMCoef.a'} & set(sent)


def test_api_ctrlset_disagreeing_with_calibration_refused():
    cal = {'PD500-0755': {'rSlope': 7.0, 'rIntcpt': 230.0}}
    with pytest.raises(ValueError, match='rSlope'):
        post_payload(pdc(), ctrlset={'rSlope': 8.3}, calibration=cal)
    assert post_payload(pdc(), ctrlset={'rSlope': 7.0}, calibration=cal)['rSlope'] == 7.0


def test_load_traces_passes_calibration_on():
    cal = {'PD500-0755': {'rSlope': 7.0, 'rIntcpt': 230.0}}
    with patch('requests.post') as post:
        post.return_value.status_code = 200
        post.return_value.json.return_value = {}
        ResiResultSet().load_traces([PDC], 'https://api.example.com/resi', calibration=cal)
        assert post.call_args.kwargs['json']['rSlope'] == 7.0


def test_slope_and_intercept_only_as_a_pair():
    for half in ({'rSlope': 7.0}, {'rIntcpt': 230.0}, {'rSlope': 7.0, 'rIntcpt': None}):
        with pytest.raises(ValueError, match='without the other'):
            calibration_for({A: half}, A)
    with pytest.raises(ValueError, match='without the other'):
        result().recompute_den_trace(calibration={B: {'rSlope': 7.0}})


def test_api_without_rpm_coef_doesnt_warn():
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        post_payload(pdc(), calibration={'PD500-0755': {'rSlope': 7.0, 'rIntcpt': 230.0}})


RPM_CAL = {'PD500-0755': {'RPMCoef': (-0.8, 1.0)}}


@pytest.mark.parametrize('reply', [{'resiapi.ver': '1.6.0'}, {'resiapi.ver': '1.5.0', 'RPMCoef.a': -0.8, 'RPMCoef.b': 1.0},
                                   {}, {'RPMCoef.a': -0.786, 'RPMCoef.b': 1.0}])
def test_warns_when_server_ignored_rpm_coef(reply):
    with pytest.warns(UserWarning, match='ignores RPMCoef'):
        post_payload(pdc(), reply, calibration=RPM_CAL)


@pytest.mark.parametrize('reply', [{'resiapi.ver': '1.7.0'}, {'resiapi.ver': '1.10.2'},
                                   {'RPMCoef.a': -0.8, 'RPMCoef.b': 1.0}])
def test_no_warning_when_server_used_rpm_coef(reply):
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        post_payload(pdc(), reply, calibration=RPM_CAL)


def test_rpm_coef_in_ctrlset_checked_too():
    with pytest.warns(UserWarning, match='ignores RPMCoef'):
        post_payload(pdc(), {'resiapi.ver': '1.6.0'}, ctrlset={'RPMCoef.a': -0.8, 'RPMCoef.b': 1.0})


@pytest.mark.parametrize('ctrl', [{'Version': 'Version_5'}, {'Standardised': False}])
def test_notes_when_fqresi_wont_use_rpm_coef(ctrl, caplog):
    import logging
    with caplog.at_level(logging.INFO, logger='imlresi'):
        post_payload(pdc(), {'resiapi.ver': '1.7.0'}, ctrlset=ctrl, calibration=RPM_CAL)
    assert 'uses it only before Version_5' in caplog.text
