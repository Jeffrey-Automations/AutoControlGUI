# Installation and Configuration

[README](../../../README.md) · [Documentation](../../README.md)

## Installation

**Requirements:** Python 3.11 or later.

```bash
pip install je_auto_control          # Core headless library
pip install "je_auto_control[gui]"   # Core + PySide6 desktop GUI
```

On Linux, install the native build prerequisites before running `pip install`:

```bash
sudo apt-get install cmake libssl-dev
```

### Optional extras

Install only the extras your workflow needs:

| Extra | What it enables |
|---|---|
| `gui` | PySide6 desktop application (52 tabs): opens on a searchable **Home** tab with starting points, recent scripts, switches for the background engines and a card per category; shows each page's commands above it, and a light and **Stop** (`Ctrl+4`) for whatever runs; searches commands and features from any page (`Ctrl+K`); builds each tab when it is first opened and brings the open tabs, theme, text size and language back next time; supports **View → Theme** (dark/light) and collapsible **Execution details** (`Ctrl+Shift+D`); and saves preferences to `~/.je_auto_control/gui.ini`. Uses native Qt styling (no `qt-material` required). |
| `webrtc` | WebRTC remote desktop and USB passthrough (`aiortc`, `av`). |
| `signaling` | Standalone signaling and config-sync server (`fastapi`, `uvicorn`). |
| `discovery` | mDNS / Zeroconf LAN host discovery. |
| `pdf` / `office` | PDF, Excel, Word, and PowerPoint document readers. |
| `fuzzy` / `locale` | `rapidfuzz` string matching and `babel` locale parsing. |
| `s3` / `audio` | S3 artifact store and system volume control. |
| `accessibility` | Native Windows UI Automation (`comtypes`; Windows only). |

OCR, VLM, and LLM backends (`pytesseract`, `easyocr`, `paddleocr`, `anthropic`, `openai`) are loaded on demand—install only the providers you use. For Tesseract:

- `find_tesseract_cmd()` checks `$TESSERACT_CMD`, `PATH`, and default installer paths.
- `set_tessdata_dir()` sets the language-data folder.
- `ocr_status()` and `ocr_languages()` report missing prerequisites before your first OCR call.

### Log file location

AutoControl writes logs to `~/.je_auto_control/logs/AutoControlGUI.log` lazily on the first log record (plain `import je_auto_control` creates no file). The log rotates to `.1` past 10 MB and tags each line with the process ID. Set `JE_AUTOCONTROL_LOG_FILE` to choose another path, or set it to `/dev/null` (`NUL` on Windows) to disable file logging.

---

## Platform support

| Platform | Backend | Input | Capture | Recording | Window management |
|---|---|:---:|:---:|:---:|:---:|
| **Windows 10 / 11** | Win32 ctypes (+ optional Interception driver) | ✅ | ✅ | ✅ | ✅ |
| **macOS 10.15+** | pyobjc / Quartz | ✅ | ✅ | ✅¹ | ✅ |
| **Linux (X11)** | python-Xlib (+ optional `uinput`) | ✅ | ✅ | ✅ | ✅ |
| **Linux (Wayland)** | `libei` via desktop portal, or `ydotool` / `wtype` + capture tool | ✅ | ✅ | ❌² | ❌³ |
| **FreeBSD / OpenBSD / NetBSD** | python-Xlib (same X11 backend as Linux) | ✅⁴ | ⚠️⁴ | ✅⁴ | ✅⁴ |
| **Android** | `adb` + `uiautomator2` | ✅ | ✅ | — | — |
| **iOS** | WebDriverAgent / `facebook-wda` + `xcrun simctl` | ✅ | ✅ | — | — |

1. **macOS recording** uses a listen-only Quartz `CGEventTap` and requires **Accessibility** permission (*System Settings → Privacy & Security → Accessibility*). Without it, recording raises an error naming the missing permission.
2. **Wayland recording:** Wayland forbids unprivileged global input hooks. Use `JE_AUTOCONTROL_LINUX_DISPLAY_SERVER=x11` on an X11/XWayland session, or opt into physical device capture via `JE_AUTOCONTROL_WAYLAND_RECORD_DEVICES`.
3. **Wayland window management:** Wayland hides other applications' windows by protocol design. `list_windows()` returns `[]` and window actions raise `AutoControlUnsupportedOperationException`.
4. **BSDs:** Input, recording, and window management work out of the box via `python-Xlib` (verified in CI on FreeBSD 14). Screen capture, image matching, OCR, and encryption require building `pillow`, `opencv-python`, and `cryptography` from ports since upstream does not publish FreeBSD wheels.

### Windows on ARM64

Windows ARM64 installs the same required dependencies as x64: mouse, keyboard, screen size, image matching, window management, UIA, the action executor, MCP/REST/TCP servers, the GUI, and the cryptographic features (secret vault, action-file encryption, Ed25519 signing, ACME/TLS, and encrypted recording). The `webrtc` extra installs too; its CRC32C runs in pure Python there, which is slower.

The wheels this relies on are `opencv-python` 5.1.0.95+ and `cryptography` 51.0.0+; `pip` picks them by itself.

### Linux Wayland setup

#### Input backends (`libei` vs. `ydotool`)
- **Default (`auto`):** Uses `libei` via the XDG desktop portal in an isolated helper process when available, falling back to CLI (`ydotool`) only when optional native libraries are absent.
- **No silent fallback after consent refusal:** Once a portal request starts, refusal, timeout, device pause, or revocation stops input rather than silently switching to `ydotool`. After fixing permissions, call `reset_native_input()` (`AC_reset_native_input` / `ac_reset_native_input` / **Diagnostics → Actions**) to retire the cached session so the next call prompts again.
- **Explicit selection:** Set `JE_AUTOCONTROL_WAYLAND_INPUT_BACKEND=libei` to require native input, or `=cli` to use `ydotool` directly.
- **`ydotool` requirements:** Requires **ydotool 1.0+** (0.1.x silently ignores arguments and is refused). Because `ydotool mousemove --absolute` uses relative motion that compositors accelerate, disable pointer acceleration for `ydotoold` (e.g., sway: `input type:pointer accel_profile flat; pointer_accel 0`) or install `liboeffis` for protocol-level absolute coordinates via `libei`. Control warning behavior with `JE_AUTOCONTROL_WAYLAND_POINTER_ACCEL` (`warn`, `flat`, or `strict`).
- **Out-of-region coordinates:** Under `libei`, a coordinate outside all granted EIS regions raises `LibeiUnavailable` without emitting motion or falling back to CLI.

#### Screen capture
Install the screenshot tool for your compositor: `grim` (sway, Hyprland, river), `gnome-screenshot` (GNOME), or `spectacle` (KDE). If none is installed, AutoControl falls back to `xdg-desktop-portal` over D-Bus (which may prompt for consent). To use a custom tool, set:

```bash
export JE_AUTOCONTROL_WAYLAND_CAPTURE_COMMAND="mycapture --png {output}"
```

> **Software cursor caveat:** On wlroots compositors without a hardware cursor plane (or with `WLR_NO_HARDWARE_CURSORS=1`), captures may include the mouse pointer. Park the cursor away from your target before capturing or matching images.

#### Driver-level input opt-ins
For applications that ignore synthetic input, you can opt into `JE_AUTOCONTROL_WIN32_BACKEND=interception` (Windows) or `JE_AUTOCONTROL_LINUX_BACKEND=uinput` (Linux). Both fall back with a warning if the driver is unavailable.

---

## Diagnostics, capabilities & GUI lifecycle

### Passive capability probing vs. active diagnostics
- **Passive probe (no prompts, no capture):** Call `probe_capabilities(BackendContext.current()).to_dict()`, `AC_probe_capabilities`, `ac_probe_capabilities`, or **Diagnostics → Actions → Inspect input and capture capabilities**. It inspects environment/PATH and cached native state without opening connections or requesting portal consent, reporting one of: `available`, `unverified`, `needs_permission`, `needs_dependency`, `unsupported`, `paused`, `revoked`, or `failed`. Try `python -m examples.capabilities`.
- **Active diagnostics (cancellable):** Call `run_diagnostics()`, `AC_diagnose`, `ac_diagnose`, or **Diagnostics → Actions → Run diagnostics** (opening the Diagnostics tab alone runs nothing). Bind a `CancellationToken` with `with cancellation_scope(token):` to cancel active checks cooperatively; abandoned Wayland portal calls send `Request.Close` with a 0.25 s cleanup budget. Try `python -m examples.cancellable_diagnostics`.

### GUI tab lifecycle & background tasks
- **Closing vs. hiding tabs:** Closing a tab with its close button releases its widget, timers, and subscriptions; reopening creates a fresh panel. **View → Tabs** (or `hide_tab`) hides a tab while preserving state.
- **Background work & Execution details:** Diagnostics, Screenshot, Report, Image Detection, Auto Click, Record, Script Executor, and other long-running tabs execute work off the GUI thread via `TaskController` and publish live status in **View → Execution details** (`Ctrl+Shift+D`). Closing a tab cancels local work and discards late replies, while shared resources (such as the shared recorder or registry TCP/WebSocket remote sessions) continue running independently.
- **Adaptive layout & RBAC banners:** The window adapts to width breakpoints (≥1,200 px side-by-side, narrower drawers), masks secret fields by default, and displays an inline banner when a run fails or when the active RBAC role lacks permission for a tab's commands.

---

## Environment variables reference

No environment variable is required to start using AutoControl. By default, AutoControl auto-selects your platform backend, binds all servers to `127.0.0.1`, and keeps opt-in security gates off. See the [full configuration reference](../../source/Eng/doc/configuration/configuration_doc.rst) for accepted values.

### Platform backends & drivers

| Variable | Default | Effect |
|---|---|---|
| `JE_AUTOCONTROL_WIN32_BACKEND` | `sendinput` | Set to `interception` to use the Windows Interception driver (falls back to `SendInput` with a warning if missing). |
| `JE_AUTOCONTROL_LINUX_BACKEND` | `x11` | Set to `uinput` to write kernel input events (falls back to XTest if `/dev/uinput` is not writable). |
| `JE_AUTOCONTROL_LINUX_DISPLAY_SERVER` | `auto` | Choose `auto`, `wayland`, or `x11` (`x11` on Wayland targets XWayland windows only). |
| `JE_AUTOCONTROL_INTERCEPTION_DLL` | `PATH` / package dir | Explicit path to `interception.dll`. |
| `JE_AUTOCONTROL_INTERCEPTION_KEYBOARD` | `1` | Interception keyboard device ID (`1`–`10`). |
| `JE_AUTOCONTROL_INTERCEPTION_MOUSE` | `11` | Interception mouse device ID (`11`–`20`). |

### Wayland

| Variable | Default | Effect |
|---|---|---|
| `JE_AUTOCONTROL_WAYLAND_INPUT_BACKEND` | `auto` | `auto`, `libei` (require native portal), or `cli` (use `ydotool` without portal consent). |
| `JE_AUTOCONTROL_WAYLAND_POINTER_ACCEL` | `warn` | `ydotool` absolute-move behavior: `warn` (warn once and move), `flat` (quiet), or `strict` (refuse move). |
| `JE_AUTOCONTROL_WAYLAND_CAPTURE_COMMAND` | unset | Custom screenshot command containing `{output}` for the PNG path. |
| `JE_AUTOCONTROL_WAYLAND_RECORD_DEVICES` | unset | Comma-separated `/dev/input/event*` devices allowed for opt-in `PhysicalRecorder`. |

### MCP server

| Variable | Default | Effect |
|---|---|---|
| `JE_AUTOCONTROL_MCP_READONLY` | unset | `1`: expose and execute only read-only tools. |
| `JE_AUTOCONTROL_MCP_TOOL_PROFILE` | unset | Comma-separated tool names and `category:<name>` entries for `static` tool mode. |
| `JE_AUTOCONTROL_MCP_ALIASES` | `1` | `0`: omit short aliases (`click`, `screenshot`, …) and serve canonical `ac_*` names only. |
| `JE_AUTOCONTROL_MCP_TOKEN` | unset | Shared bearer token for MCP HTTP transport (disabled when RBAC is enabled). |
| `JE_AUTOCONTROL_MCP_ALLOWED_ORIGINS` | loopback only | Comma-separated extra browser origins allowed on MCP HTTP (e.g., `https://tool.example:8443`). |
| `JE_AUTOCONTROL_MCP_CONFIRM_DESTRUCTIVE` | unset | `1`: prompt client via MCP elicitation before destructive tools run. |
| `JE_AUTOCONTROL_MCP_PATH_ROOTS` | unset | OS-separated directories confining every MCP file-path tool argument. |
| `JE_AUTOCONTROL_MCP_PATH_ROOTS_FROM_CLIENT` | unset | `1`: also accept directories reported by the client's `roots/list`. |
| `JE_AUTOCONTROL_MCP_ENV_REF_ALLOW` | unset | Comma-separated env-var names/globs (`fnmatch`) readable by `ac_resolve_ref`. |
| `JE_AUTOCONTROL_MCP_AUDIT` | unset | JSONL file path for per-call MCP audit records. |
| `JE_AUTOCONTROL_MCP_ERROR_SHOTS` | unset | Directory to save automatic screenshots when a writable MCP tool fails. |
| `JE_AUTOCONTROL_FAKE_BACKEND` | unset | `1`: record mouse/keyboard/clipboard calls in memory for display-free CI. |

### REST, RBAC & chat-ops

| Variable | Default | Effect |
|---|---|---|
| `JE_AUTOCONTROL_RBAC_USERS` | unset | Path to RBAC user store file; enables per-user roles on REST, MCP HTTP, and TCP socket servers. |
| `JE_AUTOCONTROL_CHATOPS_SCRIPT_ROOT` | unset (`run` refused) | Directory from which chat-ops `run` may load action files. |

### Action execution & signing

| Variable | Default | Effect |
|---|---|---|
| `JE_AUTOCONTROL_ALLOWED_PACKAGES` | unset (none) | Comma-separated packages allowed for `AC_add_package_to_executor` (read at startup). |
| `JE_AUTOCONTROL_REQUIRE_SIGNED_ACTIONS` | unset | `1`: refuse unsigned action files or invalid signature sidecars. |
| `JE_AUTOCONTROL_ACTION_SIGNING_PRIVATE_KEY` | unset | Ed25519 private key PEM path (signing machine only). |
| `JE_AUTOCONTROL_ACTION_SIGNING_PUBLIC_KEY` | unset | Matching Ed25519 public key PEM path (execution machines). |
| `JE_AUTOCONTROL_ACTION_SIGNING_PASSPHRASE` | unset | Passphrase for an encrypted Ed25519 private key. |
| `JE_AUTOCONTROL_ACCEPT_LEGACY_ACTION_SIGNATURES` | unset | `1`: temporary migration flag allowing legacy HMAC sidecars alongside a configured public key. |

### Remote desktop, logging & testing

| Variable | Default | Effect |
|---|---|---|
| `JE_AUTOCONTROL_REMOTE_DOWNLOAD_DIR` | `~/Downloads/AutoControl` | Directory confining files pushed by a remote-desktop host to a viewer. |
| `JE_AUTOCONTROL_USB_PASSTHROUGH` | unset | `1`: enable USB passthrough opcodes over remote desktop. |
| `AC_SIGNALING_SECRET` | unset | Shared secret (`X-Signaling-Secret`) for the signaling / config-sync server. |
| `JE_AUTOCONTROL_LOG_FILE` | `~/.je_auto_control/logs/AutoControlGUI.log` | Log file path (use `/dev/null` or `NUL` to disable). |
| `JE_AUTOCONTROL_ENV` | `default` | Active environment name for `active_environment()` in the asset store. |
| `JE_AUTOCONTROL_REDACTION` | `off` | Default screenshot redaction policy: `off`, `moderate`, or `strict`. |
| `JE_AUTOCONTROL_PYTEST_ARTIFACTS` | `./autocontrol_screenshots` | Output directory for pytest failure screenshots. |
