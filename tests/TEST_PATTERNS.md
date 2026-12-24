# Writing Reveal tests

A test earns its place when it can fail for a plausible bug, its expected answer did not come from Reveal, and no
cheaper test catches the same bug. Pytest settings and markers: `pyproject.toml`. Shared fixtures: `conftest.py`.

## Where the expected answer comes from

Say which of these a new expected value is, in the test or its docstring:

| Source | Use it for | Example |
|---|---|---|
| A real toolchain | what a language means | the oracles run by `scripts/recall_gate.py` |
| Construction | you wrote the program, so you know the answer | `test_callers_agreement.py` |
| Agreement | two answers to one question must match | `test_cross_subsystem_agreement_back1096.py` |
| Reasoning | an edge case worked out by hand | `test_importers_outside_path_back2778.py` |
| Snapshot | showing that output changed, never that it is right | `test_core_tier_golden.py` |

Two answers can agree and both be wrong: give an agreement test a constructed answer when you can.

## Rules

- **Assert the answer, not its presence.** `is not None`, "the key exists" and `mock.assert_called()` pass on wrong
  answers. Assert the names, lines, counts and exit code.
- **Prove it can fail.** Run a regression test on the unfixed code first. Give a new kind of check a broken control.
- **An empty result needs a visible control.** "No secret was printed" also passes when the section was left out, so
  assert that a harmless neighbour was printed (`test_secret_masking_agreement.py`).
- **Put a regression in the behaviour's existing test file,** with the task id in the case label or docstring. A
  file named for a ticket is the exception.
- **A bug in one language adds its form to every language that has the construct.** Prefer a table with a row per
  language to a test per language.
- **A known wrong answer is `xfail(strict=True)` with its task id,** never a weaker assertion. The fix must remove it.
- **Fake only the edges:** process, network, clock, platform. Analysis takes data and returns data; give it real input.
- **There is no coverage target.** The suite already enters nearly every function; what it lacks is right answers to
  compare with.

## Running

```bash
pytest tests/test_x.py                    # one file; -n auto is the default
pytest -n 0 --pdb tests/test_x.py         # serial, for the debugger
pytest --durations=10                     # the slowest tests
# The fast local loop: skips the CLI, MCP, cross-language, dependency and external-state lanes
pytest tests/ -m "not (cli or mcp or conformance or compat or external_fixture)"
```

CI runs the whole suite. Mark a new file with its lane (`pytestmark = pytest.mark.component`), judged by what it
calls, not by its name.

## Isolation

- Write files under `tmp_path`, and pass `encoding='utf-8'`. Compare paths with forward slashes: Windows CI runs too.
- Run the command line in-process with `conftest._run_reveal_direct`. Start a subprocess only to test the process
  itself, its environment or an import-time setting.
- Set the environment through `monkeypatch`, and do not read the developer's home directory: CI has an empty one.
- A test that reads the disk cache back carries `@pytest.mark.disk_cache`.
- A module that registers an adapter when it is imported changes the registry for every later test. Register it inside
  the test and undo it.
