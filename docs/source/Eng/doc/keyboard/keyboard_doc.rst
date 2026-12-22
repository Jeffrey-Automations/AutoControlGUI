========
Keyboard
========

.. code-block:: python

   import je_auto_control as ac

   ac.write("Any text, with Capitals")
   ac.type_keyboard("enter")
   ac.hotkey(["ctrl", "shift", "s"])

``write`` types text, ``type_keyboard`` presses one key, and ``hotkey`` (which also takes ``"ctrl+shift+s"``) holds keys
down in order and releases them in reverse.

Key names
=========

These names work on every platform: ``ctrl``, ``shift``, ``alt``, ``enter``, ``esc``, ``tab``, ``space``,
``backspace``, ``up``, ``down``, ``left``, ``right``, ``home``, ``end``, ``pageup``, ``pagedown``, ``help``, letters,
digits and ``f1`` to ``f20``. Others belong to one platform, such as ``command`` on macOS and ``win`` elsewhere.

``ac.keyboard_keys_table`` holds every name the computer you are on accepts, and
:doc:`/API/special/keyboard_keys` lists them for each platform. To turn a key code back into its name:

.. code-block:: python

   print(ac.keyboard_key_name(27))     # "escape" on Windows

Type text
=========

``write`` types capitals, line breaks and tabs as they stand. On Windows and X11 it types any character, on any
keyboard layout, Chinese and emoji included.

``write`` puts the text into the log and the test record, and returns it. For a password, use ``write_secret``: the
log gets only the length, and an error never shows a character.

.. code-block:: python

   import os

   ac.write_secret(os.environ["APP_PASSWORD"])

``write_secret`` needs a keyboard backend that types characters directly, which only Windows has. Elsewhere it
refuses before typing anything.

Hold a key
==========

.. code-block:: python

   ac.press_keyboard_key("shift")
   ac.click_mouse("mouse_left", x=500, y=300)
   ac.release_keyboard_key("shift")

   ac.hold_key("down", 1.5)              # for 1.5 seconds
   print(ac.check_key_is_press("a"))     # is somebody holding it now?

``is_shift=True`` holds Shift around ``type_keyboard``, ``press_keyboard_key``, ``hotkey`` and every key of
``write``.

In a JSON file
==============

.. code-block:: json

   [
     ["AC_write", {"write_string": "Hello"}],
     ["AC_type_keyboard", {"keycode": "enter"}],
     ["AC_hotkey", {"key_code_list": ["ctrl", "s"]}]
   ]

``AC_press_keyboard_key``, ``AC_release_keyboard_key``, ``AC_check_key_is_press`` and ``AC_write_secret`` (argument
``secret``) are the others.

Keyboard layouts
================

Eight Windows names stand for a *character* rather than a key: ``slash``, ``backslash``, ``semicolon``, ``quote``,
``backquote``, ``bracketleft``, ``bracketright`` and ``equal``. AutoControl asks the layout of the window in front
which key types it. If the layout has no such key without Shift, as ``/`` on a German keyboard, the key at the US
position is pressed. ``oem_1`` to ``oem_8`` always mean a position.

On X11, ``write`` takes the key of each character from the server's current layout: ``@`` is AltGr with ``q`` on a
German keyboard. A character no key has is put on an unused key for the moment. With
``JE_AUTOCONTROL_LINUX_BACKEND=uinput`` that is not possible, and such a character raises
``AutoControlKeyboardException``.

Errors
======

An unknown key name raises ``AutoControlCantFindKeyException``.

See also
========

- :doc:`/Eng/doc/new_features/v122_features_doc` types through the clipboard, for programs that lose keys.
- :doc:`/Eng/doc/new_features/v210_features_doc` checks a field after typing.
- :doc:`/Eng/doc/new_features/v208_features_doc` covers Chinese and Japanese input methods.
