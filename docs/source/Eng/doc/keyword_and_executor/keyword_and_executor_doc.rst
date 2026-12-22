======================
Flows and the executor
======================

A flow is a list of steps in a JSON file. Each step is the name of a command and its arguments:

.. code-block:: json

   [
     ["AC_set_mouse_position", {"x": 500, "y": 300}],
     ["AC_click_mouse", {"mouse_keycode": "mouse_left"}],
     ["AC_write", {"write_string": "Hello ${who}"}]
   ]

.. code-block:: bash

   je_auto_control validate hello.json                  # checks the names, runs nothing
   je_auto_control run hello.json --var who=world

.. code-block:: python

   import je_auto_control as ac

   result = ac.execute_action(ac.read_action_json("hello.json"))
   ac.execute_files(ac.get_dir_files_as_list("flows"))              # every .json file in a folder

The result has one entry for each step, with what the step returned or its error.

Find a command
==============

``je_auto_control list-commands --filter window`` lists the commands whose names contain a word. The Script Builder
in the :doc:`window </Eng/doc/gui/gui_doc>` shows the arguments of each one. Most commands take the same arguments as
the Python function they call.

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - For
     - Commands to start with
   * - Mouse
     - ``AC_click_mouse``, ``AC_set_mouse_position``, ``AC_press_mouse``, ``AC_release_mouse``, ``AC_mouse_scroll``
   * - Keyboard
     - ``AC_write``, ``AC_type_keyboard``, ``AC_hotkey``, ``AC_write_secret``
   * - Finding things
     - ``AC_a11y_click``, ``AC_locate_and_click``, ``AC_click_text``, ``AC_vlm_click``
   * - Waiting
     - ``AC_wait_text``, ``AC_wait_image``, ``AC_wait_window``, ``AC_wait_pixel``, ``AC_sleep``
   * - Checking
     - ``AC_assert_text``, ``AC_assert_image``, ``AC_assert_window``, ``AC_assert_var``
   * - Screen
     - ``AC_screenshot``, ``AC_screen_size``
   * - Reports
     - ``AC_set_record_enable``, ``AC_generate_html_report``, ``AC_generate_json_report``, ``AC_generate_xml_report``
   * - Other flows and programs
     - ``AC_execute_action``, ``AC_execute_files``, ``AC_shell_command``, ``AC_execute_process``

An on/off argument takes ``true`` or ``false``. As text, ``"true"``, ``"yes"``, ``"on"`` and ``"1"`` mean on, and
anything else means off.

Variables
=========

``${name}`` is replaced when the step runs. A value comes from ``--var``, from ``AC_set_var``, from a loop, or from a
command whose name ends in ``_to_var``, such as ``AC_ocr_to_var`` and ``AC_shell_to_var``.

.. code-block:: json

   [
     ["AC_set_var", {"name": "count", "value": 1}],
     ["AC_inc_var", {"name": "count", "by": 2}],
     ["AC_write", {"write_string": "${count}"}]
   ]

``${person.name}`` reads a field of a row or object and ``${names.0}`` an item of a list. Commands that take a variable's
*name*, such as ``AC_if_var``, accept the same paths. A placeholder for which there is no variable is an error.

An argument that is nothing but ``"${count}"`` keeps the type of the value; inside other text it becomes text.
``${secrets.NAME}`` reads from the secret store and is masked in every log.

Decide
======

.. code-block:: json

   [
     ["AC_if_var", {"name": "count", "op": "gt", "value": 2,
       "then": [["AC_write", {"write_string": "many"}]],
       "else": [["AC_write", {"write_string": "few"}]]}],
     ["AC_if_image_found", {"image": "update.png", "threshold": 0.9,
       "then": [["AC_a11y_click", {"name": "Later"}]]}]
   ]

``op`` is one of ``eq``, ``ne``, ``lt``, ``le``, ``gt``, ``ge``, ``contains``, ``startswith`` and ``endswith``.
``AC_if_pixel`` compares the colour of a point.

Repeat
======

.. code-block:: json

   [
     ["AC_loop", {"times": 3, "body": [["AC_type_keyboard", {"keycode": "tab"}]]}],
     ["AC_for_each", {"items": ["a", "b"], "as": "letter", "body": [
       ["AC_write", {"write_string": "${letter}"}]
     ]}],
     ["AC_for_each_row", {"source": {"kind": "csv", "path": "people.csv"}, "as": "person", "body": [
       ["AC_write", {"write_string": "${person.name}"}]
     ]}],
     ["AC_while_image", {"image": "loading.png", "max_iter": 60, "body": [["AC_sleep", {"seconds": 1}]]}]
   ]

``AC_while_var`` repeats while a variable compares as asked. ``AC_break`` leaves a loop and ``AC_continue`` goes on
with the next pass. ``AC_for_each_row`` reads CSV, JSON, SQLite and Excel.

Recover
=======

.. code-block:: json

   [
     ["AC_retry", {"max_attempts": 3, "backoff": 0.5, "body": [
       ["AC_a11y_click", {"name": "Sign in"}],
       ["AC_wait_text", {"target": "Welcome", "timeout": 10}]
     ]}],
     ["AC_try", {
       "body": [["AC_locate_and_click", {"image": "save.png", "mouse_keycode": "mouse_left"}]],
       "error_var": "why",
       "catch": [["AC_screenshot", {"file_path": "failed.png"}]],
       "finally": [["AC_a11y_click", {"name": "Close"}]]}]
   ]

``AC_try`` goes on after ``catch`` unless ``"reraise": true`` is given.

Reuse and run together
======================

.. code-block:: json

   [
     ["AC_define_macro", {"name": "greet", "params": ["who"], "body": [
       ["AC_write", {"write_string": "Hello ${who}"}]
     ]}],
     ["AC_call_macro", {"name": "greet", "args": {"who": "Ann"}}],
     ["AC_parallel", {"branches": [
       [["AC_wait_text", {"target": "Done"}]],
       [["AC_wait_image", {"image": "error.png"}]]
     ]}]
   ]

``AC_parallel`` ends when every branch has ended.

When a step fails
=================

All command names are checked before the first step runs. After that:

- A failed step puts its error into the result, and the next step runs. ``je_auto_control run`` then ends with exit
  code 1. ``execute_action(steps, raise_on_error=True)`` raises at the first error instead.
- A failed check (``AC_assert_*``) ends the flow, unless it is inside ``AC_try`` or ``AC_retry``.
- ``AC_break``, ``AC_continue``, a stop request, Ctrl+C and the end of the program are never treated as errors.

An error that is not one of the library's own or Python's common ones, such as ``cv2.error`` or a plugin's, arrives as
``AutoControlForeignException``. Its ``original`` holds the error itself.

Stop a flow
===========

Give the flow a name and stop it from another thread or another flow:

.. code-block:: json

   [["AC_run_stoppable", {"run_id": "night", "body": [["AC_sleep", {"seconds": 3600}]]}]]

.. code-block:: json

   [["AC_stop_execution", {"run_id": "night"}]]

Without ``run_id``, ``AC_stop_execution`` stops every flow that was started this way. The window's **Stop** does the
same. The flow ends with ``ExecutionStopped``.

Waiting commands end at once: pauses, searches, OCR, model calls, HTTP requests, ``adb`` and commands that wait for
a program's output. What cannot be interrupted finishes in the background and its result is dropped. Three things
take longer:

- Setting a value or pressing a control through accessibility gets up to 5 seconds to finish. If it does not,
  ``AccessibilityWriteOutcomeUnknown`` says that it may or may not have happened.
- ``AC_parallel`` ends when its last branch does.
- A screen recording is closed properly first.

``AC_send_email`` may have sent the message when it is stopped.

Use your own Python functions
=============================

A flow can load a Python package, but only one you have allowed. Otherwise any flow could run anything.

.. code-block:: json

   [
     ["AC_add_package_to_executor", ["time"]],
     ["time_sleep", [2]]
   ]

.. code-block:: bash

   je_auto_control run flow.json --allow-package time
   JE_AUTOCONTROL_ALLOWED_PACKAGES=time,my_plugins je_auto_control start-server

.. code-block:: python

   ac.executor.allow_packages("time")

Each function becomes a command named after the package and the function. Give the arguments as a list when the
function, like ``time.sleep``, takes none by name. Allowing a package allows its submodules.
No command can allow one, so a flow cannot do it for itself.

To add a single function as a command:

.. code-block:: python

   def greet(name):
       print("Hello", name)

   ac.add_command_to_executor({"AC_greet": greet})
   ac.execute_action([["AC_greet", {"name": "Ann"}]])

Limits and permissions
======================

These matter when several people or programs share one process.

**Stored flows keep their owner.** A macro or a voice command remembers who registered it. When it runs, both that
person and whoever starts it need the permission each step asks for. A user can redefine only their own macros. MCP
clients without a name are treated as separate users.

**Named stores hold 1,024 names each.** These are the stores of ``AC_cas_put``, ``AC_dedup_check``,
``AC_idempotency_begin``, ``AC_bulkhead_run``, ``AC_sequence_observe`` and ``AC_outbox_enqueue``. A name too many
raises ``RegistryFullError``; the existing ones keep working. The names are freed when the process ends.

**Generated documents keep references.** ``AC_generate_sop`` and ``AC_generate_code`` fill in the variables they know.
Secrets, and names that only exist while the flow runs, are written as they stand.

**Values from the environment are masked.** ``AC_resolve_ref`` returns the value of an ``env://`` reference, and the
rest of the run shows ``***`` instead of it in logs and results. A ``file://`` value is not masked.
