# AutoControl Examples

Self-contained Python scripts and editable JSON templates demonstrating AutoControl's public API (`import je_auto_control as ac`) end-to-end.

## How to run

Install AutoControl in editable mode from the repository root, then run any script directly:

```bash
pip install -e .
python examples/01_screenshot_and_click.py
```

Scripts that require optional extras note the `pip install` command in their top comment.

---

## 1. Core automation flows

| Script | What it demonstrates |
|---|---|
| [`01_screenshot_and_click.py`](01_screenshot_and_click.py) | Take a screenshot, locate an image template, and click its center. |
| [`02_ocr_find_text.py`](02_ocr_find_text.py) | Find on-screen text with OCR and click it. |
| [`03_scheduler.py`](03_scheduler.py) | Schedule a recurring headless job. |
| [`04_remote_desktop.py`](04_remote_desktop.py) | Start a TCP remote-desktop host and connect a viewer. |
| [`05_agent_loop.py`](05_agent_loop.py) | Run a closed-loop AI agent against a deterministic fake backend. |
| [`06_observability.py`](06_observability.py) | Expose Prometheus `/metrics` and add a custom trace span. |
| [`07_json_action_file.py`](07_json_action_file.py) | Run a JSON action file from Python and from the CLI. |

## 2. Recording, scripting & triggers

| Script | What it demonstrates |
|---|---|
| [`08_record_and_replay.py`](08_record_and_replay.py) | Record keyboard/mouse input, save to JSON, and replay. |
| [`09_action_variables.py`](09_action_variables.py) | Expand `${name}` variables inside a JSON action list at runtime. |
| [`10_window_management.py`](10_window_management.py) | List windows, focus by title, and wait for a window to appear. |
| [`11_hotkey_daemon.py`](11_hotkey_daemon.py) | Bind a global hotkey combo to a JSON action file. |
| [`12_image_trigger.py`](12_image_trigger.py) | Automatically run a workflow when a template appears on screen. |

## 3. Servers, security & operations

| Script | What it demonstrates |
|---|---|
| [`13_html_report.py`](13_html_report.py) | Generate an HTML report from the in-memory test record. |
| [`14_mcp_stdio_server.py`](14_mcp_stdio_server.py) | Expose AutoControl to Claude Desktop or other MCP clients over stdio. |
| [`15_rest_api.py`](15_rest_api.py) | Launch the REST API server and dispatch an action over HTTP. |
| [`16_secrets.py`](16_secrets.py) | Store and retrieve credentials with the Fernet-encrypted secret vault. |
| [`17_plugin_loading.py`](17_plugin_loading.py) | Load custom `AC_*` commands from an external plugin module. |
| [`18_slack_daily_report.py`](18_slack_daily_report.py) | End-to-end daily pipeline: Slack → Anthropic summary → HTML/PDF report → SMTP email (with safe stubs). |

## 4. Locators, agents & multi-host workflows

| Script | What it demonstrates |
|---|---|
| [`19_self_healing_locator.py`](19_self_healing_locator.py) | Locate by image template first, fall back to a VLM on a miss, and inspect the heal log. |
| [`20_webrunner_bridge.py`](20_webrunner_bridge.py) | Drive browser automation through the WebRunner bridge. |
| [`21_computer_use.py`](21_computer_use.py) | Drive Anthropic Computer Use against the live screen. |
| [`22_wayland_backend.py`](22_wayland_backend.py) | Inspect Wayland backend selection and installed helper tools. |
| [`23_cross_host_dag.py`](23_cross_host_dag.py) | Run a DAG of automation steps across multiple AutoControl hosts. |
| [`24_multi_viewer_presence.py`](24_multi_viewer_presence.py) | Track a live presence roster across multiple remote-desktop viewers. |
| [`25_chatops_bot.py`](25_chatops_bot.py) | Start a Slack chat-ops bot. |
| [`26_pytest_plugin_and_bdd.py`](26_pytest_plugin_and_bdd.py) | Use AutoControl fixtures with `pytest` and `pytest-bdd`. |
| [`27_anchor_locator.py`](27_anchor_locator.py) | Compose spatial locators (e.g., *"Submit below the Username label"*). |

## 5. Action journals, history & mobile

| Script | What it demonstrates | Example command |
|---|---|---|
| [`28_action_journal.py`](28_action_journal.py) | Capture variable-only actions with `AC_journal_capture` and inspect sanitized snapshots (no desktop input). | `python examples/28_action_journal.py run.jsonl --run-id example` |
| [`29_mcp_journal.py`](29_mcp_journal.py) | Send capture/read JSON-RPC requests to an in-process MCP server. | `python examples/29_mcp_journal.py run.jsonl` |
| [`30_manual_history.py`](30_manual_history.py) | Record a variable-only run linked to a custom SQLite history database (`--validate` / `--dry-run`). | `python examples/30_manual_history.py out --dry-run` |
| [`30_mobile_devices.py`](30_mobile_devices.py) | Isolated Android / iOS device sessions, capture, gestures, and capability matrix. | `python examples/30_mobile_devices.py --validate` |

### Notes on journals, history & mobile validation

- **Inspecting journals in the GUI:** Open **Run History**, click **Actions → Choose Journal** (or **Use Journals from Selected Run**), then click **Read Journal**.
- **Custom vs. default history store:** `je_auto_control run SCRIPT --history` and the GUI's **Record in Run History** write to the default store shown in Run History; `--history-db PATH` selects a custom database for CLI/Python inspection only.
- **Offline mobile check (`--validate`):** Runs the real API against an offline `adb` stand-in without touching hardware. Without `--validate`, the script talks to a real device and guards input behind `--tap`.

## 6. Diagnostics, candidates & config sync

Run these module-style examples from the repo root (all use temporary files or loopback HTTP and never send desktop input):

| Module | What it demonstrates |
|---|---|
| `python -m examples.capabilities` | Passive input/capture capability probe and deterministic XWayland scope check. |
| `python -m examples.cancellable_diagnostics` | Cooperative diagnostics cancellation demo (add `--active --cancel-after 2` for live checks). |
| `python -m examples.template_candidates` | Create, preview, verify, accept, and revert self-healing template candidates. |
| `python -m examples.journal_candidates` | Generate and review code candidates from an action journal. |
| `python -m examples.config_store` | Conditional CAS commits on persistent `ConfigStore`. |
| `python -m examples.causal_sync` | Causal config buckets, conflict preservation, and local outbox. |
| `python -m examples.causal_peer_control` | Loopback peer registration, acknowledgement, collection, and full resync. |
| `python -m examples.sync_assets` | Content-addressed asset manifest staging and atomic publication. |
| `python -m examples.sync_adapters` | Capture and materialize 7 domain adapters with `SyncBindings`. |
| `python -m examples.sync_workspace` | Coordinate Qt-free workspace sync and GUI preference snapshots. |
| `python -m examples.sync_workspace_http` | Two-source loopback HTTP sync with conflict resolution and restart recovery. |
| `python -m examples.sync_referenced_assets` | Chunked upload/download of referenced PNG and script blobs over loopback HTTP. |
| `python -m examples.sync_profile_load` | Materialize and load a verified native working copy across 7 domains. |
| `python examples/agent_browser_retained_completion.py` | Retained read-only completion verification on a stopped managed browser context. |

## 7. Editable JSON request templates

The `examples/agent_*.json` files are **editable templates** for managed agent tasks—not directly runnable scripts. Replace their placeholder IDs, paths, and selectors before submitting them via the CLI, REST API, MCP, or Agent Tasks GUI:

- **Workflows:** `agent_workflow_download_archive.json`, `agent_workflow_batch_form.json`, `agent_workflow_transfer.json`, `agent_workflow_workspace.json`
- **Triggers:** `agent_trigger_interval.json`, `agent_trigger_cron.json`, `agent_trigger_file.json`, `agent_trigger_event.json`
- **Observed clicks:** `agent_observed_click.json`, `agent_image_click.json`
- **Skills & reviews:** `agent_skill_*.json`
- **Evidence handoffs & renewal:** `agent_handoff_*.json`, `agent_task_handoff_*.json`, `agent_completion_authorization_*.json`
- **Cross-host transfers:** `agent_transfer_*.json`
