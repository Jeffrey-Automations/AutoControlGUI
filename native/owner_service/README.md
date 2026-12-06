# Linux Owner Service

An optional, administrator-installed root service that isolates AutoControl's display-free Linux helper processes inside dedicated **cgroup v2** trees.

When enabled, every helper and all of its descendants live in one cgroup that the helper's UID cannot escape. Closing a helper's channel kills the entire cgroup tree—even children that double-forked or called `setsid()`—and crashes are automatically reclaimed when the guardian restarts.

## When it is used

- **Opt-in only:** The Python package never builds, installs, or starts this service. Without `/etc/je_auto_control/owner_service.json`, helpers run as ordinary local processes.
- **Display-free helpers only:** Protected helpers run with unique UIDs/GIDs and an empty environment, so they cannot access X11 or Wayland. Desktop and browser helpers continue running locally; dependency probes and remote-device helpers use the owner service.
- **Check host mode:** Call `agent_runtime_status()` and inspect `helper_containment`.

---

## Current status

- Verified as root on one disposable WSL host (Fedora 44, Linux 6.18).
- **Production gate closed by default:** Standard `build.sh` builds refuse protected launches until a reviewed release opens the gate in `native_owner.c` (only `NO_PROTECTED_ACCEPTANCE` test builds open it).
- Remaining review findings are tracked in `Progress.md`.

---

## Security & containment model

### Process, identity & seccomp isolation
- **Per-helper UID/GID:** Each live helper gets its own unshared UID/GID drawn from a 128-ID policy range (4 slices of 32 IDs; no `/etc/passwd` entries needed), preventing helpers from `ptrace`-ing or signaling each other. Ranges must be `>= 1000`, unused on the host, and disjoint from system/client/service IDs.
- **Minimal service capabilities:** The service retains only `CAP_SETUID`, `CAP_SETGID`, and `CAP_SETPCAP` with `SECBIT_NOROOT`, `no_new_privs`, and an inherited **seccomp** filter (x86-64 and arm64) that restricts `setresuid`/`setresgid` to the manifest's payload range, blocks `setgroups`/user namespaces (`clone3` → `ENOSYS`), disables kernel keyrings, blocks `openat2`/`io_uring`, and prevents setting SUID/SGID bits.
- **Pidfd authentication:** Packets are authenticated via kernel `pidfd` rather than spoofable `SCM_CREDENTIALS`. Nested-capable payloads reach the guardian via POSIX ACLs on `/run`.
- **Resource & cgroup caps:** Helpers start with `umask 077` and core limit `0`. The guardian verifies every cgroup directory from the mount down is un-delegated and enforces per-helper, per-epoch (`records`), and subtree PID/memory caps (`subtree_pids_max`, `subtree_memory_max`).

### Epochs, leases & rollovers
- Clients renew leases in the background (`OP_RENEW`) up to `lease_max_age_ns`.
- When an epoch exhausts its quota or record slots, idle epochs drain and roll over immediately; epochs with active leases retire alongside up to **3** concurrent retiring epochs while new clients receive a fresh epoch (turning away excess opens with `AgentControlBusy`).
- Connections without an open lease hold a spent epoch for at most 5 seconds, and per-account handoffs are capped at 32 connections/second.

### Mount/IPC namespaces & post-epoch purging
- Each epoch runs in private **mount** and **IPC** namespaces, overlaying fresh `tmpfs` mounts over `/tmp`, `/var/tmp`, `/dev/shm`, `/run/lock`, `/var/crash`, and any manifest `purge_roots` (mirroring host `noexec`/`nosymfollow`/`ro` flags and counting pages against the epoch memory cap).
- Manifests are rejected if the listener, service binary, or any policy executable/working-dir/path argument lies inside a purge root (only `TMPDIR`/`TMP`/`TEMP` may point to a purge root).
- After an epoch ends, a child process in a slave mount namespace purges payload-owned files, POSIX message queues (via the mount API), and SysV IPC objects before recycling the UID slice. Stubborn/deep payload directories are quarantined inode-safely on the same filesystem, foreign mounts (such as FUSE) are safely detached inside the purge namespace without crossing mounts (`RESOLVE_NO_XDEV`), and stalled purges are killed and retried with exponential backoff.

---

## Components

| Path | Role |
|---|---|
| `src/guardian_*.c`, `guardian.h` | Root guardian: durable epoch journal, cgroup delegation, client account/namespace verification, service supervision, and crash recovery. |
| `src/service_*.c`, `native_service.*` | Unprivileged service (`CAP_SETUID`/`SETGID`/`SETPCAP` only): pidfd packet auth, leases, helper launch, and I/O relay. |
| `src/native_owner*.c`, `native_launch_linux.c`, `native_relay_linux.c` | Core per-helper record, worker thread, cgroup, and descriptor manager. |
| `config/owner_manifest.example.c` | Compiled-in policy manifest template (accounts, namespaces, helper programs, paths). |
| `build.sh` | Compiles `owner_guardian` and `owner_service` against a manifest. |
| `tests/run_checks.py` | Unprivileged build and unit test runner (any Linux host). |
| `tests/purge_*` | Purge stall-watch, purge-root validation, and fault-path acceptance tests. |
| `tests/protected_run.py` | Root acceptance suite for disposable test VMs (provisions & tears down test accounts/cgroups). |

---

## Host requirements

- **Kernel & libc:** Linux **6.13+** with cgroup v2, `pidfs` (`PIDFD_GET_INFO`, `SO_PASSPIDFD`, `cgroup.kill`), **glibc 2.42+**, and a C11 compiler.
- **Mount API / mqueue:** Guardian confinement must allow `fsopen` for POSIX message queues (otherwise `/dev/mqueue` must be mounted in the guardian's IPC namespace).
- **Logging:** Configure `journald` with `SplitMode=none` (or volatile storage) so recycled payload UIDs cannot read an earlier helper's `user-<uid>.journal`.
- **Core dumps:** `kernel.core_pattern` should be a file pattern or pipe to `systemd-coredump`/`apport` (unknown pipe/socket handlers log a startup warning).
- **World-writable directories:** Every directory helpers can write must be listed in `purge_roots` on a UID-preserving filesystem. On **WSL**, mount `/mnt/*` with `umask=022` (or disable automount) and note that WSL's `/wsl-capture-crash` handler is unrecognized.

---

## Administrator installation

1. **Create accounts & reserve IDs:** Create a dedicated service account (with its own primary group) and a socket group; add the client user to the socket group. Reserve 128 unused UIDs and matching GIDs (`>= 1000`) for helpers.
2. **Author the manifest:** Copy `config/owner_manifest.example.c` to `owner_manifest.c`, replace every `EDIT` value, and review carefully.
3. **Build & install binaries:** Run `./build.sh owner_manifest.c build/` and install `owner_guardian` and `owner_service` as root-owned, non-world-writable executables at the manifest paths.
4. **Prepare cgroups & state dir:** Create the root-owned `0755` cgroup subtree and root-only state directory; enable `pids` and `memory` in every ancestor's `cgroup.subtree_control`.
5. **Supervise `owner_guardian`:** Run as root under systemd (`Restart=on-failure`). Recreate `/run/je_auto_control` (`0755`, root-owned) and the cgroup subtree on every boot (e.g., via `tmpfiles.d` and `ExecStartPre=`).
6. **Write the client binding:** Create root-owned, read-only `/etc/je_auto_control/owner_service.json`:

```json
{
  "endpoint": "/run/je_auto_control/owner.sock",
  "policies": [
    {
      "argv": [
        "/usr/bin/python3", "-I", "-u", "-m",
        "je_auto_control.utils.agent_runtime.native_worker"
      ],
      "policy": 1
    }
  ]
}
```

---

## Verification

```sh
# Unprivileged checks (safe on any Linux build machine)
python3 tests/run_checks.py

# Root acceptance tests — DISPOSABLE TEST VM ONLY
sudo python3 -I tests/protected_run.py "$PWD" <repository-root>
sudo python3 -I tests/installed_host_acceptance.py "$PWD" <repository-root> <client-account>
```

> **Warning:** `protected_run.py` creates and deletes system accounts plus `/sys/fs/cgroup/autocontrol-test`, `/var/lib/autocontrol-test`, `/run/autocontrol-test`, and `/opt/autocontrol-test`. Run it only on a disposable test machine or VM.
