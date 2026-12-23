# Managed Agent Tasks

The **managed agent runtime** (experimental) provides a single, policy-enforced **observe → act → verify** lifecycle shared by external MCP/REST clients, deterministic recorded skills, and configured local Ollama models.

> **Security model:** A task's specification never grants operating-system permissions. Planning, execution, and completion verification are strictly separated, and native target acceptance remains tracked in [Progress.md](../Progress.md).

---

## 1. Starting, stopping & host readiness

Importing `je_auto_control` never launches a background service or touches a target. Manage the local runtime explicitly:

```powershell
je_auto_control agent-task start
je_auto_control agent-task status
je_auto_control agent-task readiness
je_auto_control agent-task list
je_auto_control agent-task stop
je_auto_control agent-task stop-all
```

- **`start`:** Launches a hidden local loopback service and writes its ephemeral address and bearer token to per-user `agent_runtime.json` (`status` never returns the token).
- **`readiness`:** Passive check requiring no running service; reports what desktop, presence, background operations, Android, iOS, browser, and local model areas still need (`native_evidence: not_recorded`, never `measured`).
- **`stop` / `stop-all`:** Cancels owned input first; active dispatch or cleanup delays retirement until resources settle. Operators cancel their own visible tasks; admins can stop all owners. Emergency HTTP control routes (`pause`, `cancel`, `stop_all`, `shutdown`, and closed DAG pauses) use a dedicated per-IP rate-limit bucket (120 req/min, burst 30) so polling cannot block emergency stops.

### Helper containment (`helper_containment` in `status`)

Reports how the host isolates helper processes without launching one:

| Field | Values |
|---|---|
| `mode` | `local` or `owner_service` |
| `intended_containment` | `windows_job_object`, `process_group`, or `owner_service_cgroup` |
| `status` | `not_probed` (Windows), `not_supported` (macOS/other POSIX), `not_configured` (Linux without binding), `binding_refused` (with `reason`), `unreachable`, or `reachable_unverified` |
| `native_evidence` | Always `not_recorded` until protected acceptance runs |

On Linux, an administrator may install the optional root-owned `/etc/je_auto_control/owner_service.json` binding (see [native/owner_service/README.md](../native/owner_service/README.md)) to isolate display-free helpers (dependency probes and remote device helpers) inside cgroup v2 trees. Desktop and browser helpers always stay in `local_process_group` so they can reach the display session.

---

## 2. Task specification & budgets

Submit a task via `je_auto_control agent-task submit task.json [--idempotency-key KEY]` or `submit_agent_task(spec, idempotency_key=...)`. `AgentTaskSpec.from_dict` validates and freezes all fields:

- **Required fields:** `goal`, non-empty `allowed_tools` (empty allowed only in `external` mode with zero planned actions on read-only observation profiles), and non-empty `success_criteria`.
- **Optional fields:**
  - `mode`: `external` *(default)*, `skill`, or `ollama` (internal modes run via durable `WorkQueue`).
  - `target`: host-configured target profile name (default `local-desktop`).
  - `apps`: explicit foreground application allow-list.
  - `roots`: canonical allowed filesystem roots (required for file operations and file completion evidence).
  - `inputs`: caller values interpolated into `${...}` placeholders by the runtime (not expanded early at executor dispatch).
  - `actions`: pinned skill proposals (`tool` + optional `arguments`), each still gated by fresh observation.
  - `budget`: defaults to `max_steps=25`, `wall_seconds=300`, `retries=2`, `action_seconds=30`, `model_seconds=120`. Wall budgets persist monotonic anchors in SQLite so restarts or clock rollbacks cannot replenish them.
  - `resume_conditions`: up to 32 `screen`, `browser`, or `file_*` clauses that a fresh observation must satisfy before the first action (receipt-based clauses are refused; failure moves the task to `waiting_user`).
- **Completion criteria (`success_criteria`):** `result_equals`, `file_exists` (`path`/`min_bytes`), `file_sha256`, `file_text`, `screen`, `browser` (`text`/`value`/`visible`/`url`), `actions_complete`, `semantic`, or `service_state`. Unknown evidence or model `"done"` text never proves completion.

---

## 3. Role boundaries

Planning, execution, and verification are strictly separated; observed screen/page content is untrusted data for all three:

| Role | What it can do | Enforced in |
|---|---|---|
| **Planner** *(model, external agent, workflow draft)* | Proposes `{tool, arguments, reference}` only; cannot alter `allowed_tools`, `roots`, `spec`, or authorization. | `runner._grounded_action`, `draft_agent_workflow` |
| **Executor** | Admits a proposal only inside the reviewed spec, live authority, resume gate, and fresh unchanged observation. | `AgentRuntime.act`, `TaskPolicy.check`, `_ground`, `check_task_authority` |
| **Verifier** | Decides completion independently from fresh evidence against `success_criteria`. | `AgentRuntime.finish` |
| **Remote node** | Never inherits the coordinator's local principal, user store, or origin headers. | `manage_agent_dag`, `manage_agent_transfer` |

---

## 4. External agent lifecycle & surfaces

1. `submit_agent_task(spec)` — Validates and persists the task (`task_id`) without taking input control.
2. `observe_agent_task(task_id)` — Acquires the target and returns a fresh `observation_id` (expires after 30 s on host monotonic clock).
3. `act_agent_task(task_id, {"tool": ..., "arguments": ..., "observation_id": ...})` — Applies one grounded proposal.
4. Observe again before the next action; stale or changed observations raise `AgentObservationStale`.
5. `finish_agent_task(task_id)` — Independently verifies `success_criteria` and confirms input retirement (`completion_contract=1`, `metadata.input_released=true`).

### Observation-local point actions
For `AC_click_mouse`, `AC_set_mouse_position`, and `AC_press_mouse`, omit raw `x`/`y` and pass one `reference`:
- `{"element_index": 0}` — Resolves the center of an observed element in native coordinates.
- `{"image_point": [120, 80]}` — Maps a pixel in the displayed redacted JPEG to native coordinates (handling DPI scale and negative monitor origins).

Editable examples: `examples/agent_observed_click.json`, `examples/agent_image_click.json`.

### Shared surfaces
- **Python / Executor / MCP:** `AC_agent_task_*`, `AC_agent_runtime_*`, lowercase `ac_agent_*` MCP tools (all require `drive_input`, even read-only get/list).
- **REST API:** Authenticated `GET /agent/tasks`, `GET /agent/task?task_id=...`, `POST /agent/{submit,observe,act,finish,pause,resume,cancel,shutdown,stop_all,draft,receipts,reconcile,prune,trigger,recover_target,skill,recovery,dag,transfer,lookup}`.
- **GUI:** **Agent Tasks** workspace tab (groups task scope, observation preview, workflows, triggers, skills, recovery, handoffs, targets, and transfers; closing the tab detaches UI requests while the service retains submitted work).

---

## 5. Local inference (Ollama)

For `mode: "ollama"`, specify an already-installed tool-capable model in `options.model` (and vision-capable model if `options.vision=true`).
- Endpoint defaults to `http://127.0.0.1:11434` and must be loopback.
- Checks `/api/show`, sends only offered tools to `/api/chat`, disables redirects, bounds HTTP concurrency, discards cancelled replies, and never pulls models or falls back to cloud endpoints. Set `OLLAMA_NO_CLOUD=1`.

---

## 6. Pre-built reviewable workflows (`draft_agent_workflow`)

Compile structured configs into immutable task specs for review before submission (`je_auto_control agent-task draft <kind> <config.json>`, `AC_agent_task_draft`, `POST /agent/draft`, or **Actions → Preview workflow**):

| Workflow | Purpose & safeguards | Example template |
|---|---|---|
| `download_archive` | Approved-origin HTTP(S) downloads (no redirects, 16 MiB cap, optional SHA-256, no overwrite, verified manifest). Supports desktop `local-files` and `browser` backends. | `examples/agent_workflow_download_archive.json` |
| `batch_form` | Validates CSV/XLSX columns, fills mapped semantic fields, reads back each value, submits, and verifies confirmation per row with durable receipts. | `examples/agent_workflow_batch_form.json` |
| `transfer` | Captures fields from a source app/page, applies an allow-listed transform (`identity`/`strip`/`upper`/`lower`/`collapse_whitespace`), fills destination, reads back, and verifies save. | `examples/agent_workflow_transfer.json` |
| `workspace` | Opens allow-listed existing documents (no executables/args), focuses uniquely matched windows, optionally snaps them, and verifies control state. | `examples/agent_workflow_workspace.json` |

All four workflows also accept `"backend": "background"`, which compiles strictly background-only actions (`AC_workflow_download`/`AC_workflow_manifest`, `AC_fixture_set_state`, `AC_service_start`/`AC_service_stop`) and refuses `apps`, `window_title`, `windows`, `position`, `AC_focus_window`, and `AC_snap_window`. Managed waits (`workflow_wait` / `AC_workflow_wait`) poll read-only control states (default 5 s, max 60 s) without ever replaying writes or submits.

---

## 7. Host target profiles (`manage_agent_target`)

Host administrators (`manage_hosts`) register immutable target profiles (`register` / `get` / `disable` / `enable` / `probe`):
- **Supported kinds:** `desktop`, `file`, `browser` (delegates to `je_web_runner` SDK contract v1 with exact `allowed_origins` and optional `-I` `helper_python`), `android` (device-side helper via `HelperControlProvider`), `background_desktop` (one program on a hidden desktop of its own, see below), plus internal `fixture`, `uia_fixture`, and `service` observation profiles.
- Tasks pin the host profile digest and cannot widen its tools, apps, roots, or origins. Disabling a profile pauses active tasks and retires input.

### Programs on hidden desktops (`background_desktop`)

A task on such a profile opens a hidden desktop ([Windows, or Linux with Xvfb](source/Eng/doc/background_desktop/background_desktop_doc.rst)), starts the profile's program there and drives it with messages to its windows. Your pointer, keyboard and screen stay yours, so these tasks need no idle desktop and run side by side:

```json
{
  "name": "invoice-editor",
  "kind": "background_desktop",
  "roots": ["C:/invoices"],
  "allowed_tools": ["AC_background_desktop_type", "AC_background_desktop_key", "AC_background_desktop_wait"],
  "settings": {"program": ["C:/tools/editor.exe", "C:/invoices/march.txt"], "window": "Editor"}
}
```

- **Settings:** `program` (an argument list whose first entry is an absolute path; a task cannot change it), and optionally `working_directory`, `window` (text of the main window's title), `start_seconds` (20 by default, at most 300, and never past the task's `action_seconds`), `chromium` or `electron`. The desktop is always `hidden`; `offscreen` is not available to managed tasks.
- **Tools:** `AC_background_desktop_windows`, `_capture`, `_controls`, `_click`, `_type`, `_key`, `_paste`, `_copy`, `_set_text`, `_invoke` and `_wait`, without `session`: they reach this program's windows and nothing else. `_paste` and `_copy` give your own clipboard back; `ctrl+c` sent with `_key` does not.
- **Observations** hold the program's windows and controls in the pixels of its picture. Text inside fields is left out; grant `AC_background_desktop_controls` to a task that needs it. With `options.vision` they carry a picture, redacted like every other.
- **Completion** is proven by files, results and artifacts as for any task: the controls and the picture have no revision and prove nothing by themselves.
- **A program that says how it is** can be driven by named steps instead, and its state proves completion: see the next section.
- **A program that says nothing** can be read by a `probe` (Windows): the [probe's description](source/Eng/doc/background_desktop/background_desktop_doc.rst) itself, in `settings`. Observations then hold `program_fields`: the `values` it finds, or `unavailable` with the reason. They help to choose the next step and never prove that a task is done. The program is launched `unmodified`, so a GPU-drawn window has no picture. A profile has `probe` or `state`, not both.
- **One task at a time per profile.** Register one profile for each program that should run beside the others. A service runs four tasks at once; `JE_AUTOCONTROL_AGENT_WORKERS` (1–32) changes that. At most 16 background desktops are open on the computer at once; `JE_AUTOCONTROL_BACKGROUND_DESKTOPS` (1–64) changes that, and a task that finds no room stays queued.
- **A program that hangs** ends its own task with `the program does not answer`; the others go on. Cancelling a task, disabling its profile, stopping the service or losing its process ends the program and everything it started. A task that had already acted does not start over in a new program: it asks for a person.

### Steps in a program that publishes its state

A program you can change can publish its state with `publish_state` ([how](source/Eng/doc/background_desktop/background_desktop_doc.rst)). A `background_desktop` profile that names that state gives its tasks one tool, `AC_background_desktop_step`, and the steps it may run:

```json
{
  "name": "notes-editor",
  "kind": "background_desktop",
  "allowed_tools": ["AC_background_desktop_step"],
  "settings": {
    "program": ["C:/tools/editor.exe"],
    "window": "Editor",
    "state": {"schema": "my-editor", "version": 1, "fields": ["screen", "saved", "text"]},
    "steps": {
      "write": {
        "when": {"screen": "editor"},
        "inputs": ["line"],
        "do": [{"tool": "AC_background_desktop_type", "arguments": {"text": {"input": "line"}}}],
        "until": {"text": {"input": "line"}}
      },
      "save": {
        "when": {"screen": "editor", "saved": false},
        "do": [{"tool": "AC_background_desktop_key", "arguments": {"key": "ctrl+s"}}],
        "until": {"saved": true},
        "timeout": 10
      }
    }
  }
}
```

A task then acts with `{"tool": "AC_background_desktop_step", "arguments": {"step": "write", "inputs": {"line": "hello"}}}` and is complete on `{"kind": "semantic", "tool": "AC_background_desktop_step", "fields": {"saved": true, "text": "hello"}}`.

- **`state`** names the schema and version the program publishes and the fields a task may read. A program that publishes another schema or version, or lacks one of those fields, is not driven.
- **A step** needs the state in `when` (optional), sends the window tools in `do` (`_type`, `_key`, `_paste`, `_click`, `_set_text`, `_invoke`, `_wait`; at most 16) and waits up to `timeout` seconds for the state in `until`. `{"input": "name"}` stands for text the task gives; every input a step names must be used.
- **Nothing is sent** when the state changed since the task saw it, when `when` does not hold, or when `until` already holds: then no answer could show whether the program handled the step.
- **A step that was sent and not answered** is an unknown effect. It is never sent again; a person looks at it.
- **Only a state published after the step** proves completion, and only by the same process. What the program said before it proves nothing.
- **Publish what a step changes, not what always changes.** A clock or a frame counter makes every observation old before it can be used.
- The program could still change by itself between the last look and the first input, so a step's receipt says `non_atomic`.

**Steps that write a command.** A program that also reads a control page ([how](source/Eng/doc/background_desktop/background_desktop_doc.rst)) can be told what to do instead of being typed at. The profile's `control` repeats what the program lets its host write, and a step has `write` in place of `do`:

```json
{
  "state": {"schema": "player", "version": 1, "fields": ["speed", "paused"]},
  "control": {
    "schema": "player-control",
    "version": 1,
    "fields": {"speed": {"type": "int", "min": 0, "max": 10}, "paused": {"type": "bool"}}
  },
  "steps": {
    "play": {
      "inputs": ["speed"],
      "write": {"speed": {"input": "speed"}, "paused": false},
      "until": {"speed": {"input": "speed"}, "paused": false}
    }
  }
}
```

- **`control`** holds the schema and version each command is stamped with, and the fields with their type (`text`, `int`, `bool`) and bounds (`min`, `max`, `max_length`, `choices`). It is the program's own `ControlSpec`, repeated: the program still has the last word.
- **An input takes the type of the field it fills**: here `{"step": "play", "inputs": {"speed": 7}}`, a number and not the text `"7"`.
- **A command the program would not take whole is refused** before it counts as an attempt. The program would act on the rest of it, and nobody asked for that.
- **A step writes one command or sends inputs, never both.** Everything else is as above: it is written only at the state the task saw, once, and the state in `until` proves it. The receipt's `command` is the command's revision.

---

## 8. Human takeover, crash recovery & reconciliation

- **Human presence gate (Windows shared desktop):** Requires the Default desktop, no held physical key, and ≥60 s inactivity. Physical input crosses private IPC immediately, pauses the task, kills blocked helpers if needed, and releases tracked keys/buttons before yielding control. `AgentHumanReview` also pauses to `waiting_user` on unsaved-document markers or unknown dialogs.
- **Crash witness recovery:** Before native dispatch, input ownership writes an fsynced crash witness that blocks new owners across databases until cleared. Recover manually after a crash with `recover_agent_target(target, note)` (`AC_agent_target_recover`, `agent-task recover-target TARGET NOTE`; requires `manage_hosts` and a trusted no-held-input probe—never replays input or kills persisted PIDs).
- **Receipts & reconciliation:** Inspect attempts with `get_agent_task_receipts(task_id)`. Uncertain effects never replay automatically; record an explicit owner review via `reconcile_agent_task(task_id, {"action_id": ..., "decision": "not_applied" | "applied", "note": ...})` before resuming.
- **Persistence, images & pruning:** SQLite stores specs, receipts, and links to `HistoryStore` and `ActionJournal` under database-bound `.agent-evidence-cache/` (check exact source/artifact hashes before upgrade or rollback). Images stay in memory unless `options.persist_images=true` (strictly redacted JPEG, ≤1280 px, ≤1 MiB, ≤100/task). Hourly maintenance and `prune_agent_tasks(keep_days=30)` clean terminal caches older than 30 days while preserving user outputs.

---

## 9. Triggers, recorded skills & evidence handoffs

- **Preauthorized triggers (`manage_agent_trigger`):** Register up to 200 `interval` (≥1 s), `cron`, `file`, or external `event` bindings (`examples/agent_trigger_*.json`). Events deduplicate atomically, cap pending tasks (`max_pending`, default 1, max 100), refresh the registrant's role on each fire, and bind event payloads only to `inputs.event.*` (never widening scope). Managed scopes block ambient `${secrets.*}` vault expansion.
- **Recorded skills (`manage_agent_skill`):** Six-step audited lifecycle (`record` → `preview` → `validate` → `accept` → `run` → `repair`, plus `review_execution` for recovered validation trials and `review_authorization`/`create_authorized` for renewing published skills). Editable templates: `examples/agent_skill_*.json`.
- **Origin path policy lifetime:** Tasks, triggers, and skills retain live origin root witnesses rechecked at every checkpoint; `JE_AUTOCONTROL_MCP_PATH_ROOTS` and session-local `JE_AUTOCONTROL_MCP_PATH_ROOTS_FROM_CLIENT` intersect rather than widen roots. Retired `PathPolicy.validate` calls raise `PathNotAllowedError`.
- **Recovery, completion renewal & handoffs:** For stopped-task successor creation, read-only completion verification/renewal, local DAG and standalone task handoffs, and cross-host outcome transfers, see [Completion verification and evidence handoffs](guides/en/evidence.md) and [Historical implementation notes](guides/en/implementation-notes.md).

---

## 10. Background desktop testing & regressions

Unlike shared-desktop tasks, `BackgroundDesktop` (`AC_background_desktop_*`, `ac_background_desktop_*`) runs programs on a separate hidden/off-screen desktop (Windows) or private Xvfb display (Linux) with no idle wait, and `run_background_regression` (`AC_background_regression`, `ac_background_regression`) runs full filmed, rubric/baseline-checked agent regressions using `claude -p`, `codex exec`, `agy -p`, APIs, or replays. It is a separate testing surface—not a managed-task target—and grants no task authority. See [background_desktop_doc.rst](source/Eng/doc/background_desktop/background_desktop_doc.rst).

---

## 11. MCP tool discovery & disclosure

To avoid sending hundreds of tool schemas upfront, AutoControl exposes metadata discovery and opt-in session disclosure:

- **Discovery APIs:** `search_mcp_tools(query, limit=10)` and `get_mcp_tool_schema(name)` (CLI: `je_auto_control_mcp --search-tools document --limit 5`, `--tool-schema ac_mcp_tool_search`; also in **Diagnostics → Actions**). Discovery is read-only and never executes tools or widens authority.
- **Disclosure modes:**
  - `full` *(default)*: unpaginated permitted tool list.
  - `progressive`: starts with 5 discovery controls (`ac_mcp_tool_search`, `ac_mcp_tool_schema`, `ac_mcp_tools_enable/disable/state`); single-use snapshot-bound pagination cursors; reduces initial `tools/list` response bytes by **99.43%** (measured: 358,029 B → 2,029 B in `docs/benchmarks/mcp-discovery-2026-10-24.json`).
  - `static`: fixed profile via `--tool-profile` or `JE_AUTOCONTROL_MCP_TOOL_PROFILE`.
- Configure embedded/HTTP servers with `MCPServer.configure_tool_disclosure(...)` or preview flags with `plan_mcp_tool_profile(...)`. Async calls preserve the accepting caller's role, session, root policy, and disclosure view.
