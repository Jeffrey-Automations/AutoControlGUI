========================================
MCP Server (Use AutoControl from Claude)
========================================

AutoControl includes a stdlib-only **Model Context Protocol (MCP)** server (JSON-RPC 2.0 over
**stdio** or **HTTP + SSE**) so Claude Desktop, Claude Code, Codex, or custom tool loops can drive
the host machine without extra runtime dependencies.

The default registry exposes **836 tools** (**817** canonical ``ac_*`` tools + **19** short aliases
such as ``click``, ``type``, ``screenshot``, ``find_text``, ``focus_window``), alongside MCP
resources, prompts, sampling, roots, logging, progress, cancellation, list-changed notifications,
and destructive-action elicitation.

Quick Start
===========

Command line (stdio)
--------------------

.. code-block:: shell

   je_auto_control_mcp
   # or
   python -m je_auto_control.utils.mcp_server

Useful inspection and startup flags:

.. code-block:: shell

   je_auto_control_mcp --list-tools                          # Dump tool catalog as JSON
   je_auto_control_mcp --list-tools --read-only              # List read-only tools only
   je_auto_control_mcp --list-resources                      # List resources
   je_auto_control_mcp --list-prompts                        # List prompts
   je_auto_control_mcp --read-only                           # Serve read-only tools only
   je_auto_control_mcp --tool-mode progressive               # Start with 5 discovery tools
   je_auto_control_mcp --tool-mode static --tool-profile ac_screen_size,ac_list_windows
   je_auto_control_mcp --fake-backend                        # In-memory backend for headless CI

Registering with Claude Desktop
-------------------------------

Add an entry under ``mcpServers`` in ``claude_desktop_config.json`` and restart Claude Desktop:

.. code-block:: json

   {
     "mcpServers": {
       "autocontrol": {
         "command": "je_auto_control_mcp"
       }
     }
   }

Registering with Claude Code
----------------------------

.. code-block:: shell

   claude mcp add autocontrol -- je_auto_control_mcp

Or add it to your project's ``.mcp.json``.

Starting Programmatically
-------------------------

.. code-block:: python

   import je_auto_control as ac
   from je_auto_control.utils.mcp_server import PluginWatcher

   # Default stdio server (blocks until stdin closes)
   ac.start_mcp_stdio_server()

   # Or custom registry with plugin hot-reload
   tools = ac.build_default_tool_registry(read_only=False, aliases=True)
   server = ac.MCPServer(tools=tools)
   watcher = PluginWatcher(server, "./plugins")
   watcher.start()
   server.serve_stdio()

Tool Catalogue & Semantics
==========================

Key tool groups (dump the complete live catalog with ``je_auto_control_mcp --list-tools``):

* **Mouse & keyboard:** ``ac_click_mouse``, ``ac_set_mouse_position``, ``ac_get_mouse_position``,
  ``ac_mouse_scroll``, ``ac_drag``, ``ac_type_text``, ``ac_press_key``, ``ac_hotkey``,
  ``ac_send_mouse_to_window``, ``ac_send_key_to_window``.
* **Screen, image & OCR:** ``ac_screen_size``, ``ac_screenshot`` (base64 PNG + ``monitor_index``),
  ``ac_list_monitors``, ``ac_get_pixel``, ``ac_diff_screenshots``, ``ac_locate_image_center``,
  ``ac_locate_and_click``, ``ac_locate_text``, ``ac_click_text``, ``ac_wait_for_image``,
  ``ac_wait_for_pixel``.
* **Window management:** ``ac_list_windows``, ``ac_focus_window``, ``ac_wait_for_window``,
  ``ac_close_window``, ``ac_window_move``, ``ac_window_minimize``, ``ac_window_maximize``,
  ``ac_window_restore`` (returns handle on acceptance, ``isError: true`` on backend refusal).
* **Semantic & background desktop:** ``ac_a11y_*``, ``ac_vlm_*``, ``ac_background_desktop_*``,
  ``ac_background_regression``.
* **Clipboard, processes, shell & recording:** ``ac_get/set_clipboard*``, ``ac_launch_process``,
  ``ac_list_processes``, ``ac_kill_process``, ``ac_shell``, ``ac_record_*``, ``ac_screen_record_*``.
* **Executor, journals & history:** ``ac_execute_actions``, ``ac_execute_action_file``,
  ``ac_stop_execution``, ``ac_list_executions``, ``ac_journal_capture``, ``ac_journal_read``,
  ``ac_list_run_history``.
* **Scheduler, triggers, hotkeys & remote desktop:** ``ac_scheduler_*``, ``ac_trigger_*``,
  ``ac_hotkey_*``, ``ac_remote_host_*``, ``ac_remote_viewer_*``.

Tool annotations, validation & cancellation
-------------------------------------------

* Every tool carries MCP ``annotations`` (``readOnlyHint``, ``destructiveHint``, ``idempotentHint``,
  ``openWorldHint``).
* Schema validation errors and runtime exceptions return a tool execution result with
  ``isError: true`` so the model can self-correct; unknown tools or malformed JSON-RPC return
  protocol errors (``-32602`` / ``-32600``).
* Every ``tools/call`` runs as a stoppable run (``mcp-…``). ``notifications/cancelled`` (answered
  with ``-32800``) or ``ac_stop_execution`` halts action lists between steps, wakes polling/gesture
  sleeps, terminates ``ac_shell`` process trees, closes active HTTP sockets, and stops waiting on
  slow image/OCR/VLM/accessibility calls. Over HTTP with revision 2026-07-28, closing the connection
  cancels the call.

Resources, Prompts & Sampling
=============================

* **Resources:**

  * ``autocontrol://files/<name>`` — Plain ``*.json`` action files in the workspace root (follows
    ``roots/list``; blocks path traversal and non-JSON files).
  * ``autocontrol://history`` — Recent run-history snapshot (requires ``read_data`` under RBAC).
  * ``autocontrol://commands`` — Full ``AC_*`` command catalog (``read_screen``).
  * ``autocontrol://screen/live`` — Base64 PNG live screen feed (supports ``resources/subscribe``).

* **Resource subscriptions:** Over stdio, updates push directly to the peer. Over HTTP,
  ``resources/subscribe`` binds to ``Mcp-Session-Id`` and delivers ``notifications/resources/updated``
  on the session's standing ``GET`` SSE stream (refused with ``-32600`` without a session).
  Stateless ``2026-07-28`` clients use ``subscriptions/listen``.
* **Prompts:** ``automate_ui_task``, ``record_and_generalize``, ``compare_screenshots``,
  ``find_widget``, ``explain_action_file``.
* **Sampling & logging:** Tools can invoke ``server.request_sampling(messages, ...)``; project logs
  forward as ``notifications/message`` (respecting ``logging/setLevel`` or per-request
  ``io.modelcontextprotocol/logLevel`` in stateless mode).

HTTP Transport (SSE, Auth, TLS & Sessions)
==========================================

.. code-block:: python

   import ssl
   import je_auto_control as ac

   ssl_context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
   ssl_context.load_cert_chain("server.crt", "server.key")

   server = ac.start_mcp_http_server(
       host="127.0.0.1",
       port=9940,
       auth_token="hunter2",   # or JE_AUTOCONTROL_MCP_TOKEN
       ssl_context=ssl_context,
   )

* ``POST /mcp`` returns ``application/json`` (or streams SSE progress + final result when
  ``Accept: text/event-stream``). Missing/invalid bearer tokens return HTTP ``401`` with
  ``WWW-Authenticate: Bearer`` (constant-time compare).
* Non-loopback browser ``Origin`` headers and DNS-rebinding ``Host`` headers receive HTTP ``403``
  unless explicitly allow-listed in ``JE_AUTOCONTROL_MCP_ALLOWED_ORIGINS``.

Sessions
--------

Handshake-era clients (``2024-11-05`` through ``2025-11-25``) receive an ``Mcp-Session-Id`` header
from ``initialize``:

* ``GET /mcp`` (``Accept: text/event-stream`` + ``Mcp-Session-Id``) opens the standing server stream
  for progress, list-changed notifications, resource updates, and elicitation prompts (one per
  session; second ``GET`` returns ``409``).
* ``DELETE /mcp`` terminates the session and releases its subscriptions. Unknown/expired IDs return
  ``404``; sessions expire after 10 minutes idle (max 128 sessions). Under RBAC, sessions belong to
  the initializing user (another user receives ``403``).

Stateless requests (2026-07-28)
-------------------------------

Requests carrying ``io.modelcontextprotocol/protocolVersion`` in ``params._meta`` (or
``MCP-Protocol-Version: 2026-07-28`` over HTTP) are served statelessly without ``initialize`` or
``Mcp-Session-Id``:

* Requires ``io.modelcontextprotocol/clientCapabilities`` (optional ``clientInfo`` and ``logLevel``).
* Supports ``server/discover``, ``tools/list``, ``tools/call``, ``resources/list``,
  ``resources/read``, ``prompts/list``, ``prompts/get``, and ``subscriptions/listen`` (SSE).
* Over HTTP, ``MCP-Protocol-Version``, ``Mcp-Method``, and ``Mcp-Name`` (for tool/prompt/resource
  reads) must match the request body (``400`` / ``-32020`` on mismatch).

Tool Modes: Full, Progressive, Static
=====================================

* ``full`` *(default)* — Lists every permitted tool.
* ``progressive`` — Starts with 5 discovery tools and enables tools per session on demand.
* ``static`` — Fixed profile configured via ``--tool-profile`` or
  ``JE_AUTOCONTROL_MCP_TOOL_PROFILE``.

See :doc:`../ai_agents/ai_agents_doc` for discovery APIs and benchmark figures.

Security Controls
=================

Read-only mode & RBAC
---------------------

* **Read-only mode (``--read-only`` / ``JE_AUTOCONTROL_MCP_READONLY=1``):** Drops every non-read-only
  tool (including later plugin registrations that do not declare ``mcp_read_only = True``), rejects
  capture artifacts and VLM branches, and never takes automatic error screenshots.
* **Opt-in RBAC (``JE_AUTOCONTROL_RBAC_USERS``):** Authenticates per-user bearer tokens instead of a
  shared token. ``readOnlyHint`` alone never grants ``viewer`` access: live screen/pure-parsing tools
  use ``read_screen``; stored files, jobs, diagnostics, and device inventories require ``read_data``;
  sensitive reads (clipboard, history, local documents/SQL/dotenv, VLM, reference resolution) and
  actions require ``drive_input``; host/user admin tools require ``manage_hosts`` / ``manage_users``.
  Stored voice commands and macros enforce both registrant and caller capabilities at dispatch.

Path & environment confinement
------------------------------

Set ``JE_AUTOCONTROL_MCP_PATH_ROOTS`` (OS-separated directories) and/or
``JE_AUTOCONTROL_MCP_PATH_ROOTS_FROM_CLIENT=1`` to confine every ``format: "path"`` and path-like
``format: "path-or-other"`` argument via ``os.path.realpath`` (including nested DAG/suite/assertion
paths). Set ``JE_AUTOCONTROL_MCP_ENV_REF_ALLOW`` (comma-separated ``fnmatch`` patterns) to limit
which ``env://`` variables ``ac_resolve_ref`` may read. Do not expose ``ac_shell``,
``ac_launch_process``, or ``ac_execute_actions`` to clients you intend to keep confined.

Confirmation prompts (elicitation)
----------------------------------

Set ``JE_AUTOCONTROL_MCP_CONFIRM_DESTRUCTIVE=1`` to require client confirmation before destructive
tools run:

* Over **stdio** or **HTTP sessions** (with an open SSE stream), the server sends
  ``elicitation/create`` and waits for the client's response.
* For **stateless 2026-07-28** requests, the first call returns ``resultType: "input_required"``
  with a signed, single-use ``requestState`` (5-minute TTL) that the client echoes back with
  ``inputResponses["confirm"]``.

.. warning::

   On HTTP sessions without an open SSE stream, or handshake-era clients that never advertised
   ``elicitation``, destructive tools run unprompted with a logged warning. Rely on loopback binding,
   bearer/RBAC tokens, and ``JE_AUTOCONTROL_MCP_READONLY`` as hard boundaries.

Audit log, error screenshots & rate limiting
--------------------------------------------

* **Audit log (off by default):** Set ``JE_AUTOCONTROL_MCP_AUDIT=/path/to/audit.jsonl`` to record
  every ``tools/call`` with secret arguments redacted at any depth.
* **Auto-screenshot on error:** Set ``JE_AUTOCONTROL_MCP_ERROR_SHOTS=/path/to/dir`` to capture a
  forensic PNG when a writable tool fails.
* **Rate limiting:** Pass ``RateLimiter(rate_per_sec=20.0, capacity=40)`` to ``MCPServer``
  (returns ``-32000`` when exceeded).

Plugin hot-reload
=================

Drop ``*.py`` files exposing top-level ``AC_*`` callables into a watched folder:

.. code-block:: python

   import je_auto_control as ac
   from je_auto_control.utils.mcp_server import PluginWatcher

   server = ac.MCPServer()
   watcher = PluginWatcher(server, directory="./plugins", poll_seconds=2.0)
   watcher.start()

Changes emit ``notifications/tools/list_changed``. Plugin tools default to mutating; a plugin author
may explicitly mark a callable read-only by setting ``AC_my_query.mcp_read_only = True`` (boolean
``True`` only; trusted, not sandboxed—review plugins carefully before exposing them on read-only
servers).

CI Smoke Tests (Fake Backend)
=============================

Run every MCP tool in headless CI without a display server using the in-memory fake backend:

.. code-block:: shell

   JE_AUTOCONTROL_FAKE_BACKEND=1 python -m je_auto_control.utils.mcp_server
