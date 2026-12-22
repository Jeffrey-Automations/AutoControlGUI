=================
Record and replay
=================

.. code-block:: bash

   je_auto_control record out.json --duration 10
   je_auto_control run out.json

Without ``--duration``, press Enter in the terminal to stop. From Python:

.. code-block:: python

   import time
   import je_auto_control as ac

   if ac.record():
       time.sleep(5)
       actions = ac.stop_record()
       ac.execute_action(actions)

``record()`` returns ``False`` when recording cannot start, and the log says why.

Two kinds of recording
======================

``stop_record()`` returns a list of steps for the executor: what was pressed and where, without the time between.
``stop_record_timeline()`` returns everything, including releases, the wheel and the time between events, so a drag
stays a drag. Replay it with ``replay_timeline``:

.. code-block:: python

   ac.record()
   time.sleep(5)
   events = ac.stop_record_timeline()
   ac.replay_timeline(events, speed=2.0)      # twice as fast

Edit a recording
================

A recording holds positions, so replace the clicks that matter with a search, by :doc:`picture
</Eng/doc/image/image_doc>` or by name. The window's **Recording Editor** page edits a recording, and these functions
do the same. Each returns a new list and leaves the old one alone.

.. code-block:: python

   actions = ac.dedupe_moves(actions)                 # keep the last of a run of moves
   actions = ac.merge_sleeps(actions)                 # one pause instead of several
   actions = ac.trim_actions(actions, 2, -1)          # cut both ends
   actions = ac.adjust_delays(actions, 0.5)           # pauses half as long
   actions = ac.scale_coordinates(actions, 1.5, 1.5)  # for a larger screen
   ac.write_action_json("out.json", actions)

``insert_action``, ``remove_action`` and ``filter_actions`` change single steps.

Platforms
=========

Windows and X11 need nothing else. macOS needs the Accessibility permission. Wayland allows no program to watch the
keyboard and mouse, so ``record()`` returns ``False`` there. Two things still work:

- ``InputStepLog`` keeps the steps your own script performs.
- ``PhysicalRecorder`` reads the devices that ``JE_AUTOCONTROL_WAYLAND_RECORD_DEVICES`` names.
