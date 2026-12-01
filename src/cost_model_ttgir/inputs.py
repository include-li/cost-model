"""Safe request schema and exact-file audit firewall."""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import json, math, sys
from .storage import digest
class InputError(ValueError): pass
_FORBIDDEN = {'timing', 'timings', 'winner', 'gap', 'observed_best', 'ground_truth', 'samples_us',
              'median_us', 'mean_us', 'latency_us', 'time_us', 'speedup', 'performance', 'trials', 'best_candidate'}
_state = ContextVar('ttgir_read_guard', default=None)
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
        # Caller adapters may translate ValueError to missing evidence.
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

REQUEST_SCHEMA = 'ttgir-request.v1'
_BACKEND_SUFFIXES = {'.amdgcn', '.llir', '.ll', '.hsaco', '.s', '.bc', '.o'}
_BACKEND_NAMES = {'metadata.json', 'compiler-metadata.json'}
_BACKEND_FIELDS = {'amdgcn', 'llir', 'llvm', 'hsaco', 'isa', 'metadata', 'compiler_metadata'}


def validate_request(data, verify_hashes=True):
    """Check the request schema without loading unused candidate inputs."""
    if not isinstance(data, dict) or data.get('schema') != REQUEST_SCHEMA:
        raise InputError('Unsupported TTGIR request schema')
    if set(data) - {'schema', 'id', 'instance', 'candidates', 'read_contract', 'comparison_kind', 'input_facts'}:
        raise InputError('Unknown request fields')
    _walk(data)
    if not isinstance(data.get('id'), str) or not data['id'] or not isinstance(data.get('instance'), dict):
        raise InputError('TTGIR request requires an ID and instance')
    if 'input_facts' in data and (not isinstance(data['input_facts'], str) or not data['input_facts']):
        raise InputError('input_facts must name a declared source-initializer artifact')
    if set(data['instance']) & {'constant_arguments', 'source_constant_buffers'}:
        raise InputError('Source initializer facts require a declared input_facts artifact and compiler/ABI binding')
    candidates = data.get('candidates')
    if not isinstance(candidates, list) or not candidates:
        raise InputError('A TTGIR request requires at least one distinct candidate')
    ids, identities = set(), set()
    for candidate in candidates:
        if not isinstance(candidate, dict) or set(candidate) != {'id', 'layout_identity', 'ttgir'}:
            raise InputError('Expected candidate ID, layout identity, and TTGIR specification')
        cid, layout, spec = (candidate[k] for k in ('id', 'layout_identity', 'ttgir'))
        if any(not isinstance(value, str) or not value for value in (cid, layout)):
            raise InputError('Candidate and layout identities must be nonempty strings')
        if cid in ids or layout in identities:
            raise InputError('Duplicate candidate ID or layout identity')
        ids.add(cid)
        identities.add(layout)
        if not isinstance(spec, dict) or set(spec) - {'kernels', 'upper_ir', 'error'}:
            raise InputError('Unknown TTGIR specification fields')
        records = spec.get('kernels', [])
        if not isinstance(records, list) or any(not isinstance(record, dict) for record in records):
            raise InputError('Prepared kernels must be a list of artifact records')
        if any(set(record) & _BACKEND_FIELDS for record in records):
            raise InputError('Backend input in TTGIR candidate')
    paths = data.get('read_contract', {})
    if not isinstance(paths, dict) or any(not isinstance(p, str) or not isinstance(h, str) for p, h in paths.items()):
        raise InputError('Expected a flat path-to-digest read contract')
    for path, expected in paths.items():
        p = Path(path).resolve()
        if p.suffix in _BACKEND_SUFFIXES or p.name in _BACKEND_NAMES:
            raise InputError('Backend input in TTGIR read contract')
        if verify_hashes:
            if digest(p) != expected:
                raise InputError('Frozen input hash changed: ' + str(p))
            if p.suffix == '.json':
                _walk(json.loads(p.read_text()))
    return data
