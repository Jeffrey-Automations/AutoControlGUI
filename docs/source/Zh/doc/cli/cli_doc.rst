======
命令列
======

.. code-block:: bash

   je_auto_control run flow.json

電腦的指令稿資料夾不在 ``PATH`` 時，``python -m je_auto_control.cli`` 是同一個程式。每個子指令都可以用 ``--help`` 查看說明。

.. list-table::
   :header-rows: 1
   :widths: 26 74

   * - 子指令
     - 作用
   * - ``run``
     - 執行流程
   * - ``validate``、``lint``
     - 不執行流程，只檢查指令名稱。兩者相同。
   * - ``fmt``
     - 用標準縮排重寫流程；``--check`` 只回報
   * - ``list-commands``
     - 列出 ``AC_*`` 指令；``--filter window`` 縮小範圍，``--json`` 輸出 JSON
   * - ``record``
     - 把滑鼠與鍵盤操作錄製成流程
   * - ``codegen``
     - 把流程變成 pytest、Python 或 Robot Framework 的測試
   * - ``journal``
     - 顯示一次有記錄的執行做了什麼
   * - ``start-server``、``start-rest``
     - 啟動供其他程式使用的伺服器
   * - ``users``
     - 管理伺服器的使用者
   * - ``agent-task``
     - 操作代理服務，請看 :doc:`/Zh/doc/ai_agents/ai_agents_doc`
   * - ``failure-bundle``
     - 把紀錄檔、截圖與診斷資料打包成 ZIP 檔，並移除機密
   * - ``list-jobs``
     - 列出它自己行程中的排程工作，所以只有從 Python 呼叫時才有用
   * - ``version``
     - 顯示版本

子指令成功時結束碼是 0，失敗時是 1，所以可以用在指令稿與 CI 中。

執行流程
========

.. code-block:: bash

   je_auto_control run flow.json --dry-run                          # 只顯示步驟，不做任何事
   je_auto_control run flow.json --var count=10 --var name=Ann
   je_auto_control run flow.json --allow-package time --allow-package my_plugins

``--var`` 的值會盡可能當作 JSON 讀取，所以上面的 ``count`` 是數字。每次執行都有自己的變數，結束後就會清除。

``--allow-package`` 指定流程可以載入的 Python 套件，請看 :doc:`/Zh/doc/keyword_and_executor/keyword_and_executor_doc`。

每個步驟的結果都會顯示出來。有步驟失敗時，結束碼是 1。

留下執行紀錄
============

.. code-block:: bash

   je_auto_control run flow.json --history                          # 寫入視窗顯示的執行歷史
   je_auto_control run flow.json --journal run.jsonl                # 把每個步驟寫入檔案
   je_auto_control journal run.jsonl --limit 100

``--history-db PATH`` 把歷史寫到另一個檔案。``--journal-run-id ID`` 替日誌中的這次執行取名，``journal --run-id ID`` 只顯示那次執行。

步驟開始與結束時，日誌各有一筆，所以只有一筆的步驟沒有做完。已知的機密在寫入時與讀取時都會遮住。檔案不存在時得到空的清單，檔案損壞時得到錯誤。

這兩個檔案都必須位於允許的資料夾：目前的資料夾、你的家目錄或暫存資料夾。要使用其他資料夾，請設定 ``AUTOCONTROL_ALLOWED_PATH_ROOTS``。

錄製與產生程式碼
================

.. code-block:: bash

   je_auto_control record flow.json --duration 10
   je_auto_control codegen flow.json --target pytest -o test_flow.py
   je_auto_control codegen flow.json --target robot -o flow.robot

不加 ``--duration`` 時，按 Enter 停止錄製。``codegen --failure-bundle`` 會讓產生的測試在失敗時存下診斷檔案。

啟動伺服器
==========

.. code-block:: bash

   je_auto_control start-rest --port 9939
   je_auto_control start-server --port 9938

兩者都只接受這台電腦的連線，並顯示存放權杖的檔案路徑：``~/.je_auto_control/rest_server_<port>.token`` 與
``socket_server_<port>.token``。只有你的帳號能讀取，伺服器停止時會刪除。

.. code-block:: bash

   curl -H "Authorization: Bearer $(cat ~/.je_auto_control/rest_server_9939.token)" \
        -H "Content-Type: application/json" \
        -d '{"actions": [["AC_screen_size"]]}' http://127.0.0.1:9939/execute

用瀏覽器時，開啟 ``http://127.0.0.1:9939/dashboard``；``/docs`` 列出所有端點。socket 伺服器請看
:doc:`/Zh/doc/socket_driver/socket_driver_doc`。

要自己決定權杖，請用 ``--token`` 或環境變數：REST 是 ``AC_TOKEN``，socket 伺服器是 ``JE_AUTOCONTROL_SOCKET_TOKEN``。``--token-file`` 可更改檔案路徑。

按 Ctrl+C 或要求程式結束，都會停止伺服器。已被其他伺服器使用的連接埠會被拒絕。

使用者
======

.. code-block:: bash

   export JE_AUTOCONTROL_RBAC_USERS=users.json
   je_auto_control users add alice --role admin
   je_auto_control users add bob --role operator
   je_auto_control users list
   je_auto_control users set-role bob viewer
   je_auto_control users rotate-token bob
   je_auto_control users remove bob

``add`` 與 ``rotate-token`` 只顯示一次權杖。設定這個變數後，伺服器只接受這些使用者的權杖，每位使用者能做的事由角色決定：``viewer``、``operator`` 或
``admin``。最後一位管理員無法移除。請看 :doc:`/Zh/doc/operations_layer/operations_layer_doc`。

舊式旗標
========

``python -m je_auto_control`` 用旗標執行流程。它有一項子指令沒有的功能，就是建立專案：

.. code-block:: bash

   python -m je_auto_control --create_project path/to/project
   python -m je_auto_control --execute_file flow.json
   python -m je_auto_control --execute_dir flows/          # 每個 .json 檔，包含子資料夾，依名稱排序
   python -m je_auto_control --execute_str '[["AC_screen_size"]]'

它一定要有旗標，否則會以錯誤結束。它不會開啟視窗；開啟視窗請用
``python -c "import je_auto_control; je_auto_control.start_autocontrol_gui()"``。
