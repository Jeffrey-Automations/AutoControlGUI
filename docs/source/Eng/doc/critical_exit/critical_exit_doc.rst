=============
Emergency key
=============

A script that moves the mouse can make it hard to stop. Turn on the emergency key before the script starts:

.. code-block:: python

   import je_auto_control as ac

   ac.CriticalExit().init_critical_exit()

   while True:
       ac.set_mouse_position(200, 400)
       ac.set_mouse_position(400, 600)

**F7** now ends the program, also while it sleeps or waits: the main thread gets a ``KeyboardInterrupt``. The key is
off unless you turn it on.

Another key:

.. code-block:: python

   critical = ac.CriticalExit()
   critical.set_critical_key("escape")
   critical.init_critical_exit()

``critical.stop()`` turns it off again. An unknown key name raises ``AutoControlCantFindKeyException``.

A press from before the listener started does not count. Cleaning up in ``finally`` still works, because
``KeyboardInterrupt`` passes through it.

On Wayland no program can watch the keyboard, so use Ctrl+C in the terminal there. In the window, **Stop** (Ctrl+4)
stops whatever runs without ending the program.
