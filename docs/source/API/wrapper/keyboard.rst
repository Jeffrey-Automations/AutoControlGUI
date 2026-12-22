========
Keyboard
========

Guide: :doc:`/Eng/doc/keyboard/keyboard_doc`. Key names: :doc:`/API/special/keyboard_keys`.

.. function:: write(write_string, is_shift=False)

   Types text. Returns it.

   :param bool is_shift: hold Shift around every key
   :raises AutoControlKeyboardException: a character cannot be typed

.. function:: write_secret(secret)

   Types text without putting it into the log, the report or an error. Windows only; elsewhere it raises before typing.

.. function:: type_keyboard(keycode, is_shift=False, skip_record=False)

   Presses and releases one key.

   :param keycode: the key's name, or its code
   :param bool skip_record: leave it out of the report
   :raises AutoControlCantFindKeyException: there is no such key

.. function:: hotkey(key_code_list, is_shift=False)

   Presses the keys in order and releases them in reverse.

.. function:: press_keyboard_key(keycode, is_shift=False, skip_record=False)

   Holds a key down until ``release_keyboard_key``.

.. function:: release_keyboard_key(keycode, is_shift=False, skip_record=False)

   Lets go of a key.

.. function:: check_key_is_press(keycode)

   Whether somebody is holding the key now.

.. function:: get_keyboard_keys_table()

   The names and codes of the keys on this platform. ``keyboard_keys_table`` is the same table.

.. function:: keyboard_key_name(keycode)

   The name of a key code, or ``None``. A key with several names always gets the same one, never an alias: 27 is
   ``"escape"`` on Windows, not ``"esc"``.
