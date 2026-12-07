============
Installation
============

Install from PyPI
=================

.. code-block:: bash

   pip install je_auto_control

Requirements
============

* Python 3.11 or higher
* pip 19.3 or higher

With GUI Support
================

.. code-block:: bash

   pip install "je_auto_control[gui]"
   python -c "import je_auto_control; je_auto_control.start_autocontrol_gui()"

While the GUI (``start_autocontrol_gui()``) is open, automatic cyclic GC is paused and run on a
GUI-thread timer (and re-enabled on exit). This keeps worker threads from triggering PySide6 6.12
deferred deletion on Windows. Plain ``import je_auto_control`` is unaffected and never imports Qt.

Optional Extras
===============

.. code-block:: bash

   pip install "je_auto_control[webrtc,signaling,discovery]"
   pip install "je_auto_control[pdf,office,fuzzy,locale,s3,audio]"
   pip install "je_auto_control[accessibility]"   # Windows UIA (comtypes)

Linux & Wayland Prerequisites
=============================

Install build prerequisites on Debian/Ubuntu:

.. code-block:: bash

   sudo apt-get install cmake libssl-dev

For Wayland sessions, install a compositor capture tool (``grim``, ``gnome-screenshot``, or
``spectacle``) or ensure ``xdg-desktop-portal`` is available. For native Wayland input, install
``libei`` / ``liboeffis`` (or ``ydotool >= 1.0`` + ``wtype`` for CLI fallback).

Supported Platforms
===================

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Platform
     - Notes
   * - Windows 10 / 11
     - Full support (Win32 ctypes + optional Interception; ARM64 omits ``cryptography`` features)
   * - macOS 10.15+
     - pyobjc / Quartz (Accessibility permission required for recording)
   * - Linux (X11 & Wayland)
     - X11 full support via ``python-Xlib``; Wayland input & capture via ``libei``/portal or CLI tools
   * - FreeBSD / BSDs
     - X11 input, recording, and window management via ``python-Xlib``
   * - Android & iOS
     - Experimental bridges (ADB / ``uiautomator2`` and WebDriverAgent / ``simctl``)
