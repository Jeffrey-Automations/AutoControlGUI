====
滑鼠
====

.. code-block:: python

   import je_auto_control as ac

   ac.set_mouse_position(500, 300)
   ac.click_mouse("mouse_left")
   ac.click_mouse("mouse_right", x=800, y=400)      # 先移動到該處
   print(ac.get_mouse_position())

座標從主螢幕的左上角算起。位在主螢幕左側或上方的螢幕，座標是負的。有小數的座標會取最接近的像素。

按鍵
====

``mouse_left``、``mouse_right`` 與 ``mouse_middle`` 在每個平台都能使用；Windows 與 X11 另有 ``mouse_x1`` 與 ``mouse_x2``。
``ac.mouse_keys_table`` 有你這台電腦接受的名稱，:doc:`/API/special/mouse_keys` 列出每個平台。

連點兩下
========

.. code-block:: python

   ac.click_mouse("mouse_left", x=500, y=300, clicks=2, interval=0.06)

Windows 與 X11 依兩次點擊的時間與距離判斷是否為連點，所以 ``interval`` 要小於系統的連點時間，Windows 預設是 500 毫秒。
macOS 的程式則讀取事件裡的點擊次數；AutoControl 會填好它，而 ``interval`` 大於系統的連點時間時，每次點擊都算單擊。

按住與拖曳
==========

.. code-block:: python

   ac.press_mouse("mouse_left", x=200, y=200)
   ac.set_mouse_position(600, 400)
   ac.release_mouse("mouse_left")

   ac.tween_drag((200, 200), (600, 400))                    # 相同的拖曳，逐步移動
   ac.drag_path([(200, 200), (400, 250), (600, 400)])       # 經過多個點

許多程式只接受逐步移動的拖曳，這時請用 ``tween_drag``。

捲動
====

.. code-block:: python

   ac.mouse_scroll(5)                    # 向上
   ac.mouse_scroll(-5)                   # 向下
   ac.mouse_scroll(-5, x=400, y=300)     # 指標先移到該處

在 X11 與 Wayland 上，``scroll_direction`` 指定正數的方向：``"scroll_up"`` （預設）、``"scroll_down"``、``"scroll_left"`` 或
``"scroll_right"``。

在 JSON 檔中
============

``AC_set_mouse_position``、``AC_click_mouse``、``AC_press_mouse``、``AC_release_mouse``、``AC_mouse_scroll`` 與
``AC_get_mouse_position`` 使用相同的參數：

.. code-block:: json

   [["AC_click_mouse", {"mouse_keycode": "mouse_left", "x": 500, "y": 300}]]

錯誤
====

按鍵名稱不存在時，拋出 ``AutoControlCantFindKeyException``。座標不是有限的數字時，在指標移動之前就拋出
``AutoControlMouseException``。

另請參閱
========

- :doc:`/Zh/doc/image/image_doc` 點擊圖片，而不是座標。
- :doc:`/Zh/doc/new_features/v4_features_doc` 有看起來像人操作的移動方式。
- :doc:`/Zh/doc/background_desktop/background_desktop_doc` 不佔用你的指標就能點擊。
