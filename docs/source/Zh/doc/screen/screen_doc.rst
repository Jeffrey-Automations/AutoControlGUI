====
畫面
====

.. code-block:: python

   import je_auto_control as ac

   width, height = ac.screen_size()
   ac.screenshot("screen.png")
   ac.screenshot("part.png", screen_region=[100, 100, 500, 400])    # 左、上、右、下
   red, green, blue = ac.get_pixel(500, 300)

``screenshot`` 也會傳回圖片，所以可以不給檔名。不指定 ``screen_region`` 時擷取主螢幕。

區域使用的座標與滑鼠相同，在 Windows 上可以位於任何一個螢幕。圖片一定和區域一樣大：落在所有螢幕之外的部分是黑色。區域沒有碰到任何螢幕時，拋出
``AutoControlScreenException``。

等待畫面
========

.. code-block:: python

   ac.wait_until_screen_stable(timeout_s=10)
   ac.wait_until_pixel_changes(x=500, y=300, timeout_s=10)
   outcome = ac.wait_until_color(region=[100, 100, 200, 200], target_rgb=[0, 160, 0], timeout_s=10)
   print(outcome.succeeded, outcome.reason)

時間到時不會拋出錯誤，請檢查 ``succeeded``。

多個螢幕
========

.. code-block:: python

   for monitor in ac.enumerate_monitors():
       print(monitor)

在 Windows 上，匯入套件會讓程式能分別感知每個螢幕的 DPI：不論縮放比例是多少，每個螢幕都使用自己的實際像素，圖片也不會被縮放。用 0.0.228 或更早的版本，
在有縮放的第二螢幕上製作的錄製內容與圖片，需要重新製作。

在 JSON 檔中
============

.. code-block:: json

   [
     ["AC_screenshot", {"file_path": "part.png", "screen_region": [100, 100, 500, 400]}],
     ["AC_wait_pixel", {"x": 500, "y": 300, "rgb": [0, 160, 0], "timeout": 10}]
   ]

另請參閱
========

- :doc:`/Zh/doc/image/image_doc` 與 :doc:`/Zh/doc/ocr_backends/ocr_backends_doc` 在圖片中尋找東西。
- :doc:`/Zh/doc/new_features/v136_features_doc` 計算跨螢幕的位置。
