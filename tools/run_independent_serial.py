#!/usr/bin/env python3
"""Run the sole native-ranking frozen driver with one CPU worker."""
import argparse
import json
from run_independent_parallel import run as _run


def run(config_path, pool_path, output):
    return _run(config_path, pool_path, output, workers=1)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    parser.add_argument('--pool', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    raise SystemExit(run(args.config, args.pool, args.output))
