==========
錄製與重播
==========

.. code-block:: bash

   je_auto_control record out.json --duration 10
   je_auto_control run out.json

不加 ``--duration`` 時，在終端機按 Enter 停止。在 Python 中：

.. code-block:: python

   import time
   import je_auto_control as ac

   if ac.record():
       time.sleep(5)
       actions = ac.stop_record()
       ac.execute_action(actions)

無法開始錄製時，``record()`` 傳回 ``False``，紀錄檔會說明原因。

兩種錄製內容
============

``stop_record()`` 傳回給執行器使用的步驟：按了什麼、在哪裡按，不包含間隔時間。``stop_record_timeline()`` 傳回全部內容，包含放開、滾輪與事件之間的時間，
所以拖曳仍然是拖曳。用 ``replay_timeline`` 重播它：

.. code-block:: python

   ac.record()
   time.sleep(5)
   events = ac.stop_record_timeline()
   ac.replay_timeline(events, speed=2.0)      # 兩倍速

編輯錄製內容
============

錄製的內容是座標，所以重要的點擊請換成用 :doc:`圖片 </Zh/doc/image/image_doc>` 或名稱尋找。視窗的 **錄製後製** 頁可以編輯錄製內容，下列函式的作用相同。
每個函式都傳回新的清單，不會改動原本的清單。

.. code-block:: python

   actions = ac.dedupe_moves(actions)                 # 連續移動只保留最後一次
   actions = ac.merge_sleeps(actions)                 # 把多次暫停合併成一次
   actions = ac.trim_actions(actions, 2, -1)          # 剪掉頭尾
   actions = ac.adjust_delays(actions, 0.5)           # 暫停時間減半
   actions = ac.scale_coordinates(actions, 1.5, 1.5)  # 用於較大的螢幕
   ac.write_action_json("out.json", actions)

``insert_action``、``remove_action`` 與 ``filter_actions`` 用來更改個別步驟。

平台
====

Windows 與 X11 不需要其他設定。macOS 需要「輔助使用」權限。Wayland 不允許任何程式監看鍵盤與滑鼠，所以 ``record()`` 在那裡傳回 ``False``。仍有兩種方式可用：

- ``InputStepLog`` 記下你自己的腳本執行的步驟。
- ``PhysicalRecorder`` 讀取 ``JE_AUTOCONTROL_WAYLAND_RECORD_DEVICES`` 指定的裝置。
