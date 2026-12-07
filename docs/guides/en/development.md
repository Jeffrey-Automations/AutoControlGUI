# Development and Resources

[README](../../../README.md) · [Documentation](../../README.md)

## Key project resources

| Resource | What it contains |
|---|---|
| [`examples/`](../../../examples) | 45 self-contained scripts: screenshot + click, OCR, scheduler, remote desktop, agent loop, observability, recording, variables, hotkeys, triggers, reports, MCP, REST, secrets, plugins, computer use, Wayland, cross-host DAGs, chat-ops, pytest/BDD, anchor locators, action journals, and config sync. |
| [Read the Docs](https://autocontrol.readthedocs.io/en/latest/) | Full user manual and API reference (English & 中文). |
| [architecture_explore.md](../../../architecture_explore.md) | Complete module-by-module architecture map. |
| [docs/CAPABILITY_MATRIX.md](../../CAPABILITY_MATRIX.md) | Stability tiers and per-platform CI verification matrix. |
| [docs/API_LIFECYCLE.md](../../API_LIFECYCLE.md) | Semantic versioning policy, wire formats, and deprecation rules. |
| [docs/AGENT_TASKS.md](../../AGENT_TASKS.md) | Full specification for managed agent tasks, workflows, skills, and recovery. |
| [docs/updates/](../../updates/README.md) | Monthly update log of completed changes and decisions. |
| [CHANGELOG.md](../../../CHANGELOG.md) | Release compatibility changelog. |
| [SECURITY.md](../../../SECURITY.md) | Security policy and vulnerability reporting. |

---

## Local development setup

```bash
git clone https://github.com/Integration-Automation/AutoControlGUI.git
cd AutoControlGUI
pip install -r dev_requirements.txt
pip install -e ".[gui,webrtc,signaling]"
# Or reproduce the locked environment with uv:
uv sync
```

## Running tests & quality gates

```bash
# Test suites
python -m pytest test/unit_test/headless                  # Headless unit tests
python -m pytest test/integrated_test/                    # Cross-module workflows
python -m coverage run -m pytest                          # Full suite with coverage (never `pytest --cov`)
python -m coverage report                                 # Enforces fail_under from pyproject.toml

# Static analysis & security
ruff check je_auto_control/
pylint je_auto_control/
bandit -c pyproject.toml -r je_auto_control/

# Typing & documentation gates
python test/verify/typing_contract_verify.py              # Strict mypy across 3 target platforms
python test/verify/typing_contract_verify.py --extras     # Same check against real PySide6 / aiortc types
python -m sphinx -b html -W docs/source docs/_build/html  # Sphinx docs build (warnings as errors)
```

> **Why `coverage run -m pytest`?** AutoControl registers a `pytest11` entry point; running `coverage run` directly avoids plugin-import ordering effects and matches CI's exact measurement. Install the `[webrtc]` extra so WebRTC modules are measured too.

### Native crash diagnostics & Wayland EI lifecycle CI

- **Native diagnostics (`native-<os>-<python>` artifacts, 7-day retention):** Headless CI runs capture merged output, versions, exit status, and Python `faulthandler` (plus all-thread batch GDB backtraces on Linux). Reproduce locally with:
  ```bash
  python scripts/ci_native_diagnostics.py --artifact-dir test-artifacts -- python -m pytest -v --tb=short --timeout=120
  ```
  *(Pass `--native` before `--` on Linux with GDB installed.)*
- **Wayland EI lifecycle (`.github/workflows/ei-lifecycle.yml`, 14-day retention):** Runs isolated `libei`/`libeis` container checks covering half-open/live teardown and out-of-region coordinate refusal without CLI fallback. Physical compositor consent and multi-monitor acceptance remain tracked in [Progress.md](../../../Progress.md).

---

## Contribution rules

Contributions are welcome—see [CONTRIBUTING.md](../../../CONTRIBUTING.md) and [CODE_OF_CONDUCT.md](../../../CODE_OF_CONDUCT.md). Key rules enforced by CI:

1. **Stay Qt-free at import:** `import je_auto_control` must never import `PySide6`.
2. **Ship both headless and GUI surfaces:** Every new feature needs a Qt-free core in `utils/` or `wrapper/`, a facade export, an `AC_*` executor command, and a thin GUI tab whose commands live in the **Actions** menu.
3. **Keep docs & maps in sync:** Update `architecture_explore.md` (re-measuring line counts with `python test/unit_test/headless/test_doc_line_counts.py --fix`), `README.md`, both Chinese README translations, and user-facing `docs/` in the same commit.
4. **Browser automation belongs in WebRunner (`je_web_runner`):** URL opening (`open_path` / `AC_open_path`) and managed browser profiles delegate to `je_web_runner` without silently falling back to an OS browser.

---

## Links & license

- **Homepage:** <https://github.com/Integration-Automation/AutoControlGUI>
- **PyPI:** <https://pypi.org/project/je_auto_control/>
- **Documentation:** <https://autocontrol.readthedocs.io/en/latest/>
- **License:** [MIT License](../../../LICENSE) © JE-Chen. See [Third_Party_License.md](../../../Third_Party_License.md) for third-party licenses.
