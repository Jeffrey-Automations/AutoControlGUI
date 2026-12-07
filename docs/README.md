# AutoControl Documentation

Start with the [project README](../README.md) for a quick overview, installation, and your first example.

## Choose your path

- **New to AutoControl?** Start with [Installation & configuration](guides/en/setup.md) and [Automation usage](guides/en/usage.md), then try runnable scripts in [examples/](../examples/README.md).
- **Connecting AI agents or MCP?** Read [Agents & integrations](guides/en/integrations.md) and the [AI agent guide](../AI.md).
- **Running managed tasks & verification?** Read [Managed agent tasks](AGENT_TASKS.md) and [Completion evidence & handoffs](guides/en/evidence.md).
- **Deploying to production or CI?** Check the [Capability matrix](CAPABILITY_MATRIX.md), [API lifecycle](API_LIFECYCLE.md), and [Running in CI](source/getting_started/run_in_ci.rst).
- **Contributing or reading internals?** See [Development & resources](guides/en/development.md) and the module map in [architecture_explore.md](../architecture_explore.md).

---

## User guides (multilingual)

| Topic | English | 繁體中文 | 简体中文 |
|---|---|---|---|
| Installation & configuration | [setup.md](guides/en/setup.md) | [setup.md](guides/zh-TW/setup.md) | [setup.md](guides/zh-CN/setup.md) |
| Automation usage | [usage.md](guides/en/usage.md) | [usage.md](guides/zh-TW/usage.md) | [usage.md](guides/zh-CN/usage.md) |
| Agents & integrations | [integrations.md](guides/en/integrations.md) | [integrations.md](guides/zh-TW/integrations.md) | [integrations.md](guides/zh-CN/integrations.md) |
| Completion evidence & handoffs | [evidence.md](guides/en/evidence.md) | [evidence.md](guides/zh-TW/evidence.md) | [evidence.md](guides/zh-CN/evidence.md) |
| Development & resources | [development.md](guides/en/development.md) | [development.md](guides/zh-TW/development.md) | [development.md](guides/zh-CN/development.md) |
| Historical implementation notes | [implementation-notes.md](guides/en/implementation-notes.md) | [implementation-notes.md](guides/zh-TW/implementation-notes.md) | [implementation-notes.md](guides/zh-CN/implementation-notes.md) |

---

## Reference & technical contracts

| Document | Purpose |
|---|---|
| [Capability matrix](CAPABILITY_MATRIX.md) | Stability tiers and per-platform CI verification status |
| [API lifecycle](API_LIFECYCLE.md) | Semantic versioning guarantees, wire formats, and compatibility notes |
| [Managed agent tasks](AGENT_TASKS.md) | Task lifecycle, workflows, skills, triggers, human takeover, and recovery |
| [Process-memory & observation contract](process_memory_contract.md) | Windows capability routing, attested process-memory/UIA/service observation contracts |
| [Media retirement contract](media_retirement_contract.md) | Resource ownership and teardown guarantees for audio, recording, LAN, and WebRTC |
| [Windows automation architecture](windows_automation_architecture.md) | Target design for the consolidated Windows platform layer |
| [Sphinx manual & API source](source/index.rst) | Full ReadTheDocs documentation source (English & 中文) |

---

## Project tracking & sub-projects

- [Examples](../examples/README.md) — Self-contained runnable Python examples
- [Update log](updates/README.md) — Monthly log of completed changes and decisions
- [Current progress](../Progress.md) — Open tasks and pending native acceptance items
- [Browser extension](../browser-extension/README.md) — Manifest V3 web action recorder
- [Language server (LSP)](../autocontrol-lsp/README.md) — Editor completion & diagnostics for `AC_*` JSON files
- [Self-healing benchmark](../benchmarks/self_healing/README.md) — Fixed-frame locator evaluation dataset & metrics
- [Android device-side helper](../native/android_helper/README.md) — On-device input fencing and settlement helper
- [Linux owner service](../native/owner_service/README.md) — Optional root-installed cgroup v2 helper containment
- [Native memory & UIA fixtures](../test/fixtures/native_memory/README.md) — Diagnostic C fixtures for Windows observation tests
