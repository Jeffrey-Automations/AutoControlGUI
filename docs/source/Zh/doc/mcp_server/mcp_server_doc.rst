==========================================
MCP 伺服器（從 Claude 等 AI 用戶端控制）
==========================================

AutoControl 內建零額外依賴的 **Model Context Protocol（MCP）** 伺服器（標準函式庫實作，支援
**stdio** 與 **HTTP + SSE** 的 JSON-RPC 2.0），讓 Claude Desktop、Claude Code、Codex 或自訂工具迴圈直接操作本機桌面。

預設工具表提供 **836 個工具** （ **817** 個標準 ``ac_*`` 工具 ＋ **19** 個簡短別名，例如
``click`` 、 ``type`` 、 ``screenshot`` 、 ``find_text`` 、 ``focus_window`` ），並完整支援 MCP
資源（Resources）、提示範本（Prompts）、取樣（Sampling）、根目錄（Roots）、日誌、進度回報、取消、清單變更通知與破壞性確認（Elicitation）。

快速開始
========

命令列啟動（stdio）
-------------------

.. code-block:: shell

   je_auto_control_mcp
   # 或
   python -m je_auto_control.utils.mcp_server

常用檢視與啟動參數：

.. code-block:: shell

   je_auto_control_mcp --list-tools                          # 以 JSON 印出工具清單
   je_auto_control_mcp --list-tools --read-only              # 僅列出唯讀工具
   je_auto_control_mcp --list-resources                      # 列出資源
   je_auto_control_mcp --list-prompts                        # 列出提示範本
   je_auto_control_mcp --read-only                           # 僅提供唯讀工具
   je_auto_control_mcp --tool-mode progressive               # 漸進揭露（初始 5 個工具）
   je_auto_control_mcp --tool-mode static --tool-profile ac_screen_size,ac_list_windows
   je_auto_control_mcp --fake-backend                        # 無顯示器 CI 記憶體假後端

註冊至 Claude Desktop
---------------------

編輯 ``claude_desktop_config.json`` 加入 ``mcpServers`` 後重啟 Claude Desktop：

.. code-block:: json

   {
     "mcpServers": {
       "autocontrol": {
         "command": "je_auto_control_mcp"
       }
     }
   }

註冊至 Claude Code
------------------

.. code-block:: shell

   claude mcp add autocontrol -- je_auto_control_mcp

或加入專案的 ``.mcp.json`` 。

從 Python 程式啟動
------------------

.. code-block:: python

   import je_auto_control as ac
   from je_auto_control.utils.mcp_server import PluginWatcher

   # 預設 stdio 伺服器（阻塞至 stdin 關閉）
   ac.start_mcp_stdio_server()

   # 或自訂工具表並搭配外掛熱載入
   tools = ac.build_default_tool_registry(read_only=False, aliases=True)
   server = ac.MCPServer(tools=tools)
   watcher = PluginWatcher(server, "./plugins")
   watcher.start()
   server.serve_stdio()

工具分類與執行語意
==================

主要工具群組（完整清單請執行 ``je_auto_control_mcp --list-tools`` ）：

* **滑鼠與鍵盤：** ``ac_click_mouse`` 、 ``ac_set_mouse_position`` 、 ``ac_get_mouse_position`` 、
  ``ac_mouse_scroll`` 、 ``ac_drag`` 、 ``ac_type_text`` 、 ``ac_press_key`` 、 ``ac_hotkey`` 、
  ``ac_send_mouse_to_window`` 、 ``ac_send_key_to_window`` 。
* **螢幕、影像與 OCR：** ``ac_screen_size`` 、 ``ac_screenshot`` （回傳 base64 PNG 並支援 ``monitor_index`` ）、
  ``ac_list_monitors`` 、 ``ac_get_pixel`` 、 ``ac_diff_screenshots`` 、 ``ac_locate_image_center`` 、
  ``ac_locate_and_click`` 、 ``ac_locate_text`` 、 ``ac_click_text`` 、 ``ac_wait_for_image`` 、 ``ac_wait_for_pixel`` 。
* **視窗管理：** ``ac_list_windows`` 、 ``ac_focus_window`` 、 ``ac_wait_for_window`` 、
  ``ac_close_window`` 、 ``ac_window_move`` 、 ``ac_window_minimize`` 、 ``ac_window_maximize`` 、
  ``ac_window_restore`` （成功回傳控制代碼，後端拒絕回傳 ``isError: true`` ）。
* **語意定位與背景桌面：** ``ac_a11y_*`` 、 ``ac_vlm_*`` 、 ``ac_background_desktop_*`` 、
  ``ac_background_regression`` 。
* **剪貼簿、行程、Shell 與錄製：** ``ac_get/set_clipboard*`` 、 ``ac_launch_process`` 、
  ``ac_list_processes`` 、 ``ac_kill_process`` 、 ``ac_shell`` 、 ``ac_record_*`` 、 ``ac_screen_record_*`` 。
* **執行器、動作日誌與紀錄：** ``ac_execute_actions`` 、 ``ac_execute_action_file`` 、
  ``ac_stop_execution`` 、 ``ac_list_executions`` 、 ``ac_journal_capture`` 、 ``ac_journal_read`` 、
  ``ac_list_run_history`` 。
* **排程、觸發器、熱鍵與遠端桌面：** ``ac_scheduler_*`` 、 ``ac_trigger_*`` 、
  ``ac_hotkey_*`` 、 ``ac_remote_host_*`` 、 ``ac_remote_viewer_*`` 。

標註、參數驗證與取消機制
------------------------

* 每個工具均附帶 MCP ``annotations`` （ ``readOnlyHint`` 、 ``destructiveHint`` 、 ``idempotentHint`` 、 ``openWorldHint`` ）。
* 參數不符 Schema 或執行例外皆回傳 ``isError: true`` 供模型自我修正；未知工具或無效 JSON-RPC 則回傳協定錯誤（ ``-32602`` ／ ``-32600`` ）。
* 每次 ``tools/call`` 皆以可停止執行（ ``mcp-…`` ）運作：收到 ``notifications/cancelled`` （回傳 ``-32800`` ）或
  ``ac_stop_execution`` 時，會中斷後續動作清單、喚醒輪詢與手勢停頓、終止 ``ac_shell`` 行程樹、關閉進行中的 HTTP socket，
  並停止等待耗時的影像／OCR／VLM／無障礙樹查詢。以 HTTP 使用 2026-07-28 版協定時，關閉連線就會取消該次呼叫。

資源、提示範本與取樣
====================

* **資源（Resources）：**

  * ``autocontrol://files/<name>`` — 工作區根目錄下的純 ``*.json`` 動作檔（跟隨 ``roots/list`` 並阻擋路徑穿越）。
  * ``autocontrol://history`` — 近期執行紀錄快照（RBAC 下需 ``read_data`` ）。
  * ``autocontrol://commands`` — 完整 ``AC_*`` 指令目錄（ ``read_screen`` ）。
  * ``autocontrol://screen/live`` — Base64 PNG 即時畫面（支援 ``resources/subscribe`` ）。

* **資源訂閱：** stdio 直接推送更新；HTTP 則綁定 ``Mcp-Session-Id`` 並透過該 session 的常駐 ``GET`` SSE 串流送達
  （未帶 session 回傳 ``-32600`` ）。無狀態 ``2026-07-28`` 用戶端改用 ``subscriptions/listen`` 。
* **提示範本（Prompts）：** ``automate_ui_task`` 、 ``record_and_generalize`` 、 ``compare_screenshots`` 、
  ``find_widget`` 、 ``explain_action_file`` 。
* **取樣與日誌：** 工具可呼叫 ``server.request_sampling(messages, ...)`` ；專案日誌以 ``notifications/message`` 轉發。

HTTP 傳輸（SSE、驗證、TLS 與工作階段）
======================================

.. code-block:: python

   import ssl
   import je_auto_control as ac

   ssl_context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
   ssl_context.load_cert_chain("server.crt", "server.key")

   server = ac.start_mcp_http_server(
       host="127.0.0.1",
       port=9940,
       auth_token="hunter2",   # 或 JE_AUTOCONTROL_MCP_TOKEN
       ssl_context=ssl_context,
   )

* ``POST /mcp`` 預設回傳 ``application/json`` （若 ``Accept: text/event-stream`` 則以 SSE 串流進度與最終結果）。
  缺少或錯誤的 Bearer Token 回傳 HTTP ``401`` 與 ``WWW-Authenticate: Bearer`` 。
* 非本機迴路的瀏覽器 ``Origin`` 與 DNS rebinding ``Host`` 標頭預設回傳 HTTP ``403`` ，除非列入 ``JE_AUTOCONTROL_MCP_ALLOWED_ORIGINS`` 。
* **交握式工作階段（ ``2024-11-05`` – ``2025-11-25`` ）：** ``initialize`` 核發 ``Mcp-Session-Id`` ，透過 ``GET /mcp`` 開啟常駐 SSE 串流，
  ``DELETE /mcp`` 終止工作階段（閒置 10 分鐘自動回收、上限 128 個；RBAC 下僅限建立該 session 的使用者存取）。
* **無狀態請求（ ``2026-07-28`` ）：** 請求帶 ``io.modelcontextprotocol/protocolVersion`` 與 ``clientCapabilities`` 時不需 ``initialize`` 或 session，
  支援 ``server/discover`` 與 ``subscriptions/listen`` ，HTTP 須在 ``MCP-Protocol-Version`` ／ ``Mcp-Method`` ／ ``Mcp-Name`` 標頭映對請求內容。

工具揭露模式（Full / Progressive / Static）
===========================================

* ``full`` *（預設）* — 一次列出所有允許的工具。
* ``progressive`` — 初始僅列出 5 個探索工具，依 session 按需啟用。
* ``static`` — 透過 ``--tool-profile`` 或 ``JE_AUTOCONTROL_MCP_TOOL_PROFILE`` 固定工具組。

探索 API 與實測數據請見 :doc:`../ai_agents/ai_agents_doc` 的「MCP session 工具清單與探索」。

安全性控制
==========

唯讀模式與 RBAC
---------------

* **唯讀模式（ ``--read-only`` ／ ``JE_AUTOCONTROL_MCP_READONLY=1`` ）：** 移除所有非唯讀工具（含事後動態載入且未宣告
  ``mcp_read_only = True`` 的外掛工具），拒絕擷取產物與 VLM 分支，且不觸發失敗自動截圖。
* **選配 RBAC（ ``JE_AUTOCONTROL_RBAC_USERS`` ）：** 改採個人 Bearer Token 驗證。 ``readOnlyHint`` 本身不授予 ``viewer`` 存取權：
  即時畫面與純解析工具需 ``read_screen`` ；檔案、排程、診斷與裝置清單需 ``read_data`` ；
  剪貼簿、歷史、本機文件／SQL／dotenv、VLM 與操作工具需 ``drive_input`` ；主機／使用者管理需 ``manage_hosts`` ／ ``manage_users`` 。
  已儲存的語音指令與巨集於執行時皆須註冊者與呼叫端同時具備權限。

路徑與環境變數限制
------------------

設定 ``JE_AUTOCONTROL_MCP_PATH_ROOTS`` 及／或 ``JE_AUTOCONTROL_MCP_PATH_ROOTS_FROM_CLIENT=1`` 可透過 ``os.path.realpath``
將所有檔案路徑參數（含巢狀 DAG／測試套件／斷言路徑）限制在指定目錄內。設定 ``JE_AUTOCONTROL_MCP_ENV_REF_ALLOW``
（逗號分隔 ``fnmatch`` 樣式）可限制 ``ac_resolve_ref`` 能讀取的 ``env://`` 變數。若要嚴格隔離用戶端，請勿開放
``ac_shell`` 、 ``ac_launch_process`` 與 ``ac_execute_actions`` 。

破壞性操作確認（Elicitation）
-----------------------------

設定 ``JE_AUTOCONTROL_MCP_CONFIRM_DESTRUCTIVE=1`` 可在執行破壞性工具前請求用戶端確認：

* **stdio** 或開啟 SSE 串流的 **HTTP 工作階段** 會透過 ``elicitation/create`` 詢問。
* **無狀態 2026-07-28** 請求則回傳 ``resultType: "input_required"`` 與有時效簽章的 ``requestState`` （5 分鐘內單次有效）。

稽核日誌、錯誤截圖與限流
------------------------

* **稽核日誌（預設關閉）：** 設定 ``JE_AUTOCONTROL_MCP_AUDIT=/path/to/audit.jsonl`` 記錄每次 ``tools/call`` 並深層遮蔽密鑰參數。
* **失敗自動截圖：** 設定 ``JE_AUTOCONTROL_MCP_ERROR_SHOTS=/path/to/dir`` 於可寫工具失敗時留存截圖。
* **限流：** 傳入 ``RateLimiter(rate_per_sec=20.0, capacity=40)`` 至 ``MCPServer`` （超限回傳 ``-32000`` ）。

Plugin Hot-Reload
=================

將定義頂層 ``AC_*`` 函式的 ``*.py`` 檔放入監控目錄：

.. code-block:: python

   import je_auto_control as ac
   from je_auto_control.utils.mcp_server import PluginWatcher

   server = ac.MCPServer()
   watcher = PluginWatcher(server, directory="./plugins", poll_seconds=2.0)
   watcher.start()

變更會自動發送 ``notifications/tools/list_changed`` 。外掛工具預設視為可寫入；作者可透過設定
``AC_my_query.mcp_read_only = True`` （僅接受布林值 ``True`` ）宣告其為唯讀（該宣告屬信任而非沙盒隔離，請務必審查外掛程式）。

CI 煙霧測試（假後端）
=====================

於無顯示器的 CI 環境使用記憶體假後端測試所有 MCP 工具：

.. code-block:: shell

   JE_AUTOCONTROL_FAKE_BACKEND=1 python -m je_auto_control.utils.mcp_server
