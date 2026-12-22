=============
Emergency key
=============

Guide: :doc:`/Eng/doc/critical_exit/critical_exit_doc`.

.. class:: CriticalExit(default_daemon=True)

   Ends the program when a key is pressed, F7 unless you choose another.

   .. method:: set_critical_key(keycode=None)

      Chooses the key, by name or code.

      :raises AutoControlCantFindKeyException: there is no such key

   .. method:: init_critical_exit()

      Starts to listen.

   .. method:: stop()

      Stops listening.
