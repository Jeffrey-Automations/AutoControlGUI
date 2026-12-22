==========================
AI Agent 與 Computer Use
==========================

**AutoControl** 是一套開源、跨平台的電腦操作（Computer-Use）與 GUI 自動化框架。
當 AI Agent 需要操控真實桌面介面——包含原生軟體、瀏覽器、遠端桌面或行動裝置，
而不只是單純操作網頁 DOM 或 REST API 時——即可使用 AutoControl。

建議的 Agent 執行迴圈
=====================

#. **觀察（Observe）** 目前畫面或無障礙樹狀態。
#. **定位（Identify）** 透過無障礙樹、OCR、影像比對或 VLM 找到目標。
#. **操作（Act）** 送出最小必要的單一輸入動作。
#. **等待（Wait）** 等待介面穩定。
#. **驗證（Verify）** 獨立查驗預期結果是否達成。
#. **復原（Recover）** 若介面變動則改用備援定位或進入明確審查。

使用 MCP 串接 AI Agent
======================

安裝 AutoControl 並啟動 stdio MCP 伺服器：

.. code-block:: bash

   pip install je_auto_control
   je_auto_control_mcp

常用啟動模式：

.. code-block:: bash

   je_auto_control_mcp --read-only                    # 僅檢視（唯讀模式）
   JE_AUTOCONTROL_MCP_ALIASES=0 je_auto_control_mcp   # 僅保留標準 ac_* 名稱
   je_auto_control_mcp --tool-mode progressive        # 漸進揭露（初始 5 個工具，體積減 99%）

stdio MCP 用戶端設定範例：

.. code-block:: json

   {
     "mcpServers": {
       "autocontrol": {
         "command": "je_auto_control_mcp"
       }
     }
   }

整合 **OpenAI Chat Completions** 時，建議使用白名單匯出精簡工具集：

.. code-block:: python

   from je_auto_control.utils.tool_use_schema import export_openai_tools

   tools = export_openai_tools(only=[
       "AC_screenshot",
       "AC_click_mouse",
       "AC_write",
       "AC_hotkey",
       "AC_click_text",
   ])

完整閉環 Python 範例見 ``examples/05_agent_loop.py`` ，MCP 傳輸、RBAC 與工作階段詳情請見
:doc:`../mcp_server/mcp_server_doc` 。

MCP session 工具清單與探索
==========================

為避免一開始就送出數百個工具 Schema，用戶端可按需查詢中繼資料（不執行任何工具）：

* **探索 API 與 CLI：** ``search_mcp_tools(query, limit=10)`` 與 ``get_mcp_tool_schema(name)``
  （CLI： ``je_auto_control_mcp --search-tools document --limit 5`` 或
  ``--tool-schema ac_mcp_tool_search`` ；GUI 位於 **Diagnostics → Actions** ）。
* **漸進揭露模式（ ``--tool-mode progressive`` ）：** 每個 session 初始只提供 5 個控制工具
  （ ``ac_mcp_tool_search`` 、 ``ac_mcp_tool_schema`` 、 ``ac_mcp_tools_enable`` 、
  ``ac_mcp_tools_disable`` 、 ``ac_mcp_tools_state`` ），可將初始 ``tools/list`` 回應體積減少 99.43%
  （實測：358,029 B → 2,029 B，詳見 ``docs/benchmarks/mcp-discovery-2026-10-24.json`` ）。
* **靜態設定檔（ ``--tool-mode static --tool-profile ...`` ）：** 供不刷新工具清單的用戶端使用固定工具組
  （亦可透過 ``JE_AUTOCONTROL_MCP_TOOL_PROFILE`` 或 ``MCPServer.configure_tool_disclosure(...)`` 設定，
  並以 ``plan_mcp_tool_profile(...)`` 預覽啟動參數）。

受管 Agent 任務（實驗性）
=========================

受管任務執行期為外部 MCP／REST 用戶端、確定性錄製技能與本機 Ollama 模型
（需設 ``OLLAMA_NO_CLOUD=1`` ，僅限本機迴路，不自動下載模型亦不回退雲端）提供統一的
**提交 → 觀察 → 操作 → 完成驗證** 生命週期。

手動啟停與狀態檢查：

.. code-block:: bash

   je_auto_control agent-task start
   je_auto_control agent-task status
   je_auto_control agent-task readiness
   je_auto_control agent-task stop

核心設計：

* **嚴格範圍與獨立驗證：** 任務鎖定 ``allowed_tools`` 、 ``roots`` 、 ``apps`` 、 ``budget`` 與
  ``success_criteria`` （ ``result_equals`` 、 ``file_*`` 、 ``screen`` 、 ``browser`` 、
  ``actions_complete`` 、 ``semantic`` 、 ``service_state`` ）。模型文字宣告完成不具證明效力；
  亦可在 ``resume_conditions`` 宣告首次動作前必須滿足的新鮮條件。
* **可審查工作流（ ``draft_agent_workflow`` ）：** 將 ``download_archive`` 、 ``batch_form`` 、
  ``transfer`` 與 ``workspace`` 編譯為不可變任務規格供審查後再提交（支援桌面 ``local-files`` 與受管瀏覽器）。
* **觀測座標動作：** 點擊／移動支援傳入 ``element_index`` 或 ``image_point`` ，經新鮮度與幾何檢查後換算為原生座標
  （過期時拋出 ``AgentObservationStale`` ）。
* **真人接管與崩潰復原：** Windows 共用桌面任務須閒置 60 秒以上且遇實體輸入立即暫停；
  崩潰見證會鎖定資源直到管理者明確呼叫 ``recover_agent_target(target, note)`` 。
  不確定的效果絕不自動重播，須以 ``reconcile_agent_task`` 留下審查紀錄。
* **主機目標設定檔（ ``manage_agent_target`` ）：** 由管理者註冊不可變的 ``desktop`` 、 ``file`` 、
  ``browser`` （委派 ``je_web_runner`` SDK 契約 v1、鎖定 ``allowed_origins`` 與可選 ``-I`` ``helper_python`` ）、
  ``android`` （裝置端 helper）、 ``background_desktop`` （一個程式在自己的隱藏桌面上，可多個同時執行，
  見 :doc:`../background_desktop/background_desktop_doc` ）及內部觀測 profile（ ``fixture`` 、 ``uia_fixture`` 、 ``service`` ）。
* **錄製技能與觸發器：** 完整審核的技能生命週期（ ``record`` → ``preview`` → ``validate`` →
  ``accept`` → ``run`` → ``repair`` ，含 ``review_execution`` 與 ``review_authorization`` ）以及
  具去重保護的 ``interval`` ／ ``cron`` ／ ``file`` ／ ``event`` 觸發器（ ``manage_agent_trigger`` ）。

受管 DAG 批次、復原與跨主機傳輸
===============================

* **受管 DAG 批次：** 透過 ``manage_agent_dag`` 與 ``run_dag(..., batch_id=..., recovery=...)``
  執行持久化全受管 DAG，以 ``inspect_agent_dag`` ／ ``lookup_agent_task`` 查詢中斷狀態，並採綁定審查續跑。
  詳見 :doc:`agent_dag_batches_doc` 。
* **受審復原與唯讀完成驗證：** 建立受審後繼任務（ ``preview`` ／ ``create`` ）、續期過期來源上限
  （ ``review_authorization`` ／ ``create_authorized`` ），或以永久唯讀 helper 驗證已確認效果
  （ ``preview_completion`` ／ ``create_completion`` ）。詳見 :doc:`agent_recovery_doc` 。
* **證據移交與跨主機傳輸：** 透過 ``review_handoff`` ／ ``create_handoff`` 移交本機 DAG 或獨立任務的完成證據，
  或使用 ``manage_agent_transfer`` 管理跨主機成果匯出與匯入。詳見 ``docs/AGENT_TASKS.md`` 與
  ``docs/guides/zh-TW/evidence.md`` 。

.. toctree::
   :maxdepth: 1

   agent_dag_batches_doc
   agent_recovery_doc

背景桌面與自動化回歸測試
========================

若希望在不等待真人閒置、完全不干擾前景畫面的情況下測試程式，並由 ``claude -p`` 、 ``codex exec`` 、
``agy -p`` 、API 後端或軌跡重播執行錄影回歸測試，請見
:doc:`../background_desktop/background_desktop_doc` 。

安全性建議
==========

能操作 GUI 的 AI 程序等於直接控制本機工作階段，部署時務必注意：

* 伺服器預設保持綁定 ``127.0.0.1`` ，僅在有驗證與明確需求時對外開放。
* 唯讀情境一律啟用 ``--read-only`` ，並為模型設定最小工具白名單。
* 切勿將 Shell、啟動程序或動態載入套件工具暴露給不受信任的模型。
* 正式環境請搭配 RBAC（ ``JE_AUTOCONTROL_RBAC_USERS`` ）、MCP 路徑根目錄限制
  （ ``JE_AUTOCONTROL_MCP_PATH_ROOTS`` ）、稽核日誌、限流與破壞性操作確認。
* 單指令派送（ ``executor.execute_one`` ／ ``run_tool_call`` ）套用與完整動作清單相同的授權、變數展開、取消與日誌規則。
