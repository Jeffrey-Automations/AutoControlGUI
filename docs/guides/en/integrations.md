# Agents and Integrations

[README](../../../README.md) · [Documentation](../../README.md)

## AI agents and computer use

**AutoControl** is an open-source, cross-platform computer-use and GUI automation framework for AI agents. Reach for it whenever an agent must drive a real desktop GUI—native applications, browsers, remote desktops, or mobile devices—rather than only a web DOM or REST API.

A reliable agent execution loop follows six steps:

**observe → identify → act → wait → verify → recover**

See [AI.md](../../../AI.md) for copy-paste MCP client snippets, tool-selection guidance, and computer-use prompt patterns.

### Quick MCP setup

```bash
pip install je_auto_control
je_auto_control_mcp
```

Useful launch flags:

| Mode | Command | When to use |
|---|---|---|
| **Standard (stdio)** | `je_auto_control_mcp` | Claude Desktop, Claude Code, and local MCP clients. Includes canonical `ac_*` tools plus short aliases (`click`, `type`, `screenshot`, `find_text`, `click_text`, `drag`, `focus_window`, `wait_image`). |
| **Read-only** | `je_auto_control_mcp --read-only` | Inspection-only clients; drops all mutating/destructive tools and blocks capture/VLM side effects. |
| **Canonical only** | `JE_AUTOCONTROL_MCP_ALIASES=0 je_auto_control_mcp` | Clients that prefer only `ac_*` tool names without short aliases. |
| **Progressive disclosure** | `je_auto_control_mcp --tool-mode progressive` | Starts with 5 discovery tools (`ac_mcp_tool_search`, `ac_mcp_tool_schema`, `ac_mcp_tools_enable/disable/state`), cutting initial payload size by ~99%. |
| **Static profile** | `je_auto_control_mcp --tool-mode static --tool-profile ac_screen_size,ac_list_windows` | Fixed minimal tool list for clients that do not refresh `tools/list`. |

For **OpenAI Chat Completions**, export a small allow-list with `export_openai_tools(only=[...])` instead of the full catalog to stay within provider limits and enforce least privilege.

---

## Testing applications unseen: background desktop & regression runs

Agents can test desktop apps without touching the user's cursor, keyboard focus, or visible screen:

- **Interactive background desktop:** `BackgroundDesktop` (`AC_background_desktop_*`, MCP `ac_background_desktop_*`, GUI **Background Desktop** tab) launches apps on a hidden desktop or off-screen parking area on Windows (or a private cookie-authenticated Xvfb display on Linux). It supports GDI/UIA capture, posted input, DevTools driving for Chromium (`chromium=True`) and Electron (`electron=True`), and internal GPU frame capture (OpenGL, Direct3D 9–12, Vulkan, 32/64-bit, HDR).
- **Automated regression runs:** `run_background_regression` (`AC_background_regression`, MCP `ac_background_regression`, GUI **Background Desktop → Actions → Run a regression from a spec file**) executes a full spec-driven test round:
  1. Launches the program on an isolated desktop and films all of its windows (including dialogs and popup menus) into `recording.mp4`.
  2. Lets an agent drive the app using only background window tools—passing every screenshot, a pixel-matched control list, and the agent's own prior step `note`s.
  3. Verifies the agent's explicit verdict (`{"stop": true, "success": true}`), non-blank video playback, expected control text, step rubric, baseline screenshot match, and optional `program_exits` check.
  4. Writes `steps.mp4`, `trajectory.jsonl`, per-step PNGs, diffs, and `report.json`. A baseline run (`update_baseline=true`) can later be replayed deterministically with `"replay"` and no LLM.

### Default CLI model backends

By default, regression runs invoke installed model CLIs in non-interactive print mode (each uses its own login; set `"via": "api"` to use Anthropic/OpenAI API keys instead, or supply scripted `decisions` for model-free runs):

| `backend` | CLI invoked | How screenshots are passed |
|---|---|---|
| `anthropic` *(default)* | `claude -p` (Claude Code) | Image block on stdin; no external tools |
| `openai` | `codex exec` | `--image` in read-only sandbox |
| `google` | `agy -p` (Antigravity CLI) | Image file opened in plan mode; commands & file writes denied |

See the full [Background Desktop guide](../../source/Eng/doc/background_desktop/background_desktop_doc.rst) for modes, limits, and spec examples.

---

## Servers and integrations

All servers bind to `127.0.0.1` by default unless you explicitly opt into another interface.

| Surface | Entry point | Summary |
|---|---|---|
| **MCP server** | `je_auto_control_mcp` (stdio) / `AC_start_mcp_http_server` | 836 tools for Claude Desktop, Claude Code, and custom tool loops (`ac_*` + short aliases). Supports handshake-era MCP (`2024-11-05`–`2025-11-25`) and stateless `2026-07-28`, bearer/RBAC auth, TLS, audit log, rate limits, cancellation, plugin hot-reload, and CI fake backend. |
| **REST API** | `je_auto_control start-rest` | Bearer/RBAC auth, per-IP rate limiting + lockout, SQLite audit hook, `/metrics`, `/openapi.json`, `/docs` Swagger UI, and `/dashboard`. |
| **TCP socket server** | `je_auto_control start-server` | Newline-framed JSON action lists protected by an `AUTH <token>` handshake (port `9938`). |
| **pytest plugin** | auto-registered | Fixtures and Gherkin steps for `pytest-bdd` / `behave`. |
| **Language server (LSP)** | `python -m autocontrol_lsp.server` | Live `AC_*` completion, hover docs, and diagnostics for action JSON files. |
| **Remote desktop** | `RemoteDesktopHost` / GUI | TCP, WebSocket, or WebRTC transport with TOTP, trust lists, TURN, and file/clipboard/audio sync. |

### TCP socket server authentication

Every connection to `je_auto_control start-server` must open with `AUTH <token>` and wait for `AUTH_OK` before sending a command (including `quit_server`):

- **Token resolution (RBAC off):** `--token` → `JE_AUTOCONTROL_SOCKET_TOKEN` → randomly generated `secrets.token_urlsafe(32)` written owner-only to `~/.je_auto_control/socket_server_<port>.token` (`--token-file` overrides; deleted on shutdown).
- **RBAC on (`JE_AUTOCONTROL_RBAC_USERS`):** Only per-user tokens are accepted. Running actions requires `drive_input`; `quit_server` requires `manage_hosts`.
- **Brute-force protection:** 10 s auth timeout, 3 tries per connection, per-IP rate limiting after 8 failed attempts/minute (valid tokens are never locked out).
- **Opt-out:** `--no-auth` / `require_auth=False` disables auth with a warning.

Use `send_socket_command(...)` in Python to read the token and authenticate automatically:

```python
import je_auto_control as ac

print(ac.send_socket_command([["AC_screen_size"]], port=9938))
ac.send_socket_command("quit_server", port=9938, token="<admin-token>")
```

*(Standalone prebuilt driver binaries are no longer committed to the repo; CI builds `AutoControlDriver` with Nuitka for each release, or build locally with `python autocontrol_driver/build_driver.py`.)*

### MCP HTTP details

- **Cancellable tool calls:** Every `tools/call` runs as a stoppable `mcp-…` run. `notifications/cancelled` (returns `-32800`) or `ac_stop_execution` halts pending action lists, wakes polling/gesture sleeps, kills captured shell trees (`ac_shell`), closes active HTTP sockets, and stops waiting on slow image/OCR/VLM/accessibility passes.
- **Resource subscriptions:** Over HTTP, `resources/subscribe` binds to the caller's `Mcp-Session-Id` and delivers `notifications/resources/updated` over that session's standing `GET` SSE stream (dropped if no stream is open; refused with `-32600` without a session). Stateless `2026-07-28` clients use `subscriptions/listen`.
- **Window state tools:** `ac_window_minimize`, `ac_window_maximize`, and `ac_window_restore` return the window handle on acceptance and `isError: true` on backend refusal.

---

## Security & hardening controls

| Control | How to enable | What it enforces |
|---|---|---|
| **Package gate** | On by default; allow via `JE_AUTOCONTROL_ALLOWED_PACKAGES`, `--allow-package`, or `executor.allow_packages(...)` | Blocks `AC_add_package_to_executor` / `AC_add_package_to_callback_executor` from importing unapproved Python packages. |
| **RBAC (Roles)** | `JE_AUTOCONTROL_RBAC_USERS=<store.json>` | Replaces shared tokens on REST, MCP HTTP, and TCP socket servers with per-user `viewer` / `operator` / `admin` roles. Viewers get `read_screen` only—stored files, jobs, diagnostics, USB inventories, clipboard, history, and VLM require `read_data` or `drive_input`. |
| **Path & env confinement** | `JE_AUTOCONTROL_MCP_PATH_ROOTS`, `JE_AUTOCONTROL_MCP_PATH_ROOTS_FROM_CLIENT=1`, `JE_AUTOCONTROL_MCP_ENV_REF_ALLOW` | Restricts MCP file arguments to canonical allowed directories and limits which `env://` names `ac_resolve_ref` may read. |
| **Signed action files** | `JE_AUTOCONTROL_REQUIRE_SIGNED_ACTIONS=1` + `JE_AUTOCONTROL_ACTION_SIGNING_PUBLIC_KEY` | Verifies Ed25519 signature sidecars before executing action files (private key stays on the signing host). |
| **Stored-action dual authority** | Automatic under RBAC / MCP | Deferred jobs, triggers, webhooks, voice commands (`AC_voice_register`), and macros (`AC_define_macro`) capture their registrant's identity. Every step runs only if **both** the registrant and current caller are authorized; deleted/revoked users cannot execute deferred work, and principals may only redefine their own macros. |
| **Remote download confinement** | On by default (`JE_AUTOCONTROL_REMOTE_DOWNLOAD_DIR`) | Confines host-pushed remote-desktop files to `~/Downloads/AutoControl`. |

---

## Remote desktop wire protocol

The default TCP transport uses length-prefixed framing with zero extra dependencies:

1. **Authentication:** Opens with an **HMAC-SHA256 challenge/response** handshake (with optional IP allow-listing via CIDR/exact IPs). Pending handshakes are bounded independently (`max_pending_handshakes=8`, `auth_timeout=10 s`) so unauthenticated peers cannot exhaust `max_clients` viewer slots.
2. **Video streaming:** JPEG frames (or H.264, which skips lagging viewers forward to a fresh keyframe at most once per second) are distributed through a shared *latest-frame slot* so slow viewers drop frames rather than stalling others.
3. **Allow-listed input:** Viewer JSON input is validated against a strict action allow-list before dispatch.

```python
# Host machine
from je_auto_control import RemoteDesktopHost

host = RemoteDesktopHost(
    token="hunter2",
    bind="127.0.0.1",
    port=0,
    fps=10,
    quality=70,
    ip_allowlist=["10.0.0.0/8", "192.168.1.100"],
)
host.start()
print("Listening on", host.port, "viewers:", host.connected_clients)
```

```python
# Viewer machine
from je_auto_control import RemoteDesktopViewer

viewer = RemoteDesktopViewer(
    host="10.0.0.5",
    port=51234,
    token="hunter2",
    on_frame=lambda jpeg: ...,
)
viewer.connect()
viewer.send_input({"action": "mouse_move", "x": 100, "y": 200})
viewer.disconnect()
```

---

## Project identity

- **Project:** AutoControl
- **Repository:** `Integration-Automation/AutoControlGUI`
- **Python package / PyPI:** `je_auto_control`
- **MCP command:** `je_auto_control_mcp`
