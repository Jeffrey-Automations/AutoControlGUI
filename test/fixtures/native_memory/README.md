# Native Memory & UI Observation Fixtures

Standalone Windows x64 C test fixtures used to validate AutoControl's internal process-memory and scoped UI Automation (UIA) observation contracts.

> **Acceptance status:** On 2026-11-26, the memory smoke round-trip, four diagnostic page layouts, and UIA child-HWND read ran once on a single Windows 11 x64 machine. Full native acceptance, dependency trust, and foreground noninterference verification remain **incomplete** and paused under `Progress.md`. Do not register these artifacts as production targets.

---

## 1. Memory fixture (`--kind memory`, default)

An x64 C executable implementing schema-1 memory buffers and a closed JSON-lines RPC protocol over inherited stdin/stdout pipes.

### Startup & RPC contract
- **Required arguments:** `--rpc --challenge <32 lowercase hex digits>`
- **Protocol:** Inherited pipes, 1,024-byte max frame size, closed operations `bootstrap`, `snapshot`, and `compare_set` (no arbitrary memory read/write, no legacy `set`, no GUI/window APIs). Malformed JSON, duplicate/unknown keys, non-ASCII/escaped strings, or oversized frames terminate the stream.
- **Buffer layout:** A `uint32` `document_id` + 12-byte zero-padded ASCII `job_status`, bracketed by an aligned 64-bit odd/even sequence counter.
- **Ledger & nonce:** Non-evicting 128-entry operation ledger (duplicate IDs return their original receipt; full ledger refuses new IDs) and a Windows CNG cryptographic launch nonce. Bootstrap PID and addresses are self-reported and must be verified independently.

### Diagnostic page layouts (`--page-layout <layout>`)

Allocates two adjacent pages with the 16-byte payload straddling the boundary (8 bytes in each page) while keeping header and sequence in static storage:

| Layout | First page | Second page | Expected reader behavior |
|---|---|---|---|
| `split` | Read-only | Read/write | Separate query regions; full valid read (`document=17`, `state="ready"`, `revision=0`) |
| `guard` | Read-only | Read/write + guard | Refused (`unreadable_region`) without reading second half |
| `noaccess` | Read-only | No access | Refused (`unreadable_region`) without reading second half |
| `decommitted` | Read-only | Reserved, decommitted | Refused (`unreadable_region`) without reading second half |

In diagnostic modes, only `bootstrap` and read-only `snapshot` are allowed; every exit path releases the allocation (exit code `3` if cleanup fails). The page runner binds addresses only after bootstrap validation, requires exact single-handle region evidence with a fresh single-use scope, and emits only closed booleans (never addresses or memory bytes). Contracts follow Microsoft's [VirtualProtect](https://learn.microsoft.com/en-us/windows/win32/api/memoryapi/nf-memoryapi-virtualprotect), [VirtualFree](https://learn.microsoft.com/en-us/windows/win32/api/memoryapi/nf-memoryapi-virtualfree), and [guard-page](https://learn.microsoft.com/en-us/windows/win32/memory/creating-guard-pages) specifications.

---

## 2. Building without execution

Compile using an installed x64 MSVC toolchain and Windows SDK into a **new, user-protected output directory** (e.g., under `%LOCALAPPDATA%`—not `%TEMP%` or a drive root writable by `Authenticated Users`, which the image lease refuses):

```powershell
# Memory fixture (default)
.venv/Scripts/python.exe test/fixtures/native_memory/build_fixture.py `
  --msvc '<MSVC version directory>' `
  --sdk '<Windows Kits/10 directory>' `
  --sdk-version '<SDK version>' `
  --output '<new protected build directory>'

# UI observation fixture
.venv/Scripts/python.exe test/fixtures/native_memory/build_fixture.py `
  --kind uia `
  --msvc '<MSVC version directory>' `
  --sdk '<Windows Kits/10 directory>' `
  --sdk-version '<SDK version>' `
  --output '<new protected build directory>'
```

What the builder checks (without ever executing the binary):
- Copies source, clears ambient compiler/linker env vars, compiles with `/MT /W4 /WX /O2 /GS /guard:cf`, and verifies source immutability.
- Runs `dumpbin` to confirm an x64 binary whose direct imports are **only** `bcrypt.dll` + `kernel32.dll` (memory fixture) or `kernel32.dll` + `user32.dll` (UIA fixture).
- Writes a build inventory manifest binding source, image, compiler, and inspector hashes (this is an inventory, not a trusted-build or reproducibility certificate).

---

## 3. Static smoke check (and gated `--execute`)

Run from the repository root to verify the build inventory, source snapshot, external SHA-256 pin, and PE plan **without executing the binary** (`execution=not_run`):

```powershell
.venv/Scripts/python.exe -c "import runpy; runpy.run_path('test/fixtures/native_memory/acceptance.py', run_name='__main__')" `
  --build '<build directory>' `
  --sha256 '<independently reviewed executable SHA-256>'
```

- Adding `--execute` (only after native acceptance is explicitly resumed in `Progress.md`) runs one owned fixture under 60 s diagnostic read/action ceilings, verifies initial state, sends one grounded `compare_set`, checks fresh readback, and retires all resources (retrying failed cleanup once; never retrying the command).
- Even `execution=passed` proves only the single smoke path—not dependency trust, foreground noninterference, fault coverage, or full native acceptance.

---

## 4. UI observation fixture (`--kind uia`)

Builds `uia_fixture.exe` from `uia_fixture.c` with a schema-2 manifest (`fixture_kind` + `executable`).

### Window & control layout
- **Required argument:** `--challenge <32 lowercase hex digits>` (inherited stdin/stdout pipes required).
- Creates an off-screen parent window without `WS_VISIBLE`, using `WS_EX_NOACTIVATE` and `WS_EX_TOOLWINDOW` (never calls `ShowWindow` or focus APIs), pumped via [MsgWaitForMultipleObjects](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-msgwaitformultipleobjects) following Microsoft's [extended window styles](https://learn.microsoft.com/en-us/windows/win32/winmsg/extended-window-styles).

| Child ID (AutomationId) | Purpose / value |
|---|---|
| `1001` | Read-only EDIT: `"17"` (document value) |
| `1002` | Read-only EDIT: `"ready"` (status value) |
| `1003` | Read-only EDIT: empty string |
| `1004` | Read-only EDIT: `"disabled"` (disabled control) |
| `1005` | Read-only password-style EDIT with synthetic secret text |
| `1006` (×2) | Two controls with different values (tests ambiguous-selector rejection) |
| `1007` | Empty writable EDIT (sole target for native accessibility write checks) |

### Bootstrap & shutdown
- Emits one JSON line to stdout (`id`, `result: {fixture, version, pid, hwnd, challenge}`); never sends control values over stdout.
- Closing stdin triggers clean shutdown; any incoming stdin byte exits with a protocol error. Startup/shutdown timeout is 5 s (exit code `3` on failed retirement).
- `OwnedUiaLauncher` binds the window through the retained process handle and `GetWindowThreadProcessId`. Because UIA omits children of a hidden parent when walked from the parent alone, the scoped reader also walks from child HWNDs anchored to that parent.
- Repeat the local UIA check (requires `comtypes`, sends no input, fails if foreground changes) with:

```powershell
.venv/Scripts/python.exe test/fixtures/native_memory/uia_acceptance.py --build '<dir>' --sha256 '<hash>' --execute
```
