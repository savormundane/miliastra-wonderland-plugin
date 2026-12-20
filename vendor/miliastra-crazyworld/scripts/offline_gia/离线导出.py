#!/usr/bin/env python3
"""Read a saved Blender project without its add-on, then update a matching GIA."""
import argparse
import sys
from pathlib import Path

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('blender', 'blend', 'source-gia', 'reference', 'baseline-report', 'out'):
        parser.add_argument('--' + name, required=True, type=Path)
    parser.add_argument('--allow-unverified-appearance', action='store_true')
    parser.add_argument('--sync-transforms', action='store_true')
    parser.add_argument('--ignore-object', action='append', default=[])
    args = parser.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from export_gia import main as export_cli

    command = ['--blender', str(args.blender), '--blend', str(args.blend), '--source-gia', str(args.source_gia),
               '--reference', str(args.reference), '--baseline-report', str(args.baseline_report),
               '--out', str(args.out), '--no-overwrite', '--json']
    if args.allow_unverified_appearance:
        command.append('--allow-unverified-appearance')
    if args.sync_transforms:
        command.append('--sync-transforms')
    for name in args.ignore_object:
        command.extend(['--ignore-object', name])
    export_cli(command)

if __name__ == '__main__':
    main()
