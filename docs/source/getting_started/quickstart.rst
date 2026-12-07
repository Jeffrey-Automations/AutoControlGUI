===========
Quick Start
===========

This guide covers the most common AutoControl tasks in a few lines of Python, JSON, or CLI.

Mouse & Keyboard Control
========================

.. code-block:: python

   import je_auto_control as ac

   # Mouse
   x, y = ac.get_mouse_position()
   ac.set_mouse_position(500, 300)
   ac.click_mouse("mouse_left")
   ac.click_mouse("mouse_right", x=800, y=400)
   ac.mouse_scroll(scroll_value=5)

   # Keyboard
   ac.type_keyboard("a")
   ac.write("Hello World")
   ac.hotkey(["ctrl_l", "c"])
   is_pressed = ac.check_key_is_press("shift_l")

Screen Capture & UI Element Location
====================================

Locate interface elements by image template, OCR text, accessibility tree, or vision model:

.. code-block:: python

   import je_auto_control as ac

   # Screen dimensions and screenshots
   width, height = ac.screen_size()
   ac.screenshot("full.png")
   ac.screenshot("region.png", screen_region=[100, 100, 500, 400])

   # Image matching
   cx, cy = ac.locate_image_center("icon.png", detect_threshold=0.85)
   ac.locate_and_click("submit_button.png", mouse_keycode="mouse_left")

   # OCR & accessibility tree
   ac.click_text("Submit")
   ac.click_accessibility_element(name="OK")

Recording & Replaying Actions
=============================

.. code-block:: python

   import time
   import je_auto_control as ac

   ac.record()
   time.sleep(5)
   actions = ac.stop_record()

   # Replay recorded actions
   ac.execute_action(actions)

Declarative JSON Action Files & CLI
===================================

Save reusable steps as ``actions.json``:

.. code-block:: json

   [
       ["AC_set_var", {"name": "msg", "value": "Hello from AutoControl"}],
       ["AC_set_mouse_position", {"x": 500, "y": 300}],
       ["AC_click_mouse", {"mouse_keycode": "mouse_left"}],
       ["AC_write", {"write_string": "${msg}"}],
       ["AC_hotkey", {"key_code_list": ["ctrl_l", "s"]}]
   ]

Run it from the command line (or preview safely with ``--dry-run``):

.. code-block:: bash

   je_auto_control run actions.json --dry-run
   je_auto_control run actions.json --var msg="Updated text"

Or execute it from Python:

.. code-block:: python

   import je_auto_control as ac

   ac.execute_action(ac.read_action_json("actions.json"))

Connecting an AI Client (MCP)
=============================

Start the built-in stdio MCP server:

.. code-block:: bash

   je_auto_control_mcp
   # Or inspection-only mode:
   je_auto_control_mcp --read-only

What's Next?
============

* :doc:`../Eng/eng_index` — English user guides (configuration, MCP, background desktops, AI agents, CLI)
* :doc:`../Zh/zh_index` — 繁體中文使用指南
* :doc:`../API/api_index` — Python API reference
* :doc:`run_in_ci` — Running AutoControl in GitHub Actions, GitLab CI, and Kubernetes
