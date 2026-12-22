# Installation and configuration

[README](../../../README.md) · [Documentation](../../README.md)

- [Install](#install)
- [Your platform](#your-platform)
- [Optional parts](#optional-parts)
- [OCR, vision and language models](#ocr-vision-and-language-models)
- [Check what works here](#check-what-works-here)
- [Log file](#log-file)
- [Settings](#settings)

## Install

You need Python 3.11 or later.

```bash
python -m pip install je_auto_control            # everything except the window
python -m pip install "je_auto_control[gui]"     # with the window
```

Importing the package never loads the window's libraries, so scripts and servers do not need `[gui]`.

## Your platform

### Windows

Windows 10 and 11 need nothing else. A program that runs as administrator only accepts input from a script that does
too.

Windows on ARM64 installs the same parts as x64. The `webrtc` extra works there as well, with a slower checksum. `pip`
picks the right versions of OpenCV (5.1.0.95 or later) and cryptography (51.0.0 or later) by itself.

A few programs, mostly games, ignore simulated input. With the
[Interception](https://github.com/oblitum/Interception) driver installed, set `JE_AUTOCONTROL_WIN32_BACKEND` to
`interception`.

### macOS

macOS 10.15 or later. Under *System Settings → Privacy & Security*, allow the program that runs Python (Terminal, your
editor) under **Accessibility**, for input and recording, and under **Screen Recording**, for pictures of the screen.
Restart that program afterwards.

### Linux with X11

```bash
sudo apt-get install cmake libssl-dev            # before pip install, on Debian and Ubuntu
```

For programs that ignore simulated input, set `JE_AUTOCONTROL_LINUX_BACKEND` to `uinput`. Your user needs write access
to `/dev/uinput`.

### Linux with Wayland

Wayland decides what a program may do, so some things differ from X11:

- **Input** goes through the desktop portal (`libei`). The desktop asks you once. If you refuse, input stops and is not
  sent another way. After changing your mind, call `ac.reset_native_input()` and it asks again.
- **Without `libei`**, AutoControl uses `ydotool` 1.0 or later and `wtype`. Turn off pointer acceleration for
  `ydotool`, or the pointer lands beside its target. In sway: `input type:pointer accel_profile flat; pointer_accel 0`.
- **Pictures** need `grim` (sway, Hyprland, river), `gnome-screenshot` (GNOME) or `spectacle` (KDE). Without them the
  portal is used, which may ask each time.
- **Recording** is off. `JE_AUTOCONTROL_WAYLAND_RECORD_DEVICES` names the devices it may read.
- **Other programs' windows** cannot be listed or moved: `list_windows()` returns an empty list.

If all you need is a program that also runs under XWayland, `JE_AUTOCONTROL_LINUX_DISPLAY_SERVER=x11` treats it as X11.

### FreeBSD, OpenBSD and NetBSD

Input, recording and windows work through X11. Pictures, OCR and encryption need Pillow, OpenCV and cryptography from
ports, because no ready-made packages exist for these systems.

### Android and iOS

These are controlled from a computer, over ADB and WebDriverAgent. See
[Mobile devices](../../source/Eng/doc/mobile/mobile_doc.rst).

## Optional parts

`python -m pip install "je_auto_control[gui,webrtc]"` adds several at once.

| Extra | Adds |
|---|---|
| `gui` | [the desktop window](../../source/Eng/doc/gui/gui_doc.rst) (52 tabs), made with PySide6 |
| `webrtc` | remote desktop over WebRTC and USB sharing (aiortc, av) |
| `signaling` | the server that connects WebRTC peers and synchronises settings (fastapi, uvicorn) |
| `discovery` | finding remote-desktop hosts on the local network (zeroconf) |
| `pdf`, `office` | reading PDF, Excel, Word and PowerPoint files |
| `fuzzy`, `locale` | approximate text matching, and dates and numbers in other languages |
| `s3`, `audio` | storing results in S3, and the system volume |
| `accessibility` | faster access to control names on Windows (comtypes) |

## OCR, vision and language models

These are chosen when they are first used, so install only what you want:

| For | Install | Then |
|---|---|---|
| Text on the screen | `pytesseract` and the Tesseract program, `easyocr`, or `paddleocr` | nothing; the first one that works is used |
| Finding by description | `anthropic` or `openai` | set `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` |
| Planning with a language model | `anthropic` | set `ANTHROPIC_API_KEY` |

EasyOCR and PaddleOCR download their models at the first use. The Tesseract installer for Windows does not add itself
to `PATH`; let AutoControl look for it:

```python
import je_auto_control as ac

print(ac.ocr_status())                      # what is missing, if anything
command = ac.find_tesseract_cmd()
if command:
    ac.set_tesseract_cmd(command)
print(ac.ocr_languages())                   # the installed languages
```

For Chinese, Japanese or Korean, pass the language, such as `click_text("登入", lang="chi_tra")`, and install its data.
[OCR backends](../../source/Eng/doc/ocr_backends/ocr_backends_doc.rst) has the language codes.

## Check what works here

```bash
python -m examples.capabilities             # from a copy of the repository
```

`probe_capabilities` looks at the platform, programs and permissions without asking for any or taking a picture, and
says for each part whether it is `available`, or what it lacks. `run_diagnostics()` goes further and tries things. The
window has both under **Diagnostics**.

## Log file

`~/.je_auto_control/logs/AutoControlGUI.log`, made when there is something to write and rotated at 10 MB.
`JE_AUTOCONTROL_LOG_FILE` names another file; `/dev/null` (`NUL` on Windows) turns it off.

## Settings

All of these are environment variables, and none is needed to start.
[The configuration chapter](../../source/Eng/doc/configuration/configuration_doc.rst) describes the values each accepts.

### Input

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
| `JE_AUTOCONTROL_MCP_DISCLOSURE` | `full` | How many tools a client sees at first: `full`, `progressive` or `static`. |
| `JE_AUTOCONTROL_MCP_ALIASES` | `1` | `0`: omit short aliases (`click`, `screenshot`, …) and serve canonical `ac_*` names only. |
| `JE_AUTOCONTROL_MCP_TOKEN` | unset | Shared bearer token for MCP HTTP transport (disabled when RBAC is enabled). |
| `JE_AUTOCONTROL_MCP_ALLOWED_ORIGINS` | loopback only | Comma-separated extra browser origins allowed on MCP HTTP (e.g., `https://tool.example:8443`). |
| `JE_AUTOCONTROL_MCP_CONFIRM_DESTRUCTIVE` | unset | `1`: prompt client via MCP elicitation before destructive tools run. |
| `JE_AUTOCONTROL_MCP_PATH_ROOTS` | unset | OS-separated directories confining every MCP file-path tool argument. |
| `JE_AUTOCONTROL_MCP_PATH_ROOTS_FROM_CLIENT` | unset | `1`: also accept directories reported by the client's `roots/list`. |
| `JE_AUTOCONTROL_MCP_ENV_REF_ALLOW` | unset | Comma-separated env-var names/globs (`fnmatch`) readable by `ac_resolve_ref`. |
| `JE_AUTOCONTROL_MCP_AUDIT` | unset | JSONL file path for per-call MCP audit records. |
| `JE_AUTOCONTROL_MCP_ERROR_SHOTS` | unset | Directory to save automatic screenshots when a writable MCP tool fails. |
| `JE_AUTOCONTROL_FAKE_BACKEND` | unset | `1`: the **MCP server** records mouse, keyboard and clipboard calls in memory, for CI without a display. Flows run any other way still operate the computer. |

### OCR, vision and language models

| Variable | Default | Effect |
|---|---|---|
| `AUTOCONTROL_OCR_BACKEND` | first that works | `tesseract`, `easyocr` or `paddleocr`. |
| `TESSERACT_CMD` | unset | Where `find_tesseract_cmd()` looks first for the Tesseract program. |
| `AUTOCONTROL_VLM_BACKEND` | the one with an API key | `anthropic` or `openai`, for finding by description. |
| `AUTOCONTROL_VLM_MODEL` | the backend's own | Model name for finding by description. |
| `AUTOCONTROL_LLM_BACKEND` | `anthropic` | Backend for planning; `anthropic` is the only one. |
| `AUTOCONTROL_LLM_MODEL` | the backend's own | Model name for planning. |

### Servers, roles and chat

| Variable | Default | Effect |
|---|---|---|
| `JE_AUTOCONTROL_RBAC_USERS` | unset | Path to RBAC user store file; enables per-user roles on REST, MCP HTTP, and TCP socket servers. |
| `JE_AUTOCONTROL_SOCKET_TOKEN` | a random one | Token clients of the TCP socket server must send. |
| `AC_TOKEN` | a random one | Token clients of the REST server must send. |
| `JE_AUTOCONTROL_CHATOPS_SCRIPT_ROOT` | unset (`run` refused) | Directory from which chat-ops `run` may load action files. |

### Running flows

| Variable | Default | Effect |
|---|---|---|
| `AUTOCONTROL_ALLOWED_PATH_ROOTS` | unset | More folders the `python -m je_auto_control...` tools may read and write, besides the current, home and temporary ones. |
| `JE_AUTOCONTROL_ALLOWED_PACKAGES` | unset (none) | Comma-separated packages allowed for `AC_add_package_to_executor` (read at startup). |
| `JE_AUTOCONTROL_REQUIRE_SIGNED_ACTIONS` | unset | `1`: refuse unsigned action files or invalid signature sidecars. |
| `JE_AUTOCONTROL_ACTION_SIGNING_PRIVATE_KEY` | unset | Ed25519 private key PEM path (signing machine only). |
| `JE_AUTOCONTROL_ACTION_SIGNING_PUBLIC_KEY` | unset | Matching Ed25519 public key PEM path (execution machines). |
| `JE_AUTOCONTROL_ACTION_SIGNING_PASSPHRASE` | unset | Passphrase for an encrypted Ed25519 private key. |
| `JE_AUTOCONTROL_ACCEPT_LEGACY_ACTION_SIGNATURES` | unset | `1`: temporary migration flag allowing legacy HMAC sidecars alongside a configured public key. |

### Background desktop

| Variable | Default | Effect |
|---|---|---|
| `AUTOCONTROL_NO_FRAME_HOOK` | unset | `1`: do not read pictures from inside programs that draw with the GPU. |
| `JE_AUTOCONTROL_BACKGROUND_DESKTOPS` | `16` | How many background desktops may be open on this computer at once (`1`–`64`). |
| `JE_AUTOCONTROL_PROGRAM_PROBES` | `~/.je_auto_control/program_probes` | Folder with the program probes that `AC_background_desktop_state` may use (Windows). |
| `JE_AUTOCONTROL_AGENT_WORKERS` | `4` | How many managed tasks an agent service runs at once (`1`–`32`). |

### Settings shared between computers

| Variable | Default | Effect |
|---|---|---|
| `AUTOCONTROL_CONFIG_STORE` | `~/.autocontrol/config-sync.sqlite3` | The settings store. |
| `AUTOCONTROL_SYNC_OUTBOX` | `~/.autocontrol/config-outbox.sqlite3` | Changes not sent yet. |
| `AUTOCONTROL_SYNC_ASSET_STORE` | `~/.autocontrol/sync-assets.sqlite3` | Files the settings refer to. |
| `AUTOCONTROL_SYNC_ADAPTER_STATE` | `~/.autocontrol/sync-adapters.sqlite3` | What was last applied on this computer. |

### Remote desktop, log and tests

| Variable | Default | Effect |
|---|---|---|
| `JE_AUTOCONTROL_REMOTE_DOWNLOAD_DIR` | `~/Downloads/AutoControl` | Directory confining files pushed by a remote-desktop host to a viewer. |
| `JE_AUTOCONTROL_USB_PASSTHROUGH` | unset | `1`: enable USB passthrough opcodes over remote desktop. |
| `AC_SIGNALING_SECRET` | unset | Shared secret (`X-Signaling-Secret`) for the signaling / config-sync server. |
| `JE_AUTOCONTROL_LOG_FILE` | `~/.je_auto_control/logs/AutoControlGUI.log` | Log file path (use `/dev/null` or `NUL` to disable). |
| `JE_AUTOCONTROL_ENV` | `default` | Active environment name for `active_environment()` in the asset store. |
| `JE_AUTOCONTROL_REDACTION` | `off` | Default screenshot redaction policy: `off`, `moderate`, or `strict`. |
| `JE_AUTOCONTROL_PYTEST_ARTIFACTS` | `./autocontrol_screenshots` | Output directory for pytest failure screenshots. |
