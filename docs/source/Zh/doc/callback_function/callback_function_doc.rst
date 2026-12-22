========
回呼函式
========

``callback_executor`` 執行一個指令，然後呼叫你的函式：

.. code-block:: python

   import je_auto_control as ac

   def finished(message):
       print(message)

   result = ac.callback_executor.callback_function(
       "AC_screenshot",
       finished,
       {"message": "The picture is saved"},
       file_path="screen.png",
   )

.. list-table::
   :header-rows: 1
   :widths: 32 68

   * - 參數
     - 意義
   * - ``trigger_function_name``
     - 要執行的指令
   * - ``callback_function``
     - 指令結束後要呼叫的函式
   * - ``callback_function_param``
     - 你的函式的參數，可以省略
   * - ``callback_param_method``
     - 預設的 ``"kwargs"`` 依名稱傳遞參數；``"args"`` 依序傳遞 *值*
   * - 其他參數
     - 指令的參數

傳回值是指令的結果。指令失敗時，不會呼叫你的函式，錯誤會寫進紀錄檔，傳回值是 ``None``。

``callback_executor`` 認得的指令比 :doc:`執行器 </Zh/doc/keyword_and_executor/keyword_and_executor_doc>` 少：只有滑鼠、鍵盤、畫面、圖片、錄製與報告指令，
以及少數輔助函式。``sorted(ac.callback_executor.event_dict)`` 會列出它們。其他指令請用 ``ac.execute_action([...])`` 執行，再於下一行呼叫你的函式。
