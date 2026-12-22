=======
Reports
=======

A report lists every step that ran, its arguments, the time, and the error if there was one. Turn recording on before
the steps, and write the report after them:

.. code-block:: json

   [
     ["AC_set_record_enable", {"set_enable": true}],
     ["AC_write", {"write_string": "Hello"}],
     ["AC_generate_html_report", {"html_name": "report"}]
   ]

The same from Python:

.. code-block:: python

   import je_auto_control as ac

   ac.test_record_instance.set_record_enable(True)
   ac.write("Hello")
   ac.generate_html_report("report")

.. list-table::
   :header-rows: 1
   :widths: 30 34 36

   * - Command
     - Argument
     - Writes
   * - ``AC_generate_html_report``
     - ``html_name``
     - ``report.html``
   * - ``AC_generate_json_report``
     - ``json_file_name``
     - ``report_success.json``, ``report_failure.json``
   * - ``AC_generate_xml_report``
     - ``xml_file_name``
     - ``report_success.xml``, ``report_failure.xml``

Give the name without its ending. The HTML file shows failed steps in red. With nothing recorded, the commands fail
with ``Record is None``.

``generate_html()``, ``generate_json()`` and ``generate_xml()`` return the content instead of writing a file. The last
two return two values, for the steps that worked and those that failed.
``ac.test_record_instance.clean_record()`` starts over.

Text passed to ``write`` is part of the report. Use ``write_secret`` for passwords.

Test suites
===========

``AC_run_suite`` runs several flows as tests, and writes a JUnit file that CI systems read:

.. code-block:: json

   [["AC_run_suite", {"junit_path": "junit.xml", "spec": {"name": "smoke", "cases": [
     {"name": "opens", "actions": [["AC_assert_window", {"title": "Notepad"}]]}
   ]}}]]

See :doc:`/Eng/doc/new_features/v3_features_doc`.

What ran earlier
================

Runs started by the scheduler, a trigger, a hotkey or the window are kept in the run history, with a screenshot of
each failure:

.. code-block:: python

   for run in ac.default_history_store.list_runs(limit=10):
       print(run)

``je_auto_control run flow.json --history`` puts a run from the command line there too.
