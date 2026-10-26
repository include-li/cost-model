"""Safe request schema and exact-file audit firewall."""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import json, math, sys
from .storage import digest, identity

class InputError(ValueError): pass
_FORBIDDEN = {'timing', 'timings', 'winner', 'gap', 'observed_best', 'ground_truth', 'samples_us',
              'median_us', 'mean_us', 'latency_us', 'time_us', 'speedup', 'performance', 'trials', 'best_candidate'}
_state = ContextVar('mix_read_guard', default=None)

def _audit(event, args):
    state = _state.get()
    if event != 'open' or state is None: return
    path = args[0]
    if not isinstance(path, (str, bytes, Path)): return
    p = str(Path(path).resolve())
    if p not in state['allowed']: raise InputError('Prediction attempted undeclared file access: ' + p)
    state['opened'].add(p)

sys.addaudithook(_audit)

@contextmanager
def read_guard(files):
    state = {'allowed': {str(Path(p).resolve()) for p in files}, 'opened': set()}
    token = _state.set(state)
    previous_bytecode = sys.dont_write_bytecode
    # Lazy imports may read declared package files but may not create temporary
    # .pyc files under a read-only prediction contract. No wider allow-list.
    sys.dont_write_bytecode = True
    try: yield state['opened']
    finally:
        sys.dont_write_bytecode = previous_bytecode
        _state.reset(token)

def _walk(value):
    if isinstance(value, dict):
        for key, child in value.items():
            if key.lower().replace('-', '_') in _FORBIDDEN: raise InputError('Performance label in prediction request: ' + key)
            _walk(child)
    elif isinstance(value, list):
        for child in value: _walk(child)
    elif isinstance(value, float) and not math.isfinite(value): raise InputError('Non-finite input number')

def validate_request(data, verify_hashes=True, layers=None, min_candidates=2, max_candidates=5):
    if set(data) - {'schema', 'id', 'instance', 'candidates', 'read_contract', 'comparison_kind'}:
        raise InputError('Unknown request fields')
    if data.get('schema') != 'mix-request.v1': raise InputError('Unsupported request schema')
    _walk(data)
    candidates = data.get('candidates', [])
    if len(candidates) < min_candidates or (max_candidates is not None and len(candidates) > max_candidates):
        raise InputError('A request requires %s–%s distinct candidates' % (min_candidates, max_candidates if max_candidates is not None else 'unbounded'))
    if len({c.get('id') for c in candidates}) != len(candidates): raise InputError('Duplicate candidate IDs')
    if len({c.get('layout_identity') for c in candidates}) != len(candidates): raise InputError('Duplicate candidate artifacts')
    for candidate in candidates:
        if set(candidate) - {'id', 'layout_identity', 'layers'}: raise InputError('Unknown candidate fields')
        for layer, spec in candidate['layers'].items():
            if layer not in ('ttgir', 'isa'): raise InputError('Unknown inference layer')
            if set(spec) - {'kernels', 'upper_ir', 'error'}: raise InputError('Unknown layer fields')
    contracts = data.get('read_contract', {})
    if set(contracts) - {'ttgir', 'isa'}: raise InputError('Unknown read contract')
    for layer, files in contracts.items():
        for path, expected in files.items():
            p = Path(path).resolve()
            if any(part in ('cost-model-ttgir', 'cost-model-isa') for part in p.parts): raise InputError('Reference-project dependency')
            if layer == 'ttgir' and (p.suffix in {'.amdgcn', '.llir', '.hsaco', '.s', '.bc'} or p.name == 'metadata.json'):
                raise InputError('Backend input in TTGIR read contract')
            if verify_hashes and (layers is None or layer in layers):
                if digest(p) != expected:raise InputError('Frozen input hash changed: ' + str(p))
                if p.suffix=='.json':_walk(json.loads(p.read_text()))
    return data

def validate_independent_request(data):
    """New strategy schema; do not alter the old 2..5 request contract."""
    try:
        validate_request(data,verify_hashes=False,min_candidates=1,max_candidates=None)
    except InputError:
        raise
    except (KeyError,TypeError,AttributeError,ValueError) as exc:
        raise InputError('Malformed independent request: '+str(exc)) from exc
    for candidate in data['candidates']:
        if not isinstance(candidate.get('id'),str) or not candidate['id']:
            raise InputError('Independent candidate IDs must be nonempty strings')
        if not isinstance(candidate.get('layout_identity'),str) or not candidate['layout_identity']:
            raise InputError('Independent layout identities must be nonempty strings')
        for spec in candidate['layers'].values():
            if 'kernels' in spec and (not isinstance(spec['kernels'],list) or any(not isinstance(k,dict) for k in spec['kernels'])):
                raise InputError('Prepared kernels must be a list of artifact records')
    return data


def case_for(request, left, right, layer):
    a, b = left['layers'].get(layer), right['layers'].get(layer)
    if not a or not b or a.get('error') or b.get('error'): raise InputError('Missing prepared ' + layer + ' layer')
    case = {'schema': 'bw1000-delta-v1', 'id': identity([request['id'], left['id'], right['id'], layer]),
            'baseline': {'kernels': a['kernels']}, 'candidate': {'kernels': b['kernels']},
            'instance': request['instance'], 'changed_layout_locations': [], 'provenance': {}}
    if a.get('upper_ir') or b.get('upper_ir'):
        if not a.get('upper_ir') or not b.get('upper_ir'): raise InputError('Unpaired caller IR')
        case['upper_ir'] = {'baseline': a['upper_ir'], 'candidate': b['upper_ir']}
    return case
