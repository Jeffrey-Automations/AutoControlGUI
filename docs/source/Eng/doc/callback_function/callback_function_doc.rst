=========
Callbacks
=========

``callback_executor`` runs a command and then calls a function of yours:

.. code-block:: python

   import je_auto_control as ac

   def finished(message):
       print(message)

   result = ac.callback_executor.callback_function(
       "AC_screenshot",
       finished,
       {"message": "The picture is saved"},
       file_path="screen.png",
   )

.. list-table::
   :header-rows: 1
   :widths: 32 68

   * - Argument
     - Meaning
   * - ``trigger_function_name``
     - The command to run
   * - ``callback_function``
     - The function to call when it has ended
   * - ``callback_function_param``
     - The arguments of your function, or nothing
   * - ``callback_param_method``
     - ``"kwargs"``, the default, passes them by name. ``"args"`` passes the *values* in order.
   * - anything else
     - The arguments of the command

The return value is the command's. When the command fails, your function is not called, the error goes into the log
and the return value is ``None``.

``callback_executor`` knows fewer commands than the :doc:`executor
</Eng/doc/keyword_and_executor/keyword_and_executor_doc>`: the mouse, keyboard, screen, picture, recording and report
commands, and a few helpers. ``sorted(ac.callback_executor.event_dict)`` lists them. For any other command, run
``ac.execute_action([...])`` and call your function on the next line.
