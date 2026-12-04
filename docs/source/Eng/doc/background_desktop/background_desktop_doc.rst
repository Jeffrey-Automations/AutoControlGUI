Background Desktop (Windows)
============================

A background desktop is a second Windows desktop that nobody looks at. A
program started on it opens its windows there; AutoControl sees them and
drives them by window messages, so an AI agent can test an application by
hand while the person at the machine keeps working. Their cursor, keyboard
focus and foreground window never change.

It needs no virtual machine, Windows Sandbox or second session: it works on
Windows Home. Elsewhere ``background_desktop_support()`` says why it is not
available (on Linux, run the application under Xvfb instead).

How it works
------------

* ``CreateDesktopW`` makes the desktop in the interactive window station, and
  programs start on it through ``STARTUPINFO.lpDesktop``. Everything launched
  is held in a job object, so closing the desktop kills it, children included.
* One thread is attached to the desktop (``SetThreadDesktop``); every call
  that touches its windows runs there.
* Input is posted to the windows as messages: mouse moves and button presses
  at the point under a click, ``WM_CHAR`` for text, ``WM_KEYDOWN`` /
  ``WM_KEYUP`` for named keys. ``SendInput`` is never used: it only reaches
  the desktop the user is looking at.
* A window's picture comes from ``PrintWindow``. The window's device context
  is never copied with ``BitBlt``: on a desktop that is not shown it reads the
  user's real screen.
* Controls are read through UI Automation: role, name, value, enabled, and a
  rectangle and centre in the picture's coordinates.

Limits
------

* **Blank pictures.** Qt, Chromium, Electron and other windows that paint
  through their own GPU surface do not paint for ``PrintWindow`` on a hidden
  desktop. The capture says so (``blank``); read the window's controls
  instead, which these toolkits do answer. Win32, WinForms and Tk windows
  capture normally.
* **Clicks some toolkits ignore.** A Tk button ignores posted clicks (it
  checks the real pointer). Move the focus with ``tab`` and press ``space``.
* **No modifier chords.** Posted key messages do not change the keyboard
  state, so ``ctrl+s`` cannot be sent; use the application's menus or keys
  without modifiers.
* A program that insists on the desktop the user is looking at (its own
  ``SendInput`` or screen capture) does not work there.

From Python
-----------

.. code-block:: python

    import je_auto_control as ac

    with ac.BackgroundDesktop() as desk:
        desk.launch(["notepad.exe"])
        window = desk.windows()[0]["window"]          # wait until it appears
        desk.type_text(window, "hello from a hidden desktop")
        picture = desk.capture(window)                 # picture.image is a Pillow image
        controls = desk.controls(window)
        for control in controls:
            print(control["role"], control["name"], control["center"])
        button = next(c for c in controls if c["role"] == "button")
        desk.click(window, *button["center"])          # picture coordinates
        desk.press_key(window, "enter")

The session functions keep a desktop open between calls, named by its
``session``: ``open_background_desktop``, ``background_launch``,
``background_windows``, ``background_capture``, ``background_click``,
``background_type``, ``background_press_key``, ``background_controls``,
``list_background_desktops`` and ``close_background_desktop``. A desktop still
open when the interpreter ends is closed then.

A ``window`` argument is a handle from the window list, text its title
contains, or omitted for the frontmost titled window. Only a window of that
desktop is ever chosen, so no input reaches the user's own windows.

Action files
------------

.. code-block:: json

    [
      ["AC_background_desktop_open", {"name": "notes-test"}],
      ["AC_background_desktop_launch", {"session": "notes-test", "argv": ["notepad.exe"]}],
      ["AC_background_desktop_type", {"session": "notes-test", "text": "typed unseen"}],
      ["AC_background_desktop_capture", {"session": "notes-test", "file_path": "notes.png"}],
      ["AC_background_desktop_close", {"session": "notes-test"}]
    ]

The commands are ``AC_background_desktop_open``, ``_close``, ``_list``,
``_launch``, ``_windows``, ``_capture``, ``_click``, ``_type``, ``_key`` and
``_controls``. The Script Builder lists them under **Background Desktop**.

MCP
---

The same ten operations are MCP tools named ``ac_background_desktop_*``.
``ac_background_desktop_capture`` returns the picture as an image block and its
facts as text, with a hint to read the controls when the picture is blank.
Launching, clicking, typing, pressing keys and closing are marked destructive,
so a client that confirms such calls asks first.

GUI
---

The **Background Desktop** tab (Automation Engines) holds one desktop. Its
Actions menu opens and closes it, launches the command line typed in the tab,
refreshes the window list, captures the selected window, reads its controls,
and types the text or presses the key typed in the tab. Clicking the picture
clicks the window at that spot. Closing the tab closes its desktop.
