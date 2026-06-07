'''Command-line entry point for evalrun.'''
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from .core import LocalStub, Result, load_cases, run_cases, save_run, summarize


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='evalrun',
        description='Run prompt cases against a deterministic local stub.',
    )
    parser.add_argument('cases', type=Path, help='INI file containing prompt cases')
    parser.add_argument(
        '--scorer',
        default='exact',
        choices=['exact'],
        help='scoring strategy (default: exact)',
    )
    parser.add_argument('--db', type=Path, help='SQLite file for run history')
    parser.add_argument('--json', action='store_true', help='emit JSON instead of text')
    return parser


def format_text(results: list[Result]) -> str:
    summary = summarize(results)
    lines = [f"passed: {summary['passed']}/{summary['total']}"]
    for result in results:
        if not result.passed:
            lines.append(
                f'FAIL {result.case_name}: expected {result.expected!r}, got {result.actual!r}'
            )
    return chr(10).join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        cases = load_cases(args.cases)
        results = run_cases(cases, LocalStub(), args.scorer)
        run_id = save_run(args.db, args.cases, args.scorer, results) if args.db else None
    except (OSError, ValueError) as exc:
        print(f'evalrun: {exc}', file=sys.stderr)
        return 2

    summary = summarize(results)
    if args.json:
        payload = {
            'suite': str(args.cases),
            'scorer': args.scorer,
            'run_id': run_id,
            'summary': summary,
            'results': [result.__dict__ for result in results],
        }
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print(format_text(results))
        if run_id is not None:
            print(f'run id: {run_id}')
    return 0 if summary['failed'] == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
