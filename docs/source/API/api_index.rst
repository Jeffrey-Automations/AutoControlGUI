=============
API reference
=============

The functions behind the first chapters of the guide, with their arguments. Everything is imported from the package
itself:

.. code-block:: python

   import je_auto_control as ac

``ac.__all__`` names all of it, and ``help(ac.click_mouse)`` describes one part. Names load when they are first used,
so importing the package is quick and needs none of the optional parts.

``je_auto_control.api`` is a small part of the package that keeps its names and arguments for longer. Use it for
programs that other people install. What it promises is written in ``docs/API_LIFECYCLE.md`` in the repository.

.. toctree::
   :maxdepth: 2
   :caption: Mouse, keyboard and screen

   wrapper/mouse
   wrapper/keyboard
   wrapper/screen
   wrapper/image
   wrapper/window
   wrapper/record
   special/mouse_keys
   special/keyboard_keys

.. toctree::
   :maxdepth: 2
   :caption: Flows and tools

   utils/executor
   utils/callback
   utils/scheduler
   utils/generate_report
   utils/file
   utils/package_manager
   utils/socket_server
   utils/critical_exit
