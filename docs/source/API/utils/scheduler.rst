=========
Scheduler
=========

Guide: :doc:`/Eng/doc/scheduler/scheduler_doc`. ``default_scheduler`` is the scheduler the window uses too.

.. class:: Scheduler(executor=None, tick_seconds=0.5)

   Runs action files at intervals or at times. Its thread ends with the program.

   :param executor: a function that receives the steps, instead of ``execute_action``
   :param float tick_seconds: how often it looks for jobs that are due

   .. method:: add_job(script_path, interval_seconds, repeat=True, max_runs=None, job_id=None)

      Runs the file every ``interval_seconds``, for the first time after one interval. Returns a ``ScheduledJob``.

   .. method:: add_cron_job(script_path, cron_expression, max_runs=None, job_id=None)

      Runs the file at the times of a five-field cron expression, in local time.

   .. method:: list_jobs()

      Every job, with ``job_id``, ``script_path``, ``runs``, ``max_runs`` and ``enabled``.

   .. method:: set_enabled(job_id, enabled)

      Pauses or resumes a job. Returns whether there is one.

   .. method:: remove_job(job_id)

      Removes a job. Returns whether there was one.

   .. method:: start()

      Starts the thread.

   .. method:: stop(timeout=2.0)

      Ends the thread and waits up to ``timeout`` seconds for it.
