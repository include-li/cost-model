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
def record_read(path):
    state = _state.get()
    if state is None: return
    p = str(Path(path).resolve())
    if p not in state['allowed']:
        error = InputError('Prediction attempted undeclared file access: ' + p)
        if state['strict']:
            state['rejected'] = error
        raise error
    state['opened'].add(p)

def _audit(event, args):
    if event == 'open' and isinstance(args[0], (str, bytes, Path)):
        record_read(args[0])
sys.addaudithook(_audit)
@contextmanager
def read_guard(files, *, canonical=False, strict=False):
    state = {'allowed': set(files) if canonical else {str(Path(p).resolve()) for p in files},
             'opened': set(), 'strict': strict}
    token = _state.set(state)
    previous_bytecode = sys.dont_write_bytecode
    # Lazy imports may read declared package files but may not create temporary
    # .pyc files under a read-only prediction contract. No wider allow-list.
    sys.dont_write_bytecode = True
    try: yield state['opened']
    finally:
        sys.dont_write_bytecode = previous_bytecode
        _state.reset(token)
        # Legacy caller adapters may translate ValueError to missing evidence.
        # A frozen request must not rank a subset after a read violation.
        if 'rejected' in state:
            raise state['rejected']
def _walk(value):
    if isinstance(value, dict):
        for key, child in value.items():
            if key.lower().replace('-', '_') in _FORBIDDEN: raise InputError('Performance label in prediction request: ' + key)
            _walk(child)
    elif isinstance(value, list):
        for child in value: _walk(child)
    elif isinstance(value, float) and not math.isfinite(value): raise InputError('Non-finite input number')

def _validate_request(data, verify_hashes=True, layers=None):
    if set(data) - {'schema', 'id', 'instance', 'candidates', 'read_contract', 'comparison_kind','baseline_id','input_facts'}:
        raise InputError('Unknown request fields')
    if data.get('schema') != 'mix-request.v1':
        raise InputError('Unsupported request schema')
    _walk(data)
    if 'input_facts' in data and (not isinstance(data['input_facts'],str) or not data['input_facts']):
        raise InputError('input_facts must name a declared source-initializer artifact')
    if isinstance(data.get('instance'),dict) and set(data['instance']) & {'constant_arguments','source_constant_buffers'}:
        raise InputError('Source initializer facts require a declared input_facts artifact and compiler/ABI binding')
    candidates = data.get('candidates', [])
    if not candidates:
        raise InputError('A native request requires at least one distinct candidate')
    if len({c.get('id') for c in candidates}) != len(candidates):
        raise InputError('Duplicate candidate IDs')
    if 'baseline_id' in data and data['baseline_id'] not in {c.get('id') for c in candidates}:
        raise InputError('Baseline is not part of the declared candidate pool')
    if len({c.get('layout_identity') for c in candidates}) != len(candidates):
        raise InputError('Duplicate candidate artifacts')
    for candidate in candidates:
        if set(candidate) - {'id', 'layout_identity', 'layers'}:
            raise InputError('Unknown candidate fields')
        for layer, spec in candidate['layers'].items():
            if layer not in ('ttgir', 'isa'):
                raise InputError('Unknown inference layer')
            if set(spec) - {'kernels', 'upper_ir', 'error'}:
                raise InputError('Unknown layer fields')
    contracts = data.get('read_contract', {})
    if set(contracts) - {'ttgir', 'isa'}:
        raise InputError('Unknown read contract')
    for layer, files in contracts.items():
        for path, expected in files.items():
            p = Path(path).resolve()
            if any((part in ('cost-model-ttgir', 'cost-model-isa') for part in p.parts)):
                raise InputError('Reference-project dependency')
            if layer == 'ttgir' and (p.suffix in {'.amdgcn', '.llir', '.hsaco', '.s', '.bc'} or p.name == 'metadata.json'):
                raise InputError('Backend input in TTGIR read contract')
            if verify_hashes and (layers is None or layer in layers):
                if digest(p) != expected:
                    raise InputError('Frozen input hash changed: ' + str(p))
                if p.suffix == '.json':
                    _walk(json.loads(p.read_text()))
    return data

def validate_request(data, verify_hashes=True, layers=None):
    """Timing-free native request schema; supports one or arbitrary k layouts."""
    try:
        _validate_request(data, verify_hashes=verify_hashes, layers=layers)
    except InputError:
        raise
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise InputError('Malformed independent request: ' + str(exc)) from exc
    for candidate in data['candidates']:
        if not isinstance(candidate.get('id'), str) or not candidate['id']:
            raise InputError('Independent candidate IDs must be nonempty strings')
        if not isinstance(candidate.get('layout_identity'), str) or not candidate['layout_identity']:
            raise InputError('Independent layout identities must be nonempty strings')
        for spec in candidate['layers'].values():
            if 'kernels' in spec and (not isinstance(spec['kernels'], list) or any((not isinstance(k, dict) for k in spec['kernels']))):
                raise InputError('Prepared kernels must be a list of artifact records')
    return data
