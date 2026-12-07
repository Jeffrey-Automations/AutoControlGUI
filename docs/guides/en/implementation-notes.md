# Historical Implementation Notes

[README](../../../README.md) · [Documentation](../../README.md)

This archive preserves detailed subsystem implementation notes migrated out of `README.md` during documentation cleanups. Entries describe engineering milestones and internal invariants across development stages—they are **not** a live acceptance checklist.

For current status and authoritative references, see:
- **Open items & pending native acceptance:** [Progress.md](../../../Progress.md)
- **Chronological change log:** [docs/updates/](../../updates/README.md)
- **Current user-facing specs:** [Managed agent tasks](../../AGENT_TASKS.md), [Capability matrix](../../CAPABILITY_MATRIX.md), [API lifecycle](../../API_LIFECYCLE.md), [Process-memory contract](../../process_memory_contract.md), [Media retirement contract](../../media_retirement_contract.md)

---

## 1. Cross-host transfers & portable evidence

- **Unified transfer surface:** `manage_agent_transfer(operation, request)`, `AC_agent_transfer`, `ac_agent_transfer`, authenticated `POST /agent/transfer`, CLI `agent-task transfer`, Script Builder, and the GUI **Transfers** page share export, import, and portable-evidence operations. Review calls return an approval token; creation requires that token, the original request key, and an explicit note.
- **Coordinator-routed management:** Registered source operations (`review`/`create`/`get`/`list`/`revoke`) route through coordinator-owned opaque reviews binding local caller, host fingerprint, peer review, manifest digest, and key (capped at 128 pending reviews and 128 retained routes). Approved intent commits before forwarding so lost replies or coordinator restarts safely retry the same grant; local principal/origin headers never cross the host boundary.
- **Source export isolation:** Exports exclude runtime/transfer databases, user stores, service connection files, and owned evidence caches before reading selected output bytes. Wire requests are capped at 1 MiB, chunks at 256 KiB (canonical base64), and artifact expiry is pinned to `source.updated + 30 days`.
- **Destination import lifecycle:** Destinations resolve sources from their own host book, support resumable verified chunk staging journaled by filesystem identity, recheck the full file list and SHA-256 digests before accepting publication (leaving mismatches in `requires_review` without overwriting user edits), and retain staging capacity until producer retirement and cleanup succeed.
- **Portable evidence grants:** `review_evidence` / `create_evidence` / `get_evidence` / `revoke_evidence` / `list_evidence` issue `evidence_only=true` / `input_authorized=false` proofs usable by coordinator DAG continuation and source-host skill operations (`handoff_id`).
- **Status:** Verified by controlled two-host and three-host separate-process tests; full fault matrix and production deployment remain tracked in `Progress.md`.

---

## 2. Managed DAG batches & recovery lineage

- **Durable batch identity:** `manage_agent_dag` (`register`/`get`/`list`/`begin`/`claim`/`record`/`finish`/`inspect`, plus `pause_batch`, `review_continuation`, `approve_continuation`, `start_continuation`, `validate_node`, `run_background`, `local_task`) pins canonical graph topology, node contracts, host configs, and `max_parallel` (1–64). Claims commit before destination contact; dependants advance only on exact matched spec, `completion_contract=1`, and confirmed input retirement.
- **Background & caller-bound runs:** Caller-driven bound runs use `AgentRuntimeClient.bound()` to pin loopback service path, endpoint, credential fingerprint, and generation. Service-owned background batches run through `WorkQueue` (4 workers, 64 pending deliveries); restarts fence old attempts into `waiting_review` without replaying unknown deliveries.
- **Local admission & source-owner recovery:** Local DAG nodes admit via closed `local_task` transport under original ownership with actual actor recorded atomically. Recovery operations support `owner_policy="source_owner"` with an `ownership_review` token so recovered children stay visible to original owners while auditing the actual reviewer.
- **Read-only completion & authority renewal:** Stopped tasks with confirmed effects can create a permanently read-only verification child (`preview_completion` / `create_completion`), renew expired origin ceilings (`review_authorization` / `create_authorized` across tasks, skills, and triggers), or hand off bounded proof back to a DAG or standalone source task.
- **Retention & control admission:** `prune_agent_tasks()` and hourly maintenance collect expired unused/settled batches (capped at 1,000 per sweep) while protecting active/review batches and recovery lineages. HTTP pause/cancel/stop-all/shutdown routes use a separate per-IP token bucket (120 req/min, burst 30) so status polling cannot starve emergency stops.

---

## 3. Managed browser, desktop & mobile targets

- **Managed browser (`kind: browser`):** Delegates exclusively to the owned `je_web_runner` SDK (`ManagedBrowserSession.contract_version == 1`, complete readback up to 8,000 UTF-16 code units). Profiles pin `settings.allowed_origins` and optional host-reviewed `settings.helper_python` (run with `-I`); `manage_agent_target("probe", ...)` validates Python dependencies in an isolated helper without launching a browser.
- **Browser actions, transfers & retained completion:** Exposes `AC_browser_navigate/click/fill/select/check/read/wait/link/download/upload` (4 MiB checked uploads, 16 MiB atomic downloads with SHA-256 manifests) and pinned `browser` completion clauses (`text`, `value`, `visible`, `url`). Stopped browser tasks with confirmed effects can freeze SDK input/network and retain up to 16 read-only contexts for up to 300 s for post-stop completion verification (`examples/agent_browser_retained_completion.py`). Browser profiles may also declare up to 64 `semantic_fields` and automatically withhold `data-secret` page text.
- **Context-continuity fence:** Finite desktop and browser skills require their original live helper context; after pause, cleanup, helper exit, or restart, continuation enters human review rather than replaying a prefix onto an unknown form state. Tasks can declare `resume_conditions` (`screen`, `browser`, or `file_*`) that must pass before the first action.
- **Android & iOS internal adapters:** `AndroidRemoteAdapter` pairs loopback ADB sessions with `AndroidCommandLease`, single-pass focus extraction, input-window/keyguard verification, and the device-side helper (`HelperControlProvider`, `android` profile kind with `AC_android_tap/swipe/key`). `IosRemoteAdapter` wraps WebDriverAgent behind a required provider; iOS Simulators use `use_ios_simulator(udid)` / `list_ios_simulators()` via `xcrun simctl`. Real-device hardware acceptance remains pending.

---

## 4. Evidence caches, presence & observation fixtures

- **Database-owned evidence caches (`.agent-evidence-cache/`):** Binds canonical database path and persistent DB identity; restored databases at new paths create fresh owned segments (`artifact_cache_state = owned | historical`) without touching historical files. Always compare exact source/artifact hashes before upgrade or rollback (see `docs/superpowers/plans/2026-11-01-deployment-rollback.md`).
- **Presence & input leases:**
  - Windows persistent presence uses a lazy runtime-owned source checking active console/WTS session state with a 0.25 s watchdog and negative-only takeover pause.
  - Linux (`LinuxListener` / `LinuxChannel` with kernel `pidfd`) and macOS (per-user Unix stream socket + audit token + `kqueue` exit watch) provide internal presence transports; X11 uses XInput2 + `logind`, Wayland reads physical `evdev` devices directly (refusing non-`ydotoold` virtual input remappers), and macOS uses a listen-only session event tap.
- **Observed-point actions & human review gates:** Managed click/move/press actions accept observation-local `element_index` or `image_point` references validated against fresh frames and redacted geometry (`AgentObservationStale` on mismatch). `AgentHumanReview` pauses into `waiting_user` on unsaved-document indicators or unknown dialogs.
- **Idle worker polling & lease maintenance:** Idle `WorkQueue` polls avoid taking a SQLite write lock when empty; lease expiry/revocation binds atomically to the exact input owner and generation so delayed watchers cannot cancel a newer lease.
- **Process-memory, UIA & service fixtures:** Internal reviewed observation seams (`fixture`, `uia_fixture`, and `service` profiles) bind pinned local-drive configs/images (refusing UNC/pipe/device paths and world-writable directories), emit version-3 multi-source `ObservationReport` payloads, and use Windows NT upcase folding for SCM service locks. Full details live in [docs/process_memory_contract.md](../../process_memory_contract.md).
