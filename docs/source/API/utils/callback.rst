=========
Callbacks
=========

Guide: :doc:`/Eng/doc/callback_function/callback_function_doc`.

.. function:: callback_executor.callback_function(trigger_function_name, callback_function, callback_function_param=None, callback_param_method="kwargs", **kwargs)

   Runs a command, then calls ``callback_function``, and returns the command's result.

   :param str trigger_function_name: a name in ``callback_executor.event_dict``
   :param callback_function: the function to call afterwards
   :param dict callback_function_param: its arguments
   :param str callback_param_method: ``"kwargs"`` passes them by name, ``"args"`` passes the values in order
   :param kwargs: the arguments of the command
   :returns: the command's result, or ``None`` when it failed
