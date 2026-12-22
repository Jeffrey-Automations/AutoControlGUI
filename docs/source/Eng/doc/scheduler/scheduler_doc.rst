=================
Run flows on time
=================

.. code-block:: python

   import time
   import je_auto_control as ac

   ac.default_scheduler.add_job("backup.json", interval_seconds=3600)       # every hour
   ac.default_scheduler.add_cron_job("report.json", "0 9 * * 1-5")          # 09:00 on weekdays
   ac.default_scheduler.start()

   while True:              # the scheduler runs while this program does
       time.sleep(60)

The window's **Scheduler** page does the same, and keeps going while the window is open.

Intervals
=========

``add_job(script_path, interval_seconds, repeat=True, max_runs=None, job_id=None)`` runs the flow for the first time
after one interval. ``repeat=False`` runs it once, and ``max_runs`` ends it after that many runs.

Cron
====

``add_cron_job(script_path, cron_expression, max_runs=None, job_id=None)`` takes the usual five fields, in local time:

.. code-block:: text

   minute  hour  day of month  month  day of week (0 = Sunday)

   0 9 * * 1-5        09:00, Monday to Friday
   */15 * * * *       every quarter of an hour
   30 23 1 * *        23:30 on the first of the month

Look at and change jobs
=======================

.. code-block:: python

   job = ac.default_scheduler.add_job("backup.json", 3600, job_id="backup")

   for job in ac.default_scheduler.list_jobs():
       print(job.job_id, job.runs, job.enabled)

   ac.default_scheduler.set_enabled("backup", False)     # pause
   ac.default_scheduler.remove_job("backup")
   ac.default_scheduler.stop()

Jobs run one after another, so a long one delays the others and never overlaps with itself. A paused job does not
catch up on what it missed. Jobs are not kept when the program ends.

When a run fails
================

The scheduler goes on. The run history keeps the error and a screenshot:

.. code-block:: python

   print(ac.default_history_store.list_runs(limit=5))

Other ways to start a flow
==========================

- By a hotkey: ``ac.default_hotkey_daemon.bind("ctrl+alt+1", "hello.json")``, then ``.start()``.
- By something on the screen, a file or an e-mail: :doc:`/Eng/doc/new_features/new_features_doc`.
- By your system's own scheduler: let it call ``je_auto_control run flow.json``. That also survives a restart.
