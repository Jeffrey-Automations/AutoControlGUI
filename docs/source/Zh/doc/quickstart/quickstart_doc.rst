========
快速開始
========

移動、點擊與輸入
================

.. code-block:: python

   import je_auto_control as ac

   ac.set_mouse_position(500, 300)
   ac.click_mouse("mouse_left")
   ac.write("Hello from AutoControl")
   ac.hotkey(["ctrl", "s"])            # macOS 請把 "ctrl" 換成 "command"
   ac.screenshot("screen.png")

為了能停下出錯的腳本，請在腳本開始之前開啟 :doc:`緊急鍵 </Zh/doc/critical_exit/critical_exit_doc>`。

尋找東西，而不是計算座標
========================

視窗一移動，座標就不對了，所以請尋找目標本身。由上往下，選第一個適用於你的程式的方法：

.. code-block:: python

   import je_auto_control as ac

   ac.click_accessibility_element(name="Save")                               # 用控制項的名稱
   ac.locate_and_click("save.png", "mouse_left", detect_threshold=0.9)       # 用圖片
   ac.click_text("Save")                                                     # 用文字（需要 OCR）
   ac.click_by_description("the Save button")                                # 用視覺模型

撰寫流程
========

流程是一個 JSON 檔：一串步驟，每個步驟是一個指令與它的參數。把這段內容存成 ``hello.json``：

.. code-block:: json

   [
     ["AC_write", {"write_string": "Hello ${who}"}],
     ["AC_type_keyboard", {"keycode": "enter"}]
   ]

.. code-block:: bash

   je_auto_control run hello.json --var who=world --dry-run    # 只顯示會執行什麼
   je_auto_control run hello.json --var who=world

在 Python 中，``ac.execute_action(ac.read_action_json("hello.json"))`` 執行同一個檔案。變數、條件與錯誤處理請看
:doc:`/Zh/doc/keyword_and_executor/keyword_and_executor_doc`。

用錄製代替撰寫
==============

.. code-block:: bash

   je_auto_control record out.json --duration 10
   je_auto_control run out.json

交給 AI 用戶端使用
==================

``je_auto_control_mcp`` 是 MCP 伺服器，由用戶端自己啟動。``je_auto_control_mcp --read-only`` 讓它只能看、不能操作。請看
:doc:`/Zh/doc/mcp_server/mcp_server_doc`。

接下來
======

- :doc:`/Zh/zh_index` 是依工作內容編排的使用指南。
- :doc:`/getting_started/run_in_ci` 說明 GitHub Actions、GitLab CI 與 Kubernetes（英文）。
- :doc:`/API/api_index` 列出函式與參數（英文）。
