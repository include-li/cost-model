"""Command-line TTGIR scoring and selection."""
import argparse
import json
from pathlib import Path

from ._resources import prediction_config
from .configuration import CONFIG_SCHEMA
from .storage import read_json, write_json


def main():
    parser = argparse.ArgumentParser(prog='cost-model-ttgir')
    sub = parser.add_subparsers(dest='command', required=True)
    command = sub.add_parser('predict')
    command.add_argument('--config', type=Path)
    command.add_argument('--request', required=True, type=Path)
    command.add_argument('--output', required=True, type=Path)
    command.add_argument('-j', '--jobs', type=int, help='Maximum TTGIR CPU workers')
    command.add_argument('--diagnostics', choices=('full', 'minimal'), default='full')
    command.add_argument('--output-mode', choices=('fast', 'evidence', 'shadow'), default='evidence')
    command.add_argument('--ttgir-timeout', type=float, help='Positive candidate budget (default: 180 seconds)')
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Immutable prediction output already exists')
    if args.jobs is not None and args.jobs < 1:
        parser.error('--jobs must be a positive integer')
    custom = read_json(args.config) if args.config else None
    if custom is not None and (not isinstance(custom, dict) or custom.get('schema') != CONFIG_SCHEMA
                               or set(custom) != {'schema', 'prediction'}):
        parser.error('Expected a ttgir-config.v1 file')
    config = prediction_config(custom['prediction'] if custom is not None else None)
    if args.ttgir_timeout is not None:
        config['ttgir_timeout_seconds'] = args.ttgir_timeout
    from .api import Predictor
    try:
        with Predictor(config) as predictor:
            result = predictor.predict(read_json(args.request), diagnostics=args.diagnostics,
                                       output_mode=args.output_mode, jobs=args.jobs)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    write_json(args.output, result)
    print(json.dumps({name: result[name] for name in ('request_id', 'selected_candidate', 'best_candidate_set',
                      'execution_status', 'execution_failure') if name in result}))
    return int(result.get('execution_status') == 'incomplete')


if __name__ == '__main__':
    raise SystemExit(main())
