=================
Find by a picture
=================

Guide: :doc:`/Eng/doc/image/image_doc`.

All three take the picture to look for, a file name or a picture from ``screenshot()``, and these arguments:

- ``detect_threshold``: how closely it has to match, from 0 to 1; 1 is exact
- ``draw_image``: mark what was found on the picture that is searched

They raise ``ImageNotFoundException`` when it is not on the screen, and ``ImageSearchInputException`` when the picture
or the threshold cannot be used.

.. function:: locate_image_center(image, detect_threshold=1.0, draw_image=False)

   The middle of the best match, as ``(x, y)``.

.. function:: locate_all_image(image, detect_threshold=1.0, draw_image=False)

   Every match, as ``[[left, top, right, bottom], ...]``.

.. function:: locate_and_click(image, mouse_keycode, detect_threshold=1.0, draw_image=False)

   Clicks the middle of the best match and returns it.
