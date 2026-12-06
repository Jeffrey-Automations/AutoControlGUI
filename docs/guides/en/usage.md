# Automation Usage

[README](../../../README.md) · [Documentation](../../README.md)

## Why AutoControl

- **One API across platforms:** `wrapper/platform_wrapper.py` selects the right backend automatically across Windows, macOS, Linux (X11/Wayland), BSD, Android, and iOS.
- **Scriptable without Python:** 927 `AC_*` commands cover the entire framework, so a single JSON file can express variables, loops, branches, retries, try/catch blocks, macros, and assertions.
- **Headless and lazy by default:** `import je_auto_control` never imports Qt, resolves public exports lazily on first access (`__all__` and `dir()` list names without eager loading; `vars()` shows only resolved names), and on X11 opens no display or keyboard listener until you perform an operation or read `keyboard_keys_table`.
- **Four ways to find elements:** Combine image template matching, OCR, native accessibility trees, and vision-language models—with spatial anchors and self-healing fallbacks.
- **Minimal core dependencies:** The REST server, JSON Schema validator, JWT, TOTP, WebSocket framing, ACME client, USB/IP protocol, and Prometheus metrics are stdlib-only.

## Choosing the right automation layer

Use the smallest tool that fits the target interface:

| Use case | Recommended tool |
|---|---|
| Pure browser DOM / web API testing | Playwright / Selenium |
| Simple Python mouse & keyboard scripts | PyAutoGUI or AutoControl |
| Native desktop apps (Win32, Qt, GTK, macOS, Electron) | **AutoControl** |
| Accessibility-tree, OCR, or vision-model GUI automation | **AutoControl** |
| Self-healing cross-platform UI locators | **AutoControl** |
| AI agents operating a real desktop | **AutoControl + MCP** |
| Portable declarative JSON workflows | **AutoControl** |

---

## 60-second quick start

### 1. Python library

```python
import je_auto_control as ac

ac.set_mouse_position(500, 300)
ac.click_mouse("mouse_left")
ac.write("Hello World")
ac.hotkey(["ctrl_l", "s"])

x, y = ac.locate_image_center("save_button.png", detect_threshold=0.9)
ac.click_text("Submit")                              # OCR
ac.click_accessibility_element(name="OK")            # Accessibility tree
ac.click_by_description("the green Submit button")   # Vision model
ac.screenshot("shot.png", screen_region=[0, 0, 800, 600])
```

### 2. JSON action file (`flow.json`)

```json
[
  ["AC_set_var", {"name": "user", "value": "alice"}],
  ["AC_locate_and_click", {"image": "login.png", "mouse_keycode": "mouse_left"}],
  ["AC_write", {"write_string": "${user}"}],
  ["AC_retry", {"max_attempts": 3, "body": [
    ["AC_wait_text", {"target": "Welcome", "timeout": 10}]
  ]}],
  ["AC_assert_text", {"text": "Welcome"}],
  ["AC_generate_html_report", {"html_name": "report"}]
]
```

```bash
je_auto_control run flow.json --var user=bob
je_auto_control run flow.json --dry-run   # preview steps without sending input
```

### 3. Desktop GUI

```bash
pip install "je_auto_control[gui]"
python -c "import je_auto_control; je_auto_control.start_autocontrol_gui()"
```

Record a workflow, edit it in **Script Builder**, and save the same JSON format that the CLI executes. *(Note: `python -m je_auto_control` is the legacy JSON runner, not the GUI.)*

---

## Capability overview

Every feature works headlessly. In the optional GUI, tab operations live in the window's **Actions** menu.

| Capability | Python API | `AC_*` commands | GUI tab |
|---|---|---|---|
| **Mouse** | `click_mouse`, `set_mouse_position`, `mouse_scroll`, `tween_drag`, `drag_path` | `AC_click_mouse`, `AC_tween_drag`, `AC_drag_path` | Auto Click |
| **Keyboard** | `write`, `write_secret`, `hotkey`, `type_keyboard`, `keyboard_key_name` | `AC_write`, `AC_write_secret`, `AC_hotkey` | Auto Click |
| **Screen & pixels** | `screenshot`, `screen_size`, `get_pixel` | `AC_screenshot` | Screenshot |
| **Image matching** | `locate_image_center`, `locate_and_click` | `AC_locate_and_click` | Image Detect |
| **OCR text** | `click_text`, `wait_for_text`, `read_text_in_region`, `ocr_status` | `AC_click_text`, `AC_wait_text`, `AC_ocr_status` | OCR Reader |
| **Accessibility tree** | `find_accessibility_element`, `click_accessibility_element` | `AC_a11y_find`, `AC_a11y_click` | Accessibility |
| **Vision-model locator** | `locate_by_description`, `click_by_description` | `AC_vlm_locate`, `AC_vlm_click` | VLM |
| **Anchor locator** | — | `AC_anchor_click`, `AC_anchor_locate` | — |
| **Self-healing locators** | `self_heal_run`, `self_heal_locate`, `self_heal_click` | `AC_self_heal_click`, `AC_self_heal_run` | Self-Healing |
| **Natural-language planner** | `plan_actions`, `run_from_description` | `AC_llm_plan` | LLM Planner |
| **Computer-use agent** | `AgentLoop`, `run_agent` | `AC_run_agent` | Computer Use |
| **Background desktop** | `BackgroundDesktop`, `open_background_desktop`, `background_capture`, `background_click`, `background_type` | `AC_background_desktop_*` | Background Desktop |
| **Background regression** | `run_background_regression`, `CliAgentBackend` | `AC_background_regression` | Background Desktop (Actions) |
| **Record & replay** | `record`, `stop_record` | `AC_record`, `AC_stop_record` | Record |
| **JSON scripting** | `execute_action`, `execute_files` | all 927 commands | Script, Script Builder |
| **Variables & control flow** | `execute_action_with_vars` | `AC_set_var`, `AC_loop`, `AC_for_each`, `AC_try`, `AC_retry` | Variables |
| **Data-driven runs** | — | `AC_for_each_row` (CSV / JSON / SQLite / Excel) | Data Sources |
| **Assertions** | `assert_text`, `assert_image` | `AC_assert_text` (+ 20 more) | Assertions |
| **Test suites** | `run_suite` | `AC_run_suite` | Test Suites |
| **Scheduler / hotkeys / triggers** | `default_scheduler`, `default_hotkey_daemon`, `default_trigger_engine` | `AC_email_trigger_add`, … | Scheduler, Hotkeys, Triggers, Webhooks, Email |
| **Window management** *(Win/macOS/X11)* | `list_windows`, `focus_window` | `AC_focus_window`, `AC_snap_window` | Window Manager |
| **Clipboard (text & image)** | `get_clipboard`, `set_clipboard`, `get_clipboard_image`, `set_clipboard_image` | `AC_clipboard_get`, `AC_clipboard_set`, `AC_clipboard_*_image` | — |
| **Remote desktop & USB** | `RemoteDesktopHost`, `RemoteDesktopViewer`, `list_usb_devices`, `enable_usb_passthrough` | `AC_start_remote_host`, `AC_remote_connect`, `AC_usb_*` | Remote Desktop, USB Devices, USB Share |
| **Secrets vault** | `default_secret_manager` | `AC_secret_set` + `${secrets.NAME}` | Secrets |
| **Reports, history & journals** | `generate_html_report`, `HistoryStore`, `manual_history_scope`, `execute_journal_run`, `inspect_journal` | `AC_generate_html_report`, `AC_history_*`, `AC_journal_*` | Report, Run History |
| **Observability & diagnostics** | `default_metric_registry`, `render_metrics_text`, `run_diagnostics` | `AC_diagnose` | Diagnostics |
| **Code generation** | `generate_code`, `generate_candidate_from_log` | `AC_generate_code`, `AC_generate_candidate_from_log` | Script Builder, Recording Editor |

Beyond this summary, `je_auto_control/utils/` contains **315** headless subpackages. See [architecture_explore.md](../../../architecture_explore.md) for the complete module map.

---

## Error handling & safety rules

### Image search: missing template vs. invalid input
AutoControl separates *valid misses* from *bad inputs* using two sibling classes under `AutoControlException`:
- **`ImageNotFoundException`** — The search ran normally and the template was not on screen.
- **`ImageSearchInputException`** — The search could not run (missing/unreadable file, single-colour template, threshold outside `0..1` or `NaN`, or OpenCV error).

Because they are siblings, absence checks (`AC_assert_image` with `present: false`, `AC_wait_image_gone`, `AC_if_image_found`'s `else` branch) fail loudly on a misspelled path instead of silently passing. Self-healing still falls back to VLM and logs why the template failed.

### Foreign exceptions in action lists
When a command raises a non-framework exception (`cv2.error`, `sqlite3.Error`, or a plugin's custom error), the executor wraps it in **`AutoControlForeignException`** (preserving `.original` and `__cause__`). With `raise_on_error=False`, the failure is recorded on that step so `AC_try`, `AC_retry`, `AC_loop`, and `AC_parallel` can handle it cleanly. Assertions (`AutoControlAssertionException` / `AssertionError`), `AC_break`/`AC_continue`, cancellation, stop requests, `KeyboardInterrupt`, and `SystemExit` are never swallowed.

### Secret masking & named registries
- **Automatic secret masking:** Values resolved from `${secrets.NAME}` or `env://` (`AC_resolve_ref` / `AC_resolve_refs`) are automatically masked (`***`) across logs, journals, audit trails, reports, CLI stderr, and nested parallel/DAG workers for the lifetime of the run, while returning real values to the caller. Generated docs (`AC_generate_sop`, `AC_generate_code`) keep `${secrets.NAME}` and unbound placeholders literal rather than expanding them.
- **Registry cap (`MAX_REGISTRY_NAMES = 1024`):** Named in-memory registries (`AC_cas_*`, `AC_dedup_check`, `AC_idempotency_*`, `AC_bulkhead_run`, `AC_sequence_observe`, `AC_outbox_*`) hold up to 1,024 names per process and raise `RegistryFullError` if exceeded.

---

## Self-healing, journals & history

### Self-healing locators & template candidates
- **Shared logical capture:** Live image/VLM self-healing shares one lazy logical capture (`screen_region = [left, top, right, bottom]`), propagates cancellation before clicking, and records schema-v2 audit metadata (frame hash, run/step ID, backend/model, timings).
- **Verified actions (`self_heal_run`):** Defaults to locating; pass `operation="click"` plus `VerificationRequest(verifier=...)` (callback) or `VerificationRequest(description=...)` (VLM post-condition) to verify the effect after clicking (`verified` is `True`, `False`, or `unknown`).
- **Original step inspection:** Use `inspect_heal_source(path, run_id, step_id)` (`AC_self_heal_source` / **Self-Healing → Actions → Inspect original step**) to inspect the sanitized journal snapshots behind a heal record.
- **Template revision workflow:** Propose, preview, verify on a fixed manifest, atomically accept, or revert updated template bytes using `create_template_candidate`, `preview_template_candidate`, `verify_template_candidate`, `accept_template_candidate`, and `revert_template_candidate` (see `python -m examples.template_candidates` and [benchmarks/self_healing/README.md](../../../benchmarks/self_healing/README.md)).

### Action journals, run history & code candidates
- **Structured journals:** Wrap runs with `journal_scope` / `execute_journal_run` (`AC_journal_capture`, CLI `run script.json --journal run.jsonl`) and inspect sanitized snapshots with `inspect_journal` (`AC_journal_read`, CLI `journal run.jsonl`, or **Run History → Choose Journal / Read Journal**).
- **Manual run history:** Opt into recording runs with `manual_history_scope`, `AC_history_capture`, CLI `run --history`, or **Record in Run History** in the GUI.
- **Journal-to-code candidates:** Turn captured journal runs into reviewed Python, pytest, or Robot Framework candidates with `generate_candidate_from_log` (`codegen --from-log run.jsonl --run-id ID`, or **Actions → Review journal candidate**). See the [journal candidates guide](../../source/Eng/doc/journal_candidates/journal_candidates_doc.rst).

---

## Configuration sync & remote transfer behavior

- **Persistent config & causal sync (experimental):** `ConfigStore` provides conditional CAS writes (`base_revision`, `operation_id`), while `CausalConfigStore`, `SyncOutbox`, `CausalSyncClient`, `SyncWorkspace`, and `SyncAssetStore` support version-3 causal conflict preservation, peer controls (`register`/`ack`/`collect`/`retire`/`full_resync`), chunked referenced-asset blobs, and 7 domain adapters materialized into inert native working copies via `load_sync_profile` (also exposed in the lazy **Workspace Sync** tab). See the [causal sync guide](../../source/Eng/doc/causal_sync/causal_sync_doc.rst) and [persistent config guide](../../source/Eng/doc/config_store/config_store_doc.rst).
- **Remote desktop file & clipboard transfers:**
  - `FolderSyncEngine` compares SHA-256 content hashes (not just mtimes), retains offline edits across restarts, uses `FileReceiveReceipt` to avoid echo loops, and supports `require_commit=True` (always enabled in GUI folder sync) to confirm atomic remote publication before advancing sync state.
  - Native receivers discard partial bytes on disconnect/cancellation; GUI reconnect retains an in-memory baseline when reconnecting to the same authenticated host fingerprint and root.
  - TCP/WebSocket clipboard pushes (`Push clipboard`) recheck connection, auth, and permissions before every native read/write and never auto-broadcast received clipboard data.

---

## Command-line interface

Every `je_auto_control run` call starts with a fresh variable scope. `--var name=value` parses valid JSON values (e.g., `count=10` → `int`) and keeps other values as strings. `run` exits with code `1` if any action fails.

```bash
je_auto_control run script.json [--var name=value] [--dry-run] [--allow-package NAME] [--history] [--journal run.jsonl]
je_auto_control validate script.json          # alias: lint
je_auto_control fmt script.json [--check]
je_auto_control list-commands [--filter mouse] [--json]
je_auto_control record out.json [--duration 5]
je_auto_control journal run.jsonl [--run-id ID] [--limit 100]
je_auto_control codegen script.json --target pytest -o test_flow.py
je_auto_control failure-bundle failure.zip --error "login timed out"
je_auto_control list-jobs
je_auto_control start-server --port 9938      # Authenticated TCP socket server (--token, --token-file, --no-auth)
je_auto_control start-rest   --port 9939      # REST API + Dashboard + Swagger
je_auto_control version
```

Under [TestPioneer](https://github.com/Integration-Automation/TestPioneer) (`TEST_PIONEER_ARTIFACT_DIR`), relative HTML/JSON/XML report filenames are written inside that artifact directory.
