# Capability Matrix

This matrix records the **stability tier** and **verification level** of every major AutoControl capability across supported desktop platforms.

## Stability tiers

- **stable** — Covered by semantic versioning compatibility guarantees (`1.0.0+`).
- **beta** — Ready for evaluation with documented limitations; may change in minor releases with a release note.
- **experimental** — Under active development; APIs and contracts may change without a deprecation window.

> **Reading verification cells:** `CI` means automated CI exercises real OS/protocol behavior. `implementation` means code exists in the tree, but CI does not run a live OS verification job for it—do not treat `implementation` as a production guarantee.

---

## Platform capability matrix

| Capability | Status | Windows | Linux X11 | Linux Wayland | macOS |
|---|---|---:|---:|---:|---:|
| **Mouse, keyboard, screenshot** | stable | CI | CI / Xvfb + `xev` | CI / sway + `libeis` | implementation |
| **JSON executor & variables** | stable | CI | CI | CI | platform-neutral |
| **Reports, trace & failure bundle** | stable | CI | CI | CI | platform-neutral |
| **Image & anchor locators** | beta | CI | CI | implementation | implementation |
| **Accessibility locator** | beta | CI | CI / AT-SPI | CI / AT-SPI | CI (tree read) |
| **Window management** | beta | CI | CI / openbox | unavailable | CI (listing) |
| **Recorder** | beta | CI | implementation | unavailable | CI |
| **REST, MCP & scheduler** | beta | CI | CI | CI | platform-neutral |
| **Remote desktop / WebRTC** | beta | tests | tests | tests | tests |
| **Structured action journals** | experimental | controlled tests | controlled tests | platform-neutral | platform-neutral |
| **Background desktop** *(hidden/offscreen, posted input, UIA, GPU frame hooks, state pages, program probes (Windows); Linux: Xvfb + XTEST + AT-SPI)* | experimental | CI (Tk/Qt + OpenGL/D3D9–12/Vulkan, 32/64-bit, HDR) | CI / Xvfb | Xvfb (X11 clients) | unavailable |
| **Background regression runs** *(agent-driven, filmed, verdict + baseline + `program_exits` + `state`)* | experimental | CI (scripted/replay); manual (`claude`, `codex`, `agy`) | implementation (Xvfb) | implementation (Xvfb) | unavailable |
| **Android & iOS bridges** | experimental | mocked CI | mocked CI | mocked CI | mocked CI |
| **LLM / VLM agents** | experimental | fake-backend CI | fake-backend CI | fake-backend CI | fake-backend CI |
| **USB passthrough** | experimental | hardware-unverified | backend tests | backend tests | hardware-unverified |

---

## Platform verification notes

### Linux X11 (`x11-verification` CI)
- Verified against a real **Xvfb** server and **openbox** window manager using independent ground-truth tools (`xev`, ImageMagick `import`, `xdotool`, `xdpyinfo`, `xwininfo`, `xprop`) over both 1-monitor and 2-monitor layouts.
- Asserts that XTest-injected events arrive with `synthetic NO` (whereas `post_key_to_window` / `post_click_to_window` intentionally send `XSendEvent` `synthetic YES` traffic).
- Window rectangles report the full frame (border + title bar, matching Win32 `GetWindowRect`), moves use `_NET_MOVERESIZE_WINDOW` for reparenting window managers, window layouts, snapping and per-window capture go through the same backend, `get_pixel` decodes 15/16-bit RGB555/RGB565 visuals alongside 24/32-bit BGR(X), `write` takes each character's key and modifiers from the server's keymap (and lends an unused keycode to characters no key has), and a hotkey another client holds is refused with its partial grabs released. CI checks these against real X servers: US, German and French keymaps, 24-, 16- and 15-bit visuals (`docker/x11_input_verify.py`).
- Plain `import je_auto_control` defers opening X displays, resolving server keycodes, starting the RECORD listener, and selecting `uinput` until actually used.

### Linux Wayland (`wayland-verification` & `ei-lifecycle` CI)
- **Split verification:** Screen capture runs in CI inside headless **sway** (including negative-origin multi-monitor layouts such as `x = -1280`), while native input is exercised against a real `libei`/`libeis` container (`.github/workflows/ei-lifecycle.yml`, verifying out-of-region refusal without CLI fallback and teardown checks).
- **Cursor in captures:** wlroots backends without a hardware cursor plane (or with `WLR_NO_HARDWARE_CURSORS=1`) composite a software cursor into the captured buffer. Park the pointer away from targets before matching images or running OCR.
- **No silent CLI fallback:** Portal refusal, timeout, device pause, revocation, or out-of-region coordinates never silently fall back to `ydotool`.
- **Window management:** Permanently `unavailable` by Wayland protocol design.
- **Accessibility:** AT-SPI2 runs over D-Bus independently of the display protocol, so accessibility works identically on X11 and Wayland (verified against live `zenity` in CI).

### macOS (`macos-capabilities` CI)
- **Recorder:** Uses a listen-only `CGEventTap` on a dedicated thread's `CFRunLoop` (verified in CI by posting and reading back real move/click/key events, with top-left coordinate conversion and `flagsChanged` modifier tracking). Requires Accessibility permission.
- **Window management & mouse:** Uses Quartz + Accessibility APIs bounded by `AXUIElementSetMessagingTimeout` (`post_key_to_window` / `post_click_to_window` are refused because macOS has no non-focused window-message equivalent); `set_position` posts `kCGEvent*MouseDragged` while a button is held.
- **Intel Macs (x86_64):** Upstream `cryptography >= 49` ships `arm64` wheels only; installing on Intel macOS requires a Rust toolchain to compile `cryptography` from source.

### FreeBSD / OpenBSD / NetBSD (`freebsd` CI)
- X11 guards use `utils/platform_id.is_x11_unix()`. A real **FreeBSD 14 VM** runs `test/verify/freebsd_verify.py` against a live X server (`query_pointer`, `query_keymap`, wheel button events).
- Because OpenCV, Pillow, and `cryptography` are imported lazily rather than at facade import time, core input and window management run immediately without ports builds; build those packages from ports to add capture, image matching, OCR, and encryption.

### ARM64 (`ubuntu-22.04-arm`, `macos-15`, `windows-11-arm`)
- Linux ARM64 and Apple Silicon macOS pass the smoke matrix.
- On **Windows ARM64**, `opencv-python >= 5.1.0.95` and `cryptography >= 51.0.0` ship `win_arm64` wheels, so image matching and the vault/encryption/signing features install like on x64; the smoke matrix runs both. The `webrtc` extra installs as well, with a pure-Python CRC32C.

---

## Subsystem verification status (experimental & internal)

All rows below are verified by deterministic headless, loopback HTTP, offscreen GUI, or injected-provider suites. They do **not** substitute for real-hardware, real-browser, or 24-hour native acceptance (tracked in [Progress.md](../Progress.md)).

| Subsystem | Verification scope | What remains pending |
|---|---|---|
| **Action journals & manual history** | Controlled capture, nested parallel/DAG links, secret masking, cancellation, Run History offscreen GUI, CLI/MCP. | Real-device acceptance. |
| **Self-healing & template candidates** | Synthetic PNG/JPEG/BMP fixed-frame datasets, controlled VLM verifiers, atomic accept/revert, rollback, offscreen GUI. | Real-app accuracy / paid-VLM acceptance. |
| **Journal-to-code candidates** | Static/dry-run validation across Python/pytest/Robot targets, provenance, secret redaction, offscreen GUI review. | Real-device acceptance. |
| **Persistent & causal config sync** | SQLite CAS, v3 causal HTTP, outbox retries, peer control, chunked asset blobs, 7 domain adapters, working-copy load, Workspace Sync GUI. | Multi-machine production convergence testing. |
| **Passive capability probe & cancellable diagnostics** | Fake/offscreen metadata checks across all 8 states, cooperative `CancellationToken`, Wayland `Request.Close`, shared `TaskController` GUI. | Real compositor consent UI & restart acceptance. |
| **MCP metadata discovery & disclosure** | `full`/`progressive`/`static` modes, single-use cursors, async handoff, plugin list-changed streams, dated benchmark (`docs/benchmarks/mcp-discovery-2026-10-24.json`). | Expanded argument-policy coverage (`Progress.md`). |
| **Managed agent tasks, DAGs & recovery** | Owned-file helpers, loopback two/three-host HTTP, durable DAG batch claims/continuation/retention, read-only completion renewal, local/standalone handoffs, separate HTTP control rate-limit bucket. | Real desktop/browser/device native acceptance & production multi-host deployment. |
| **Cross-host outcome & evidence transfers** | Owned multi-process source/destination export, chunk staging, digest checks, coordinator-routed consent, portable evidence adoption. | Complete fault matrix & production deployment. |
| **Managed browser (`je_web_runner` SDK)** | Real SDK with fake Chromium inside owned helper: contract v1, bounded readback, forms/transfers/uploads/downloads, retained read-only completion, `semantic_fields` + `data-secret` redaction. | Real Chromium production acceptance. |
| **Presence & physical-activity transports** | Windows console/WTS watchdog, Linux `pidfd` Unix sockets + XInput2/evdev, macOS audit-token sockets + event tap (unit/loopback/CI). | Non-Windows shared desktop admission & live hardware soak tests. |
| **Process-memory, UIA, document & service background ops** | Version-3 multi-source `ObservationReport`, `semantic`/`service_state` completion, NT-upcase service locks, `BackgroundOperationSession`/`BackgroundDocumentAdapter`/`DesktopNoninterferenceMonitor`, `backend="background"` workflows, cross-platform profiles, bounded resource probe, plus live Windows x64 + x86 (WOW64) C fixture roundtrip, 4 page layouts, fault matrix & foreground noninterference checks. | Independent deployment trust, third-party app selection, non-Windows native acceptance & 24-hour soak runs. |
| **CI native crash diagnostics** | `native-<os>-<python>` artifacts (7-day retention) with Python `faulthandler` and Linux batch GDB backtraces. | Diagnostic infrastructure only. |
