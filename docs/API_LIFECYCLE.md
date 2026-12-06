# Public API Lifecycle

This document defines AutoControl's **semantic versioning promises**, **wire/file format versions**, **caller compatibility rules**, and **lifecycle boundaries** for beta and experimental surfaces.

---

## 1. Versioning & stability promises (`1.0.0+`)

AutoControl follows semantic versioning starting with **1.0.0 (2026-10-09)**:

| Tier | Scope | Breaking-change policy |
|---|---|---|
| **Stable** | `je_auto_control.api` and capabilities marked **stable** in [CAPABILITY_MATRIX.md](CAPABILITY_MATRIX.md) | Requires a new major version (`2.0.0`) plus a deprecation window using `je_auto_control.utils.deprecation.deprecated` (naming version introduced, planned removal, and replacement). |
| **Beta** | Public exports on `import je_auto_control` outside `je_auto_control.api` | May change in a minor release (`1.x`) with a release note in `CHANGELOG.md` and no deprecation window. |
| **Experimental** | Managed agent tasks, cross-host transfers, mobile sessions, observation fixtures, causal sync | May change in any release without a compatibility window. |

> **Platform note for 1.0+:** Stable rows are exercised by CI on Windows, Linux X11, and Linux Wayland. macOS input currently remains beta-level until CI drives a real pointer there. Unverified real-hardware items live in [Progress.md](../Progress.md).

---

## 2. Lazy facade & import contract

- **Lazy attribute resolution:** Both `je_auto_control` and `je_auto_control.utils.remote_desktop` resolve public exports on first attribute access while preserving exact export names, order, and object identities.
  - `__all__` and `dir()` discover exports without eagerly importing every submodule; `vars()` lists only resolved names; `from je_auto_control import *` resolves all names.
  - Optional remote-desktop feature groups degrade together to `None` on `ImportError` (other exceptions propagate). `is_webrtc_available()` reflects the live public WebRTC host value.
  - `importlib.reload()` does **not** refresh already-cached exports or optional-feature availability outcomes.
- **Qt-free import:** `import je_auto_control` never imports `PySide6`.
- **Lazy X11 startup:** Importing `je_auto_control` on X11 opens no X display, selects no `uinput` device, and starts no RECORD listener until an operation runs or `keyboard_keys_table` / `get_keyboard_keys_table()` is accessed.

---

## 3. Formats and wire versions

Persistent files and network protocols carry explicit versions; readers refuse unknown versions instead of guessing.

| Format | Version | Status | Contract & compatibility |
|---|---|---|---|
| **Action journal (`*.jsonl`)** | `schema_version` 1 | beta | One `start` and one `end` record per action grouped by `run_id`; secrets masked before write; torn lines reported cleanly. |
| **Config-sync wire (`GET/PUT /config/{user_id}`)** | `version` 2 / causal `version` 3 | experimental | Conditional CAS envelope (`base_revision`, `operation_id`, `bucket`); stale revision or `operation_mismatch` returns `409`; bare legacy buckets return `428` unless `--allow-blind-config-writes`. Causal v3 adds peer registration, acks, retirement epochs, and deletion fences. |
| **Config-sync blobs (`/blobs/{user_id}/{sha256}`)** | v1 (additive) | experimental | Content-addressed blob upload/download/quota (`413` over per-blob cap, `507` over account quota). |
| **Action-file signature sidecar (`<file>.sig`)** | envelope `version` 2 | beta | JSON Ed25519 envelope (`key_id`, `signature`); private key signs, public key verifies. Legacy HMAC sidecars are refused once a public key is configured unless `JE_AUTOCONTROL_ACCEPT_LEGACY_ACTION_SIGNATURES=1`. |
| **USB passthrough payloads & ACL (`usb_acl.json`)** | `request_id` + ACL `version` 1 | experimental | Viewer requests include `request_id` (1–64 chars). ACL embeds its HMAC-SHA256 signature inside `usb_acl.json` (with `usb_acl.json.lock`); older readers expecting a `.sig` sidecar deny everything until recreated. |
| **Self-healing evaluation manifest (`*.json`)** | `schema_version` 1 | beta | Fixed-frame dataset + locator versions for `evaluate_healing_manifest`. |
| **Multi-source observation report** | report `version` 3 | experimental | Host-pinned `field_scope`, up to 4 tagged sources (`snapshot`/`partial`/`failure`), disjoint values and per-field failure reasons. Versions 1 and 2 are rejected. |
| **GUI settings (`gui.ini` / `gui_settings.ini`)** | unversioned | internal | Theme, text size, window geometry, and legacy nav settings; unreadable values fall back to defaults. |

---

## 4. Caller compatibility notes

- **`execute_action` signature:** `je_auto_control.execute_action(actions, *, raise_on_error=False, dry_run=False, step_callback=None, result_callback=None)` matches `executor.execute_action`.
- **Exception hierarchy:** Every framework error derives from `AutoControlException` (keeping standard builtin bases where helpful: `DeviceError(RuntimeError)`, `DeviceTimeoutError(TimeoutError)`, `JournalFormatError(ValueError)`, `AuthorizationError(PermissionError)`, `MediaRetirementError(RuntimeError)`).
- **Image search errors:** `ImageSearchInputException` (missing/corrupt/blank template or invalid threshold) and `ImageNotFoundException` (searched, not on screen) are **siblings** under `AutoControlException`. Catch both if handling bad paths; absence checks fail on invalid inputs.
- **Foreign exceptions:** Non-framework exceptions raised by a command (`cv2.error`, `sqlite3.Error`, plugin errors) are wrapped in `AutoControlForeignException` (`.original` / `__cause__`) so `AC_try`/`AC_retry`/`AC_loop`/`AC_parallel` can catch them. Assertions, loop signals, stops, cancellation, `KeyboardInterrupt`, and `SystemExit` are never contained.
- **Wayland consent errors:** Refused or revoked portal consent raises `WaylandAuthorisationError` and never silently falls back to `ydotool`.
- **Named executor registry cap:** Stateful registries (`AC_cas_*`, `AC_dedup_check`, `AC_idempotency_*`, `AC_bulkhead_run`, `AC_sequence_observe`, `AC_outbox_*`) cap at `MAX_REGISTRY_NAMES` (`1,024`) names per process and raise `RegistryFullError`.
- **Voice commands & macros:** Steps run only when both the registrant and the current caller hold the required capability; only a macro's owner (or trusted local code) can redefine it.
- **MCP HTTP `resources/subscribe`:** Scoped to the caller's `Mcp-Session-Id` and delivered on its standing `GET` SSE stream; requests without a session are refused with `-32600`.
- **URL delegation (`open_path` / `AC_open_path`):** URL plans report `backend="je_web_runner"` and propagate `WebRunnerBridgeError` when WebRunner is unavailable (no silent OS browser fallback).
- **Strict typing:** The entire package is covered by strict `mypy` (`python test/verify/typing_contract_verify.py`).

---

## 5. `1.1.0` beta surface replacements

Release `1.1.0` replaced several `1.0.x` beta implementations (see [CHANGELOG.md](../CHANGELOG.md) for removed names):

- **Action journal:** Replaced `start_action_journal` / `read_events` / `list_journal_runs` with `journal_scope` / `execute_journal_run` / `inspect_journal`.
- **Config sync:** Replaced timestamp-only `ConfigBucket`/`BlobStore` helpers with persistent `ConfigStore`, causal `CausalConfigStore`/`SyncOutbox`/`CausalSyncClient`/`SyncWorkspace`, and chunked `SyncAssetStore`.
- **Healing evaluation:** Replaced `evaluate_healing_dataset` / `template_match_strategy` with `evaluate_healing_manifest` / `evaluate_locators` and `*_template_candidate` functions.
- **Capabilities, MCP modes & Wayland auth:** Consolidated passive `probe_capabilities`, CLI `--tool-mode full|progressive|static` (removed `JE_AUTOCONTROL_MCP_TOOL_MODE`), `AuthorizationContext(user_id, role, store_path=...)`, and `reset_native_input()`.

---

## 6. Experimental & beta subsystem contracts

Detailed operational contracts for experimental surfaces live in their dedicated references:

| Area | Key public APIs / surfaces | Primary reference |
|---|---|---|
| **MCP tool discovery & disclosure** | `search_mcp_tools`, `get_mcp_tool_schema`, `plan_mcp_tool_profile`, `MCPServer.configure_tool_disclosure`, `ToolView`/`ToolPage` | [docs/AGENT_TASKS.md](AGENT_TASKS.md#mcp-tool-discovery--disclosure) & [mcp_server_doc.rst](source/Eng/doc/mcp_server/mcp_server_doc.rst) |
| **Managed agent tasks, workflows, skills & triggers** | `submit_agent_task`, `observe_agent_task`, `act_agent_task`, `finish_agent_task`, `draft_agent_workflow`, `manage_agent_skill`, `manage_agent_trigger`, `manage_agent_target` | [docs/AGENT_TASKS.md](AGENT_TASKS.md) |
| **Managed DAG batches & recovery** | `manage_agent_dag`, `run_dag(..., batch_id=..., recovery=...)`, `manage_agent_recovery`, `AgentRuntimeClient.bound()`, `local_task`, `owner_policy="source_owner"` | [docs/AGENT_TASKS.md](AGENT_TASKS.md) & [agent_dag_batches_doc.rst](source/Eng/doc/ai_agents/agent_dag_batches_doc.rst) |
| **Evidence handoffs & cross-host transfers** | `review_handoff`/`create_handoff`, `review_completion_authorization`/`create_authorized_completion`, `manage_agent_transfer`, `artifact_cache_state` (`.agent-evidence-cache/`) | [docs/guides/en/evidence.md](guides/en/evidence.md) & [implementation-notes.md](guides/en/implementation-notes.md) |
| **Owned Wayland EI sender** | `EiWorkerClient` (cached by `NORMAL` selector; 16 KiB frames, 128 events/req; direct `LibeiBackend` stays in-process) | [docs/guides/en/setup.md](guides/en/setup.md#linux-wayland-setup) |
| **Process-memory, UIA & service fixtures** | `semantic` & `service_state` completion criteria, `fixture` / `uia_fixture` / `service` profiles, report version 3 | [docs/process_memory_contract.md](process_memory_contract.md) |
| **Media & WebRTC retirement** | `MediaRetirementError`, `retirement_status`, `create_owned_session_offer()`, `session_retirement()` | [docs/media_retirement_contract.md](media_retirement_contract.md) |
| **Mobile device sessions** | `DeviceContext`, `DeviceSession`, `open_device`, `use_device`, `use_ios_simulator`, `list_ios_simulators`, `android` target profile | [mobile_doc.rst](source/Eng/doc/mobile/mobile_doc.rst) |
| **Config sync & peer control** | `ConfigStore`, `CausalSyncClient`, `SyncControlRequest`, `SyncWorkspace`, `load_sync_profile` | [causal_sync_doc.rst](source/Eng/doc/causal_sync/causal_sync_doc.rst) |
