# Development

[README](../../../README.md) · [Documentation](../../README.md)

- [Set up](#set-up)
- [Test and check](#test-and-check)
- [Rules for a change](#rules-for-a-change)
- [Find your way around](#find-your-way-around)
- [When Python itself crashes in CI](#when-python-itself-crashes-in-ci)

## Set up

```bash
git clone https://github.com/Jeffrey-Automations/AutoControlGUI.git
cd AutoControlGUI
pip install -r dev_requirements.txt
pip install -e ".[gui,webrtc,signaling]"
```

`uv sync` installs the exact versions in the lock file instead.

## Test and check

```bash
python -m pytest test/unit_test/headless/test_cli.py       # the tests of what you changed
python -m pytest test/unit_test/headless                   # all tests that need no screen
python -m pytest test/integrated_test                      # several parts together

ruff check je_auto_control/
pylint je_auto_control/
bandit -c pyproject.toml -r je_auto_control/
python test/verify/typing_contract_verify.py               # types on Windows, macOS and Linux
python -m sphinx -b html -W docs/source docs/_build/html   # the manual; a warning is an error
```

Files named `*_test.py` are not tests. They are scripts for trying things by hand, and they move the real mouse and
keyboard as soon as they are loaded.

Measure coverage with `python -m coverage run -m pytest` and then `python -m coverage report`, with `[webrtc]`
installed. `pytest --cov` can start after modules are already loaded and then counts too little.

`test_doc_examples.py` checks the examples in the guides and the manual against the program: commands, arguments,
imports, function signatures and links. Run it, `test_doc_counts.py` and `test_actions_menu_gui.py` after changing a
document.

## Rules for a change

[CONTRIBUTING.md](../../../CONTRIBUTING.md) has the whole process. CI checks most of these rules:

1. `import je_auto_control` never imports PySide6.
2. A new feature works without the window. It has its logic in `utils/` or `wrapper/`, a name in
   `je_auto_control/__init__.py`, an `AC_*` command and a page in the window that only calls that logic. The page's
   commands are in its **Actions** menu.
3. The three READMEs, the guides and the manual change in the same commit as the code.
   [architecture_explore.md](../../../architecture_explore.md) too:
   `python test/unit_test/headless/test_doc_line_counts.py --fix` updates its line counts.
4. A function has a cyclomatic complexity of 10 or less, a file 750 lines or fewer, a line 120 characters or fewer.

## Find your way around

| Where | What |
|---|---|
| [`examples/`](../../../examples/README.md) | 45 self-contained scripts, one per feature |
| [architecture.md](../../../architecture.md) | the layers, the main flows and what other projects rely on |
| [architecture_explore.md](../../../architecture_explore.md) | every module and what it does |
| [Read the Docs](https://autocontrol.readthedocs.io/en/latest/) | the manual and the API reference, in English and Chinese |
| [CAPABILITY_MATRIX.md](../../CAPABILITY_MATRIX.md) | how stable each part is and where CI tests it |
| [API_LIFECYCLE.md](../../API_LIFECYCLE.md) | what may change between versions |
| [Progress.md](../../../Progress.md) | what is still to do |
| [docs/updates](../../updates/README.md), [CHANGELOG.md](../../../CHANGELOG.md) | what was done and why, and what changed for users |

## When Python itself crashes in CI

A crash inside a native library ends Python without a normal error. The headless jobs therefore keep an artifact named
`native-<system>-<python>` for seven days, with the output, the versions, the exit status and every thread's stack. To
get the same here:

```bash
python scripts/ci_native_diagnostics.py --artifact-dir test-artifacts -- python -m pytest -v --timeout=120
```

On Linux with GDB, `--native` before the `--` adds native stacks. The Wayland input tests run in a container of their
own (`.github/workflows/ei-lifecycle.yml`).
