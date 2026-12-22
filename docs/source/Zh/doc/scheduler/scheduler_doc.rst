============
定時執行流程
============

.. code-block:: python

   import time
   import je_auto_control as ac

   ac.default_scheduler.add_job("backup.json", interval_seconds=3600)       # 每小時
   ac.default_scheduler.add_cron_job("report.json", "0 9 * * 1-5")          # 週一到週五 09:00
   ac.default_scheduler.start()

   while True:              # 這個程式執行期間，排程器才會運作
       time.sleep(60)

視窗的 **排程器** 頁有相同的功能，在視窗開啟期間持續運作。

固定間隔
========

``add_job(script_path, interval_seconds, repeat=True, max_runs=None, job_id=None)`` 在一個間隔之後第一次執行流程。``repeat=False`` 只執行一次，
``max_runs`` 在執行指定次數後結束。

Cron
====

``add_cron_job(script_path, cron_expression, max_runs=None, job_id=None)`` 使用常見的五個欄位，以本地時間計算：

.. code-block:: text

   分  時  日  月  星期（0 是星期日）

   0 9 * * 1-5        週一到週五 09:00
   */15 * * * *       每 15 分鐘
   30 23 1 * *        每月 1 日 23:30

查看與更改工作
==============

.. code-block:: python

   job = ac.default_scheduler.add_job("backup.json", 3600, job_id="backup")

   for job in ac.default_scheduler.list_jobs():
       print(job.job_id, job.runs, job.enabled)

   ac.default_scheduler.set_enabled("backup", False)     # 暫停
   ac.default_scheduler.remove_job("backup")
   ac.default_scheduler.stop()

工作一次執行一個，所以時間長的工作會讓其他工作延後，但同一個工作不會重疊執行。暫停的工作不會補做錯過的次數。程式結束後，工作不會保留。

執行失敗時
==========

排程器會繼續運作，執行歷史會留下錯誤與截圖：

.. code-block:: python

   print(ac.default_history_store.list_runs(limit=5))

其他啟動流程的方式
==================

- 用快捷鍵：``ac.default_hotkey_daemon.bind("ctrl+alt+1", "hello.json")``，然後 ``.start()``。
- 用畫面上的東西、檔案或電子郵件：:doc:`/Zh/doc/new_features/new_features_doc`。
- 用系統自己的排程：讓它執行 ``je_auto_control run flow.json``。這樣重新開機後也有效。
