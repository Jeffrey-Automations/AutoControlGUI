=======
Windows
=======

Find a program's window by part of its title, and bring it to the front before you type:

.. code-block:: python

   import je_auto_control as ac

   ac.wait_for_window("Notepad", timeout=10)
   ac.focus_window("Notepad")
   ac.write("Hello")

Capital letters do not matter unless you pass ``case_sensitive=True``.

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - Function
     - What it does
   * - ``list_windows()``
     - Every window as ``(handle, title)``; ``titled_only=True`` leaves out those without a title
   * - ``find_window("Notepad")``
     - The first match, or ``None``
   * - ``foreground_window()``
     - The window in front
   * - ``get_window_geometry("Notepad")``
     - Its position and size, or ``None``
   * - ``move_window_by_title("Notepad", 0, 0, 800, 600)``
     - Moves and resizes it
   * - ``minimize_window_by_title("Notepad")``
     - Minimizes it
   * - ``close_window_by_title("Notepad")``
     - Asks it to close, as its close button does
   * - ``wait_until_window_closed("Notepad")``
     - Waits until it is gone

In a JSON file these are ``AC_list_windows``, ``AC_wait_window``, ``AC_focus_window``, ``AC_move_window``,
``AC_minimize_window`` and ``AC_close_window``:

.. code-block:: json

   [
     ["AC_wait_window", {"title_substring": "Notepad", "timeout": 10}],
     ["AC_focus_window", {"title_substring": "Notepad"}]
   ]

Platforms
=========

Windows, macOS and X11 are covered. Wayland does not let a program see other programs' windows: ``list_windows()``
returns an empty list there.

See also
========

- :doc:`/Eng/doc/new_features/v134_features_doc` arranges several windows,
  and :doc:`/Eng/doc/new_features/v147_features_doc` keeps one on top.
- :doc:`/Eng/doc/background_desktop/background_desktop_doc` works in a program without bringing it to the front.
