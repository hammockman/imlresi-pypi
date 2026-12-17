"""ResiAPI's v2 API (/v2/predict), as an option of Trace.process_using_resiapi.

v2 passes FQResi's own inputs through and supplies none of its own: the
controls go in the request's sData, under the names the server's FQResi
has (GET /v2/controls), and any field it doesn't know is refused. imlresi
builds the request it would send to /predict, then reshapes it here, and
flattens the reply back to /predict's layout so the rest of imlresi reads
it as before; the parts only v2 has are kept under reply['v2'].

There is no default WebSite: FQResi 4 and 5.7 fail without one, so send it
in the ctrlset (e.g. 'HQP', the value /predict sets).
"""
# request fields v2 takes outside sData
TOP_LEVEL = ('rgp', 'trace_format', 'trace_filename', 'feature.locations', 'rVar_sw', 'include')
# /predict controls FQResi has no field for
DROPPED = ('fixCoef',)
# one control, two names: TreeClass on FQResi 4, MOEmodel on 5
SYNONYMS = ('TreeClass', 'MOEmodel')
# reply parts /predict also has at its top level
PREDICT_PARTS = ('rPos', 'ringData', 'regVar', 'feed.results', 'rsawmill', 'cTrace', 'drill', 'feed', 'rVar_sw', 'inp')

_controls_cache = {}


def v2_base(api_uri):
    """The server's base URL from a base URL, its /v2/predict or its /predict."""
    uri = str(api_uri).rstrip('/')
    for tail in ('/v2/predict', '/predict'):
        if uri.endswith(tail):
            return uri[:-len(tail)]
    return uri


def controls(base, get):
    """The sData fields the server's FQResi has (GET /v2/controls), once per
    server and process. get(url) returns the parsed reply."""
    if base not in _controls_cache:
        reply = get(base + '/v2/controls')
        fields = reply.get('sData') if isinstance(reply, dict) else None
        if not fields:
            raise ValueError(f"{base}/v2/controls lists no sData fields: is it a ResiAPI v2 server?")
        _controls_cache[base] = frozenset(fields)
    return _controls_cache[base]


def to_v2(inp, fields):
    """A /predict request as a /v2/predict one, for a server whose FQResi
    has the sData fields `fields`. ValueError for a control it doesn't have."""
    body = {k: inp[k] for k in TOP_LEVEL if k in inp}
    sdata, unknown = {}, []
    for k, v in inp.items():
        if k in TOP_LEVEL or k in DROPPED or k in ('RPMCoef.a', 'RPMCoef.b'):
            continue
        if k in fields:
            sdata[k] = v
        elif k in SYNONYMS:
            other = SYNONYMS[1 - SYNONYMS.index(k)]
            if other not in fields:
                unknown.append(k)
        else:
            unknown.append(k)
    for k in SYNONYMS:  # a name the server lacks, sent under the one it has
        other = SYNONYMS[1 - SYNONYMS.index(k)]
        if k in inp and k not in fields and other in fields:
            if other in inp and inp[other] != inp[k]:
                raise ValueError(f"TreeClass and MOEmodel are one control, but were given as "
                                 f"{inp['TreeClass']!r} and {inp['MOEmodel']!r}")
            sdata.setdefault(other, inp[k])
    if unknown:
        raise ValueError(f"the server's FQResi has no field {sorted(unknown)} (v2 refuses fields it doesn't know); "
                         f"it has: {sorted(fields)}")
    body['sData'] = sdata
    if inp.get('RPMCoef.a') is not None or inp.get('RPMCoef.b') is not None:
        body['RPMCoef'] = {'a': inp.get('RPMCoef.a'), 'b': inp.get('RPMCoef.b')}
    return body


def flatten(reply):
    """A /v2/predict reply in /predict's layout: sData's fields, the
    provenance, RPMCoef.a/b and the shared parts at the top; the whole
    v2 reply (less what moved) under 'v2'."""
    v2 = dict(reply)
    flat = dict(v2.get('provenance') or {})
    rpm = v2.get('RPMCoef')
    if isinstance(rpm, dict):
        flat['RPMCoef.a'], flat['RPMCoef.b'] = rpm.get('a'), rpm.get('b')
    flat.update(v2.pop('sData', None) or {})  # FQResi's own fields win over the copies
    flat.update({k: v2.pop(k) for k in PREDICT_PARTS if k in v2})
    flat['v2'] = v2
    return flat


def error_detail(status_code, body):
    """A v2 error reply (JSON) as one message, with a hint where FQResi
    failed for want of a WebSite."""
    if not isinstance(body, dict):
        return None
    msg = str(body.get('error') or body.get('detail') or '')
    problems = body.get('problems')
    if problems:
        msg += ': ' + '; '.join(str(p) for p in (problems if isinstance(problems, list) else [problems]))
    defaults = body.get('from.fqresi.defaults') or []
    if status_code == 422 and 'WebSite' in defaults:
        msg += (" (WebSite was left at FQResi's default: FQResi 4 and 5.7 need one, so send it in the "
                "ctrlset, e.g. 'HQP', the value /predict sets)")
    return msg or None
