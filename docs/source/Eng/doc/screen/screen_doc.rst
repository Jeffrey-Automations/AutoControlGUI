======
Screen
======

.. code-block:: python

   import je_auto_control as ac

   width, height = ac.screen_size()
   ac.screenshot("screen.png")
   ac.screenshot("part.png", screen_region=[100, 100, 500, 400])    # left, top, right, bottom
   red, green, blue = ac.get_pixel(500, 300)

``screenshot`` also returns the picture, so the file name can be left out. Without ``screen_region`` it takes the
main screen.

The region uses the same coordinates as the mouse, and on Windows it may lie on any screen. The picture is always
as large as the region: what lies outside every screen is black. A region that touches no screen raises
``AutoControlScreenException``.

Wait for the screen
===================

.. code-block:: python

   ac.wait_until_screen_stable(timeout_s=10)
   ac.wait_until_pixel_changes(x=500, y=300, timeout_s=10)
   outcome = ac.wait_until_color(region=[100, 100, 200, 200], target_rgb=[0, 160, 0], timeout_s=10)
   print(outcome.succeeded, outcome.reason)

These do not raise an error when the time is up, so look at ``succeeded``.

Several screens
===============

.. code-block:: python

   for monitor in ac.enumerate_monitors():
       print(monitor)

On Windows, importing the package makes the process *per-monitor DPI aware*: every screen is addressed in its own
pixels, whatever its scale, and pictures are not resized. Recordings and pictures made on a scaled second screen
with version 0.0.228 or earlier have to be made again.

In a JSON file
==============

.. code-block:: json

   [
     ["AC_screenshot", {"file_path": "part.png", "screen_region": [100, 100, 500, 400]}],
     ["AC_wait_pixel", {"x": 500, "y": 300, "rgb": [0, 160, 0], "timeout": 10}]
   ]

See also
========

- :doc:`/Eng/doc/image/image_doc` and :doc:`/Eng/doc/ocr_backends/ocr_backends_doc` find things in the picture.
- :doc:`/Eng/doc/new_features/v136_features_doc` works out positions across screens.
