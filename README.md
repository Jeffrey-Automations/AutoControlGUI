# AutoControl

[English](README.md) | [繁體中文](README/README_zh-TW.md) | [简体中文](README/README_zh-CN.md)

**AutoControl** (`je_auto_control`) is a cross-platform Python framework for automating desktop applications. Drive the mouse and keyboard, capture screens, and locate UI elements using images, OCR, accessibility trees, or vision models—through Python, declarative JSON action files, a desktop GUI, or AI agents over MCP.

---

## Quick start

**Requirements:** Python 3.11 or later (CI covers 3.11 to 3.14). On Linux, install the native build prerequisites
(`sudo apt-get install cmake libssl-dev`) before `pip install`; see [Installation & configuration](docs/guides/en/setup.md)
for each platform.

### 1. Install the core package

```bash
python -m pip install je_auto_control
```

Verify your installation without sending any mouse or keyboard input:

```python
import je_auto_control as ac

print(ac.screen_size())
```

Optional extras add features on top of the headless core (`python -m pip install "je_auto_control[<extra>]"`):

| Extra | What it enables |
|---|---|
| `gui` | PySide6 desktop application (pins `PySide6==6.12.1`) |
| `webrtc` | WebRTC remote desktop and USB passthrough (`aiortc`, `av`) |
| `signaling` | Standalone signaling and config-sync server (`fastapi`, `starlette`, `uvicorn`) |
| `discovery` | mDNS / Zeroconf LAN host discovery |
| `pdf`, `office` | PDF, Excel, Word and PowerPoint readers (`pypdf`, `openpyxl`, `python-docx`, `python-pptx`) |
| `fuzzy`, `locale` | `rapidfuzz` string matching and `babel` locale parsing |
| `s3`, `audio` | S3 artifact store (`boto3`) and system volume control (`pycaw`) |
| `accessibility` | Native Windows UI Automation (`comtypes`, Windows only) |

OCR, VLM and LLM providers (`pytesseract`, `easyocr`, `paddleocr`, `anthropic`, `openai`) are not extras: they are
loaded on demand, so install only the ones you use.

### 2. Run a declarative JSON workflow

Save a workflow as `flow.json`:

```json
[
  ["AC_set_var", {"name": "greeting", "value": "Hello AutoControl"}],
  ["AC_click_text", {"target": "Search"}],
  ["AC_write", {"write_string": "${greeting}"}],
  ["AC_hotkey", {"key_code_list": ["enter"]}]
]
```

`AC_click_text` finds the text with OCR, so it needs an OCR provider such as `pytesseract` with Tesseract installed
(`ocr_status()` reports what is missing). Run the workflow from the command line, or preview the steps safely with
`--dry-run`:

```bash
je_auto_control run flow.json --dry-run
je_auto_control run flow.json
```

### 3. Launch the optional desktop GUI

Importing `je_auto_control` stays completely headless (it never imports Qt). Install the `[gui]` extra when you want the visual workspace:

```bash
python -m pip install "je_auto_control[gui]"
python -c "import je_auto_control; je_auto_control.start_autocontrol_gui()"
```

---

## Key capabilities

- **Cross-platform input & window control** — Control mouse, keyboard, hotkeys, clipboard, and windows behind one API across Windows, macOS, Linux (X11 & Wayland), BSDs, Android, and iOS.
- **Four ways to find UI elements** — Combine OpenCV image template matching, OCR text recognition, native accessibility trees (Windows UIA, macOS Accessibility, Linux AT-SPI2), and vision-language models (VLMs), with anchor locators and self-healing fallbacks.
- **Declarative JSON workflows & CLI** — Express full workflows—including variables, loops, branches, retries, assertions, data-driven rows, and HTML/JSON/XML reports—as portable JSON action files.
- **AI agents & MCP integration** — Connect Claude Desktop, Claude Code, Codex, or custom tool loops via a built-in stdio/HTTP MCP server (`je_auto_control_mcp`), REST API, or TCP socket server.
- **Background desktop & automated regression testing** — Launch and test applications on an isolated hidden or off-screen desktop (Windows, or private Xvfb on Linux) without moving your cursor or stealing focus. Drive them manually or via AI CLI agents (`claude -p`, `codex exec`, `agy -p`), record video, and check results against baselines.
- **Desktop GUI & remote control** — Launch a PySide6 workspace starting on a searchable **Home** tab, with each page's commands above it, one **Stop** (`Ctrl+4`) for whatever runs, a search over commands and features (`Ctrl+K`), lazy-loaded tabs that come back next time, a collapsible **Execution details** pane (`Ctrl+Shift+D`), recording/playback, Script Builder, scheduling, and TCP/WebSocket/WebRTC remote desktop.

---

## Platform overview

| Platform | Input & Capture | Recording | Window Management | Notes |
|---|---|:---:|:---:|---|
| **Windows 10 / 11** | Win32 (`SendInput` / optional Interception) | ✅ | ✅ | Full support; background desktops support GDI, UIA, DevTools (Chromium/Electron), and GPU hooks (OpenGL/D3D9–12/Vulkan). See [Windows ARM64 notes](docs/guides/en/setup.md#windows-on-arm64). |
| **macOS 10.15+** | pyobjc / Quartz | ✅ | ✅ | Recording uses a Quartz event tap and requires Accessibility permission. |
| **Linux (X11)** | python-Xlib (optional `uinput`) | ✅ | ✅ | Full support including AT-SPI2 accessibility and EWMH window management. |
| **Linux (Wayland)** | `libei` via desktop portal (isolated helper) or `ydotool`/`wtype`; `grim`/`gnome-screenshot`/`spectacle`/portal capture | Opt-in `evdev` | ❌ | Wayland forbids global window manipulation by design. Refused portal consent never silently falls back. |
| **FreeBSD / OpenBSD / NetBSD** | X11 backend (`python-Xlib`) | ✅ | ✅ | Screen capture / image features require building Pillow/OpenCV from ports. |
| **Android & iOS** | ADB / `uiautomator2` (Android), WebDriverAgent / `simctl` (iOS) | — | — | Experimental bridges; see [mobile docs](docs/source/Eng/doc/mobile/mobile_doc.rst). |

For full per-feature verification status, see the [Capability Matrix](docs/CAPABILITY_MATRIX.md).

---

## Security & operational highlights

AutoControl defaults to **least privilege** across all server and automation surfaces:

- **Loopback by default** — MCP HTTP, REST, and TCP socket servers bind to `127.0.0.1` unless explicitly configured otherwise.
- **Authenticated TCP socket server** — `je_auto_control start-server` (port `9938`) requires an `AUTH <token>` handshake by default (using `--token`, `JE_AUTOCONTROL_SOCKET_TOKEN`, or an owner-only token file under `~/.je_auto_control/`). Use `ac.send_socket_command(...)` to authenticate automatically, or pass `--no-auth` only in trusted isolated environments.
- **Opt-in RBAC, path confinement & signing** — Enable role-based access control (`JE_AUTOCONTROL_RBAC_USERS`), MCP read-only mode (`--read-only`), MCP file-path roots (`JE_AUTOCONTROL_MCP_PATH_ROOTS`), and Ed25519 action-file signature verification (`JE_AUTOCONTROL_REQUIRE_SIGNED_ACTIONS`).
- **Package loading gate** — Dynamic package loading commands (`AC_add_package_to_executor`) refuse arbitrary imports unless packages are explicitly allow-listed via `JE_AUTOCONTROL_ALLOWED_PACKAGES` or `--allow-package`.
- **Cancellable operations & secret masking** — MCP tool calls, GUI background tasks, shell commands, HTTP requests, and image/OCR/VLM searches support cooperative cancellation; `${secrets.*}` and `env://` values are masked in logs, journals, and audit output.

See [Agents and integrations](docs/guides/en/integrations.md) and [Installation and configuration](docs/guides/en/setup.md) for setup details and environment variables.

---

## Important runtime notes

- **GUI garbage collection on Windows (PySide6 6.12):** While the desktop GUI is open, automatic cyclic GC is paused and collected periodically on the GUI thread to avoid a PySide6 6.12 deferred-deletion abort on worker threads; it is restored on exit. Headless scripts are unaffected.
- **Image search error types:** `ImageSearchInputException` signals unusable inputs (missing/corrupt/blank template or invalid threshold), while `ImageNotFoundException` means a valid search did not find the template on screen. Both inherit from `AutoControlException` as siblings.
- **Experimental features:** Managed agent tasks, cross-host evidence transfers, process-memory/UIA/service observation fixtures, and mobile bridges include experimental surfaces whose native acceptance status is tracked in [Progress.md](Progress.md).

---

## Documentation

| Guide | What you will find |
|---|---|
| [Installation & configuration](docs/guides/en/setup.md) | Optional extras, platform prerequisites, Wayland setup, diagnostics, and full environment-variable reference |
| [Automation usage](docs/guides/en/usage.md) | 60-second quick start (Python, JSON, GUI), capability overview, error handling, self-healing, sync, and CLI reference |
| [Agents & integrations](docs/guides/en/integrations.md) | AI agents, MCP server, background regression runs, REST/TCP servers, RBAC hardening, and remote desktop protocol |
| [Completion evidence & handoffs](docs/guides/en/evidence.md) | Managed task evidence handoffs, read-only completion renewal, and DAG verification contracts |
| [Development & resources](docs/guides/en/development.md) | Local dev setup, test suites, typing/linting/Sphinx gates, and contribution rules |
| [Documentation index](docs/README.md) | Complete index of user guides, Sphinx manuals, contracts, and architecture references |
| [Examples](examples/README.md) | Runnable, self-contained scripts covering core flows, triggers, MCP, REST, and mobile |
| [Capability matrix](docs/CAPABILITY_MATRIX.md) | Per-platform verification status and stability tiers |
| [API lifecycle](docs/API_LIFECYCLE.md) | Semantic versioning policy, wire formats, and compatibility notes |
| [Managed agent tasks](docs/AGENT_TASKS.md) | Full reference for managed task runtime, workflows, skills, triggers, and recovery |
| [Implementation notes](docs/guides/en/implementation-notes.md) | Detailed historical implementation notes and deep subsystem records |
| [Progress](Progress.md) | Open work items and pending native acceptance tasks |

---

## Project layout

```
je_auto_control/        the package: platform backends (windows, osx, linux_with_x11, linux_wayland,
                        android, ios), wrapper API, executor, MCP/REST/socket servers, GUI
je_auto_control_pytest.py   pytest plugin (entry point `pytest11`)
autocontrol-lsp/        language server and VS Code extension for action-JSON files
browser-extension/      Manifest V3 web recorder that exports AutoControl action files
autocontrol_driver/     scripts that build the standalone driver executable
native/                 Android helper app and the optional Linux owner service (cgroup isolation)
docker/, k8s/helm/      container images (X11, Wayland, ydotool and others) and a Helm chart
examples/               runnable example scripts
benchmarks/             latency and GUI start-up benchmarks
docs/                   user guides, Sphinx manuals and references
test/                   unit, integrated, GUI and manual tests
README/                 translated READMEs and WHAT'S NEW
```

---

## Links

- Source: https://github.com/Jeffrey-Automations/AutoControlGUI
- Documentation: https://autocontrol.readthedocs.io/en/latest/
- PyPI: https://pypi.org/project/je_auto_control/
- Changelog: [CHANGELOG.md](CHANGELOG.md) and [WHATS_NEW.md](WHATS_NEW.md)

---

## License

[MIT License](LICENSE) © JE-Chen. See [Third_Party_License.md](Third_Party_License.md) for bundled and optional third-party licenses.
