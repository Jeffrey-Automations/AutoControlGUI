============
命令列介面
============

AutoControl 可以直接從命令列執行自動化腳本。

子命令 ``python -m je_auto_control.cli run script.json`` 可加上 ``--var name=value``
與 ``--dry-run``。每次呼叫都有獨立變數範圍，不論是否傳入 ``--var``；種子與動作寫入的
變數在成功或出錯後都會捨棄，包含在同一個 Python 行程中重複呼叫與預演。

擷取與查閱動作日誌
==================

.. code-block:: bash

   python -m je_auto_control.cli run script.json --journal run.jsonl --journal-run-id example
   python -m je_auto_control.cli journal run.jsonl --run-id example --limit 100

``run --journal PATH`` 附加結構化生命週期快照，保留原有 stdout 紀錄與動作失敗的退出碼，
也支援 ``--dry-run`` 與 ``--var``。未傳入 ``--journal-run-id ID`` 時會產生新的 run ID；
該選項必須搭配 ``--journal``。此操作不會自動建立 history 列或資料庫。

``journal PATH`` 驗證整份檔案，再以 JSON 陣列按附加順序輸出遮罩後的快照。
``--run-id`` 篩選指定執行；``--limit`` 在篩選後限制輸出筆數，允許 1–10,000，預設 100。
驗證仍會讀取整份檔案。開始與結束快照分開呈現，未完成項目不會被推定成功。
檔案不存在時回傳空陣列且不建立檔案；已提交的資料損壞時在任何 JSON 輸出前報錯。
查閱會再次套用日誌遮罩規則，不修改來源檔。兩個入口皆沿用既有的允許根目錄檢查；
預設範圍以外的位置可透過 ``AUTOCONTROL_ALLOWED_PATH_ROOTS`` 設定。

明確記錄手動執行歷史
------------------------

.. code-block:: bash

   python -m je_auto_control.cli run script.json --history
   python -m je_auto_control.cli run script.json --history --history-db history.sqlite --journal run.jsonl
   python -m je_auto_control.cli run script.json --history --dry-run

``--history`` 在預設 Run History store 建立手動擁有者。``--history-db PATH``
必須搭配該旗標，沿用允許根目錄檢查，離開時關閉 custom store，不會切換 GUI 的預設 store。
既有或巢狀 journal 擷取會連結到此擁有者；原本 stdout 紀錄、變數範圍與失敗 exit code
保持不變。executor 記錄的失敗，以及傳遞出的錯誤／取消，會結算為 ``error``。
預覽使用 ``cli.preview``，實際執行使用 ``cli.run``；沒有選用 history 時，包含僅使用
journal 的情況，都不會開啟 history 資料庫。

執行單一動作檔案
================

.. code-block:: bash

   python -m je_auto_control --execute_file "path/to/actions.json"

   # 簡寫
   python -m je_auto_control -e "path/to/actions.json"

執行資料夾內所有檔案
====================

.. code-block:: bash

   python -m je_auto_control --execute_dir "path/to/action_files/"

   # 簡寫
   python -m je_auto_control -d "path/to/action_files/"

資料夾（含子資料夾）裡每個 ``.json`` 檔都會執行，依路徑排序；指向資料夾外的連結不會跟進。

直接執行 JSON 字串
==================

.. code-block:: bash

   python -m je_auto_control --execute_str '[["AC_screenshot", {"file_path": "test.png"}]]'

放行動作檔要載入的套件
======================

``AC_add_package_to_executor`` 與 ``AC_add_package_to_callback_executor`` 會拒絕沒有被放行的套件。
從命令列放行的方式有兩種：環境變數 ``JE_AUTOCONTROL_ALLOWED_PACKAGES``\ （以逗號分隔的套件名稱，含子模組），
對上面的旗標、``start-server``、``start-rest`` 與 MCP server 等所有入口都適用；以及 ``je_auto_control run``
的 ``--allow-package NAME``\ （可重複），只對該次執行有效。

.. code-block:: bash

   JE_AUTOCONTROL_ALLOWED_PACKAGES=time,my_plugins python -m je_auto_control -e "path/to/actions.json"

   python -m je_auto_control.cli run script.json --allow-package time --allow-package my_plugins

建立專案範本
============

.. code-block:: bash

   python -m je_auto_control --create_project "path/to/my_project"

   # 簡寫
   python -m je_auto_control -c "path/to/my_project"

啟動 GUI
========

.. code-block:: bash

   python -m je_auto_control

.. note::

   啟動 GUI 需要安裝 ``[gui]`` 額外套件：
   ``pip install je_auto_control[gui]``

啟動 TCP socket 伺服器
======================

.. code-block:: bash

   python -m je_auto_control.cli start-server --host 127.0.0.1 --port 9938

客戶端每條連線都必須先送 ``AUTH <token>``。token 依序取 ``--token``、
``$JE_AUTOCONTROL_SOCKET_TOKEN``，都沒有則隨機產生；它以僅擁有者可讀的方式寫入
``--token-file``（預設 ``~/.je_auto_control/socket_server_<port>.token``），指令會印出
這個路徑，伺服器停止時刪除檔案。RBAC 下只接受使用者 token，也不寫檔。``--no-auth``
恢復不驗證的協定，並記錄一則警告：任何連得到伺服器的程序都能執行任何指令。握手與
限制見 Socket 伺服器說明。

啟動 REST API 伺服器
====================

.. code-block:: bash

   python -m je_auto_control.cli start-rest --host 127.0.0.1 --port 9939

除了 ``GET /health``，每個請求都需要 ``Authorization: Bearer <token>``。token 依序取
``--token``、``$AC_TOKEN``，都沒有則隨機產生；它以僅擁有者可讀的方式寫入 ``--token-file``
（預設 ``~/.je_auto_control/rest_server_<port>.token``），指令會印出這個路徑，伺服器停止時
刪除檔案。RBAC 下使用每位使用者自己的 token，也不寫檔。

.. code-block:: bash

   curl -H "Authorization: Bearer $(cat ~/.je_auto_control/rest_server_9939.token)" \
        -H "Content-Type: application/json" \
        -d '{"actions": [["AC_screen_size"]]}' http://127.0.0.1:9939/execute

用瀏覽器開啟 ``/dashboard`` 可以查看伺服器，``/docs`` 列出所有端點。

這兩個指令在按下 Ctrl+C 或收到終止要求時結束；用戶端送出 ``quit_server`` 時，
``start-server`` 也會結束。已被其他伺服器使用的連接埠會被拒絕。

管理 RBAC 使用者
================

.. code-block:: bash

   python -m je_auto_control.cli users --users users.json add alice --role admin
   python -m je_auto_control.cli users --users users.json list
   python -m je_auto_control.cli users --users users.json set-role bob operator
   python -m je_auto_control.cli users --users users.json rotate-token bob
   python -m je_auto_control.cli users --users users.json remove bob

RBAC 啟用時 REST API 與 MCP server 的使用者（見維運層章節的「角色」）。``--users`` 指定
存放檔，預設取自 ``JE_AUTOCONTROL_RBAC_USERS``；``--json``\ （放在子指令之前）以 JSON
輸出結果。``add``\ （``--role viewer|operator|admin``、``--name``、``--tag``）與
``rotate-token`` 只印出 token 一次——它不會被存下來，之後無法再顯示。最後一位 admin
不能被移除或降級；``remove`` 找不到使用者時結束碼為 1。
``python -m je_auto_control.utils.rbac`` 接受相同的參數，只是不需要開頭的 ``users``。
