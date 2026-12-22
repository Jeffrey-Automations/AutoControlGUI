==================
The Desktop Window
==================

``python -m pip install "je_auto_control[gui]"`` installs the window and
``je_auto_control.start_autocontrol_gui()`` opens it. Everything it does can also
be done without it: each page only calls the functions and ``AC_*`` commands
described in the rest of this guide.

Home
====

The window opens on **Home**:

- **Start** leads to what most sessions begin with: recording, building a
  script, opening a script file, connecting to another computer.
- **Recent scripts** lists the action files opened or saved last, on any page.
  **File > Open Recent** has all eight of them.
- **Working in the background** switches the global hotkeys, the scheduler and
  the trigger engine on and off. The **Tools** menu has the same three switches.
- The cards below hold every feature, grouped by what it is for. Type in the
  search box to narrow them; Enter opens the best match. A feature's English
  name finds it in every language.

Commands
========

A page's commands stand in a bar above it. The filled button is the page's main
command, and Ctrl+Enter runs it. What does not fit the width is under **More**,
and the **Actions** menu always lists all of them.

A command that fills one field, such as choosing a file or a screen region, is
an icon at the end of that field.

What is running
===============

The light at the end of the tab bar is filled while anything runs: a page's
work, a recording, or a script a hotkey, a trigger or the scheduler started. The
words beside it name the page. **Stop** (Ctrl+4) stops all of it. Pressed once,
it lets scripts finish their ``finally`` steps; pressed again, it interrupts
those too.

Switching to another tab leaves the work running. Closing a page's tab stops the
script, recording or clicking it started; Remote Desktop sessions go on.

Finding things from any page
============================

Ctrl+K opens a search over the page. It lists the page's own commands first and
then every feature. Arrow keys choose, Enter runs or opens, Escape closes it.

Between runs
============

The window comes back with the tabs that were open, the theme, the text size and
the language. Pages are built when they are first opened, so many open tabs do
not slow the start. The first start is in the system's language when it is one
of the four available (English, Traditional Chinese, Simplified Chinese,
Japanese), otherwise in English.

These choices are kept in ``~/.je_auto_control/gui.ini``. Recent scripts, open
tabs and the language stay on this machine: workspace synchronisation does not
carry them.

Keyboard
========

=================  ====================================================
Ctrl+K             Search features and commands
Ctrl+Enter         Run the page's main command
Ctrl+4             Stop everything that is running
Ctrl+O             Open a script file
Ctrl+W             Close the current tab (so does a middle click on it)
Alt+Home           Go to Home
Ctrl+Shift+D       Show or hide the execution details
=================  ====================================================

While a remote screen has the keyboard, all keys go to the remote computer,
these included.

Opening it from your own program
================================

``start_autocontrol_gui()`` returns when the window is closed. While it is open,
Python's cyclic garbage collection runs on the window's thread instead of on
whichever thread happens to allocate, because Qt objects may only be destroyed
there. ``gc.isenabled()`` is therefore ``False`` meanwhile. ``gc.collect()``
works as usual, and the normal behaviour returns when the window closes.
