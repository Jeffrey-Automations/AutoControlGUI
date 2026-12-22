==========
用圖片尋找
==========

從截圖中剪下目標的一小塊圖片，存成 PNG 檔。AutoControl 會在畫面上尋找它：

.. code-block:: python

   import je_auto_control as ac

   ac.locate_and_click("save.png", "mouse_left", detect_threshold=0.9)

   x, y = ac.locate_image_center("save.png", detect_threshold=0.9)
   boxes = ac.locate_all_image("row.png", detect_threshold=0.9)      # [[左, 上, 右, 下], ...]

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - 參數
     - 意義
   * - ``image``
     - 檔案，或 ``ac.screenshot()`` 傳回的圖片
   * - ``detect_threshold``
     - 需要多相符，從 0 到 1。預設的 1 表示完全相符；0.9 允許些微差異，最低建議設為 0.8。
   * - ``draw_image``
     - 在被搜尋的圖片上標出找到的位置，供除錯使用

好的圖片會包含目標、盡量少的周圍內容，而且不只一種顏色。它只會以剪下時的大小與縮放比例被找到。

等待目標出現
============

.. code-block:: json

   [
     ["AC_wait_image", {"image": "ready.png", "threshold": 0.9, "timeout": 15}],
     ["AC_locate_and_click", {"image": "save.png", "mouse_keycode": "mouse_left", "detect_threshold": 0.9}],
     ["AC_wait_image_gone", {"image": "saving.png", "timeout_s": 30}]
   ]

找不到的時候
============

.. code-block:: python

   try:
       ac.locate_image_center("save.png", detect_threshold=0.9)
   except ac.ImageNotFoundException:
       print("不在畫面上")
   except ac.ImageSearchInputException as error:
       print("圖片或門檻無法使用：", error)

``ImageNotFoundException`` 表示搜尋正常，但目標不在畫面上。``ImageSearchInputException`` 表示無法搜尋：檔案不存在或損壞、圖片只有一種顏色，或門檻不在 0 到
1 之間。

這兩種錯誤互不包含，所以打錯的檔名絕不會被當作「不在畫面上」：``AC_assert_image`` 搭配 ``"present": false`` 會失敗，``AC_wait_image_gone``
會拋出錯誤，``AC_if_image_found`` 會失敗，而不是執行 ``else``。使用這種圖片的影像觸發器會被停用，紀錄檔會說明原因。

程式改版時
==========

``self_heal_click`` 先用圖片尋找，找不到時再詢問視覺模型：

.. code-block:: python

   ac.self_heal_click(template_path="save.png", description="the Save button")

請看 :doc:`/Zh/doc/new_features/healing_evaluation_doc`。

其他比對方式
============

- 大小或角度不同：:doc:`/Zh/doc/new_features/v158_features_doc`、:doc:`/Zh/doc/new_features/v131_features_doc`
- 淺色與深色主題：:doc:`/Zh/doc/new_features/v217_features_doc`
- 相符的分數：:doc:`/Zh/doc/new_features/v127_features_doc`
- 圖片中要忽略的部分：:doc:`/Zh/doc/new_features/v129_features_doc`
- 依顏色尋找：:doc:`/Zh/doc/new_features/v128_features_doc`、:doc:`/Zh/doc/new_features/v139_features_doc`
