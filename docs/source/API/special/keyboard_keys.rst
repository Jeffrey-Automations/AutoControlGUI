=========
Key names
=========

To see every name the computer you are on accepts:

.. code-block:: python

   import je_auto_control as ac

   print(sorted(ac.keyboard_keys_table))

On every platform
=================

.. list-table::
   :header-rows: 1
   :widths: 60 40

   * - Name
     - Key
   * - ``a`` to ``z``, ``0`` to ``9``
     - Letters and digits
   * - ``f1`` to ``f20``
     - Function keys
   * - ``enter``, ``return``
     - Enter
   * - ``esc``, ``tab``, ``space``, ``backspace``, ``help``
     -
   * - ``ctrl``, ``shift``, ``alt``
     - The left ones; ``alt`` is Option on macOS
   * - ``up``, ``down``, ``left``, ``right``
     - Arrows
   * - ``home``, ``end``, ``pageup``, ``pagedown``
     -

Windows and Linux
=================

.. list-table::
   :header-rows: 1
   :widths: 60 40

   * - Name
     - Key
   * - ``win``
     - Windows key, or Super
   * - ``delete``, ``del``, ``insert``
     -
   * - ``capslock``, ``numlock``, ``scrolllock``, ``pause``
     -
   * - ``prtsc``, ``prtscr``, ``print``
     - Print Screen
   * - ``apps``
     - Menu key
   * - ``f21`` to ``f24``
     -
   * - ``num0`` to ``num9``, ``add``, ``subtract``, ``multiply``, ``divide``, ``decimal``, ``separator``
     - Number pad

Windows
=======

.. list-table::
   :header-rows: 1
   :widths: 60 40

   * - Name
     - Key
   * - ``lcontrol``, ``rcontrol``, ``lshift``, ``rshift``, ``lmenu``, ``rmenu``, ``lwin``, ``rwin``
     - Left and right separately; ``menu`` is Alt
   * - ``escape``, ``prior``, ``next``, ``capital``, ``scroll``, ``snapshot``
     - The Win32 names of Escape, Page Up, Page Down, Caps Lock, Scroll Lock and Print Screen
   * - ``slash``, ``backslash``, ``semicolon``, ``quote``, ``backquote``, ``bracketleft``, ``bracketright``, ``equal``
     - The key that types this character on the layout in use
   * - ``oem_1`` to ``oem_8``, ``oem_102``
     - Punctuation by position
   * - ``oem_plus``, ``oem_comma``, ``oem_minus``, ``oem_period``
     - The keys with ``+``, ``,``, ``-`` and ``.``
   * - ``volume_mute``, ``volume_up``, ``volume_down``
     - Volume
   * - ``media_play_pause``, ``media_next_track``, ``media_prev_track``, ``media_stop``
     - Playback
   * - ``browser_back``, ``browser_forward``, ``browser_home``, ``browser_refresh``
     - Browser

Linux
=====

.. list-table::
   :header-rows: 1
   :widths: 60 40

   * - Name
     - Key
   * - ``ctrlleft``, ``ctrlright``, ``shiftleft``, ``shiftright``, ``altleft``, ``altright``, ``winleft``, ``winright``
     - Left and right separately
   * - ``prntscrn``
     - Print Screen

macOS
=====

.. list-table::
   :header-rows: 1
   :widths: 60 40

   * - Name
     - Key
   * - ``command``, ``option``, ``fn``
     -
   * - ``control_right``, ``shift_right``, ``option_right``
     - The right ones
   * - ``caps_lock``
     -
   * - ``volume_up``, ``volume_down``, ``volume_mute``
     - Volume
   * - ``eisu``, ``kana``, ``yen``
     - Japanese keyboards

On Linux and macOS, a punctuation character is its own name, such as ``ac.type_keyboard("/")``. For text, use
``ac.write``.
