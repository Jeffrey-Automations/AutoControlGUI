=======
Windows
=======

Guide: :doc:`/Eng/doc/window/window_doc`. All of them look for the first window whose title contains the text.

.. function:: list_windows(titled_only=False)

   Every window as ``(handle, title)``. Empty on Wayland.

.. function:: find_window(title_substring, case_sensitive=False)

   The first match as ``(handle, title)``, or ``None``.

.. function:: foreground_window()

   The window in front as ``(handle, title)``, or ``None``.

.. function:: wait_for_window(title_substring, timeout=10.0, poll=0.5, case_sensitive=False)

   Waits for it and returns its handle.

.. function:: focus_window(title_substring, case_sensitive=False)

   Brings it to the front.

   :raises AutoControlActionException: there is no such window

.. function:: get_window_geometry(title, case_sensitive=False)

   Its position and size, or ``None``.

.. function:: move_window_by_title(title_substring, x, y, width=None, height=None, case_sensitive=False)

   Moves it, and resizes it when a size is given. Returns whether it worked.

.. function:: minimize_window_by_title(title_substring, case_sensitive=False)

   Minimizes it. Returns whether it worked.

.. function:: close_window_by_title(title_substring, case_sensitive=False)

   Asks it to close. Returns ``False`` when there is no such window.
