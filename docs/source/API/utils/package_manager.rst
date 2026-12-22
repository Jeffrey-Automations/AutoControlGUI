===============
Package manager
===============

Adds the functions of a Python package as commands. The package has to be allowed first; see *Use your own Python
functions* in :doc:`/Eng/doc/keyword_and_executor/keyword_and_executor_doc`.

.. code-block:: python

   import je_auto_control as ac

   ac.package_manager.allow_packages("time")
   ac.package_manager.add_package_to_executor("time")
   ac.execute_action([["time_sleep", [2]]])

.. class:: PackageManager

   ``package_manager`` is the one the program uses.

   .. method:: allow_packages(*packages)

      Allows packages and their submodules, besides those in ``JE_AUTOCONTROL_ALLOWED_PACKAGES``.

      :raises AutoControlExecuteActionException: a name is not a module name

   .. method:: set_allow_arbitrary_packages(enabled)

      Allows every package. Any flow can then run anything.

   .. method:: add_package_to_executor(package)

      Adds the functions and classes of a package as ``package_name`` commands.

      :raises AutoControlExecuteActionException: the package is not allowed; it has not been imported

   .. method:: add_package_to_callback_executor(package)

      The same for ``callback_executor``.
