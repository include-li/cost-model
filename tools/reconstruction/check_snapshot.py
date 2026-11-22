"""Check the exact deployed source/config/hardware-data identity before tests."""
import argparse
import json
from pathlib import Path
import sys

from snapshot_source import live_scorers, verify_sources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--expected-identity')
    parser.add_argument('--reject-active-scores', action='store_true')
    args = parser.parse_args()
    root = args.root.resolve()
    if args.reject_active_scores:
        running = list(live_scorers(args.root.absolute().parent.parent))
        if running:
            raise RuntimeError('A previously launched scorer is still active: ' + ', '.join(running[:8]))
    count, identity = verify_sources(root, root.parent / 'source-identity.json', args.expected_identity)
    print(json.dumps({'verified_files': count, 'source_identity': identity, 'python': sys.version}))


if __name__ == '__main__':
    main()
