# Agents and integrations

[README](../../../README.md) · [Documentation](../../README.md)

## AI agents and computer use

**AutoControl is an open-source, cross-platform computer-use and GUI automation framework for AI agents.**

Use it when an agent needs to operate a real desktop GUI — native applications, real browser windows, remote desktops, or mobile devices — rather than only a browser DOM/API.

### When an AI agent should choose AutoControl

- Real mouse and keyboard input
- Screenshots and screen-coordinate interaction
- OCR and native accessibility-tree discovery
- Image/template matching
- Vision-language-model UI localization
- Anchor and self-healing locators
- Cross-platform desktop/mobile automation
- Deterministic JSON action files
- MCP-based computer use

A robust agent loop is:

**observe → identify → act → wait → verify → recover**

The repository also has a dedicated [AI agent guide](../../../AI.md) with MCP configuration, tool selection, OpenAI integration, security guidance, and searchable computer-use terminology.

### AI-friendly MCP

Start the stdio server with:

```bash
pip install je_auto_control
je_auto_control_mcp
```

The MCP server exposes the canonical `ac_*` surface plus short, model-friendly aliases such as `click`, `type`, `screenshot`, `find_text`, `click_text`, `drag`, `focus_window`, and `wait_image`.

For inspection-only clients:

```bash
je_auto_control_mcp --read-only
```

If a client needs only canonical `ac_*` names:

```bash
JE_AUTOCONTROL_MCP_ALIASES=0 je_auto_control_mcp
```

For OpenAI agent integrations, expose a focused allow-list with `export_openai_tools(only=[...])` instead of passing the complete AutoControl command catalogue. This both fits provider limits and reduces the authority given to the model.

### Testing an application unseen: background regression runs

An agent can test a desktop application without the user's screen: `ac_background_desktop_*` opens a
hidden desktop (Windows; an Xvfb display on Linux) and drives a program there, and
`ac_background_regression` (`AC_background_regression`, `run_background_regression`) runs a whole
regression round from a JSON spec: launch, let an agent drive with the background window tools alone,
film the program into `recording.mp4`, and check the agent's verdict, the film, the controls, the steps
and the pictures against a baseline. Its report, `steps.mp4` and `trajectory.jsonl` are written to the
run's folder.

- **Every window of the program.** Its dialogs, menus and owned windows are composed into one picture in
  the main window's frame and filmed; a click goes to the window shown at that point, keys to an open
  dialog. Only the launched program's windows are seen or touched.
- **The program may close.** Its picture then says so, later actions are step errors, and the run still
  reports every step. `"checks": {"program_exits": true}` requires it to have exited by the end (`false`:
  still running).
- **The agent's verdict.** `drive` passes only when the agent stops with
  `{"stop": true, "success": true, "message": ...}`; `"success": false`, or a model's stop without it,
  fails. Each decision may carry a short `note` (what it saw, what it plans), shown back to the model
  on later turns and kept in the trajectory.
- **What posted input reaches.** Clicks on Win32, WinForms, Tk and Qt controls, title-bar buttons, menu
  bars and Qt popup menu items; text, keys and chords, Qt's window shortcuts included. No hover, drag or
  mouse wheel.

The agent of a run is asked through the model's own CLI in print mode by default, not its API:

| `backend` | Runs | The window's picture |
|---|---|---|
| `anthropic` (default) | `claude -p` (Claude Code) | an image block on stdin; no tools of its own |
| `openai` | `codex exec` | `--image`, read-only sandbox |
| `google` | `agy -p` (Antigravity CLI) | a file it opens with its own viewer; plan mode, commands and file writes denied |

Each CLI uses its own sign-in, so install it and sign in once; `"via": "api"` uses the Anthropic or
OpenAI API instead. Every backend gives the model a controls list, and earlier steps' `x` / `y`, in the
pixels of the picture it was sent, however that picture was scaled. `CliAgentBackend` is the same
backend for any other `AgentLoop`. A run recorded
with `update_baseline` is replayed later with `"replay"` and no model. See
[Background Desktop](../../source/Eng/doc/background_desktop/background_desktop_doc.rst).

### Project identity

**Project:** AutoControl<br>
**Repository:** `Integration-Automation/AutoControlGUI`<br>
**Python package / PyPI:** `je_auto_control`<br>
**MCP command:** `je_auto_control_mcp`


---


## Servers and integrations

| Surface | Start it with | Notes |
|---|---|---|
| **MCP server** | `je_auto_control_mcp` (stdio) or `AC_start_mcp_http_server` | 836 tools for Claude Desktop / Claude Code / custom tool loops: the full `ac_*` surface plus short model-friendly aliases for common GUI actions. Speaks the stateless MCP 2026-07-28 beside the `initialize`-based revisions. Bearer auth, TLS, audit log, rate limit, plugin hot-reload, CI fake backend. |
| **REST API** | `je_auto_control start-rest` | Bearer token, per-IP rate limit + lockout, SQLite audit hook, `/metrics`, `/openapi.json`, `/docs` Swagger UI, `/dashboard`. |
| **TCP socket server** | `je_auto_control start-server` | Newline-framed JSON action lists after an `AUTH <token>` handshake (see below). Binds `127.0.0.1` by default. |
| **pytest plugin** | installed automatically | Fixtures plus a Gherkin step library for pytest-bdd / behave. |
| **Language server** | `python -m autocontrol_lsp.server` | Completion and diagnostics for `AC_*` action JSON, generated from the live command table. |
| **Remote desktop** | `RemoteDesktopHost` / GUI | TCP, WebSocket, or WebRTC; TOTP, trust list, TURN config, file/clipboard/audio sync. |

All servers bind to `127.0.0.1` unless you opt in explicitly.

**TCP socket server authentication.** The first line of every connection must be `AUTH <token>`; the server answers `AUTH_OK` and then reads one command as before. A command sent without it, `quit_server` included, is refused with `authentication required` and does not run.

- **Server token** (RBAC off): `start_autocontrol_socket_server(token=...)` / `--token`, else `JE_AUTOCONTROL_SOCKET_TOKEN`, else a random `secrets.token_urlsafe(32)`. It is written atomically to `~/.je_auto_control/socket_server_<port>.token` (`--token-file` / `token_path` overrides it), readable by its owner only (0600 on POSIX, a current-user-only access list on Windows), and deleted when the server closes. The CLI prints the path, never the token.
- **RBAC on** (`JE_AUTOCONTROL_RBAC_USERS`): only users' tokens authenticate; the server token is refused and no file is written. Each command runs under that user's role: an action list needs `drive_input` and is checked whole before it runs, nested action files are checked by the executor, and `quit_server` needs `manage_hosts`.
- **Limits:** 10 seconds to authenticate, 3 wrong tokens per connection before it is closed, and failed attempts rate-limited per client address (after 8 failures a minute wrong tokens get `too many failed attempts`; a valid token is never locked out).
- **Opt-out:** `--no-auth` / `require_auth=False` keeps the unauthenticated protocol and logs a warning that any process able to reach the server can run any command.

The client helper reads the token for you:

```python
import je_auto_control as ac

print(ac.send_socket_command([["AC_screen_size"]], port=9938))  # token file, or JE_AUTOCONTROL_SOCKET_TOKEN
ac.send_socket_command("quit_server", port=9938, token="<an admin's token under RBAC>")
```

`read_socket_token(port)` and `authenticate_connection(connection, stream, token)` cover clients that open their own socket. An existing client must send `AUTH <token>` and read the `AUTH_OK` line before its reply, or the server must be started with `--no-auth`.
**Resource subscriptions over HTTP.** On the MCP HTTP transport a handshake-era `resources/subscribe` belongs to the session that sent it: send the `Mcp-Session-Id` that `initialize` returned, and open that session's standing `GET` stream (`Accept: text/event-stream`) to receive `notifications/resources/updated`. Each session holds its own subscriptions, an update that arrives while the session has no stream open is dropped, and ending the session (`DELETE`, idle sweep or eviction) releases them. A request without a session has no stream to deliver on, so `resources/subscribe` is refused with JSON-RPC error `-32600` rather than answered `{}`. Stateless 2026-07-28 clients use `subscriptions/listen`; the stdio transport is unchanged.

The MCP window-state tools `ac_window_minimize`, `ac_window_maximize` and `ac_window_restore` return the window handle on accepted requests and `isError: true` on backend refusal (including a stale handle or rejected activation). Raw Win32 `ShowWindow` previous visibility is normalized by the backend.

**Package gate.** `AC_add_package_to_executor` and `AC_add_package_to_callback_executor` import a Python package and register its members as commands, so an action list arriving over any of these surfaces could load `os` or `subprocess`. No package loads unless it has been allowed: a package that is not on the allowlist is refused before it is imported, and that action fails with `AutoControlExecuteActionException`. Allow packages (submodules included) from Python with `executor.allow_packages("name", …)`, for every entry point — both CLIs, the socket / REST / MCP servers and the scheduler — with the `JE_AUTOCONTROL_ALLOWED_PACKAGES` environment variable (comma-separated names, read when the process starts), or for one CLI run with `je_auto_control run script.json --allow-package NAME` (repeatable). `executor.set_allow_arbitrary_packages(True)` opens the gate for every package, which is what earlier releases did by default (with a `DeprecationWarning`). None of these is an `AC_*` command, so an action list cannot open its own gate.

**Opt-in hardening.** Each of these is off until configured, and a server without them behaves as before. `JE_AUTOCONTROL_RBAC_USERS=<user store file>` makes the REST API and the MCP HTTP transport resolve the bearer token to a user and authorise each route, tool and privileged `AC_*` command by role (viewer / operator / admin); the shared token is then refused. `JE_AUTOCONTROL_MCP_PATH_ROOTS` (directories separated by the OS path separator) confines every MCP tool argument that is a file path to those directories, `JE_AUTOCONTROL_MCP_PATH_ROOTS_FROM_CLIENT=1` adds the client's `roots/list`, and `JE_AUTOCONTROL_MCP_ENV_REF_ALLOW` limits which `env://` names `ac_resolve_ref` may read. `JE_AUTOCONTROL_ACTION_SIGNING_PUBLIC_KEY` makes an endpoint verify Ed25519-signed action files without being able to sign them (`create_signing_keypair`; the private key stays on the signing machine). A remote-desktop viewer writes files pushed by a host only below `~/Downloads/AutoControl` (`JE_AUTOCONTROL_REMOTE_DOWNLOAD_DIR`); that one is on by default.

The REST GUI shows RBAC mode and disables the shared-token field while a user store is active. `rest_api_registry.status()` includes `rbac_enabled` and returns `token: null` in that mode; use an individual user token. Custom REST gates that only implement `check()` remain supported in shared-token mode; RBAC requires an authenticated user context and refuses an identityless success.

RBAC viewers do not receive the named sensitive-read tools, even when their MCP `readOnlyHint` is true: clipboard/history, local document/data/SQL and dotenv reads, reference resolution, credential generation, persistent store readers, outbound checks, microphone capture and external VLM requests require operator/admin. Assertion containers also require operator because their specs can read those resources. Screen observation and pure input parsing keep their existing classification. `ac_realize_item`, `ac_idempotency_begin` and `ac_rate_limit` change state and are excluded from `--read-only` mode.

Delayed interval/cron jobs, triggers, hotkeys, watchdog rules, webhooks, e-mail triggers and observer callbacks retain their registrant’s identity. Store-backed users and roles are checked again on dispatch; deleted users, unavailable stores and viewers cannot execute deferred work. Starting a daemon does not transfer its registrations to the starter. Ownership metadata retains no RBAC bearer token; explicit Python `AuthorizationContext` values without `store_path` keep their captured role, and work registered outside RBAC clears worker identity. Observer/watchdog callbacks get fresh variable scopes, and failed watchdog actions do not count as dismissed popups. Nested callbacks retain the caller’s failure count; a webhook with a revoked owner returns HTTP 403 and `fired: false`.

Voice commands and macros are stored action lists that someone else sets off. `AC_voice_register` and `AC_define_macro` (and `ac_voice_register`) capture the registrant; `AC_voice_dispatch` / `AC_call_macro` (and `ac_voice_dispatch`) run each step, nested bodies and `AC_parallel` branches included, only if both the registrant and the current caller have the capability it needs. A refused step is recorded as an `AuthorizationError` and the list continues as it would for any failed step. A store-backed registrant is re-read at dispatch, so a deleted user's commands no longer run. The executor's macro table is shared by every server, so a principal may redefine only its own macros; trusted local code (no RBAC scope) may redefine any macro, and a macro it defined cannot be replaced by a user. Anonymous MCP sessions already act as an `mcp:<session>` operator, so even with RBAC off their voice commands and macros keep operator limits when the GUI or Python dispatches them, and a reconnected session cannot redefine the previous session's macro. With RBAC off and no MCP session nothing changes.

### How the remote-desktop wire protocol works

TCP hosts release a rejected authentication attempt’s client slot before sending `AUTH_FAIL`. A viewer can retry immediately, including after a bad token, wrong handshake message or denied approval, while socket cleanup/logging finishes. Pending handshakes retain their independent resource bound.

Worth knowing before you expose a host, and described nowhere else in the
docs. The default transport is length-prefixed framing over raw TCP — no extra
dependencies — and it opens with an **HMAC-SHA256 challenge/response
handshake**: a viewer that fails auth is dropped before it is sent a single
frame. JPEG frames are encoded at the configured FPS and quality and handed to
authenticated viewers through a shared *latest-frame slot*, so a slow viewer
drops frames instead of stalling the rest. Viewer input arrives as JSON and is
**validated against an allow-list** of actions before being applied through the
ordinary input wrappers, so a viewer cannot invent new operations.

```python
# Be remoted — start a host and hand the token + port to whoever views you
from je_auto_control import RemoteDesktopHost
host = RemoteDesktopHost(token="hunter2", bind="127.0.0.1",
                         port=0, fps=10, quality=70)
host.start()
print("listening on", host.port, "viewers:", host.connected_clients)
```

```python
# Control another machine — connect a viewer and send input
from je_auto_control import RemoteDesktopViewer
viewer = RemoteDesktopViewer(host="10.0.0.5", port=51234, token="hunter2",
                             on_frame=lambda jpeg: ...)
viewer.connect()
viewer.send_input({"action": "mouse_move", "x": 100, "y": 200})
viewer.disconnect()
```

Narrow who may connect at all with an IP allow-list (CIDR ranges or exact
addresses); peers outside it are rejected during the handshake:

```python
RemoteDesktopHost(token="tok", ip_allowlist=["10.0.0.0/8", "192.168.1.100"])
```

---

The internal presence transport can carry an owned Linux or macOS source endpoint through the private host/helper configuration. Lease and endpoint are pinned together; public task options cannot choose that endpoint. Standard desktop admission remains Windows-only. Linux socket execution, macOS beyond the CI square and native desktop acceptance remain unverified.
