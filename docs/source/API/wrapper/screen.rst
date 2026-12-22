======
Screen
======

Guide: :doc:`/Eng/doc/screen/screen_doc`.

.. function:: screen_size()

   The main screen's ``(width, height)``.

.. function:: screenshot(file_path=None, screen_region=None)

   Takes a picture of the main screen, or of a region on any screen, and returns it.

   :param str file_path: where to save it; without one it is only returned
   :param list screen_region: ``[left, top, right, bottom]``
   :raises AutoControlScreenException: the region touches no screen

.. function:: get_pixel(x, y, hwnd=None)

   The colour of a point as ``(red, green, blue)``.

   :param hwnd: a window to read from instead of the screen, on Windows
