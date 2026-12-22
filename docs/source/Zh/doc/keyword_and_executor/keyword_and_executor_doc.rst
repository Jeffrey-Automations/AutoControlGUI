============
流程與執行器
============

流程是 JSON 檔中的一串步驟。每個步驟是指令的名稱與它的參數：

.. code-block:: json

   [
     ["AC_set_mouse_position", {"x": 500, "y": 300}],
     ["AC_click_mouse", {"mouse_keycode": "mouse_left"}],
     ["AC_write", {"write_string": "Hello ${who}"}]
   ]

.. code-block:: bash

   je_auto_control validate hello.json                  # 只檢查名稱，不執行
   je_auto_control run hello.json --var who=world

.. code-block:: python

   import je_auto_control as ac

   result = ac.execute_action(ac.read_action_json("hello.json"))
   ac.execute_files(ac.get_dir_files_as_list("flows"))              # 資料夾裡的每個 .json 檔

每個步驟在結果中有一筆，內容是它傳回的值或發生的錯誤。

尋找指令
========

``je_auto_control list-commands --filter window`` 列出名稱包含該字的指令。:doc:`視窗 </Zh/doc/gui/gui_doc>` 的「腳本編輯器」會顯示每個指令的參數。
多數指令的參數與它呼叫的 Python 函式相同。

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - 用途
     - 可以從這些指令開始
   * - 滑鼠
     - ``AC_click_mouse``、``AC_set_mouse_position``、``AC_press_mouse``、``AC_release_mouse``、``AC_mouse_scroll``
   * - 鍵盤
     - ``AC_write``、``AC_type_keyboard``、``AC_hotkey``、``AC_write_secret``
   * - 尋找東西
     - ``AC_a11y_click``、``AC_locate_and_click``、``AC_click_text``、``AC_vlm_click``
   * - 等待
     - ``AC_wait_text``、``AC_wait_image``、``AC_wait_window``、``AC_wait_pixel``、``AC_sleep``
   * - 檢查
     - ``AC_assert_text``、``AC_assert_image``、``AC_assert_window``、``AC_assert_var``
   * - 畫面
     - ``AC_screenshot``、``AC_screen_size``
   * - 報告
     - ``AC_set_record_enable``、``AC_generate_html_report``、``AC_generate_json_report``、``AC_generate_xml_report``
   * - 其他流程與程式
     - ``AC_execute_action``、``AC_execute_files``、``AC_shell_command``、``AC_execute_process``

開關類的參數接受 ``true`` 或 ``false``。以文字表示時，``"true"``、``"yes"``、``"on"`` 與 ``"1"`` 是開，其他都是關。

變數
====

步驟執行時，``${name}`` 會換成實際的值。值可以來自 ``--var``、``AC_set_var``、迴圈，或名稱以 ``_to_var`` 結尾的指令，例如 ``AC_ocr_to_var`` 與
``AC_shell_to_var``。

.. code-block:: json

   [
     ["AC_set_var", {"name": "count", "value": 1}],
     ["AC_inc_var", {"name": "count", "by": 2}],
     ["AC_write", {"write_string": "${count}"}]
   ]

``${person.name}`` 讀取一列資料或物件的欄位，``${names.0}`` 讀取清單的項目。需要變數「名稱」的指令，例如 ``AC_if_var``，也接受同樣的路徑。
``${...}`` 裡的變數不存在時會發生錯誤。

參數只有 ``"${count}"`` 時，會保留值的型別；混在其他文字中時，會變成文字。``${secrets.NAME}`` 從機密庫讀取，在所有紀錄中都會被遮住。

判斷
====

.. code-block:: json

   [
     ["AC_if_var", {"name": "count", "op": "gt", "value": 2,
       "then": [["AC_write", {"write_string": "many"}]],
       "else": [["AC_write", {"write_string": "few"}]]}],
     ["AC_if_image_found", {"image": "update.png", "threshold": 0.9,
       "then": [["AC_a11y_click", {"name": "Later"}]]}]
   ]

``op`` 可以是 ``eq``、``ne``、``lt``、``le``、``gt``、``ge``、``contains``、``startswith`` 或 ``endswith``。``AC_if_pixel`` 比較某個點的顏色。

重複
====

.. code-block:: json

   [
     ["AC_loop", {"times": 3, "body": [["AC_type_keyboard", {"keycode": "tab"}]]}],
     ["AC_for_each", {"items": ["a", "b"], "as": "letter", "body": [
       ["AC_write", {"write_string": "${letter}"}]
     ]}],
     ["AC_for_each_row", {"source": {"kind": "csv", "path": "people.csv"}, "as": "person", "body": [
       ["AC_write", {"write_string": "${person.name}"}]
     ]}],
     ["AC_while_image", {"image": "loading.png", "max_iter": 60, "body": [["AC_sleep", {"seconds": 1}]]}]
   ]

``AC_while_var`` 在變數符合條件時持續重複。``AC_break`` 離開迴圈，``AC_continue`` 進入下一次。``AC_for_each_row`` 可以讀取 CSV、JSON、SQLite 與
Excel。

復原
====

.. code-block:: json

   [
     ["AC_retry", {"max_attempts": 3, "backoff": 0.5, "body": [
       ["AC_a11y_click", {"name": "Sign in"}],
       ["AC_wait_text", {"target": "Welcome", "timeout": 10}]
     ]}],
     ["AC_try", {
       "body": [["AC_locate_and_click", {"image": "save.png", "mouse_keycode": "mouse_left"}]],
       "error_var": "why",
       "catch": [["AC_screenshot", {"file_path": "failed.png"}]],
       "finally": [["AC_a11y_click", {"name": "Close"}]]}]
   ]

除非指定 ``"reraise": true``，否則 ``AC_try`` 在 ``catch`` 之後會繼續執行。

重複使用與同時執行
==================

.. code-block:: json

   [
     ["AC_define_macro", {"name": "greet", "params": ["who"], "body": [
       ["AC_write", {"write_string": "Hello ${who}"}]
     ]}],
     ["AC_call_macro", {"name": "greet", "args": {"who": "Ann"}}],
     ["AC_parallel", {"branches": [
       [["AC_wait_text", {"target": "Done"}]],
       [["AC_wait_image", {"image": "error.png"}]]
     ]}]
   ]

所有分支都結束後，``AC_parallel`` 才會結束。

步驟失敗時
==========

執行第一個步驟之前，會先檢查所有指令名稱。之後：

- 失敗的步驟把錯誤寫進結果，然後執行下一個步驟，``je_auto_control run`` 的結束碼會是 1。``execute_action(steps, raise_on_error=True)`` 則在第一個錯誤就拋出。
- 檢查失敗（``AC_assert_*``）時流程就會停止，除非它位於 ``AC_try`` 或 ``AC_retry`` 之中。
- ``AC_break``、``AC_continue``、停止要求、Ctrl+C 與程式結束，絕不會被當作錯誤。

不屬於這個函式庫、也不是 Python 常見類別的錯誤，例如 ``cv2.error`` 或外掛自己的錯誤，會以 ``AutoControlForeignException`` 出現，``original`` 是原本的錯誤。

停止流程
========

替流程取名，就能從另一個執行緒或另一個流程停止它：

.. code-block:: json

   [["AC_run_stoppable", {"run_id": "night", "body": [["AC_sleep", {"seconds": 3600}]]}]]

.. code-block:: json

   [["AC_stop_execution", {"run_id": "night"}]]

不指定 ``run_id`` 時，``AC_stop_execution`` 會停止所有以這種方式啟動的流程。視窗的 **停止** 作用相同。流程會以 ``ExecutionStopped`` 結束。

等待中的指令會立刻結束：暫停、尋找、OCR、模型呼叫、HTTP 要求、``adb``，以及等待程式輸出的指令。無法中斷的工作會在背景做完，結果不會使用。有三件事需要較久：

- 經由無障礙功能設定值或按下控制項，最多有 5 秒可以完成。來不及時，``AccessibilityWriteOutcomeUnknown`` 表示不確定是否已經生效。
- ``AC_parallel`` 要等最後一個分支結束。
- 螢幕錄影會先妥善關閉檔案。

停止 ``AC_send_email`` 時，郵件可能已經送出。

使用自己的 Python 函式
======================

流程可以載入 Python 套件，但只能載入你允許的套件，否則任何流程都能執行任何東西。

.. code-block:: json

   [
     ["AC_add_package_to_executor", ["time"]],
     ["time_sleep", [2]]
   ]

.. code-block:: bash

   je_auto_control run flow.json --allow-package time
   JE_AUTOCONTROL_ALLOWED_PACKAGES=time,my_plugins je_auto_control start-server

.. code-block:: python

   ac.executor.allow_packages("time")

每個函式會變成以套件與函式命名的指令。像 ``time.sleep`` 這樣不接受參數名稱的函式，請用清單傳遞參數。允許一個套件也會允許它的子模組。
沒有任何指令能允許套件，所以流程無法替自己開放。

把單一函式加為指令：

.. code-block:: python

   def greet(name):
       print("Hello", name)

   ac.add_command_to_executor({"AC_greet": greet})
   ac.execute_action([["AC_greet", {"name": "Ann"}]])

限制與權限
==========

多個人或多個程式共用同一個行程時，才需要注意這些事。

**存下的流程會記得擁有者。** 巨集與語音指令會記住是誰登記的。執行時，登記者與啟動者都要具備每個步驟需要的權限。使用者只能重新定義自己的巨集。
沒有名稱的 MCP 用戶端會視為不同的使用者。

**具名的儲存區各能存放 1,024 個名稱。** 這是指 ``AC_cas_put``、``AC_dedup_check``、``AC_idempotency_begin``、``AC_bulkhead_run``、
``AC_sequence_observe`` 與 ``AC_outbox_enqueue`` 的儲存區。超過時拋出 ``RegistryFullError``，已有的名稱照常運作。行程結束時會釋放所有名稱。

**產生的文件會保留參照。** ``AC_generate_sop`` 與 ``AC_generate_code`` 會填入已知的變數。機密，以及只在流程執行時才存在的名稱，會照原樣寫出。

**來自環境變數的值會被遮住。** ``AC_resolve_ref`` 傳回 ``env://`` 參照的值，之後在這次執行的紀錄與結果中都顯示為 ``***``。``file://`` 的值不會遮住。
