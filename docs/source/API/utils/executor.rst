========
Executor
========

Guide: :doc:`/Eng/doc/keyword_and_executor/keyword_and_executor_doc`.

.. function:: execute_action(action_list, *, raise_on_error=False, dry_run=False, step_callback=None, result_callback=None)

   Runs a list of steps and returns a dictionary with the result, or the error, of each.

   :param action_list: the steps, or ``{"auto_control": [...]}``
   :param bool raise_on_error: raise at the first error
   :param bool dry_run: go through the steps without running them
   :param step_callback: called with each step before it runs
   :param result_callback: called with the name, the arguments, the result and the position of each step
   :raises AutoControlActionException: a command does not exist; nothing has run then

.. function:: execute_files(execute_files_list)

   Runs action files one after another and returns a list of their results.

.. function:: add_command_to_executor(command_dict)

   Adds commands, as ``{"AC_name": function}``.

``executor.event_dict`` holds the commands that are functions. ``executor.known_commands()`` also has those for flow
control, such as ``AC_loop``.
