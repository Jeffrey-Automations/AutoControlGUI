============
Installation
============

Requirements
============

* **Python** >= 3.11
* **pip** >= 19.3

Basic Installation
==================

Install the core headless package from PyPI:

.. code-block:: bash

   pip install je_auto_control

Importing ``je_auto_control`` never loads Qt. On Linux X11, plain import opens no X display,
selects no ``uinput`` device, and starts no keyboard listener until you run an operation or
explicitly access ``keyboard_keys_table`` / ``get_keyboard_keys_table()``.

With Desktop GUI Support
========================

Install the optional PySide6 workspace:

.. code-block:: bash

   pip install "je_auto_control[gui]"

Launch it from Python:

.. code-block:: bash

   python -c "import je_auto_control; je_auto_control.start_autocontrol_gui()"

.. note::

   While the desktop window is open, cyclic garbage collection is paused and run on a GUI-thread
   timer (and restored on exit) to prevent a PySide6 6.12 deferred-deletion abort on worker
   threads. Headless scripts are unaffected.

Optional Extras
===============

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - Extra
     - Enables
   * - ``gui``
     - PySide6 desktop workspace (searchable Home tab, lazy-loaded tabs, Script Builder, Remote Desktop)
   * - ``webrtc``
     - WebRTC remote desktop and USB passthrough (``aiortc``, ``av``)
   * - ``signaling``
     - Standalone signaling and config-sync server (``fastapi``, ``uvicorn``)
   * - ``discovery``
     - mDNS / Zeroconf LAN host discovery
   * - ``pdf`` / ``office``
     - PDF, Excel, Word, and PowerPoint document reading
   * - ``fuzzy`` / ``locale``
     - ``rapidfuzz`` matching and ``babel`` locale parsing
   * - ``s3`` / ``audio``
     - S3 artifact storage and system volume control
   * - ``accessibility``
     - Native Windows UI Automation (``comtypes``; Windows only)

Linux Prerequisites
===================

On Debian/Ubuntu, install build prerequisites before installing AutoControl:

.. code-block:: bash

   sudo apt-get install cmake libssl-dev

For Wayland screen capture, install your compositor's screenshot tool (``grim``,
``gnome-screenshot``, or ``spectacle``) or ensure ``xdg-desktop-portal`` is running.

Platform Support
================

.. list-table::
   :header-rows: 1
   :widths: 20 15 25 40

   * - Platform
     - Status
     - Backend
     - Notes
   * - Windows 10 / 11
     - Supported
     - Win32 ctypes (+ optional Interception)
     - Full support. On Windows ARM64, ``cryptography`` has no prebuilt wheel at the security floor; all other features (including OpenCV image matching) work.
   * - macOS 10.15+
     - Supported
     - pyobjc / Quartz
     - Input, capture, window management, and Quartz event-tap recording (requires Accessibility permission).
   * - Linux (X11)
     - Supported
     - python-Xlib (+ optional ``uinput``)
     - Full support including AT-SPI2 accessibility and EWMH window management.
   * - Linux (Wayland)
     - Supported (input & capture)
     - ``libei`` / portal (or ``ydotool`` / ``wtype``) + capture tool
     - Window management is unavailable by protocol design; global recording requires opt-in ``evdev`` or X11.
   * - FreeBSD / BSDs
     - Supported (X11)
     - python-Xlib
     - Input, recording, and window management work directly; capture/image/crypto need ports builds.
   * - Android / iOS
     - Experimental
     - ADB / ``uiautomator2``, WebDriverAgent / ``simctl``
     - See :doc:`../Eng/doc/mobile/mobile_doc`.
