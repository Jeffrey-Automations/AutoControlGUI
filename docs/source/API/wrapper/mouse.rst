=====
Mouse
=====

Guide: :doc:`/Eng/doc/mouse/mouse_doc`. Buttons: :doc:`/API/special/mouse_keys`.

.. function:: get_mouse_position()

   The pointer's position as ``(x, y)``, or ``None`` when it cannot be read.

.. function:: set_mouse_position(x, y)

   Moves the pointer. Returns ``(x, y)``.

   :raises AutoControlMouseException: a coordinate is not a finite number

.. function:: click_mouse(mouse_keycode, x=None, y=None, clicks=1, interval=0.0)

   Presses and releases a button, at the pointer or at ``x``, ``y``.

   :param mouse_keycode: the button's name, or its code
   :param int clicks: how often; 2 is a double click
   :param float interval: seconds between the clicks
   :returns: ``(button, x, y)``
   :raises AutoControlCantFindKeyException: there is no such button

.. function:: press_mouse(mouse_keycode, x=None, y=None)

   Holds a button down until ``release_mouse``.

.. function:: release_mouse(mouse_keycode, x=None, y=None)

   Lets go of a button.

.. function:: mouse_scroll(scroll_value, x=None, y=None, scroll_direction="scroll_up")

   Turns the wheel: a positive number goes up, a negative one down.

   :param str scroll_direction: which way a positive number goes. X11 and Wayland only: ``"scroll_up"``,
      ``"scroll_down"``, ``"scroll_left"`` or ``"scroll_right"``

``mouse_keys_table`` holds the names and codes of the buttons on this platform.
