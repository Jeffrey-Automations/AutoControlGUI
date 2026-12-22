=================
Find by a picture
=================

Cut a small picture of the thing out of a screenshot and save it as a PNG file. AutoControl looks for it on the
screen:

.. code-block:: python

   import je_auto_control as ac

   ac.locate_and_click("save.png", "mouse_left", detect_threshold=0.9)

   x, y = ac.locate_image_center("save.png", detect_threshold=0.9)
   boxes = ac.locate_all_image("row.png", detect_threshold=0.9)      # [[left, top, right, bottom], ...]

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - Argument
     - Meaning
   * - ``image``
     - The file, or a picture from ``ac.screenshot()``
   * - ``detect_threshold``
     - How closely it has to match, from 0 to 1. The default, 1, is exact. 0.9 allows small differences, and 0.8 is a
       reasonable lowest value.
   * - ``draw_image``
     - Marks what was found on the picture that is searched, for debugging

A good picture shows the thing and little of what surrounds it, and more than one colour. It is found at the size
and scale it was cut at.

Wait for it
===========

.. code-block:: json

   [
     ["AC_wait_image", {"image": "ready.png", "threshold": 0.9, "timeout": 15}],
     ["AC_locate_and_click", {"image": "save.png", "mouse_keycode": "mouse_left", "detect_threshold": 0.9}],
     ["AC_wait_image_gone", {"image": "saving.png", "timeout_s": 30}]
   ]

When it is not found
====================

.. code-block:: python

   try:
       ac.locate_image_center("save.png", detect_threshold=0.9)
   except ac.ImageNotFoundException:
       print("It is not on the screen")
   except ac.ImageSearchInputException as error:
       print("The picture or the threshold cannot be used:", error)

``ImageNotFoundException`` means the search worked and the thing is not there. ``ImageSearchInputException`` means the
search could not run: the file is missing or damaged, it has one colour only, or the threshold is not between 0 and 1.

Neither is a kind of the other. A misspelt file name therefore never counts as "not on the screen":
``AC_assert_image`` with ``"present": false`` fails, ``AC_wait_image_gone`` raises, and ``AC_if_image_found`` fails
instead of running its ``else``. An image trigger with such a picture is switched off, and the log says why.

When the program changes
========================

``self_heal_click`` tries the picture first and asks a vision model when it is no longer found:

.. code-block:: python

   ac.self_heal_click(template_path="save.png", description="the Save button")

See :doc:`/Eng/doc/new_features/healing_evaluation_doc`.

Other ways to match
===================

- Another size or angle: :doc:`/Eng/doc/new_features/v158_features_doc`,
  :doc:`/Eng/doc/new_features/v131_features_doc`
- Light and dark themes: :doc:`/Eng/doc/new_features/v217_features_doc`
- The score of a match: :doc:`/Eng/doc/new_features/v127_features_doc`
- Parts of the picture to ignore: :doc:`/Eng/doc/new_features/v129_features_doc`
- By colour: :doc:`/Eng/doc/new_features/v128_features_doc`, :doc:`/Eng/doc/new_features/v139_features_doc`
