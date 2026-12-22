========
程式視窗
========

用標題的一部分尋找程式的視窗，並在輸入之前把它移到最前面：

.. code-block:: python

   import je_auto_control as ac

   ac.wait_for_window("Notepad", timeout=10)
   ac.focus_window("Notepad")
   ac.write("Hello")

除非指定 ``case_sensitive=True``，否則不分大小寫。

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - 函式
     - 作用
   * - ``list_windows()``
     - 所有視窗的 ``(handle, title)``；``titled_only=True`` 會略過沒有標題的視窗
   * - ``find_window("Notepad")``
     - 第一個相符的視窗，或 ``None``
   * - ``foreground_window()``
     - 最前面的視窗
   * - ``get_window_geometry("Notepad")``
     - 位置與大小，或 ``None``
   * - ``move_window_by_title("Notepad", 0, 0, 800, 600)``
     - 移動並調整大小
   * - ``minimize_window_by_title("Notepad")``
     - 最小化
   * - ``close_window_by_title("Notepad")``
     - 要求視窗關閉，效果與按下關閉按鈕相同
   * - ``wait_until_window_closed("Notepad")``
     - 等到視窗消失

在 JSON 檔中，對應的指令是 ``AC_list_windows``、``AC_wait_window``、``AC_focus_window``、``AC_move_window``、``AC_minimize_window`` 與
``AC_close_window``：

.. code-block:: json

   [
     ["AC_wait_window", {"title_substring": "Notepad", "timeout": 10}],
     ["AC_focus_window", {"title_substring": "Notepad"}]
   ]

平台
====

支援 Windows、macOS 與 X11。Wayland 不讓程式看到其他程式的視窗，所以 ``list_windows()`` 在那裡會傳回空的清單。

另請參閱
========

- :doc:`/Zh/doc/new_features/v134_features_doc` 排列多個視窗，:doc:`/Zh/doc/new_features/v147_features_doc` 讓視窗保持在最上層。
- :doc:`/Zh/doc/background_desktop/background_desktop_doc` 不必把程式移到最前面就能操作。
