# Completion Verification and Evidence Handoffs

[README](../../../README.md) · [Documentation](../../README.md)

This guide explains how AutoControl's managed agent runtime verifies task completion when a task stops early, when its original authorization expires, or when a separate caller holds the recovery evidence.

> **Core rule:** Evidence handoffs and read-only completion tasks **never replay desktop input**, **never launch new action helpers**, and **never transfer task ownership or input permissions**. They only project bounded, independently verified proof (IDs, digests, and verification status).

---

## 1. Local DAG evidence handoffs

When a local DAG node stops and a different caller executes its recovery child, that caller can explicitly hand off completion proof back to the original DAG without sharing ordinary task access.

### Workflow

1. **Review:** Call `manage_agent_recovery("review_handoff", {"task_id": "<final-evidence-id>", "batch_id": "<batch>", "node_id": "<node>"})`. The service derives the recipient from the real original DAG admission and returns a `handoff_review` token.
2. **Create:** An authorized manager calls `manage_agent_recovery("create_handoff", ...)` with the same IDs, `"review": "<handoff_review>"`, and a non-empty `"note"`.
3. **Adopt in DAG continuation:** Include `"handoff_id"` alongside `node_id`, `action`, and `task_id` in `review_continuation`, then explicitly approve and start the continuation.
4. **Inspect or revoke:** Use `get_handoff` / `revoke_handoff` (by `handoff_id`) and `list_handoffs` (by `batch_id` + `node_id`).

### Guarantees
- Supports up to **16 real recovery links**, including a privately admitted permanent read-only verifier.
- Revalidates owners, admitting reviewers, issuing-session root witnesses, consumer ceilings, scope, effect snapshots, completion, and input retirement at issuance, approval, start, and dependency checks.
- Grants expire no later than the earliest retained terminal witness's **30-day** deadline; revoked IDs never reactivate.
- Returned payloads contain only bounded IDs, hashes, and status (no private task arguments, captures, or user-store paths).

---

## 2. Renewing read-only completion authorization

If a stopped task's original origin path references have expired or become unavailable, you can explicitly authorize a **permanently read-only** completion check under current, equal-or-narrower roots:

1. **Review:** Call `manage_agent_recovery("review_completion_authorization", {"task_id": "<source-id>"})`. Inspect the server-derived `verification_spec` and the retained/replaced/current origin context.
2. **Create:** Call `manage_agent_recovery("create_authorized_completion", ...)` with `task_id`, the returned `snapshot`, `authorization_review`, and a non-empty `note` (add `ownership_review` when using `owner_policy="source_owner"`). Callers cannot supply a custom `verification_spec`.

### Rules & limits
- The child task is **permanently read-only**—it verifies current criteria against confirmed original effects without sending input, replaying actions, restoring captures, or altering old witnesses.
- New roots are the **intersection** of the original ceiling, prior reader ceiling, and current session. Changed source/effect evidence is refused.
- Both admission and final completion recheck live authority inside their SQLite write transaction and roll back on changes.
- A retired successful reader can be explicitly renewed again, preserving its narrower ceiling and inherited restrictions.
- Recording a skill draft with `completion_task_id` uses the approved restricted scope and original semantic actions, but the draft still requires its own fresh validation trial.

---

## 3. Handing off evidence from a renewed reader

The same `review_handoff` / `create_handoff` operations support transferring proof from a privately renewed read-only reader back to its original local DAG:

- Select the renewed reader's `task_id` and the original `batch_id` / `node_id`. The preview includes `evidence.completion_authorization` (completion task/review ID, bound review digest, approved-root count, and origin IDs—omitting store paths, arguments, and captures).
- The grant uses the exact already-verified reader roots; changing the intersection requires a new review and verification run.
- Up to **16 recovery links** may combine reviewed executable successors and private readers; every link's snapshot, admission, and authority remain bound in one SQLite write transaction.
- After an origin expires, historical `get`/`list`/`revoke` remain readable for audit, but supply no live completion or input grant.

---

## 4. Standalone (non-DAG) task evidence handoffs

The five handoff operations also support standalone source tasks by passing `source_task` instead of `batch_id` + `node_id` (the two forms are mutually exclusive):

| Operation | Key parameters |
|---|---|
| `review_handoff` | `source_task`, final evidence `task_id` |
| `create_handoff` | Same IDs + `"review": <handoff_review>` + non-empty `note` |
| `list_handoffs` | `source_task` |
| `get_handoff` / `revoke_handoff` | `handoff_id` |

### Using a task handoff with managed skills
Pass `handoff_id` explicitly into existing skill operations:
- **`record` + `completion_task_id`:** Creates a draft from confirmed original semantic actions (still requires its own fresh validation trial).
- **`accept` + `completion_task_id`:** Publishes an approved candidate while preserving the original validation trial ID.
- **`review_execution` / `accept` + `execution_task_id` (+ optional `completion_task_id`):** Verifies the complete original semantic action plan across real execution links plus optional separate read-only completion evidence. A reader never substitutes for an execution task or validation trial.

---

## Surfaces, templates & current scope

- **Shared surfaces:** Python (`manage_agent_recovery`), `AC_agent_task_recovery`, MCP, authenticated REST, CLI, Script Builder, and the Agent Tasks **Handoffs** / **Recovery** GUI pages (GUI Actions prepare editable JSON requests without automatically dispatching consent or publication).
- **Editable templates under `examples/`:**
  - Local DAG handoffs: `agent_handoff_*.json` (5 files)
  - Completion renewal: `agent_completion_authorization_review.json`, `agent_completion_authorization_create.json`
  - Standalone task & skill handoffs: `agent_task_handoff_review.json`, `agent_task_handoff_create.json`, `agent_skill_recording_handoff.json`, `agent_skill_completion_handoff.json`, `agent_skill_execution_handoff_review.json`, `agent_skill_execution_handoff_accept.json`
- **REST static assets:** Installed wheels/sdists bundle the REST Dashboard and Swagger HTML/CSS/JS assets under the same localhost auth rules; serving static pages grants no task or desktop input authority.
- **Open items:** Cross-host handoffs, remote readers, real-device/browser/desktop native acceptance, and 24-hour soak testing remain tracked in [Progress.md](../../../Progress.md).
