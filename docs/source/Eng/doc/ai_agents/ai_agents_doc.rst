==========================
AI Agents and Computer Use
==========================

**AutoControl** is an open-source, cross-platform computer-use and GUI automation framework
designed for AI agents. Use it whenever an agent must operate a real desktop interface—native
applications, browsers, remote desktops, or mobile devices—instead of only a web DOM or REST API.

Recommended Agent Loop
======================

#. **Observe** the current screen or accessibility tree.
#. **Identify** the target via accessibility, OCR, image matching, or VLM.
#. **Act** with the smallest required input.
#. **Wait** for the UI to settle.
#. **Verify** the expected post-condition independently.
#. **Recover** using an alternate locator or explicit review if state diverged.

MCP for AI Agents
=================

Install AutoControl and launch the stdio MCP server:

.. code-block:: bash

   pip install je_auto_control
   je_auto_control_mcp

Common modes:

.. code-block:: bash

   je_auto_control_mcp --read-only                # Inspection-only clients
   JE_AUTOCONTROL_MCP_ALIASES=0 je_auto_control_mcp   # Canonical ac_* names only
   je_auto_control_mcp --tool-mode progressive    # Start with 5 discovery tools (~99% smaller)

Example stdio MCP client configuration:

.. code-block:: json

   {
     "mcpServers": {
       "autocontrol": {
         "command": "je_auto_control_mcp"
       }
     }
   }

For **OpenAI Chat Completions**, export a focused allow-list instead of the full catalog:

.. code-block:: python

   from je_auto_control.utils.tool_use_schema import export_openai_tools

   tools = export_openai_tools(only=[
       "AC_screenshot",
       "AC_click_mouse",
       "AC_write",
       "AC_hotkey",
       "AC_click_text",
   ])

See ``examples/05_agent_loop.py`` for a runnable closed-loop Python agent example and
:doc:`../mcp_server/mcp_server_doc` for full MCP transport, RBAC, and session details.

MCP Tool Discovery & Session Availability
=========================================

To keep prompt sizes small, clients can inspect tool metadata on demand without executing tools:

* **Discovery APIs & CLI:** ``search_mcp_tools(query, limit=10)`` and ``get_mcp_tool_schema(name)``
  (CLI: ``je_auto_control_mcp --search-tools document --limit 5`` or
  ``--tool-schema ac_mcp_tool_search``; also in **Diagnostics → Actions**).
* **Progressive mode (``--tool-mode progressive``):** Starts each session with 5 discovery tools
  (``ac_mcp_tool_search``, ``ac_mcp_tool_schema``, ``ac_mcp_tools_enable``, ``ac_mcp_tools_disable``,
  ``ac_mcp_tools_state``), cutting initial ``tools/list`` payload bytes by 99.43%
  (measured: 358,029 B → 2,029 B in ``docs/benchmarks/mcp-discovery-2026-10-24.json``).
* **Static profile (``--tool-mode static --tool-profile ...``):** Fixed minimal tool set for
  clients that do not refresh ``tools/list`` (or via ``JE_AUTOCONTROL_MCP_TOOL_PROFILE`` /
  ``MCPServer.configure_tool_disclosure(...)``). Preview flags with ``plan_mcp_tool_profile(...)``.

Managed Agent Tasks (Experimental)
==================================

The managed task runtime provides a policy-enforced **submit → observe → act → finish** lifecycle
shared by external MCP/REST clients, deterministic recorded skills, and configured local Ollama
models (``OLLAMA_NO_CLOUD=1``; loopback only, no auto-download or external fallback).

Start and inspect the local service explicitly:

.. code-block:: bash

   je_auto_control agent-task start
   je_auto_control agent-task status
   je_auto_control agent-task readiness
   je_auto_control agent-task stop

Key capabilities:

* **Strict scope & verification:** Tasks pin ``allowed_tools``, ``roots``, ``apps``, ``budget``,
  and ``success_criteria`` (``result_equals``, ``file_*``, ``screen``, ``browser``,
  ``actions_complete``, ``semantic``, ``service_state``). Model stop text never proves completion.
  Tasks can also declare ``resume_conditions`` that a fresh observation must satisfy before the
  first action.
* **Reviewable workflows (``draft_agent_workflow``):** Compile ``download_archive``, ``batch_form``,
  ``transfer``, and ``workspace`` templates into immutable specs for review before submission
  (supports desktop ``local-files`` and managed ``browser`` backends).
* **Observation-local actions:** Click/move/press actions accept ``element_index`` or
  ``image_point`` references resolved against fresh redacted frames (``AgentObservationStale`` on
  drift).
* **Human takeover & crash recovery:** Windows shared-desktop tasks require 60 s of unlocked
  inactivity and pause immediately on physical input; crash witnesses block new owners until
  explicit ``recover_agent_target(target, note)`` recovery. Uncertain attempts require explicit
  ``reconcile_agent_task`` review rather than blind replay.
* **Host target profiles (``manage_agent_target``):** Immutable admin-registered ``desktop``,
  ``file``, ``browser`` (``je_web_runner`` SDK contract v1, exact ``allowed_origins``, optional
  ``-I`` ``helper_python`` + dependency ``probe``), ``android`` (device-side helper),
  ``background_desktop`` (one program on a hidden desktop of its own, several side by side:
  see :doc:`../background_desktop/background_desktop_doc`), and internal
  observation profiles (``fixture``, ``uia_fixture``, ``service``).
* **Recorded skills & triggers:** Audited skill lifecycle (``record`` → ``preview`` → ``validate``
  → ``accept`` → ``run`` → ``repair``, plus ``review_execution`` and ``review_authorization``) and
  deduplicated ``interval`` / ``cron`` / ``file`` / ``event`` triggers (``manage_agent_trigger``).

Managed DAG Batches, Recovery & Transfers
=========================================

* **Managed DAG batches:** Register and run durable all-managed graphs with ``manage_agent_dag``
  and ``run_dag(..., batch_id=..., recovery=...)``, inspect interrupted runs with
  ``inspect_agent_dag`` / ``lookup_agent_task``, and pause/continue with actor-bound review. See
  :doc:`agent_dag_batches_doc`.
* **Reviewed recovery & read-only completion:** Create reviewed successors (``preview`` / ``create``),
  renew expired origin ceilings (``review_authorization`` / ``create_authorized``), or verify
  confirmed effects with a permanently read-only helper (``preview_completion`` /
  ``create_completion``, ``review_completion_authorization`` / ``create_authorized_completion``). See
  :doc:`agent_recovery_doc`.
* **Evidence handoffs & cross-host transfers:** Transfer bounded, revocable completion proofs
  (``review_handoff`` / ``create_handoff``) for local DAGs or standalone tasks, or manage reviewed
  cross-host file/evidence exports and imports via ``manage_agent_transfer``. Full details live in
  ``docs/AGENT_TASKS.md`` and ``docs/guides/en/evidence.md``.

.. toctree::
   :maxdepth: 1

   agent_dag_batches_doc
   agent_recovery_doc

Background Desktop & Regression Runs
====================================

For testing desktop applications unseen without waiting for user idle time—including filmed
multi-window runs driven by ``claude -p``, ``codex exec``, ``agy -p``, API backends, or replayed
trajectories—see :doc:`../background_desktop/background_desktop_doc`.

Security Guidelines
===================

An AI-controlled GUI process has direct control over the host session:

* Bind servers to ``127.0.0.1`` unless remote exposure is intentional and authenticated.
* Use ``--read-only`` for inspection-only clients and explicit tool allow-lists for models.
* Do not expose shell, process-launch, or package-loading tools to untrusted models.
* Enable RBAC (``JE_AUTOCONTROL_RBAC_USERS``), MCP path roots (``JE_AUTOCONTROL_MCP_PATH_ROOTS``),
  audit logs, rate limiting, and confirmation prompts in shared or production environments.
* Single-command dispatch (``executor.execute_one`` / ``run_tool_call``) enforces the same
  authorization, variable interpolation, cancellation, and journal capture as full action lists.
