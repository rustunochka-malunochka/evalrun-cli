'''Tests for evalrun core and command line.'''
from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from evalrun.cli import main
from evalrun.core import (
    Case,
    LocalStub,
    exact_match,
    get_scorer,
    load_cases,
    run_cases,
    save_run,
    summarize,
)

SAMPLE = '''[ok]
prompt = status for healthy nginx request
expected = 200
stub = 200
tags = http, smoke

[mismatch]
prompt = status for missing nginx asset
expected = 404
stub = 500
tags = http
'''


class LoadCasesTest(unittest.TestCase):
    def test_loads_cases_and_tags(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'cases.ini'
            path.write_text(SAMPLE, encoding='utf-8')
            cases = load_cases(path)
        self.assertEqual([case.name for case in cases], ['ok', 'mismatch'])
        self.assertEqual(cases[0].expected, '200')
        self.assertEqual(cases[0].tags, ('http', 'smoke'))
        self.assertEqual(cases[1].stub_response, '500')

    def test_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            load_cases(Path('/no/such/evalrun-cases.ini'))

    def test_missing_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'cases.ini'
            path.write_text('[bad]\nexpected = 1\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                load_cases(path)

    def test_missing_expected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'cases.ini'
            path.write_text('[bad]\nprompt = hello\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                load_cases(path)


class ScoringTest(unittest.TestCase):
    def test_exact_trims_outer_whitespace(self):
        self.assertTrue(exact_match('200\n', ' 200 '))

    def test_internal_whitespace_matters(self):
        self.assertFalse(exact_match('not found', 'not  found'))

    def test_unknown_scorer(self):
        with self.assertRaises(ValueError):
            get_scorer('fuzzy')


class RunnerTest(unittest.TestCase):
    def test_run_cases_records_pass_and_fail(self):
        cases = [
            Case('ok', 'prompt', '200', '200'),
            Case('bad', 'prompt', '200', '500'),
        ]
        results = run_cases(cases, LocalStub())
        self.assertTrue(results[0].passed)
        self.assertFalse(results[1].passed)
        self.assertEqual(summarize(results)['failed'], 1)

    def test_overrides_take_precedence(self):
        cases = [Case('ok', 'prompt', '200', '200')]
        result = run_cases(cases, LocalStub({'ok': '201'}))[0]
        self.assertEqual(result.actual, '201')
        self.assertFalse(result.passed)


class PersistenceTest(unittest.TestCase):
    def test_save_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'runs.sqlite'
            results = run_cases([Case('ok', 'prompt', '200', '200')], LocalStub())
            run_id = save_run(db, Path('cases.ini'), 'exact', results)
            with sqlite3.connect(db) as connection:
                total = connection.execute('SELECT COUNT(*) FROM results').fetchone()[0]
                passed = connection.execute(
                    'SELECT passed FROM runs WHERE id = ?', (run_id,)
                ).fetchone()[0]
        self.assertEqual(run_id, 1)
        self.assertEqual(total, 1)
        self.assertEqual(passed, 1)


class CliTest(unittest.TestCase):
    def test_json_output_and_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'cases.ini'
            path.write_text(SAMPLE, encoding='utf-8')
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                code = main([str(path), '--json'])
        self.assertEqual(code, 1)
        payload = json.loads(buffer.getvalue())
        self.assertEqual(payload['summary']['total'], 2)
        self.assertEqual(payload['summary']['passed'], 1)
        self.assertEqual(payload['summary']['failed'], 1)

    def test_success_exit_code_and_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'cases.ini'
            path.write_text(
                '''[ok]
prompt = status for healthy nginx request
expected = 200
stub = 200
''',
                encoding='utf-8',
            )
            db = Path(tmp) / 'runs.sqlite'
            with redirect_stdout(io.StringIO()):
                code = main([str(path), '--db', str(db)])
            with sqlite3.connect(db) as connection:
                runs = connection.execute('SELECT COUNT(*) FROM runs').fetchone()[0]
        self.assertEqual(code, 0)
        self.assertEqual(runs, 1)

    def test_missing_file_returns_two(self):
        with redirect_stderr(io.StringIO()):
            code = main(['/no/such/evalrun-cases.ini'])
        self.assertEqual(code, 2)


if __name__ == '__main__':
    unittest.main()
