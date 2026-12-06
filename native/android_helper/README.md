# Android Device-Side Helper

An on-device Android instrumentation helper that enforces **input fencing** and **per-command settlement** for AutoControl's managed Android lease contract (`AndroidCommandLease`).

## Why a device-side helper is needed

Host-side locks, `adb shell` exit codes, or killing a local process cannot guarantee what happens on an Android device after a takeover, lease expiry, or cancellation. Running a small helper directly on the device provides two guarantees:

1. **Epoch fencing:** Once the epoch advances, stale writers immediately stop injecting and any pressed pointers/keys are released.
2. **Exact settlement:** Every command settles by its own `request_id`, device `boot_id`, and `epoch`, reporting whether input was released and the queue is empty.

## Current status (Stage 4 of 4)

- **Built & tested in CI** (`.github/workflows/android-helper.yml`):
  - `core/` — JVM-tested fence ledger and protocol handler.
  - `app/` — Debug instrumentation APK tested by the CI `emulator` job (`emulator_check.py` on x86_64) for boot identity, settled taps, stale-epoch refusal, mid-swipe fencing, and `getevent` separation of physical vs. injected input.
- **Host integration:** Implemented in `HelperControlProvider` (`je_auto_control/utils/agent_runtime/android_helper_provider.py`), speaking this protocol over ADB's `localabstract:` socket (no `adb forward` needed) with `GeteventSource` for physical-input detection.
- **Pending:** Real-device hardware acceptance (tracked in `Progress.md`).

---

## Protocol (version 1)

The helper runs via `am instrument -w` with `UiAutomation` privileges and listens on the abstract local socket `je_auto_control_helper` (accessible manually with `adb forward tcp:<port> localabstract:je_auto_control_helper`).

- **Framing:** One JSON object per line, maximum **64 KiB**.
- **IDs:** 32 lowercase hexadecimal characters.
- **Monotonic epochs:** A command only ever runs under the epoch it began with; fencing is final and cannot move backward.

| Request | Reply | Purpose |
|---|---|---|
| `{"op":"hello"}` | `{"protocol":1,"boot_id":…,"helper_epoch":…,"epoch":…}` | Returns kernel `/proc/sys/kernel/random/boot_id`, helper startup epoch, and current fence epoch. |
| `{"op":"fence","epoch":E}` | `{"epoch":E,"fenced":[ids…],"inflight":id\|null,"queue_empty":bool}` | Advances fence to `E`; queued older commands become `fenced`, and any injecting command stops between events and releases pressed input. |
| `{"op":"begin","id":I,"epoch":E,"command":{…}}` | `{"id":I,"accepted":bool,"reason":…}` | Enqueues a bounded `tap`, `swipe`, or `key` command. Refused if `E` is stale, `I` was already seen, or the queue is full. |
| `{"op":"settle","id":I}` | `{"id":I,"boot_id":…,"epoch":E,"status":S,"input_released":bool,"queue_empty":bool}` | Reports status (`queued`, `injecting`, `completed`, `rejected`, `fenced`, `failed`). Only `completed` with `input_released: true` certifies an effect. |

---

## Directory layout

- **`core/`** — Pure Kotlin, Android-free state machine tested on the JVM:
  - `FenceLedger`: monotonically tracks generations so fencing back to a retired value cannot revive an in-flight command; `queue_empty` is true only when nothing is queued *and* nothing is injecting.
  - `ProtocolHandler`: validates closed, bounded `tap`, `swipe`, and `key` shapes.
  - `PointerGesture` & `ClientLoop`: aborts gestures cleanly on the first refused DOWN/MOVE/UP event and isolates per-client I/O errors.
- **`app/`** — Android instrumentation package:
  - `HelperServer`: restricts abstract socket access to `shell` or `root` peers and enforces line-size limits.
  - `Injector`: sole event writer; checks fence state between events and releases held input on takeover.
- **`settings.gradle.kts`, `build.gradle.kts`** — Gradle build configuration (`compileSdk 35`, `minSdk 26`, AGP `8.7.3`).
