"""Native-ranking CLI. Benchmark imports are isolated from prediction."""
import argparse
import json
import sys
from pathlib import Path
from .storage import read_json, write_json
from .configuration import MODES, validate_modes, validate_prediction_config


def main():
    parser = argparse.ArgumentParser(prog='cost-model-mix')
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('build-candidate-pool', 'predict', 'evaluate', 'run-suite', 'predict-suite-group'):
        command = sub.add_parser(name)
        command.add_argument('--config', required=True)
        command.add_argument('--output', required=True)
        if name == 'build-candidate-pool':
            command.add_argument('--limit', type=int)
        if name in ('predict', 'predict-suite-group'):
            command.add_argument('--request', required=True)
        if name == 'predict':
            command.add_argument('--mode', choices=MODES)
            command.add_argument('-j', '--jobs', type=int, help='Maximum CPU workers (ttgir-only)')
            command.add_argument('--diagnostics', choices=('full','minimal'), default='full')
            command.add_argument('--output-mode', choices=('fast','evidence'), default='evidence')
            command.add_argument('--ttgir-timeout', type=float, help='Positive TTGIR analysis wall budget in seconds (default 180)')
        if name == 'predict-suite-group':
            command.add_argument('--modes', required=True)
        if name in ('evaluate', 'run-suite'):
            command.add_argument('--pool', required=True)
        if name == 'evaluate':
            command.add_argument('--predictions', required=True)
        if name == 'run-suite':
            command.add_argument('--modes')
    args = parser.parse_args()
    config = read_json(args.config)
    validate_prediction_config(config['prediction'])
    if args.command == 'predict' and Path(args.output).exists():
        parser.error('Immutable prediction output already exists')
    if args.command == 'build-candidate-pool':
        from .benchmark.pool import build
        result = build(config['data'], args.output, args.limit)
    elif args.command in ('predict', 'predict-suite-group'):
        from .api import Predictor
        if getattr(args, 'ttgir_timeout', None) is not None:
            if args.ttgir_timeout <= 0 or not __import__('math').isfinite(args.ttgir_timeout): parser.error('TTGIR timeout must be finite and positive')
            config['prediction'].setdefault('analysis_timeouts_by_layer', {})['ttgir'] = args.ttgir_timeout
        if getattr(args, 'jobs', None) is not None:
            if args.jobs < 1:
                parser.error('--jobs must be a positive integer')
            if (args.mode or config['prediction'].get('mode', 'mix')) != 'ttgir-only':
                parser.error('--jobs requires --mode ttgir-only')
        request = read_json(args.request)
        if args.command == 'predict':
            with Predictor(config['prediction']) as predictor:
                prediction = predictor.predict(request, args.mode, diagnostics=args.diagnostics,
                                               output_mode=args.output_mode, jobs=args.jobs)
            write_json(args.output, prediction)
            result = {key: prediction[key] for key in
                      ('request_id', 'mode', 'selection_strategy', 'comparison_count', 'calls',
                       'best_candidate_set', 'selected_candidate', 'selection_layer')}
            if prediction.get('execution_status') == 'incomplete':
                result.update(execution_status='incomplete', execution_failure=prediction['execution_failure'])
        else:
            predictor = Predictor(config['prediction'])
            result, failed = {}, False
            for mode in validate_modes(args.modes):
                try:
                    prediction = predictor.predict(request, mode)
                    write_json(Path(args.output)/mode/(request['id']+'.json'), prediction)
                    result[mode] = {'calls': prediction['calls'], 'selected': prediction['selected_candidate']}
                except Exception as exc:
                    result[mode], failed = {'error': str(exc)}, True
            print(json.dumps(result, ensure_ascii=False))
            return int(failed)
    elif args.command == 'evaluate':
        from .benchmark.selection_evaluate import evaluate
        metrics = evaluate(args.pool, args.predictions, args.output, config['evaluation'])
        result = {key: metrics[key] for key in ('quality_targets_met', 'models', 'data_preparation')}
    else:
        from .benchmark.suite import run
        result = run(args.pool, args.config, args.output,
                     validate_modes(args.modes) if args.modes else None)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result.get('execution_status') == 'incomplete' or
               (args.command == 'run-suite' and not result.get('successful', False)))


if __name__ == '__main__':
    sys.exit(main())
