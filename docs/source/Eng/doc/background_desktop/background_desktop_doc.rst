Background Desktop (Windows and Linux)
======================================

A background desktop is where an AI agent tests an application by hand while
the person at the machine keeps working. AutoControl starts the program there,
sees its windows and drives them by window messages and UI Automation; the
user's cursor and keyboard focus are not used.

It needs no virtual machine, Windows Sandbox or second session: it works on
Windows Home, and on Linux with Xvfb (see `On Linux`_). Elsewhere
``background_desktop_support()`` says why it is not available.

Two modes
---------

=============  ==============================================  ==============================================
               ``hidden`` (default)                            ``offscreen``
=============  ==============================================  ==============================================
Where          A Windows desktop of its own                    The user's desktop, past the screens' edge
Pictures       Win32, WinForms, Tk, Qt Widgets; OpenGL,        Everything, GPU-drawn windows included
               Direct3D 9 to 12 and Vulkan programs from
               inside them
User's screen  Never touched                                   Never drawn on (see below)
Focus          Never taken                                     Taken back if a program takes it
Needs          Nothing                                         The display on
=============  ==============================================  ==============================================

**hidden.** ``CreateDesktopW`` makes a second desktop in the interactive window
station, and programs start on it through ``STARTUPINFO.lpDesktop``. Nobody
looks at it, so nothing there can reach the user. But Windows composes only the
desktop on screen: a window that draws through its own GPU surface leaves no
picture there. A program drawing through OpenGL, Direct3D 9 to 12 or Vulkan is
then pictured from inside itself (see `Frames from inside a program`_); a window
that still captures blank has its controls read instead, which these toolkits
do answer, or ``offscreen``. Windows that paint through GDI, Qt Widgets among
them, are pictured as they are.

**offscreen.** For GPU-drawn applications. The program runs on the user's own
desktop, where its pictures exist, and its windows are kept out of the way:

* The program starts minimized and unactivated, and its first window is
  restored straight to a place past the right edge of every screen, behind an
  empty window region while it moves: it is never drawn on a screen. A
  window-event hook moves any of its windows that is created on, or moves onto,
  a screen, and a sweep five times a second catches one no event announced.
  The window is listed once it has its real size and place. A program started
  through a virtual environment's ``python.exe`` is the exception: that
  launcher does not pass on that its child starts minimized, so its window
  shows for about a tenth of a second before it is moved.
* If one of its windows takes the foreground, the foreground is handed straight
  back to the window the user had, and checked again for two seconds. Several
  off-screen sessions, of one process or of several, tell each other's programs
  from the user's: two programs that asked for the foreground eight times a
  second, one per session, held it for at most 45 ms.
* Its windows are taken off the taskbar.
* While the session is open, the display is kept from turning off. Windows
  composes nothing while the display is off, and GPU-drawn windows then
  capture blank unless they are pictured from inside (below). ``screen_state()`` says why (``display``: on, off or dimmed;
  ``session_locked``, from the session's own lock flag), and an off-screen
  capture carries it as ``screen``. Opening with ``wake_display=True`` turns a
  display that is off back on with a mouse event that moves nothing; the
  user's desktop is then on show, so it is off unless asked for.
* While the user's session is locked (measured by locking this machine):
  programs keep drawing (an OpenGL loop read back every frame it drew while
  locked), and a window that existed before the lock keeps being pictured.
  A window created while locked is never composed and captures blank; an
  GPU-drawn program is then pictured from inside itself (below).
  Typing, clicks, keys, controls, ``set_text`` and ``invoke`` reached the
  program in both modes, and a browser or an Electron app driven through
  DevTools was pictured as usual.

Measured on Windows 11 with a separate process watching: a Qt window with an
OpenGL area was never drawn on a screen and never held the foreground. Edge,
launched with ``chromium=True`` and driven through DevTools (below), was never
on a screen and never took the foreground, in either mode.

In both modes everything launched is held in a job object, so closing the
session kills it, children included, and one thread does every call that
touches the windows, in physical pixels.

Seeing and driving
------------------

* **Pictures** come from ``PrintWindow``. The window's device context is never
  copied with ``BitBlt``: on a desktop that is not shown it reads the user's
  real screen. ``blank`` says the client area is one colour. A program Windows
  scales (one that is not per-monitor DPI aware, on a display above 100 %)
  paints at its own, smaller size: it is asked to paint in its own DPI
  awareness and the picture is scaled to the pixels it covers, and a click is
  posted in its own units, so pictures and clicks are in physical pixels for
  every program.
* **Controls** are read through UI Automation: role, name, value, enabled, and
  a rectangle and centre in the picture's coordinates.
* **Clicks, text and keys** are posted to the windows as messages: mouse moves
  and button presses at the point, ``WM_CHAR`` for text, ``WM_KEYDOWN`` /
  ``WM_KEYUP`` for named keys. ``SendInput`` is never used: it only reaches the
  desktop the user is looking at. Text and keys go to the control with the
  keyboard focus; a window never activated (off-screen) has none, so they go
  where the last click went, which is told it has the focus first.
* **Chords** such as ``ctrl+s``, ``alt+f4`` or ``ctrl+shift+tab`` hold their
  modifiers in the program's own keyboard state: this thread's input state is
  joined to the program's (``AttachThreadInput``) and the keys are marked down
  there (``SetKeyboardState``) only while the program handles the chord. The
  keyboard the user types on is not touched. Everything posted to the program
  before is handled first, so text typed just before is not read with Ctrl
  held: as many empty messages are sent as were posted, since each message the
  program fetches lets one sent message through.
* **A click's button** is held the same way while the program handles the
  button-down, and let go before the button-up: a toolkit that reads the mouse
  buttons' state rather than the message (Tk makes its ButtonPress from
  ``GetKeyState``) sees a press and a release, so a Tk button is pressed by a
  posted click.
* **Popup menus.** The real cursor is on no window of a background desktop, so
  a window that asks to hear when the mouse leaves it (``TrackMouseEvent``) is
  told at once that it has. Qt asks on the button-down, and a ``QMenu`` that
  hears that leave before the button-up forgets the item it was pressed on:
  the release only closed the menu. So between the button-down and the
  button-up a click posts a move one pixel aside with the button held, and
  queues the up together with it: the move puts the pointer back over the item
  and the leave it starts in turn arrives after the up. An item of a Qt popup
  menu, opened by ``QMenu.exec()`` or by a tool button's drop-down, runs its
  action on a posted click.
* **The title bar and the window's frame.** A click is first hit-tested by the
  window itself (``WM_NCHITTEST``). A point in the client area is clicked as
  above. A caption button goes as the system command it stands for
  (``WM_SYSCOMMAND``: ``SC_CLOSE``, ``SC_MINIMIZE``, ``SC_MAXIMIZE`` or
  ``SC_RESTORE``), so the X of a title bar closes the window as it asks to be
  closed; a double click on the caption maximizes or restores it, and on the
  system menu icon closes it. A menu bar or a scroll bar outside the client
  area gets the non-client button messages (``WM_NCLBUTTONDOWN`` / ``UP`` with
  the hit code). A single click on the caption or a sizing border presses
  nothing and is not posted (with no real mouse to follow it would start a move
  or a resize). The result names the ``area`` and the ``command`` sent.
* **Qt's shortcuts** (``QShortcut`` and ``QAction`` in their default
  ``Qt::WindowShortcut`` context, which Qt acts on only for its active window)
  fire on posted keys: a Qt window launched on the desktop is active in its own
  program, and when a window of the program closes and leaves it no active
  window, the ``WM_SETFOCUS`` posted before the keys makes Qt take the window as
  active again. Checked live with Ctrl, Alt and Shift chords, function keys,
  Escape, Space and digits, in both modes.
* **set_text** and **invoke** act through UI Automation instead: set an edit's
  value, or press a button, flip a check box or choose an item, at a point of
  the picture. Nothing is typed or clicked, so they work where input does not
  (a Chromium page takes posted keys only while its window is focused) and a
  program that activates itself when clicked stays in the background.
* **Chromium browsers** (Chrome, Edge, Chromium) launched with
  ``chromium=True`` are driven through their DevTools protocol, and need
  neither the off-screen mode nor the user's display:

  - The browser gets a profile of its own (deleted at close) unless
    ``--user-data-dir`` is given: otherwise a browser the user has open takes
    the request and shows it on the user's screen.
  - It starts with no window (``--no-startup-window``), and the pages it was
    given open afterwards through DevTools in windows made in the background,
    so it never takes the keyboard focus, even while starting.
  - In those windows, a click, text or a key inside the page goes to the page
    through DevTools, which is told it has the focus: no window is clicked,
    activated or focused. ``set_text`` and ``invoke`` there click the point
    and, for text, select what is there and insert the new text. A click on
    the browser's own toolbar is still a posted click.
  - A capture's page area is the page as the browser's own compositor draws
    it, so a browser has a full picture on a hidden desktop, with the display
    off or with the session locked.
  - DevTools listens on ``127.0.0.1`` on a port chosen at random, found in the
    profile's ``DevToolsActivePort``; while the session is open another
    program of the same machine could connect to it, as to any debugging
    port. The browser's only profile is the session's own. Pipes instead of a
    port do not work: the browser restarts itself as a new process at start
    and the pipes stay behind.
  - The page is also exposed to UI Automation and keeps drawing while nothing
    shows it.

* **Electron apps** (VS Code, Discord, GitHub Desktop …) launched with
  ``electron=True`` are driven through DevTools the same way: DevTools on a
  port of their own and a profile of their own (an app that allows a single
  instance would otherwise hand the launch to a copy the user has open), then
  page input and page pictures as above. An app opens its windows itself, so
  it is not started windowless; use the hidden mode for it, where it is never
  on screen: off-screen, an Electron window places and shows itself and can
  be seen for a moment at start. Verified with a minimal Electron 37 app:
  typing, Enter and ``ctrl+s`` through DevTools, its WebGL canvas captured, no
  focus taken, in both modes.

On Linux
--------

A session on Linux is an Xvfb display of its own (``BackgroundDesktop()``
makes one there; the class is ``XvfbDesktop``). Xvfb is an X server that draws
into memory:

* Programs launched in the session get its ``DISPLAY`` and are told to use X11
  even on a Wayland desktop (``GDK_BACKEND``, ``QT_QPA_PLATFORM``,
  ``SDL_VIDEODRIVER``, Chromium's ``--ozone-platform``), so their windows
  open there. Each starts in a process group of its own; closing the session
  ends those groups and the server.
* Software OpenGL draws into the same memory, so GPU-drawn programs have
  pictures too: there is no off-screen mode on Linux, and ``mode`` must be
  ``hidden``.
* Pictures come from the X server (``GetImage``; the window is raised first,
  since X keeps no picture of what is covered). Clicks, text and keys come
  from its XTEST extension: the display's own pointer and keyboard, never the
  user's. A character the keyboard map has no key for is typed by giving a
  spare keycode its keysym, as ``xdotool`` does. Chords hold real modifier
  keys there.
* The display accepts only clients holding a random cookie, written to a
  file only the user can read (``-auth``), and listens on no TCP port, so no
  other program on the machine can see it or type into it.
* Controls are read and acted on through AT-SPI, only for applications whose
  process belongs to a process group the session launched; rectangles are in
  the picture's coordinates (each control's position in its window less the
  frame's, since GTK 4 has no screen coordinates to give). GTK applications are
  bridged by ``GTK_MODULES``, Qt by ``QT_LINUX_ACCESSIBILITY_ALWAYS_ON``. The
  controls need an accessibility bus (``at-spi2-core`` on the user's D-Bus
  session); the pictures and input do not.
* It needs the ``Xvfb`` program (Debian and Ubuntu: ``xvfb``) and python-Xlib.

Verified in a Debian container: a python-Xlib program's picture, clicks,
typing and ``ctrl+s``; a client without the cookie refused; ``glxgears``
captured with its OpenGL drawing; zenity (GTK 4) read, its entry set and its OK
button invoked through AT-SPI.

Frames from inside a program
----------------------------

A window Windows does not compose (any window on a hidden desktop, one created
while the session is locked, every window while the display is off) has no
picture to copy, although the program goes on drawing. AutoControl then reads
the frame inside the program, just before the program hands it to Windows:

* **OpenGL**: ``SwapBuffers`` and ``wglSwapBuffers`` are wrapped and the back
  buffer is read with ``glReadPixels``; the program's read framebuffer, pixel
  pack buffer and pack state are put back after.
* **Direct3D 9**: ``IDirect3DDevice9::Present``, ``IDirect3DDevice9Ex::PresentEx``
  and ``IDirect3DSwapChain9::Present`` are wrapped; a multisampled back buffer is
  resolved into a plain render target first (``StretchRect``), then copied into
  system memory (``GetRenderTargetData``). A plain Direct3D 9 device lives by
  the old lost-device rules: where its desktop is not on show (a hidden desktop,
  a locked session) the kernel reports the desktop switched, ``CreateDevice``
  fails and every ``Present`` loses the device. There ``Direct3DCreate9`` is
  answered with a ``Direct3DCreate9Ex`` object, whose devices are 9Ex devices
  that run anywhere; what a 9Ex device does differently is made to look as a
  plain one's would: a managed texture, volume or cube texture is made in the
  default pool with ``D3DUSAGE_DYNAMIC`` (still lockable), a managed vertex or
  index buffer in the default pool, and ``S_PRESENT_OCCLUDED`` is answered
  ``S_OK``. ``Direct3DCreate9`` is wrapped as d3d9.dll loads, before the program
  can call it. Nothing changes for a program whose desktop is on show.
* **Direct3D 11**: the DXGI swap chain's ``Present`` and ``Present1`` are
  wrapped and the back buffer is copied through a staging texture (flip and
  blit swap chains).
* **Direct3D 12**: the same wrappers copy the current back buffer into a
  readback buffer. The copy runs on the program's own direct queue, the last
  one ``ExecuteCommandLists`` ran (wrapped as well), so it comes after what the
  program drew; a fence says when it is done.
* **Vulkan**: a program calls its driver through function pointers it asked
  the loader for, which no wrapper reaches, so a Vulkan layer of AutoControl's
  own (``VK_LAYER_AUTOCONTROL_frame_hook``) answers the same requests from
  ``vkQueuePresentKHR``. It adds ``TRANSFER_SRC`` to a swap chain's image usage
  where the surface allows it, copies the presented image into a host-visible
  buffer on the presenting queue after the semaphores the program presents
  with, and presents with a semaphore of its own that the copy signals.

**HDR.** Back buffers deeper than 8 bits are converted to 8-bit sRGB inside the
program: 10-bit SDR keeps its top 8 bits; HDR10 (PQ, BT.2020) is decoded to
light, turned into BT.709, SDR white placed at 203 nits (ITU-R BT.2408) and
highlights rolled off softly into white; 16-bit float (scRGB) is linear light
treated the same way. A swap chain's colour space is the one the program gives
it (``SetColorSpace1``, wrapped; Vulkan's ``imageColorSpace``), else, for
Direct3D, the one the display it shows on is in.

**32-bit programs** get libraries built for them (``ac_frame_hook_x86.dll``,
``ac_vk_layer_x86.dll``). The 64-bit Python loads one into a 32-bit program
through that program's own ``LoadLibraryW``, which it finds in the 32-bit
kernel32's export table. A 32-bit program launched suspended has no kernel32
yet, only its 32-bit ntdll (found among its image mappings): a thread of its
own run at that ntdll's ``RtlExitUserThread`` starts the process and ends, and
the library is then loaded while the program's own thread is still suspended.

**When it is loaded.** A program the session launches gets the library before
it runs a line of its own: a 64-bit program is still suspended when a thread
of its own loads the library (that thread also starts the process, so the
program's static imports are there), and it is resumed once the hooks are set,
within five seconds; a 32-bit program the same, once its process is started as
above. So the hook sees what a program tells its swap chains from the start,
an HDR10 colour space included. The library brings no GPU module into a
program: it hooks each API once its module is there, as the loader announces
them (``LdrRegisterDllNotification``). Any other program of the session's job
(a child of one it launched) gets it when a picture of it comes back blank.
Chromium browsers and Electron apps, pictured through DevTools, get none.

**The Vulkan layer** is an explicit layer, loaded only where it is named: every
program a session launches gets an environment that names it
(``VK_LOADER_LAYERS_ENABLE``, ``VK_INSTANCE_LAYERS``) and says where it is
(``VK_ADD_LAYER_PATH``); two manifests, ``ac_vk_layer_x64.json`` and
``ac_vk_layer_x86.json``, let each loader take the library of its own
architecture (``library_arch``). Nothing is registered on the machine, except
when the session runs elevated: the loader ignores layer paths from the
environment in an elevated program (a program the session launches is
elevated exactly when its Python is), so the manifests are then listed under
``HKLM\SOFTWARE\Khronos\Vulkan\ExplicitLayers`` (the 32-bit one in the
32-bit view) while a session holds them, and the entries this process added are
removed when its last session closes.

**How a function is wrapped** (``native/ac_hook.h``). On x86 and x64 the
wrappers are inline hooks (MinHook, vendored unmodified with its BSD licence),
so a program that looked the function up with ``GetProcAddress`` is caught as
well. MinHook has no ARM64, so the ARM64 library is built on a portable backend
(``ac_hook_portable.c``) that patches no code: it replaces virtual table slots
(each device, swap chain or queue class's table, as the program makes them),
and wraps an export in the import table of every module, patched again as
modules load, and in what ``GetProcAddress`` answers. A native ARM64 program
gets ``ac_frame_hook_arm64.dll`` and, from ``native/arm64/``, the ARM64 Vulkan
layer (the loaders of x64 and ARM64 programs both read ``library_arch`` "64",
so the session points each program at the folder for the machine its
executable is built for). For a program of another architecture than this
Python's, ``LoadLibraryW`` and ``RtlExitUserThread`` are read from the export
tables of the kernel32 and ntdll in the program's own memory: a 32-bit
program's come from ``SysWOW64`` on x64 Windows and from ``SyChpe32`` on ARM64
Windows.

**A window started minimized** (off-screen mode starts every program
minimized, so that nothing flashes on a screen) is restored to its parking
place before OpenGL makes a surface for it: ``SetPixelFormat`` and
``wglCreateContext`` are wrapped, and the session tells the library where the
parking place is. Some OpenGL drivers (measured: AMD's) make a window's
surface the size the window has at that moment and keep a minimized window's
0 x 0 for good; such a program drew nothing off-screen before. A frame is copied only when asked for, so a program pays
nothing otherwise; the window is asked to paint again while the frame is
awaited (a program that draws only when asked, as Qt does, would otherwise
never swap). The request and the frame pass through a section only this
user's processes can open (``Local\AutoControlFrameHook_<pid>``); it is
reserved, and the pages a frame takes are committed as it is written.

When it is used: a capture came back blank, or, on a hidden desktop, the
program has a GPU API loaded (Windows pictures such a window white there). A
window that drew no frame within a second is pictured as before from then on.
Only a program held in the session's own job is ever loaded into, never one the
user runs. ``AUTOCONTROL_NO_FRAME_HOOK=1`` turns all of it off.

Measured, 64-bit and 32-bit, on a hidden desktop and off-screen: OpenGL (through
``ctypes`` too, with no import to rewrite, and a Qt window with an OpenGL area);
Direct3D 9 and 9Ex, multisampled too, a plain Direct3D 9 program with a managed
texture on a hidden desktop too; Direct3D 11 with flip and blit swap chains,
``Present`` and ``Present1``, 10-bit, HDR10 and 16-bit float back buffers;
Direct3D 12; Vulkan, 10-bit too, its functions taken from
``vkGetDeviceProcAddr``. Each came back in its program's colour, in 0.1 to 0.2
seconds a capture with the display on (a capture lasts until the program
presents its next frame; with the display off Windows paced the test programs
to one present in about 0.7 seconds). Vulkan's HDR10 and 16-bit float swap
chains were measured with Windows HDR turned on for the test (the surface
offers no HDR format otherwise). An elevated session was run as well: the
layer was listed under HKLM (both views) while it was open and gone after,
and elevated 64-bit and 32-bit Vulkan programs were pictured through it.

On ARM64 Windows every program gets the portable backend, which changes entries
in tables and no code: native programs the ARM64 libraries, x64 and x86 programs,
which Windows emulates there, the ones in ``native/emulated/``. Those two were
run on x64 as well (``AUTOCONTROL_FRAME_HOOK_DIR`` names a folder whose libraries
are taken first): every case above came back in its colour in both modes. CI runs
the native and the 32-bit programs on an ARM64 machine.

The libraries are built with MSVC by ``python scripts/build_frame_hook.py``
(``native/ac_frame_hook.c``, ``ac_frame_d3d9.c``, ``ac_frame_d3d9ex.c``,
``ac_frame_convert.c``, ``ac_hook_minhook.c`` or ``ac_hook_portable.c`` and
``ac_vk_layer.c``; x64, x86 and, with Visual Studio's ARM64 build tools,
ARM64) and shipped in the package; the Vulkan
headers they need (Khronos, Apache-2.0 or MIT) are vendored in
``native/vulkan/``.

Limits
------

* **What posted input reaches.** Checked live in both modes: clicks on Win32,
  WinForms, Tk and Qt controls; a title bar's buttons and a double click on
  the caption; menu bars and scroll bars outside the client area; the items of
  Qt popup menus; text, named keys and chords, Qt's window shortcuts included.
  What it does not do: move a window by its title bar or resize it by its
  border (nothing is posted for a single click there); hover, drag and drop or
  turn the mouse wheel (a session's input is clicks, text, keys, ``set_text``
  and ``invoke``); and reach a program that reads the real cursor's position
  (``GetCursorPos``) instead of the message's.
* **UI Automation's invoke on Tk.** A Tk button exposes no invoke pattern
  that presses it: click it instead.
* **Windows' software OpenGL** (``GDI Generic``: a machine with no GPU driver,
  such as a CI runner) draws only the part of a window that is on a screen, so
  an OpenGL window parked off-screen stays black, inside the program too; use
  the hidden mode there, where it is pictured.
* **On ARM64 Windows** the portable backend misses a caller that kept a function's address from
  before the library loaded; programs the session launches load it before they
  run. An elevated session that runs x64 and ARM64 Vulkan programs at once
  lists both manifests in the same registry view, and a loader may take the
  other one.
* **Security software** may object to a library being loaded into another
  process: turn it off with ``AUTOCONTROL_NO_FRAME_HOOK=1`` if it does.
* A program that insists on the desktop the user is looking at (its own
  ``SendInput`` or screen capture) does not work in the hidden mode.
* macOS has no background desktop.

Regression runs
---------------

``run_background_regression`` (``AC_background_regression``, the
``ac_background_regression`` MCP tool, or **Run a regression from a spec
file** in the tab's Actions menu) does a whole test round on a background
desktop of its own, and the user's desktop is never touched:

1. the desktop is opened in the spec's mode and the program launched there;
2. the program's windows, composed into one picture (see "The program's
   windows" below), are filmed from that desktop into ``recording.mp4`` for the
   whole run, paced to real time, each step marked at its moment;
3. an agent drives the program: a model, given the goal and each picture of
   the program, or scripted ``decisions``; or a trajectory an earlier run wrote
   is replayed. The agent's
   only tools are the background desktop's window tools (look, read the
   controls, click, type, press keys, set text, invoke), bound to the run's
   desktop and to the program's windows; opening desktops, launching programs
   and every other command are refused and recorded as that step's error;
4. the run is checked: the agent said the goal was met (see "The agent's
   verdict"); the film plays back whole and is not blank (and changes, when
   ``min_motion`` is set); the program's controls hold the expected text; the
   steps meet a ``trajectory`` rubric (see ``evaluate_trajectory``); the last
   picture, or the picture after every step, matches its golden in the
   baseline folder; and, when ``program_exits`` is given, the program has
   exited by the end (``true``) or still runs (``false``); and, when ``state``
   is given (``{"saved": true}``), the state the program publishes holds those
   values (see "Reading a program's own state"), waited for up to ten seconds;
5. the run's folder gets ``steps.mp4`` (each step's picture with its caption,
   green or red by its outcome), ``trajectory.jsonl``, ``step-NN.png``,
   ``final.png``, a ``diff-*.png`` for each picture that differs, and
   ``report.json``, which the call also returns; the desktop is closed,
   killing what was launched there.

.. code-block:: json

    {
      "name": "editor-typing",
      "mode": "hidden",
      "launch": {"argv": ["python", "editor.py"]},
      "window": "My Editor",
      "agent": {"goal": "Type hello into the editor and press Enter",
                "backend": "anthropic", "max_steps": 15},
      "record": {"fps": 4, "max_blank_ratio": 0.2},
      "checks": {"controls_contain": ["hello"],
                 "trajectory": {"required_actions": ["AC_background_desktop_type"]},
                 "baseline": "baseline", "compare": "steps", "tolerance_pct": 1.0,
                 "masks": [[0, 0, 40, 20]]}
    }

Scripted ``decisions`` take the same shape as a model's answers: a tool call
with an optional ``note``, and a stop with its verdict. This one closes the
program and expects it gone:

.. code-block:: json

    {
      "name": "editor-quits",
      "launch": {"argv": ["python", "editor.py"]},
      "window": "My Editor",
      "agent": {"goal": "Quit the editor",
                "decisions": [
                  {"tool": "AC_background_desktop_key", "input": {"key": "ctrl+q"},
                   "note": "the File menu says Ctrl+Q quits"},
                  {"stop": true, "success": true, "message": "the editor closed"}]},
      "checks": {"program_exits": true}
    }

A model is asked through its own command-line tool in print mode, not its
API, unless ``"via": "api"``: ``"backend": "anthropic"`` (the default for an
agent without ``decisions``) runs Claude Code (``claude -p``, the picture sent
as an image block, no tools of its own), ``"openai"`` runs ``codex exec
--image`` in a read-only sandbox, and ``"google"`` runs Google's Antigravity
CLI (``agy -p``) in plan mode with its commands and file writes denied, the
picture a file it opens with its own file viewer. Each CLI uses its own
sign-in, so it has to be installed and signed in once (``executable`` names it
when it is not on ``PATH``; ``model`` and ``timeout_s`` are passed on). Each
step runs the CLI once with the goal, the tools, the steps so far and the
window's picture, and the model answers with one JSON decision; a picture
larger than 1280 pixels is scaled down and the answer's ``x`` / ``y`` scaled
back. A CLI that fails (not signed in, a limit, a timeout) ends the run with
its message in the ``drive`` check, and the steps taken so far are still
filmed and reported. ``"via": "api"`` uses the Anthropic or OpenAI API with
their keys instead.

A first run with ``update_baseline=true`` records its pictures and its
trajectory in the baseline folder instead of comparing with them. A later spec
with ``"replay": "baseline/trajectory.jsonl"`` in place of ``agent`` plays
those steps again without a model, which is the regression to run on every
change; a step that was refused when it was recorded is not counted against
the replay. Relative paths in a spec file are read against its folder, and every
path in a spec (the baseline, the replay, the working folder) must lie inside
that folder, the working folder or the temporary folder: a run writes and
clears its baseline, and a spec may come from an MCP client.
``masks`` (``[left, top, right, bottom]``) leave out parts of a picture that
change on their own, such as a blinking caret or a clock.

The program's windows
~~~~~~~~~~~~~~~~~~~~~

A run follows every window of the program it launched, not one: its dialogs,
menus and owned windows are in the agent's picture and in the film, and input
reaches them.

* **Which windows.** Only the program's: on Windows the windows of the
  processes the run launched (the desktop's job, ``program_windows()``), on
  Linux the windows of the run's own Xvfb display. A window of any other
  process is never pictured or touched, and a ``window`` the agent names must
  be one of the program's. The input method's own windows and minimized ones
  are left out.
* **The main window.** The window the spec's ``window`` names: a window titled
  exactly so, else the first whose title contains it (without ``window``, the
  frontmost titled window). When it closes and another window of the program
  remains, the run follows that one (titled as the spec names, else the
  frontmost titled one); ``report.json`` lists the windows followed under
  ``windows``.
* **The frame.** The picture's frame is the main window's rectangle, grown to
  take in every other window of the program where it lies on the desktop. While
  the other windows lie over the main one (a dialog centred on its owner; in the
  off-screen mode every window is parked at the same place) the frame is the
  main window's own, so ``x`` / ``y`` are the main window's picture coordinates
  as before. Each window is pasted where it lies, back to front in the desktop's
  order; the rest of a grown frame is black. The film keeps the size of its
  first picture: a picture of another size is scaled to fit, its shape kept.
* **Where input goes.** A click, ``invoke`` or ``set_text`` at a point goes to
  the frontmost window shown at that point (tooltips take no click), at that
  point of its own picture, and its result names the window (``shown_in``). The
  point is read in the frame of the last picture the agent was shown. Keys and
  typed text go to the frontmost titled window in front of the main window (an
  open dialog), else to the main window. ``AC_background_desktop_controls``
  lists the controls of every window, front window first, in the picture's
  pixels, and ``AC_background_desktop_windows`` gives each window's place in the
  picture (``in_picture``).
* **The program closing.** Once the program shows no window, its picture is a
  dark one that says the program's windows are closed (not counted as blank by
  the film), every action is refused with that reason and recorded as the
  step's error, and the run goes on to its checks with every step kept. A
  scenario whose goal is to close the program passes with
  ``"checks": {"program_exits": true}``: the program shows no window and the
  processes the run launched have ended by the end of the run (an exit is
  waited for up to ten seconds). ``"program_exits": false`` asks the opposite.

The agent's verdict
~~~~~~~~~~~~~~~~~~~

The ``drive`` check passes only when the agent says the goal was met. A model
ends its run with ``{"stop": true, "success": true, "message": "..."}``, or
``"success": false`` with why the goal cannot be met; the system prompt and
the CLI backend's answer rule ask for it, and the trajectory's stop entry
records it (``"success"``). A model's stop without ``success`` counts as not
met, and the ``drive`` check's detail says so. The API backends
(``"via": "api"``) stop when the model answers without calling a tool: the
answer is read for that JSON object, and its ``success`` is carried when it
is a JSON boolean. Scripted ``decisions`` written without ``success`` keep
passing when they stop, as before; one with ``"success": false`` fails. A
backend passed in code (``backend=``) is held to the rule of the spec's
``agent.backend``. A replay passes when every step runs without a new error.

What the CLI backend shows the model of the steps so far is in the pixels of
the picture it is sent: when the picture was scaled down, the ``x`` / ``y`` of
earlier steps and the centres of a controls list are scaled with it. The
latest controls list is shown one control per line (role, name, value, centre)
with a budget of 4,000 characters, where any other result is clipped at 300;
the trajectory and the report keep every result at full size. The Anthropic
API backend (``"via": "api"``) does the same with the picture it fits to the
model's image limits: a controls list comes back as that compact tool result,
in the picture's pixels, and so do the steps a restarted history summarises.
The OpenAI API backend sends the picture at its own size, so its controls are
already in the picture's pixels; it gets the compact form too.

Each decision may carry a short ``note``: what the model saw and what it plans
next. The CLI backend's answer rule asks for one, because every turn runs the
CLI afresh and the model would otherwise see only its earlier tools and their
results, not its own reasoning (how long it has waited through a loading
screen, what it counted, which part of the goal is done). The agent loop keeps
it on the step (``AgentStep.note``, at most 500 characters), the prompt shows
the newest eight notes beside their steps (300 characters each), and the
trajectory records it as each entry's ``note``. With the API backends the
text a model writes beside a tool call is that step's note: the OpenAI
conversation keeps it anyway, and the Anthropic backend's summary of a
restarted history shows the newest notes the same way.

From Python
-----------

.. code-block:: python

    import je_auto_control as ac

    with ac.BackgroundDesktop(mode="offscreen") as desk:
        desk.launch(["my_qt_app.exe"])
        window = desk.wait_window("My App")["window"]["window"]
        picture = desk.capture(window)                 # picture.image is a Pillow image
        controls = desk.controls(window)
        field = next(c for c in controls if c["role"] == "edit")
        desk.set_text(window, *field["center"], "hello")
        button = next(c for c in controls if c["role"] == "button")
        desk.invoke(window, *button["center"])         # or desk.click(...): picture coordinates

The session functions keep a desktop open between calls, named by its
``session``: ``open_background_desktop(name=None, mode="hidden")``,
``background_launch``, ``background_wait``, ``background_state``, ``background_windows``, ``background_capture``,
``background_click``, ``background_type``, ``background_press_key``,
``background_paste``, ``background_copy``, ``background_set_text``, ``background_invoke``, ``background_controls``,
``list_background_desktops`` and ``close_background_desktop``. A desktop still
open when the interpreter ends is closed then.

A ``window`` argument is a handle from the window list, text its title
contains, or omitted for the frontmost titled window. Only a window of that
session (its desktop, or off-screen its programs) is ever chosen, so no input
reaches the user's own windows.

Waiting for a window
--------------------

How long a program takes to show its window depends on what else the machine is
doing, so wait for the window rather than for some seconds. ``background_wait``
(``AC_background_desktop_wait``, ``BackgroundDesktop.wait_window``) looks every
``poll`` seconds until:

* a window shows and its program answers messages, so what is sent next is
  handled (``window`` is a handle, text its title contains, or omitted for any);
* with ``gone``, no such window shows any more;
* with ``control_text``, a control of the window has that text in its name or
  value, or with ``gone`` none has.

It returns ``waited``, ``window`` and ``control``. After ``timeout`` seconds (10
unless given) it raises ``BackgroundDesktopTimeout``, which says what was
showing and whether the launched programs still run or how they ended.

Reading a program's own state
-----------------------------

A picture and the controls say what a program shows. A program you can change can also say how it is, in a few named
fields, and that is the surest thing to wait for:

.. code-block:: python

    from je_auto_control import publish_state

    publish_state({"screen": "editor", "saved": True}, schema="my-editor", version=1)

Every program launched on a background desktop finds a small shared page in its environment, and this call writes to
it. Started any other way there is no page: the call does nothing and returns ``False``, so it can stay in the program.
A program without AutoControl copies one file: ``je_auto_control/utils/state_page/publisher.py`` for Python (standard
library only), or ``ac_state_page.h`` beside it for C and C++:

.. code-block:: c

    static ac_state_page page;
    ac_state_open(&page, "my-game", 1);
    ac_state_publish(&page, "{\"screen\":\"map\",\"saved\":false}");

``background_state`` (``AC_background_desktop_state``, ``BackgroundDesktop.state``) returns ``schema``, ``version``,
``revision``, ``program`` (the process that wrote it) and ``fields``. With ``expect`` it waits until those fields hold
exactly those values, type included, and raises ``BackgroundDesktopTimeout`` after ``timeout`` seconds:

.. code-block:: json

    ["AC_background_desktop_state", {"session": "notes-test", "expect": {"saved": true}, "timeout": 20}]

* A state is always one whole state: a sequence number and a checksum show the reader one that is still being written,
  and it looks again. ``revision`` grows by one with every change, so two equal revisions are the same state.
* A state counts only while the process that wrote it runs. After that, reading raises ``StatePageError``.
* Name the program with ``program`` (the ``pid`` its launch returned) when several on one desktop publish.
* At most 64 fields, each text, a whole number, true, false or null, within 64 KiB together. Publish no passwords or
  tokens: any program of the same user can read the page.
* The page is a file in a temporary folder only that user can open. Closing the session deletes it.

Writing a program's commands
----------------------------

A program that reads a *control page* can be driven without the keyboard, by consent. The state page is the
program speaking; the control page is the program listening. The program opens the page, says which fields may
be written and in what range, and reads only the ones that fit — the host never changes the program's memory,
it writes to a page the program chose to read:

.. code-block:: python

    from je_auto_control import ControlSubscriber, ControlSpec

    control = ControlSubscriber(ControlSpec({"speed": {"type": "int", "min": 0, "max": 10},
                                             "mode": {"type": "text", "choices": ["slow", "fast"]},
                                             "paused": {"type": "bool"}}))
    command = control.read()            # None until the host writes, then the latest whole command
    if command is not None and command.revision != applied:
        apply(command.fields)           # only fields the spec allows are here; the program has the last word
        applied = command.revision
    publish_state({"applied": applied, "speed": speed})     # the answer, on the state page

Started any other way there is no page and ``read`` returns ``None`` for ever, so the loop can stay in the
program. A program without AutoControl copies one file: ``je_auto_control/utils/state_page/subscriber.py`` for
Python (standard library only), or ``ac_control_page.h`` beside it for C and C++:

.. code-block:: c

    static ac_control_page control;
    static char text[AC_CONTROL_TEXT];
    ac_control_command command;
    int64_t speed;
    ac_control_open(&control);
    if (ac_control_read(&control, &command, text, sizeof text) && command.revision != applied) {
        if (ac_control_int(text, "speed", 0, 10, &speed))   /* 0 for a value outside 0 to 10 */
            set_speed(speed);
        applied = command.revision;
    }

``background_control`` (``AC_background_desktop_control``, ``BackgroundDesktop.control``) writes a command as one
delivery and returns its ``revision``. A program that publishes the last revision it applied has answered that very
command, so the two pages together are a conversation:

.. code-block:: python

    told = ac.background_control("game-test", {"speed": 7, "paused": False})
    state = ac.background_state("game-test", expect={"applied": told["revision"]}, timeout=20)
    assert state["fields"]["speed"] == 7

.. code-block:: json

    ["AC_background_desktop_control", {"session": "game-test", "fields": {"speed": 7, "paused": false}}]

A managed task can do the same in one step: see ``write`` in ``docs/AGENT_TASKS.md``.

* The host sends the named values in force together; the program keeps only the fields it declared writable,
  within the ranges it declared, and drops the rest (``command.rejected`` says why each was dropped).
* A bound the spec could not hold a value to (``max`` on text, a ``min`` that is no whole number) raises
  ``ValueError`` when the program makes its ``ControlSpec``.
* Every write is a new delivery: ``revision`` grows whether or not the fields changed, so the program can
  tell a fresh command from one it has already applied.
* Name the program with ``program`` (the ``pid`` its launch returned) when several run on one desktop; give
  ``schema`` and ``version`` to name the contract the program checks.
* At most 64 fields, each text, a whole number, true, false or null, within 64 KiB together. The page is a
  file in a temporary folder only that user can open, deleted when the session closes.
* A program that never reads its page is unaffected; this writes a shared page, never the program's memory.

Reading a program that says nothing
-----------------------------------

A program you cannot change publishes no state. When you know where it keeps a value, from its map file or its debug
symbols for example, a *program probe* can read it on Windows. A probe is a JSON file that says for exactly one build of
one program where a few named fields are:

.. code-block:: json

    {
      "program_probe": 1,
      "version": 1,
      "executable": {
        "name": "editor.exe",
        "sha256": "5f0c6a1e9b7d4c3288e1f0a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6"
      },
      "fields": {
        "document": {"offset": "0x3000", "type": "u32"},
        "title": {"offset": "0x3008", "pointers": [16, 8], "type": "utf8", "size": 64}
      }
    }

``offset`` counts from the start of the program's executable in memory. With ``pointers`` a pointer is read there, the
first number is added to it, and so on; the last sum is where the value is. The types are ``bool``, ``i8`` to ``i64``,
``u8`` to ``u64``, ``utf8`` and ``utf16``; a text also has a ``size`` in bytes and ends at its first zero. A pointer that
is zero makes the field ``null``. ``certutil -hashfile editor.exe SHA256`` prints the hash.

Save it as ``editor.json`` in ``~/.je_auto_control/program_probes`` (``JE_AUTOCONTROL_PROGRAM_PROBES`` names another
folder), launch the program with ``unmodified`` and give the probe's name to the command that reads a state:

.. code-block:: json

    [
      ["AC_background_desktop_launch", {"session": "notes-test", "argv": ["editor.exe"], "unmodified": true}],
      ["AC_background_desktop_state", {"session": "notes-test", "probe": "editor", "expect": {"document": 7}}]
    ]

In Python, ``background_state(session, probe="editor")`` does the same, and ``load_program_probe(path)`` reads a probe from
anywhere.

* **Only programs this session launched are read**, and only when their executable has the probe's name and SHA-256.
  After an update the program is refused until the probe is made for the new build. The program that is read may be one
  the launched program started; name one with ``program`` when several fit.
* **Nothing is written, and nothing is searched for.** Commands choose a probe by its file name only, never by a path or
  an address, so who may add files to the folder decides what can be read. Do not describe passwords or tokens.
* ``unmodified`` launches the program without the libraries that take pictures from inside it. A program launched
  otherwise, or started by one that was, is refused. A window drawn with the GPU then has no picture on a hidden desktop.
* **The fields can be from different moments**: the program goes on while they are read, so one can be new and the next
  still old. Put every field you go on to use into ``expect``, not only the last one to change. ``revision`` is ``null``
  for the same reason, and a managed task never takes the fields as proof that it is done. ``publish_state`` has neither
  problem.
* At most 32 fields, eight pointers each, 1024 bytes for a text. A ``u64`` is read up to 2\ :sup:`63` - 1. Values in the
  program's DLLs and floating-point numbers cannot be described.

Pasting and copying
-------------------

Windows has one clipboard for all desktops, so a program that copies on a hidden desktop replaces what you copied.
Text rarely needs it: ``background_set_text`` and ``background_type`` use no clipboard. For a program that only takes
a paste, or whose text can only be copied, two calls borrow the clipboard and give yours back:

.. code-block:: json

    [
      ["AC_background_desktop_paste", {"session": "notes-test", "text": "line one\nline two"}],
      ["AC_background_desktop_copy", {"session": "notes-test"}]
    ]

``background_paste`` (``AC_background_desktop_paste``, ``BackgroundDesktop.paste_text``) presses ``ctrl+v``, or the
``key`` it is given. ``background_copy`` (``AC_background_desktop_copy``, ``BackgroundDesktop.copy_text``) presses
``ctrl+c`` and returns the ``text`` the program copied.

* One session on the computer has its turn at a time; the others wait. A turn takes about a third of a second, or a
  second longer with a program that does not say it is the one reading (``read_by`` is then ``unknown``).
* Your copy comes back when the program has read the text, not after a guessed delay. If you paste during a turn you
  get the text meant for the program.
* What you copy during a turn stays on the clipboard, and the result says ``newer copy kept``.
* Text, HTML, pictures, copied files and other formats that are plain data come back, up to 256 MB. Where something
  could not be put back (a program's private handles, files offered without a path), the call raises
  ``BackgroundDesktopClipboard`` before touching anything. ``not_restored`` names formats their program did not hand
  over. Cells you *cut* in Excel become a copy, since only Excel knows they were cut.
* A program that pastes or copies nothing within ``timeout`` seconds (5 unless given) raises
  ``BackgroundDesktopTimeout``.
* ``ctrl+c`` sent as a key, or a program that copies by itself, still replaces your copy. The result of the action then
  says ``clipboard_replaced``.
* On Linux each session has a clipboard of its own, and these calls need ``xclip`` or ``xsel``.

Several desktops at once
------------------------

Each session has its own desktop, its own thread and its own programs, so an
action file can drive several at once: give each ``AC_parallel`` branch a
session. Up to eight are open at a time in one process, and up to sixteen on the
computer (``JE_AUTOCONTROL_BACKGROUND_DESKTOPS`` changes that).

What one session does never holds up another: opening one leaves calls on the
others free, and a program that stops answering costs only its own session. A
call waits at most 30 seconds and then raises ``BackgroundDesktopTimeout`` (a
``BackgroundDesktopError`` and a ``TimeoutError``). It then does nothing more,
even if the program answers later, and until it returns every other call on that
session is refused at once. Closing the session ends the program and works in
that state too. Stopping a run ends its wait for a call within a tenth of a
second or so.

Capturing is bounded by the machine, not by the number of sessions: measured
with one 1000x700 window each, one session gave about 51 pictures a second and
eight about 92 in total.

``background_glance(session)`` says how one session is without waiting behind
its other calls: ``status`` is ``ready``, ``busy`` or ``stuck`` (a program there
does not answer), and for a ready one it adds the front window's title and a
small picture of it.

A batch over a data file
------------------------

``run_background_batch`` runs one action list for every row of a data list, each
row on a hidden desktop of its own, a few at a time:

.. code-block:: python

    from je_auto_control import run_background_batch

    fill_form = [
        ["AC_background_desktop_launch", {"session": "${session}", "argv": ["editor.exe"]}],
        ["AC_background_desktop_wait", {"session": "${session}", "window": "Editor"}],
        ["AC_background_desktop_type", {"session": "${session}", "text": "${row.name}"}],
        ["AC_background_desktop_key", {"session": "${session}", "key": "ctrl+s"}],
        ["AC_background_desktop_wait", {"session": "${session}", "window": "saved"}],
    ]
    report = run_background_batch(fill_form, "people.csv", max_parallel=4, record_path="people.jsonl")
    for entry in report.failures:
        print(entry.row, entry.error)

The actions read the row as ``${row.column}`` and ``${row_number}`` (counted from
0) and name the row's desktop as ``${session}``. Both the actions and the rows
may be given as a list or as a file: an action file, and a ``.csv``, ``.json`` or
``.xlsx`` file; any data source of ``load_rows`` works too. Every row starts from
the variables the caller had and keeps what it sets to itself. Its desktop is
closed after it, with every program launched there. When as many desktops as may
be open are taken, a row waits for a place, ten minutes at most.

A row that fails stops no other; the report says which failed and why. Test in
the actions what must be true (wait for a window, for the program's state), since
a row passes when all its actions ran without an error.

``record_path`` names a new file that keeps, line by line, when each row started
and how it ended. Run the same rows again with ``only_failed=True`` and that file
to leave out the rows that passed. The others are run: those that failed, those
the batch never came to, and those that were running when it was stopped. What
such a row had done by then is not known, so make the actions safe to repeat, or
look first. The file holds no data of the rows, but an error's text may quote
some. It is refused for rows that changed meanwhile.

Measured with a small form that saves a name to a file: a hundred rows, four at a
time, took 37 seconds. Three were made to fail, were listed with their reasons,
and were the only ones the second run touched.

Action files
------------

.. code-block:: json

    [
      ["AC_background_desktop_open", {"name": "notes-test", "mode": "offscreen"}],
      ["AC_background_desktop_launch", {"session": "notes-test", "argv": ["notepad.exe"]}],
      ["AC_background_desktop_wait", {"session": "notes-test", "window": "Notepad"}],
      ["AC_background_desktop_type", {"session": "notes-test", "text": "typed unseen"}],
      ["AC_background_desktop_capture", {"session": "notes-test", "file_path": "notes.png"}],
      ["AC_background_desktop_close", {"session": "notes-test"}]
    ]

The commands are ``AC_background_desktop_open``, ``_close``, ``_list``,
``_launch``, ``_wait``, ``_state``, ``_windows``, ``_capture``, ``_click``, ``_type``, ``_key``, ``_paste``,
``_copy``, ``_set_text``, ``_invoke``, ``_controls``, ``_glance`` and ``_batch``, and ``AC_background_regression``
runs a whole regression (see above). The Script Builder lists them under
**Background Desktop**.

Managed tasks
-------------

A managed agent task can have a hidden desktop of its own: its target profile
(``"kind": "background_desktop"``) names the program, and the task gets the
window commands above for that program alone. Tasks on different profiles run
side by side, each in a process of its own, so a program that hangs stops
nobody else. ``docs/AGENT_TASKS.md`` section 7 has the profile and its limits.

If the program publishes its state, the profile can name steps instead: what
state each needs, what it sends and what state it leads to. A task gives a
step's name; nothing is sent once the state has changed, and the state the
program publishes afterwards proves that the task is done.

MCP
---

The same eighteen operations are MCP tools named ``ac_background_desktop_*``.
``ac_background_desktop_capture`` returns the picture as an image block and its
facts as text, with a hint when the picture is blank. Launching, clicking,
typing, pressing keys, pasting, copying, setting text, invoking, closing and running a batch are marked
destructive, so a client that confirms such calls asks first.
``ac_background_regression`` runs a whole regression and returns its report and
the run's last picture; it is marked destructive too.

GUI
---

The **Background Desktop** tab (Automation Engines) shows every open desktop of
this process with a small picture, whether it is ready, working or not answering,
and how many programs run there, those of scripts and batches included. The
pictures are taken in turn, about four a second in all, and only while the tab is
on show; with eight desktops open, one of them hanging, the window stayed as
quick as with none. Managed tasks keep their desktops in processes of their own,
so those are not listed.

The commands act on the desktop chosen there. The Actions menu opens another in
the mode chosen in the tab, closes the chosen one, launches
the command line typed in the tab (with the Chromium switches when that box is
checked) and waits for its first window, refreshes the window list, captures the selected window, reads its
controls or the state its program publishes (or the fields the probe named in the tab finds, for a program launched
with *Load nothing into the program* checked), types or pastes the text or presses the key typed in the tab,
puts what the program copies into the tab's text field, and sets the text
of, or invokes, the control selected in the list. Clicking the picture clicks
the window at that spot. **Run a regression from a spec file** runs one on a
desktop of its own, then shows its verdict, the folder with the film and the
report, and its last picture. **Run a batch over a data file** asks for the action
file, the data file, how many desktops at once and the record, and runs it while
the tab stays in use; **Stop the batch** ends it. Closing the tab stops its batch
and closes the desktops opened there.
