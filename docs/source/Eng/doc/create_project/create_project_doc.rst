===============
Start a project
===============

.. code-block:: bash

   python -m je_auto_control --create_project path/to/project

.. code-block:: python

   import je_auto_control as ac

   ac.create_project_dir("path/to/project")                     # makes path/to/project/AutoControl
   ac.create_project_dir("path/to/project", "MyFlows")          # makes path/to/project/MyFlows

.. code-block:: text

   AutoControl/
     keyword/
       keyword1.json           types text and writes a report
       keyword2.json           moves the mouse and writes a report
       bad_keyword_1.json      is refused, to show what that looks like
     executor/
       executor_one_file.py    runs keyword1.json
       executor_folder.py      runs every file in keyword/ except bad_*.json
       executor_bad_file.py    runs bad_keyword_1.json and ends with the error

The examples really move the mouse and type, into the window in front. Open an empty editor before you start one.

Files that already exist are left alone; ``overwrite=True`` replaces them. The function returns the files it wrote and
the ones it skipped. The scripts find ``keyword/`` from their own place, so the project can be moved.
