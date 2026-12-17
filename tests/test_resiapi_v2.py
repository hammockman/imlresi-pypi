"""ResiAPI's v2 API as an option of process_using_resiapi (mocked server)."""
import warnings
from unittest.mock import MagicMock, patch

import pytest

from imlresi import ResiAPIError, ResiResultSet, Trace
from imlresi import resiapi_v2
from imlresi.resiapi_v2 import flatten, to_v2, v2_base

PDC = 'tests/data/2-178-withfeed.pdc'  # instrument PD500-0755
FQ5 = {'MOEmodel': 'Density', 'Resource': '', 'RingMethod': 'Annual', 'Standardised': True,
       'BaselineMethod': 'Linear', 'WebSite': '', 'Version': 'Version_4', 'rSlope': None, 'rIntcpt': None}
FQ4 = {k: v for k, v in FQ5.items() if k not in ('MOEmodel', 'Version')} | {'TreeClass': 'Density'}

REPLY = {
    'api.version': 2,
    'provenance': {'fqresi.ver': '5.7.0', 'resiapi.ver': '1.8.0', 'resiapi.sha': 'abc'},
    'sData': {'PrMOE': 11.2, 'TreeID': 'TEST 7', 'UBDIA': 23.4, 'ResiCode': 'PD500-0755'},
    'sources': {'Resource': 'request'},
    'RPMCoef': {'a': -0.786, 'b': 1.0, 'source': 'instrument'},
    'instrument.row': {'ResiCode': 'PD500-0755'},
    'rPos': [1, 2], 'ringData': {}, 'cTrace': [0.1], 'warnings': [],
}


@pytest.fixture(autouse=True)
def fresh_cache():
    resiapi_v2._controls_cache.clear()
    yield
    resiapi_v2._controls_cache.clear()


def response(status, body):
    r = MagicMock()
    r.status_code = status
    r.json.return_value = body
    r.text = str(body)
    return r


def call(fields=FQ5, reply=REPLY, status=200, uri='https://host/api', **kw):
    tr = Trace()
    tr.read(PDC)
    with patch('requests.get', return_value=response(200, {'sData': fields})) as get, \
         patch('requests.post', return_value=response(status, reply)) as post:
        res = tr.process_using_resiapi(uri, api='v2', **kw)
    return tr, res, get, post


def test_base_url():
    for u in ('https://h/x', 'https://h/x/', 'https://h/x/predict', 'https://h/x/v2/predict'):
        assert v2_base(u) == 'https://h/x'


def test_request_goes_to_v2_with_controls_in_sdata():
    tr, res, get, post = call()
    assert get.call_args.args[0] == 'https://host/api/v2/controls'
    assert post.call_args.args[0] == 'https://host/api/v2/predict'
    body = post.call_args.kwargs['json']
    assert set(body) == {'rgp', 'trace_format', 'trace_filename', 'sData'}
    sd = body['sData']
    assert 'fixCoef' not in sd and 'TreeClass' not in sd and 'WebSite' not in sd  # no default WebSite
    assert sd['MOEmodel'] == 'Density' and sd['Resource'] == 'RadiataPine'
    assert tr._inp == body


def test_treeclass_on_fqresi4():
    _, _, _, post = call(fields=FQ4)
    sd = post.call_args.kwargs['json']['sData']
    assert sd['TreeClass'] == 'Density' and 'MOEmodel' not in sd


def test_reply_flattened():
    tr, res, _, _ = call()
    assert res['PrMOE'] == 11.2 and res['UBDIA'] == 23.4
    assert res['resiapi.ver'] == '1.8.0' and res['RPMCoef.a'] == -0.786
    assert res['rPos'] == [1, 2] and res['cTrace'] == [0.1]
    assert res['v2']['sources'] == {'Resource': 'request'} and 'sData' not in res['v2']
    assert tr.get_ubdia() == 23.4


def test_unknown_control_refused_locally():
    with pytest.raises(ValueError, match='Version'):
        call(fields=FQ4, ctrlset={'Version': 'Version_5', 'WebSite': 'HQP'})


def test_treeclass_and_moemodel_must_agree():
    with pytest.raises(ValueError, match='one control'):
        call(ctrlset={'TreeClass': 'Density', 'MOEmodel': 'Other'}, fields=FQ4)


def test_website_and_calibration_sent():
    cal = {'PD500-0755': {'rSlope': 7.0, 'rIntcpt': 230.0, 'RPMCoef': (-0.8, 1.0)}}
    reply = REPLY | {'RPMCoef': {'a': -0.8, 'b': 1.0, 'source': 'request'}}
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        _, res, _, post = call(reply=reply, ctrlset={'WebSite': 'HQP', 'fixCoef': True}, calibration=cal)
    body = post.call_args.kwargs['json']
    assert body['sData'] == {'WebSite': 'HQP', 'rSlope': 7.0, 'rIntcpt': 230.0}
    assert body['RPMCoef'] == {'a': -0.8, 'b': 1.0}


def test_rpm_coef_not_used_warns():
    cal = {'PD500-0755': {'RPMCoef': (-0.8, 1.0)}}
    with pytest.warns(UserWarning, match='ignores RPMCoef'):
        call(calibration=cal)  # REPLY says source 'instrument'


def test_controls_asked_once_per_server():
    tr = Trace()
    tr.read(PDC)
    with patch('requests.get', return_value=response(200, {'sData': FQ5})) as get, \
         patch('requests.post', return_value=response(200, REPLY)):
        for _ in range(3):
            tr.process_using_resiapi('https://host/api', api='v2')
        tr.process_using_resiapi('https://other', api='v2')
    assert [c.args[0] for c in get.call_args_list] == ['https://host/api/v2/controls', 'https://other/v2/controls']


def test_400_lists_problems():
    with pytest.raises(ResiAPIError, match='bad request: sData.Foo unknown; x') as e:
        call(status=400, reply={'error': 'bad request', 'problems': ['sData.Foo unknown', 'x']})
    assert e.value.status_code == 400


def test_422_without_website_hints():
    body = {'error': 'FQResi: object not found', 'warnings': [], 'from.fqresi.defaults': ['WebSite', 'Version']}
    with pytest.raises(ResiAPIError, match="send it in the ctrlset, e.g. 'HQP'"):
        call(status=422, reply=body)


def test_v1_default_unchanged():
    tr = Trace()
    tr.read(PDC)
    with patch('requests.get') as get, patch('requests.post', return_value=response(200, {})) as post:
        tr.process_using_resiapi('https://host/predict')
    get.assert_not_called()
    assert post.call_args.args[0] == 'https://host/predict' and 'sData' not in post.call_args.kwargs['json']


def test_bad_api_refused():
    with pytest.raises(ValueError, match="'v1' or 'v2'"):
        Trace().process_using_resiapi('https://h', api='v3')


def test_load_traces_v2():
    with patch('requests.get', return_value=response(200, {'sData': FQ5})), \
         patch('requests.post', return_value=response(200, REPLY)) as post:
        rs = ResiResultSet().load_traces([PDC], 'https://host/api', api='v2')
    assert post.call_args.args[0] == 'https://host/api/v2/predict'
    assert rs.results[0].PrMOE == 11.2 and rs.results[0].UBDIA == 23.4


def test_to_v2_and_flatten_directly():
    body = to_v2({'rgp': {}, 'trace_format': 'PDC', 'include': ['x'], 'RingMethod': 'Annual',
                  'feature.locations': {'czs': 1}}, {'RingMethod'})
    assert body == {'rgp': {}, 'trace_format': 'PDC', 'include': ['x'], 'feature.locations': {'czs': 1},
                    'sData': {'RingMethod': 'Annual'}}
    assert flatten({'sData': {'a': 1}})['a'] == 1


def test_sdata_wins_over_provenance_copy():
    res = flatten({'sData': {'resiapi.ver': 'from sData'}, 'provenance': {'resiapi.ver': '1.8.0'}})
    assert res['resiapi.ver'] == 'from sData'
    assert res['v2']['provenance']['resiapi.ver'] == '1.8.0'


@pytest.mark.parametrize('api', ['v1', 'v2'])
@pytest.mark.parametrize('half', [{'RPMCoef.a': -0.8}, {'RPMCoef.b': 1.0}])
def test_half_rpm_coef_refused_locally(api, half):
    tr = Trace()
    tr.read(PDC)
    with patch('requests.get') as get, patch('requests.post') as post:
        with pytest.raises(ValueError, match='go together'):
            tr.process_using_resiapi('https://host', api=api, ctrlset={'WebSite': 'HQP'} | half)
    post.assert_not_called()
