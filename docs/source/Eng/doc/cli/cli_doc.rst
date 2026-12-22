============
Command line
============

.. code-block:: bash

   je_auto_control run flow.json

``python -m je_auto_control.cli`` is the same program, for a computer where the scripts folder is not on ``PATH``.
Every subcommand explains itself with ``--help``.

.. list-table::
   :header-rows: 1
   :widths: 26 74

   * - Subcommand
     - What it does
   * - ``run``
     - Runs a flow
   * - ``validate``, ``lint``
     - Check the names of the commands in a flow without running it. The two are the same.
   * - ``fmt``
     - Rewrites a flow with standard indentation; ``--check`` only reports
   * - ``list-commands``
     - Lists the ``AC_*`` commands; ``--filter window`` narrows the list, ``--json`` prints JSON
   * - ``record``
     - Records the mouse and keyboard into a flow
   * - ``codegen``
     - Turns a flow into a test for pytest, Python or Robot Framework
   * - ``journal``
     - Prints what a recorded run did
   * - ``start-server``, ``start-rest``
     - Start a server for other programs
   * - ``users``
     - Manages the users of the servers
   * - ``agent-task``
     - Works with the agent service, see :doc:`/Eng/doc/ai_agents/ai_agents_doc`
   * - ``failure-bundle``
     - Packs a log, a screenshot and diagnostics into a ZIP file, with secrets removed
   * - ``list-jobs``
     - Lists scheduled jobs of its own process, so it is only useful from Python
   * - ``version``
     - Prints the version

A subcommand ends with 0 when it worked and 1 when it did not, so it can be used in scripts and CI.

Run a flow
==========

.. code-block:: bash

   je_auto_control run flow.json --dry-run                          # show the steps, do nothing
   je_auto_control run flow.json --var count=10 --var name=Ann
   je_auto_control run flow.json --allow-package time --allow-package my_plugins

A value of ``--var`` is read as JSON where possible, so ``count`` above is a number. Each run starts with its own
variables and forgets them at the end.

``--allow-package`` names a Python package the flow may load, see :doc:`/Eng/doc/keyword_and_executor/keyword_and_executor_doc`.

The result of each step is printed. The exit code is 1 when a step failed.

Keep a record of a run
======================

.. code-block:: bash

   je_auto_control run flow.json --history                          # in the run history the window shows
   je_auto_control run flow.json --journal run.jsonl                # every step, in a file
   je_auto_control journal run.jsonl --limit 100

``--history-db PATH`` writes the history to another file. ``--journal-run-id ID`` names the run in the journal, and
``journal --run-id ID`` prints only that run.

The journal has one entry when a step starts and one when it ends, so a step without a second entry did not finish.
Known secrets are masked when it is written and again when it is read. A missing file gives an empty list, a damaged one
an error.

Both files must be inside an allowed folder: the current one, your home folder or the temporary folder. Set
``AUTOCONTROL_ALLOWED_PATH_ROOTS`` to use others.

Record and generate
===================

.. code-block:: bash

   je_auto_control record flow.json --duration 10
   je_auto_control codegen flow.json --target pytest -o test_flow.py
   je_auto_control codegen flow.json --target robot -o flow.robot

Without ``--duration``, press Enter to stop recording. ``codegen --failure-bundle`` makes the generated test save a
diagnostic file when it fails.

Start a server
==============

.. code-block:: bash

   je_auto_control start-rest --port 9939
   je_auto_control start-server --port 9938

Both listen on this computer only and print the path of the file that holds the token:
``~/.je_auto_control/rest_server_<port>.token`` and ``socket_server_<port>.token``. Only your account can read it, and it
is removed when the server stops.

.. code-block:: bash

   curl -H "Authorization: Bearer $(cat ~/.je_auto_control/rest_server_9939.token)" \
        -H "Content-Type: application/json" \
        -d '{"actions": [["AC_screen_size"]]}' http://127.0.0.1:9939/execute

With a browser, open ``http://127.0.0.1:9939/dashboard``; ``/docs`` lists every endpoint. The socket server is described
in :doc:`/Eng/doc/socket_driver/socket_driver_doc`.

To choose the token yourself, use ``--token`` or the environment variable: ``AC_TOKEN`` for REST and
``JE_AUTOCONTROL_SOCKET_TOKEN`` for the socket server. ``--token-file`` changes the path of the file.

Ctrl+C or a termination request stops a server. A port that another server uses is refused.

Users
=====

.. code-block:: bash

   export JE_AUTOCONTROL_RBAC_USERS=users.json
   je_auto_control users add alice --role admin
   je_auto_control users add bob --role operator
   je_auto_control users list
   je_auto_control users set-role bob viewer
   je_auto_control users rotate-token bob
   je_auto_control users remove bob

``add`` and ``rotate-token`` show the token once. When this variable is set, the servers accept only the tokens of these
users, and each user may do what the role allows: ``viewer``, ``operator`` or ``admin``. The last admin cannot be removed.
See :doc:`/Eng/doc/operations_layer/operations_layer_doc`.

The older flags
===============

``python -m je_auto_control`` runs flows with flags. It has one feature the subcommands do not have, creating a project:

.. code-block:: bash

   python -m je_auto_control --create_project path/to/project
   python -m je_auto_control --execute_file flow.json
   python -m je_auto_control --execute_dir flows/          # every .json file, subfolders included, sorted
   python -m je_auto_control --execute_str '[["AC_screen_size"]]'

It needs a flag: without one it ends with an error. It does not open the window; that is
``python -c "import je_auto_control; je_auto_control.start_autocontrol_gui()"``.
