============
Installation
============

You need Python 3.11 or later.

.. code-block:: bash

   python -m pip install je_auto_control            # everything except the window
   python -m pip install "je_auto_control[gui]"     # with the window

Importing the package never loads the window's libraries, so scripts and servers do not need ``[gui]``.
To open the window:

.. code-block:: bash

   python -c "import je_auto_control; je_auto_control.start_autocontrol_gui()"

Your platform
=============

**Windows 10 and 11**, on x64 and ARM64, need nothing else. A program that runs as administrator only accepts
input from a script that does too. For programs that ignore simulated input, install the
`Interception <https://github.com/oblitum/Interception>`_ driver and set ``JE_AUTOCONTROL_WIN32_BACKEND`` to
``interception``.

**macOS 10.15 or later** asks for two permissions. Under *System Settings > Privacy & Security*, allow the
program that runs Python under **Accessibility**, for input and recording, and under **Screen Recording**, for
pictures of the screen. Restart that program afterwards.

**Linux with X11.** On Debian and Ubuntu, run this before installing:

.. code-block:: bash

   sudo apt-get install cmake libssl-dev

For programs that ignore simulated input, set ``JE_AUTOCONTROL_LINUX_BACKEND`` to ``uinput``. Your user needs
write access to ``/dev/uinput``.

**Linux with Wayland** decides what a program may do, so some things differ from X11:

- *Input* goes through the desktop portal (``libei``), which asks you once. If you refuse, input stops and is
  not sent another way; ``reset_native_input()`` asks again. Without ``libei``, ``ydotool`` 1.0 or later and
  ``wtype`` are used.
- *Pictures* need ``grim``, ``gnome-screenshot`` or ``spectacle``. Without them the portal is used, which may ask
  each time.
- *Recording* is off until ``JE_AUTOCONTROL_WAYLAND_RECORD_DEVICES`` names the devices it may read.
- *Other programs' windows* cannot be listed or moved.

``JE_AUTOCONTROL_LINUX_DISPLAY_SERVER=x11`` treats the session as X11, for programs that run under XWayland.

**FreeBSD, OpenBSD and NetBSD** work through X11. Pictures, OCR and encryption need Pillow, OpenCV and
cryptography from ports.

**Android and iOS** devices are controlled from a computer. See :doc:`/Eng/doc/mobile/mobile_doc`.

Optional parts
==============

``python -m pip install "je_auto_control[gui,webrtc]"`` adds several at once.

.. list-table::
   :header-rows: 1
   :widths: 24 76

   * - Extra
     - Adds
   * - ``gui``
     - The desktop window (PySide6). See :doc:`/Eng/doc/gui/gui_doc`.
   * - ``webrtc``
     - Remote desktop over WebRTC and USB sharing (aiortc, av)
   * - ``signaling``
     - The server that connects WebRTC peers and synchronises settings (fastapi, uvicorn)
   * - ``discovery``
     - Finding remote-desktop hosts on the local network (zeroconf)
   * - ``pdf``, ``office``
     - Reading PDF, Excel, Word and PowerPoint files
   * - ``fuzzy``, ``locale``
     - Approximate text matching, and dates and numbers in other languages
   * - ``s3``, ``audio``
     - Storing results in S3, and the system volume
   * - ``accessibility``
     - Faster access to control names on Windows (comtypes)

OCR engines and model providers are separate. Reading text needs Tesseract, EasyOCR or PaddleOCR (see
:doc:`/Eng/doc/ocr_backends/ocr_backends_doc`), and finding things by description needs ``anthropic`` or
``openai`` with its API key.

Check what works here
=====================

.. code-block:: python

   import je_auto_control as ac
   from je_auto_control.api import BackendContext, probe_capabilities

   print(probe_capabilities(BackendContext.current()).to_dict())    # asks for nothing and takes no picture
   print(ac.run_diagnostics().to_dict())                            # tries things

What next
=========

:doc:`/getting_started/quickstart` has the first steps, and :doc:`/Eng/doc/configuration/configuration_doc` every setting.
