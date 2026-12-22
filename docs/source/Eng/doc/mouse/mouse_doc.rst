=====
Mouse
=====

.. code-block:: python

   import je_auto_control as ac

   ac.set_mouse_position(500, 300)
   ac.click_mouse("mouse_left")
   ac.click_mouse("mouse_right", x=800, y=400)      # moves there first
   print(ac.get_mouse_position())

Coordinates count from the top left of the main screen. A screen to the left of it or above it has negative
coordinates. A fraction is rounded to the nearest pixel.

Buttons
=======

``mouse_left``, ``mouse_right`` and ``mouse_middle`` work everywhere; Windows and X11 add ``mouse_x1`` and ``mouse_x2``.
``ac.mouse_keys_table`` holds what the computer you are on accepts, and :doc:`/API/special/mouse_keys` lists every
platform.

Double click
============

.. code-block:: python

   ac.click_mouse("mouse_left", x=500, y=300, clicks=2, interval=0.06)

Windows and X11 recognise a double click by the time and distance between the clicks, so keep ``interval`` below
the system's double-click time, 500 ms by default on Windows. macOS programs read a click count from the event
instead; AutoControl sets it, and when ``interval`` is longer than the system's time each click counts as a single
one.

Hold and drag
=============

.. code-block:: python

   ac.press_mouse("mouse_left", x=200, y=200)
   ac.set_mouse_position(600, 400)
   ac.release_mouse("mouse_left")

   ac.tween_drag((200, 200), (600, 400))                    # the same, moving gradually
   ac.drag_path([(200, 200), (400, 250), (600, 400)])       # through several points

Many programs only accept a drag that moves gradually. Use ``tween_drag`` for those.

Scroll
======

.. code-block:: python

   ac.mouse_scroll(5)                    # up
   ac.mouse_scroll(-5)                   # down
   ac.mouse_scroll(-5, x=400, y=300)     # with the pointer there

On X11 and Wayland, ``scroll_direction`` names the direction a positive number takes: ``"scroll_up"`` (the
default), ``"scroll_down"``, ``"scroll_left"`` or ``"scroll_right"``.

In a JSON file
==============

``AC_set_mouse_position``, ``AC_click_mouse``, ``AC_press_mouse``, ``AC_release_mouse``, ``AC_mouse_scroll`` and
``AC_get_mouse_position`` take the same arguments:

.. code-block:: json

   [["AC_click_mouse", {"mouse_keycode": "mouse_left", "x": 500, "y": 300}]]

Errors
======

An unknown button raises ``AutoControlCantFindKeyException``. A coordinate that is not a finite number raises
``AutoControlMouseException`` before the pointer moves.

See also
========

- :doc:`/Eng/doc/image/image_doc` clicks on a picture instead of a position.
- :doc:`/Eng/doc/new_features/v4_features_doc` has movement that looks human.
- :doc:`/Eng/doc/background_desktop/background_desktop_doc` clicks without using your pointer.
