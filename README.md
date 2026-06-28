# evalrun-cli

`evalrun-cli` runs prompt cases from an INI file against a deterministic
local stub and scores each response with an exact-match check. It is aimed at
small prompt experiments where you want repeatable results and a local history
without calling a hosted model.

## What it does

- Reads one case per INI section, with `prompt`, `expected`, and optional `stub` and `tags`.
- Sends every prompt through `LocalStub`, which returns the configured stub response.
- Scores responses with the `exact` scorer after trimming surrounding whitespace.
- Prints a pass/fail summary and returns `1` when any case fails.
- Optionally records runs and per-case results in a SQLite database.

## Case file

```ini
[healthy_request]
prompt = classify status for: GET /health 200
expected = 200
stub = 200
tags = nginx, smoke

[missing_asset]
prompt = classify status for: GET /missing 404
expected = 404
stub = 404
tags = nginx
```

## Usage

```bash
evalrun cases.ini --scorer exact
evalrun cases.ini --db evalruns.sqlite --json
```

A failing case prints the expected and actual values. The JSON form includes a
summary plus every case result, which is convenient for scripts.

## Edge cases and limits

- Exact matching is strict inside a response; only leading and trailing whitespace is ignored.
- A case without `stub` resolves to an empty response, so it will fail unless `expected` is empty.
- The local stub is deterministic and does not model a real LLM.
- The SQLite file is append-only; old runs are never pruned automatically.
- Python 3.11 or newer is required.

## Tests

```bash
python -m unittest discover -s tests -v
```
