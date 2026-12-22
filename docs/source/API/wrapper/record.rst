=================
Record and replay
=================

Guide: :doc:`/Eng/doc/record/record_doc`.

.. function:: record()

   Starts to record the keyboard and mouse. Returns whether it started; if not, the log says why.

.. function:: stop_record()

   Stops, and returns what was pressed and where as steps for ``execute_action``.

.. function:: stop_record_timeline()

   Stops, and returns every event with the time since the one before: presses, releases, moves and the wheel.

.. function:: replay_timeline(events, *, speed=1.0, sink=None, sleep=None, min_gap=0.0, max_gap=None)

   Replays what ``stop_record_timeline`` returned, and returns how many events were played.

   :param float speed: 2.0 is twice as fast
   :param float min_gap: the shortest pause between two events, in seconds
   :param float max_gap: the longest one
   :param sink: a function that receives the events instead of the mouse and keyboard
   :param sleep: a function that waits instead of the usual pause
