# Reviewed Process-Memory & Background Observation Contract

This contract defines AutoControl's internal Windows background-observation seams: closed routing channels, attested read-only process memory, scoped read-only UI Automation (UIA), and Windows service-status/control adapters.

> **Current status:** Verification covers injected native providers, synthetic PE32/PE32+ images, hidden Python helpers, and real Windows x64 + x86 (WOW64) execution of `memory_fixture.exe` (roundtrip, split/guard/noaccess/decommitted page layouts, fault matrix, handle/memory stability, and foreground noninterference). Independent deployment trust, real third-party application selection, non-Windows native acceptance, and 24-hour soak runs remain tracked in [Progress.md](../Progress.md). No arbitrary-address memory tool is exposed anywhere in the public API.

---

## 1. Ownership and scope

- **Single lifecycle owner:** Application adapters own `ProcessMemoryReader` inside existing managed helpers; `AgentRuntime` retains ownership of tasks, cancellation, and authority (no separate observer daemon).
- **Reviewed probes only:** Host code reviews a `ReviewedProbe` binding exact application versions, architectures, semantic field names, decoder, and resolver. Queries may only pick a subset of those fields—never addresses, offsets, process enumeration, or new permissions.
- **Live checkpoints:** Adapters pass `TaskOperation.checkpoint` into `observe()` (plus an optional lighter `poll` between queries). The full checkpoint runs before opening the target, before every memory read, before decoding, and before returning. Calling the internal reader alone grants no authorization.

---

## Windows capability matrix

| Operation | Source and scope | Background requirement | Evidence and present state |
|---|---|---|---|
| Process/session identity | Retained OS handle, creation time, session and architecture; reviewed application attestor | Read/query/synchronize rights only; no privilege escalation | Typed calls, injected tests, and Windows x64/x86 owned-fixture native checks implemented; third-party attestors pending |
| UI state | UIA read-only element properties for an explicitly selected application | No Invoke, SetValue or focus change | Scoped reader and read-only managed adapter tested via injected/helper suites and live COM fixture reads; deployment trust pending |
| Browser state | Existing WebRunner managed DOM session and reviewed origins | Dedicated managed browser; no desktop input fallback | Existing browser path; this reader adds no browser access |
| Fixture semantic state | Reviewed schema resolved for the retained fixture process identity | Bounded `VirtualQueryEx` / `ReadProcessMemory` provider; no writes | Verified on Windows x64 and x86 (WOW64) across roundtrip, 4 page layouts, fault matrix, and handle stability; third-party app probes pending |
| Application command | Each application's official API, CLI or IPC with scoped resources | Must independently prove that it caused no foreground/focus/mouse/input interference; what the user does meanwhile is `user_active` and passes, a program of ours in the foreground or real input sent by us is `disturbed` and fails | Unified `BackgroundOperationSession`, `BackgroundDocumentAdapter`, `DesktopNoninterferenceMonitor`, and `ContinuousNoninterferenceWatcher` tested headlessly; third-party app adapters pending |
| Program on a hidden desktop | The one program a `background_desktop` target profile names, started by the task's own helper on a desktop of its own (Windows) or an Xvfb display (Linux) | Never the user's desktop: no real input, no `offscreen` mode, no other program; an action during which one of its windows was in the user's foreground is `disturbed` and fails | `BackgroundDesktopTarget`, its worker and host adapter; four tasks side by side, one stuck, run live on Windows |
| State a program publishes | The state page of the one program a `background_desktop` profile names (`utils/state_page`), limited to the fields the profile lists | Read-only on this side; counts only while the process that wrote it runs; nothing is written to the program | `BackgroundStateTarget` and its host adapter: sequence-checked snapshots ground the profile's named steps and prove `semantic` completion; tested with stand-ins and live on Windows with four programs side by side, one of them stuck. Available on Linux, unsupported on macOS |
| Command a program reads | The control page of the one program a `background_desktop` profile names (`utils/state_page`), limited to the fields, types and ranges the profile's `control` lists | Written to a page the program opened itself and may ignore; the program's own memory is never written | A profile step with `write` puts one command there and counts as done only once the program's state page says so; tested with stand-ins and live on Windows. Available on Linux, unsupported on macOS |
| Fields a probe finds in a program | A program probe (`located_probe.py`): offsets and pointer steps in the one executable, by name and SHA-256, a file on the host describes; commands name the file, never a path or an address | Bounded reads of a program this session started, launched `unmodified` so that nothing of ours is in it; no writes, no search, no other process, Windows only | `ProgramProbes` (`background_desktop/_probes.py`): always `best_effort`, so it grounds nothing and proves nothing; managed tasks show it as `program_fields`. Run live on an owned test program that publishes nothing; no third-party program has been probed |
| OS service operation | Specific approved service's management interface | Explicit service scope and independent status readback | Scoped SCM reader/controller, NT-upcase service locks, and `service_state` completion tested via injected/helper suites; native service acceptance pending |
| Completed background task | Fresh state or artifact verification under current runtime authority | Observation does not grant execution rights or replace a completion receipt | `BackgroundOperationSession.verify`, `semantic`/`service_state` criteria, and `backend="background"` workflows tested headlessly; long-duration soak pending |

This table is mirrored row-for-row as executable data in `je_auto_control/utils/process_memory/background_profile.py` (`WINDOWS_PROFILE`, alongside honest `MACOS_PROFILE` and `LINUX_PROFILE` via `profile_for_platform()`, verified by `test_process_memory_background_profile.py` and surfaced passively in `agent_runtime_readiness`). Desktop mouse, keyboard, focus, and foreground switching are **not** valid `Channel` values (`hidden_desktop` is messages to a program on a desktop of its own, not that path); pending, unsupported, or unknown operations fail closed as `unsupported` and never fall back to desktop input.

---

## 2. Retained identity, attestation & private reads

### Windows provider (`windows.py`, `windows_native.py`)
- Opens handles strictly with `PROCESS_QUERY_INFORMATION`, `PROCESS_VM_READ`, and `SYNCHRONIZE` (never write, terminate, or privilege-adjustment rights). Failed closes remain owned in the cleanup queue.
- Uses pointer-sized ctypes and explicit 28-byte/48-byte `VirtualQueryEx` layouts; 32-bit callers refuse 64-bit targets; requires `IsWow64Process2`.
- Re-measures PID, process creation time, Windows session ID, architecture, and liveness after attestation and after every read chunk—reused PIDs or changed mappings invalidate the observation.
- Each native read is bounded to **1 MiB** inside one committed, readable, unguarded region; a single monotonic deadline covers open, resolve, read, decode, and cleanup (cooperative checkpoints detect overruns; hard preemption relies on helper process retirement).

### Owned-launch attestation (`windows_launch.py`, `windows_image.py`)
`launch_attested` attests only processes launched directly by the host against a `PinnedExecutable` (host/session labels, executable/version IDs, lowercase SHA-256):

1. **Trusted path & file lease:** `WindowsImageObserver.lease()` opens the executable with `GENERIC_READ` + `FILE_SHARE_READ` only (each caller's own cap within 1 GiB, 64 MiB for the pinned images below; 64 KiB read buffer). `windows_image_trust.require_trusted_image` refuses any path containing a reparse point/junction or any ancestor directory writable/renameable by accounts outside `SYSTEM`, `Administrators`, `TrustedInstaller`, and the running user, and confirms the handle's final path matches the configured path.
2. **Constant-time pin check:** Compares the leased bytes' SHA-256 against the pin before launch.
3. **Owned child launch:** `PopenLauncher` starts the binary via explicit `argv` (no `shell=True`, minimal system-only `PATH`, no host tokens/keys), measuring PID and birth time directly from `CreateProcess`'s handle.
4. **Post-launch corroboration:** A second `WindowsImageObserver` verifies the child's image has the identical volume, 128-bit file ID, size, digest, PID, and birth time before minting a `ProcessIdentity`.

> **Boundary:** `WindowsImageObserver` alone produces current image-file evidence—not loaded-code integrity or DLL/Python-source trust. `plan_pinned_image` / `guard_probe_image` additionally hash PE32+ (`x64`) and PE32 (`x86`) headers and executable sections on each observation (restoring loader-rewritten `ImageBase` and, for PE32 only, pinned non-overlapping `HIGHLOW` code relocations; rejecting writable code sections or any x64 code relocations), but do not prove third-party DLL integrity.

### Resolver view & semantic consistency
- The reviewed resolver runs fresh on every observation as `resolve(identity, view)` using a single-use `view` (`view.read`, `view.main_module` via `K32EnumProcessModulesEx` / `K32GetModuleInformation`) charged to the same byte/region/deadline budget.
- Decoders emit strictly typed scalars (bounded strings, signed 64-bit ints, booleans, or `null`)—never raw bytes, handles, PIDs, or addresses.
- Targets implementing the even/odd 64-bit sequence counter produce `consistency="sequence_checked"` with a checked `revision`; targets without one produce `consistency="best_effort"` (`revision=None`).
- Closed failure codes cover unsupported probes, denied scope, changed target, unreadable region, partial read, inconsistent snapshot, budget/deadline exhaustion, decode failure, and cleanup failure. Cancellation and authority errors always propagate unchanged.

---

## 3. Semantic grounding & report version 3

### Multi-source `ObservationReport` (version 3)
Host-selected semantic adapters may declare an ordered `observation_sources` tuple (up to 4 sources) and up to 64 unique `observation_fields`:
- Every source is tagged `snapshot`, `partial`, or `failure`. `PartialObservation` keeps valid scalar values (including `""`, `False`, `None`) disjoint from fixed per-field failure reasons (`not_found`, `ambiguous`, `protected`, `unsupported`, `unreadable`, `budget_exceeded`).
- All sources must agree on target lifetime, values (no bool/int coercion), and checked revisions. Partial, conflicting, or `best_effort` reports remain visible for diagnostics but **cannot** ground commands or prove semantic completion. Versions 1 and 2 are rejected.
- `MemorySemanticTarget` and `NativeSemanticTarget` enforce non-display routing, pin task/owner/store identity, recheck state before `perform_grounded`, and require explicit boolean cleanup acknowledgement before retiring a helper.

### `semantic` completion criterion
```json
{"kind": "semantic", "tool": "AC_increment", "fields": {"value": 1}}
```
- Requires `tool` to already be in the task's `allowed_tools` and a confirmed command witness recorded before dispatch.
- Every semantic capture must fit entirely inside the current read request on the host's `time.perf_counter()` clock domain (cached pre-dispatch captures are rejected).
- Fresh observations must match target identity, adapter, schema, source, and have `revision >= witness.revision` with a new `observation_id` starting after the witness ended. Exact scalar match → `passed`; value mismatch → `failed`; missing/best-effort/uncertain evidence → `unknown`.

---

## 4. Pinned deployment profiles

Every pinned `config_path` and deployment `image` must be a **local drive path** (UNC shares, `\\.\pipe\`, `\\?\` device paths, and `..` segments are refused). Config files are bounded to **16 KiB** and checked against their exact SHA-256 before parsing duplicate-free closed JSON.

### 4.1 Memory fixture profile (`kind: "fixture"`)
- **Profile settings:** `config_path` + `config_sha256` only; `allowed_tools: ["AC_fixture_set_state"]`; `roots: []`; `apps: []`.
- **Config JSON (schema 1):** `schema`, `host`, `target`, `image`, `image_sha256`, `read_timeout` (`<= 60 s`).
- **Behavior:** Runs packaged isolated worker `je_auto_control.utils.agent_runtime.fixture_worker` (`-I -u -m`). Corroborates `process_memory` and `fixture_protocol` (`compare_set` over 1,024-byte correlated RPC with 40-byte `JEPMFIX1` header challenge).
- **Static probe:** `manage_agent_target("probe", ...)` runs `--inspect` in a bounded background helper (15 s bootstrap / 10 s inspection, max 2 concurrent per host) and reports `static_artifacts_ready`, `fixture_execution=not_run`, `native_evidence=not_recorded`.

### 4.2 UI observation fixture profile (`kind: "uia_fixture"`)
- **Profile settings:** `config_path` + `config_sha256` only; `allowed_tools: []`; `roots: []`; `apps: []`.
- **Config JSON (schema 1):** `schema`, `kind: "uia_fixture"`, `host`, `target`, `image`, `image_sha256`, `max_image_bytes` (`<= 64 MiB`), `attestation_timeout` (`<= 60 s`).
- **Behavior:** Built via `test/fixtures/native_memory/build_fixture.py --kind uia` (schema-2 build manifest; see [native_memory/README.md](../test/fixtures/native_memory/README.md)). Isolated worker `uia_worker` binds the hidden window via retained handle + `GetWindowThreadProcessId`, pins root runtime ID, walks bounded raw-tree ancestry on the COM owner thread, protects password fields, and publishes read-only `best_effort` source `uia` (refusing all commands). Probe reports `not_supported` and `native_evidence=not_recorded`.

### 4.3 Windows service profile (`kind: "service"`)
- **Profile settings:** `config_path`, `config_sha256`, and `service_key`.
- **Config JSON (schema 1):** `schema`, `kind: "service"`, `target`, `service_key`, `operations` (non-empty subset of `["start", "stop"]`).
- **Behavior:**
  - `WindowsServiceStatusReader` / `WindowsServiceController` open SCM (`SC_MANAGER_CONNECT` + `SERVICE_QUERY_STATUS` + allowed `START`/`STOP` only) for Win32 own/shared-process services and record attempts in a non-evicting per-session ledger (restarting a helper never auto-replays).
  - Service locks fold non-ASCII service keys with Windows' own NT upcase table (`RtlUpcaseUnicodeChar`, never Python's `.upper()`) under `.je_auto_control/service_ownership` so every SCM spelling shares one lock.
  - Supports the closed `service_state` completion criterion (adapter-scoped tools `AC_service_start` → `"running"` or `AC_service_stop` → `"stopped"`), requiring a matching acceptance receipt plus a fresh post-acceptance SCM query from the same retained owner. Passing reports latest SCM state only—not service health, dependency safety, or desktop noninterference.

---

## 5. Cleanup ownership

Every reader, observer, launcher, and channel tracks failed handle/process closes explicitly (`pending_cleanup=True`) and exposes retryable `close()` / `close_pending()`. A cleanup failure never returns a successful observation or silently releases ownership; callers and runtimes must retain failed owners until retirement succeeds.

### Windows API references
- Memory & PE: [VirtualQueryEx](https://learn.microsoft.com/en-us/windows/win32/api/memoryapi/nf-memoryapi-virtualqueryex), [ReadProcessMemory](https://learn.microsoft.com/en-us/windows/win32/api/memoryapi/nf-memoryapi-readprocessmemory), [MEMORY_BASIC_INFORMATION](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-memory_basic_information), [IsWow64Process2](https://learn.microsoft.com/en-us/windows/win32/api/wow64apiset/nf-wow64apiset-iswow64process2), [PE format](https://learn.microsoft.com/en-us/windows/win32/debug/pe-format)
- Image & Window ownership: [QueryFullProcessImageNameW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-queryfullprocessimagenamew), [CreateFileW](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew), [FILE_ID_INFO](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_id_info), [GetWindowThreadProcessId](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getwindowthreadprocessid)
- Services: [OpenSCManagerW](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/nf-winsvc-openscmanagerw), [OpenServiceW](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/nf-winsvc-openservicew), [QueryServiceStatusEx](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/nf-winsvc-queryservicestatusex), [StartServiceW](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/nf-winsvc-startservicew), [ControlService](https://learn.microsoft.com/en-us/windows/win32/api/winsvc/nf-winsvc-controlservice)
