======
緊急鍵
======

會移動滑鼠的腳本可能很難停下來。請在腳本開始之前開啟緊急鍵：

.. code-block:: python

   import je_auto_control as ac

   ac.CriticalExit().init_critical_exit()

   while True:
       ac.set_mouse_position(200, 400)
       ac.set_mouse_position(400, 600)

現在按 **F7** 就會結束程式，即使它正在暫停或等待：主執行緒會收到 ``KeyboardInterrupt``。除非你開啟，否則這個鍵沒有作用。

使用其他按鍵：

.. code-block:: python

   critical = ac.CriticalExit()
   critical.set_critical_key("escape")
   critical.init_critical_exit()

``critical.stop()`` 會關閉它。按鍵名稱不存在時，拋出 ``AutoControlCantFindKeyException``。

開始監聽之前按下的鍵不算。``finally`` 中的清理仍會執行，因為 ``KeyboardInterrupt`` 會經過它。

在 Wayland 上，沒有程式能監看鍵盤，所以請在終端機按 Ctrl+C。在視窗中，**停止** （Ctrl+4）會停止正在執行的工作，而不會結束程式。
