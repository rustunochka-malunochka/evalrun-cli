'''Core data model, case loading, scoring, and persistence for evalrun.'''
from __future__ import annotations

import configparser
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Mapping


@dataclass(frozen=True)
class Case:
    '''A single prompt case loaded from an INI suite.'''

    name: str
    prompt: str
    expected: str
    stub_response: str | None = None
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Result:
    '''Outcome of scoring one case.'''

    case_name: str
    passed: bool
    expected: str
    actual: str
    scorer: str


def load_cases(path: Path) -> list[Case]:
    '''Load and validate prompt cases from an INI file.'''
    if not path.exists():
        raise FileNotFoundError(f'case file not found: {path}')
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(path, encoding='utf-8')
    if not parser.sections():
        raise ValueError(f'no cases found in {path}')

    cases: list[Case] = []
    for name in parser.sections():
        section = parser[name]
        prompt = section.get('prompt', '').strip()
        if not prompt:
            raise ValueError(f'case {name!r} is missing a prompt')
        if 'expected' not in section:
            raise ValueError(f'case {name!r} is missing expected output')
        expected = section.get('expected', '').strip()
        stub = section.get('stub')
        stub_response = stub.strip() if stub is not None else None
        tags = tuple(
            tag.strip()
            for tag in section.get('tags', '').split(',')
            if tag.strip()
        )
        cases.append(
            Case(
                name=name,
                prompt=prompt,
                expected=expected,
                stub_response=stub_response,
                tags=tags,
            )
        )
    return cases


class LocalStub:
    '''Deterministic stub model that returns configured case responses.'''

    def __init__(self, overrides: Mapping[str, str] | None = None) -> None:
        self._overrides = dict(overrides or {})

    def complete(self, case: Case) -> str:
        if case.name in self._overrides:
            return self._overrides[case.name]
        if case.stub_response is not None:
            return case.stub_response
        return ''


def exact_match(expected: str, actual: str) -> bool:
    '''Compare outputs exactly after trimming surrounding whitespace.'''
    return actual.strip() == expected.strip()


SCORERS = {'exact': exact_match}


def get_scorer(name: str):
    '''Return a scorer callable by name.'''
    try:
        return SCORERS[name]
    except KeyError as exc:
        raise ValueError(f'unknown scorer: {name}') from exc


def run_cases(
    cases: Iterable[Case],
    stub: LocalStub,
    scorer: str = 'exact',
) -> list[Result]:
    '''Run every case through the stub and score the responses.'''
    score = get_scorer(scorer)
    results: list[Result] = []
    for case in cases:
        actual = stub.complete(case)
        results.append(
            Result(
                case_name=case.name,
                passed=score(case.expected, actual),
                expected=case.expected,
                actual=actual,
                scorer=scorer,
            )
        )
    return results


def summarize(results: list[Result]) -> dict[str, int | float]:
    '''Return aggregate counts for a completed run.'''
    total = len(results)
    passed = sum(1 for result in results if result.passed)
    return {
        'total': total,
        'passed': passed,
        'failed': total - passed,
        'score': round(passed / total, 4) if total else 0.0,
    }


def save_run(
    db_path: Path,
    suite: Path,
    scorer: str,
    results: list[Result],
) -> int:
    '''Persist a run and its per-case results, returning the run id.'''
    db_path.parent.mkdir(parents=True, exist_ok=True)
    created_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
    summary = summarize(results)
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            '''
            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY,
                created_at TEXT NOT NULL,
                suite TEXT NOT NULL,
                scorer TEXT NOT NULL,
                total INTEGER NOT NULL,
                passed INTEGER NOT NULL
            )
            '''
        )
        connection.execute(
            '''
            CREATE TABLE IF NOT EXISTS results (
                run_id INTEGER NOT NULL,
                case_name TEXT NOT NULL,
                passed INTEGER NOT NULL,
                expected TEXT NOT NULL,
                actual TEXT NOT NULL,
                FOREIGN KEY (run_id) REFERENCES runs(id)
            )
            '''
        )
        cursor = connection.execute(
            'INSERT INTO runs (created_at, suite, scorer, total, passed) VALUES (?, ?, ?, ?, ?)',
            (created_at, str(suite), scorer, summary['total'], summary['passed']),
        )
        run_id = int(cursor.lastrowid)
        connection.executemany(
            'INSERT INTO results (run_id, case_name, passed, expected, actual) VALUES (?, ?, ?, ?, ?)',
            [
                (run_id, result.case_name, int(result.passed), result.expected, result.actual)
                for result in results
            ],
        )
    return run_id
