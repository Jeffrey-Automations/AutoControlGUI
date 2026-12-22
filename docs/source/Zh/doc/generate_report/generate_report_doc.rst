====
報告
====

報告列出執行過的每個步驟、參數、時間，以及發生的錯誤。在步驟之前開啟紀錄，在步驟之後產生報告：

.. code-block:: json

   [
     ["AC_set_record_enable", {"set_enable": true}],
     ["AC_write", {"write_string": "Hello"}],
     ["AC_generate_html_report", {"html_name": "report"}]
   ]

在 Python 中的寫法：

.. code-block:: python

   import je_auto_control as ac

   ac.test_record_instance.set_record_enable(True)
   ac.write("Hello")
   ac.generate_html_report("report")

.. list-table::
   :header-rows: 1
   :widths: 30 34 36

   * - 指令
     - 參數
     - 產生的檔案
   * - ``AC_generate_html_report``
     - ``html_name``
     - ``report.html``
   * - ``AC_generate_json_report``
     - ``json_file_name``
     - ``report_success.json``、``report_failure.json``
   * - ``AC_generate_xml_report``
     - ``xml_file_name``
     - ``report_success.xml``、``report_failure.xml``

名稱不要包含副檔名。HTML 檔以紅色顯示失敗的步驟。沒有任何紀錄時，這些指令會失敗，訊息是 ``Record is None``。

``generate_html()``、``generate_json()`` 與 ``generate_xml()`` 傳回內容，不寫入檔案。後兩者傳回兩個值，分別是成功與失敗的步驟。
``ac.test_record_instance.clean_record()`` 會清空紀錄。

傳給 ``write`` 的文字會出現在報告中，密碼請用 ``write_secret``。

測試套件
========

``AC_run_suite`` 把多個流程當作測試執行，並寫出 CI 系統能讀取的 JUnit 檔：

.. code-block:: json

   [["AC_run_suite", {"junit_path": "junit.xml", "spec": {"name": "smoke", "cases": [
     {"name": "opens", "actions": [["AC_assert_window", {"title": "Notepad"}]]}
   ]}}]]

請看 :doc:`/Zh/doc/new_features/v3_features_doc`。

之前執行過什麼
==============

由排程器、觸發器、快捷鍵或視窗啟動的流程，會留在執行歷史中，失敗時附上截圖：

.. code-block:: python

   for run in ac.default_history_store.list_runs(limit=10):
       print(run)

``je_auto_control run flow.json --history`` 會把從命令列執行的流程也記錄進去。
