===========
Quick Start
===========

Move, click and type
====================

.. code-block:: python

   import je_auto_control as ac

   ac.set_mouse_position(500, 300)
   ac.click_mouse("mouse_left")
   ac.write("Hello from AutoControl")
   ac.hotkey(["ctrl", "s"])            # "command" instead of "ctrl" on macOS
   ac.screenshot("screen.png")

To stop a script that has gone wrong, turn on the :doc:`emergency key </Eng/doc/critical_exit/critical_exit_doc>`
before it starts.

Find things instead of counting pixels
======================================

A position is only right until a window moves. Look for the thing itself, in the first of these ways that works
for your program:

.. code-block:: python

   import je_auto_control as ac

   ac.click_accessibility_element(name="Save")                               # by the control's name
   ac.locate_and_click("save.png", "mouse_left", detect_threshold=0.9)       # by a picture
   ac.click_text("Save")                                                     # by its text (needs OCR)
   ac.click_by_description("the Save button")                                # by a vision model

Write a flow
============

A flow is a JSON file: a list of steps, each a command and its arguments. Save this as ``hello.json``:

.. code-block:: json

   [
     ["AC_write", {"write_string": "Hello ${who}"}],
     ["AC_type_keyboard", {"keycode": "enter"}]
   ]

.. code-block:: bash

   je_auto_control run hello.json --var who=world --dry-run    # shows what would run
   je_auto_control run hello.json --var who=world

From Python, ``ac.execute_action(ac.read_action_json("hello.json"))`` runs the same file.
:doc:`/Eng/doc/keyword_and_executor/keyword_and_executor_doc` goes on with variables, conditions and error handling.

Record instead of writing
=========================

.. code-block:: bash

   je_auto_control record out.json --duration 10
   je_auto_control run out.json

Let an AI client use it
=======================

``je_auto_control_mcp`` is an MCP server that a client starts for itself. ``je_auto_control_mcp --read-only``
lets it look and not act. See :doc:`/Eng/doc/mcp_server/mcp_server_doc`.

What next
=========

- :doc:`/Eng/eng_index` is the user guide, arranged by task.
- :doc:`/getting_started/run_in_ci` covers GitHub Actions, GitLab CI and Kubernetes.
- :doc:`/API/api_index` lists functions and their arguments.
