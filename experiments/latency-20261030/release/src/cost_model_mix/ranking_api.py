"""Saved native entrypoint; RankingPredictor is the sole Predictor alias."""
from pathlib import Path
from .api import Predictor as RankingPredictor
from .storage import read_json, write_json

def main():
    """Saved spelling of the sole native-ranking entrypoint."""
    import argparse
    import json
    from .storage import write_json
    parser = argparse.ArgumentParser(description='Q18 native-ranking predictor (no GPU/timing inputs)')
    parser.add_argument('--config', required=True)
    parser.add_argument('--request', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--mode', choices=('mix', 'isa-only', 'ttgir-only'))
    parser.add_argument('--diagnostics', choices=('full','minimal'), default='full')
    args = parser.parse_args()
    output = Path(args.output)
    if output.exists():
        parser.error('immutable prediction output already exists')
    config = dict(read_json(args.config)['prediction'])
    predictor = RankingPredictor(config)
    result = predictor.predict(read_json(args.request), args.mode, diagnostics=args.diagnostics)
    write_json(output, result)
    print(json.dumps({k: result[k] for k in ('selected_candidate', 'selection_layer', 'calls', 'analysis_seconds')}, ensure_ascii=False))
    return 0

if __name__=='__main__':
    raise SystemExit(main())
