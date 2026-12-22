Menu-Driven GUI: the Actions Menu Replaces In-Tab Buttons
=========================================================

The main window is redesigned around a menu bar and a low-button tab layout.
Tabs keep only their inputs, tables, and result/status views; every tab's
commands move to one predictable place — a window-level **Actions** menu that
rebuilds for the active tab.

The Actions menu
----------------

Independent tabs, including Auto Click, Record, Script Executor, Screenshot,
Image Detection and Report, expose ``menu_actions()`` returning
``[(label_key, handler), ...]``. The menu bar queries the active page and
renders its commands. Registry-supplied actions remain supported for embedders.

49 of 51 registered tabs surface their commands this way. **Script Builder**
and **Remote Desktop** intentionally keep their interactive panel layouts, and
the Actions menu shows a placeholder there. Controls a window-level menu cannot
replace stay in place: per-page browse buttons inside stacked trigger forms,
the visibility-toggled data-source browse button, and stateful auto-refresh
checkboxes.

The navigation panel
--------------------

.. note::
   The navigation panel was later replaced by the Home tab's category cards;
   see :doc:`v225_features_doc`.

Image Detection is built only when opened and owns its template, threshold,
draw option and mouse-button selection. Matching runs through ``TabTask`` with
an input snapshot. **Actions > Stop run** cancels pending work. Closing the page
discards late results; reopening creates fresh inputs. Hiding the page preserves
them. Cancellation is checked before detection and before each move/click step
in ``locate_and_click``. An entered native call may still finish. Cropping remains
interactive, and the draw option retains the backend's visualization behavior.


Every registered tab is listed on the left of the window, grouped by the same
five categories, whether it is open or not; open tabs are shown in bold.
Click a feature to open it (or bring it to the front). The search box filters
the list as you type — by title, by key (``usb_devices``) or by category — and
**Return** opens the first match. ``Ctrl+K`` (**View → Search Features...**)
puts the cursor in the search box from anywhere, and ``Ctrl+B``
(**View → Navigation Panel**) hides or shows the panel.

A tab is built the first time it is on screen. The window starts with three
tabs in its bar — Record, Script Builder and Remote Desktop — and Record in
front; the other two are built on the first click, and every other tab when
you open it. Nothing of Script Builder or Remote Desktop (which loads the
WebRTC stack) is imported before that.

The View menu
-------------

* **View → Tabs** shows or hides any registered tab, grouped by category
  (Core / Editing / Detection & Vision / Automation Engines / System). The
  default layout opens with just Record, Script Builder, and Remote Desktop;
  everything else is one menu click away. Tabs are closable — closing one is
  the same as unchecking it in the View menu.
* **View → Theme** switches between the dark and the light theme. Both come
  from one set of design tokens in ``gui/theme.py``; the window no longer
  uses ``qt-material``.
* **View → Text Size** offers auto (screen-height based) and preset font
  sizes applied live, on top of the active theme.

Workspace size and preferences
------------------------------

Pages scroll horizontally and vertically when their minimum layout exceeds the
window. The tab registry and embedded ``tabs.widget/indexOf/currentWidget``
APIs continue to use the original page, including after hiding and reopening.
Close buttons are vectors painted in the current palette without image assets.

On window close, theme, text size, navigation visibility and width are saved
through QSettings to ``~/.je_auto_control/gui.ini``. Delete that file to reset
preferences. Embedders and tests can pass ``settings=QSettings(...)`` to
``AutoControlGUIUI`` to select a separate settings file. The home path is
resolved at construction time; the test suite redirects it to its scratch home.
The ``gui`` extra requires only PySide6; applications using ``qt_material``
directly must declare that dependency themselves.

The contract test
-----------------

``test/unit_test/headless/test_actions_menu_gui.py`` guards the contract: every
registered tab must expose commands through registry actions or a
``menu_actions()`` hook (the two exempt tabs aside), and every entry must be a
non-empty ``label_key`` string paired with a callable. A new tab that forgets
the hook fails CI instead of silently shipping with no reachable commands. The
probe runs the full widget construction in a subprocess so the Qt lifetime
cannot destabilise the rest of the headless suite.

``test/unit_test/headless/test_gui_feature_parity.py`` holds the rest: the
window opens on the three workflow tabs, every registered tab opens from the
navigation panel and fills the Actions menu, a window of 640×420 scrolls
instead of clipping, and the mixed-DPI geometry helpers agree with a
100% + 125% desktop.

Measuring the GUI
-----------------

Two scripts print a JSON report and never show a window (they run on Qt's
``offscreen`` platform and leave the GUI settings file alone):

.. code-block:: bash

   python benchmarks/gui_startup.py --runs 5 --output after.json
   python benchmarks/gui_workloads.py --output workloads.json
   python benchmarks/gui_startup.py --compare before.json after.json

``gui_startup.py`` starts the window in fresh interpreters and reports
``startup_ms`` (first line to first painted frame), its phases, and the
process's memory. ``gui_workloads.py`` opens every tab once
(``first_open_ms`` per tab), revisits them, types in the search box and
switches theme while a 5 ms timer ticks; ``event_loop_p95_ms`` is how late
those ticks arrive. ``theme_switch_ms`` is the stall of a switch,
``theme_deferred_ms`` how long the pages of the unselected tabs took to be
restyled afterwards and ``theme_deferred_longest_turn_ms`` the longest single
turn of that. ``--compare`` sets two reports side by side and refuses
when the workload or the environment differs.

To compare against another checkout with the same interpreter, run that
checkout's copy of the scripts with ``PYTHONPATH`` set to its root: the
editable install's finder comes after the path entries, so the checkout's
package is the one imported.

Background work in a tab
------------------------

A tab that waits on a network peer or a device starts that work through
``je_auto_control.gui.tab_task_controller`` instead of a bare thread:

.. code-block:: python

   from je_auto_control.gui.tab_task_controller import CancellationToken, task_controller

   def fetch(url: str, token: CancellationToken) -> dict:
       token.raise_if_cancelled()
       return download(url, timeout=token.remaining(default=10.0))

   url = self._url_edit.text()                      # read the widget first
   handle = task_controller().submit(
       functools.partial(fetch, url), owner=self, timeout_s=30.0)
   handle.result.connect(self._show)                # emitted on the GUI thread
   handle.error.connect(self._show_error)           # the exception object
   handle.finished.connect(self._enable_button)     # once, whatever happened

What it adds to a plain worker:

* **Cancellation reaches the backend.** The work receives a
  ``CancellationToken``: it polls ``raise_if_cancelled()`` / ``wait()``, hands
  ``remaining()`` to a backend that takes a timeout, and registers how to let
  go of what it holds with ``on_cancel()``. ``handle.cancel()`` runs those at
  once, on the cancelling thread. Work started through ``TabTask`` runs in a
  cancellation scope that a Stop or a deadline cancels, and the network
  helpers follow it: ``http_client.perform_call`` sends nothing once it is
  cancelled and does not hand on a reply that arrived afterwards, and the
  signaling waits (``wait_for_answer`` / ``wait_for_offer``, which also take
  ``cancelled=``) end within about 0.1 s.
* **Typed outcomes.** ``result`` carries the return value, ``error`` the
  exception, ``progress`` whatever ``token.report_progress()`` was given. A
  timeout is reported as ``TaskTimeout``, a cancellation as ``TaskCancelled``.
* **Owner death.** The handle is a child of ``owner``. Destroying the tab
  cancels the work, and a result that arrives afterwards goes to ``discard=``
  (close the session nobody will use), never to a slot of the dead widget.
* **No worker touches a widget.** Work that is a widget's method, or closes
  over one, is refused with ``TaskUsageError`` before it starts.

A Stop that joins a thread goes through ``je_auto_control.gui._slow_op``, which
sits on the controller. ``SlowOp(self).run(backend.stop, on_done=...,
on_error=...)`` runs one such call at a time: it returns ``False`` while an
earlier one is out (a second click does nothing), ``busy`` is true until the
outcome arrives -- the tab shows "Stopping…" meanwhile -- and ``on_done`` runs
on the GUI thread once it is false again, which is where the code that used to
follow the blocking call goes. The Scheduler, Triggers, Hotkeys, E-mail
Triggers, Webhooks, REST API and USB Sharing tabs and the Remote Desktop host
panel stop (and, where a start first stops, start) this way, and so does Quick
Connect's *Start hosting* / *Stop*, whose badge reads *Starting…* / *Stopping…*
meanwhile. The WebRTC panels let go of their session at once and hand its
shutdown to a ``StopQueue``, so the next session can start while the old one
closes; Quick Connect's and the Viewer tab's *Disconnect* now do the same
through ``registry.detach``, and a new connect closes the session it replaces
on its own worker before connecting. Callbacks are held
weakly: pass a method and ``args=``, not a ``functools.partial`` or a lambda
that closes over the tab.

A shutdown handed to a ``StopQueue`` that raises is not only logged:
``je_auto_control.gui._stop_custody.stop_custody()`` keeps it, with its error
and the authority captured when it was queued, for the life of the
application -- the object is out of the panel's hands, but what it held may
still be open. ``stop_each`` still runs every stop and then raises
``StopsFailed`` naming each failed one, so each is kept on its own. The
Diagnostics tab lists them from the custody's snapshot (which runs nothing and
waits on no native lock); **Retry failed stops** runs each again on a worker
under its original authority and releases the ones that succeed, and **Forget
selected failed stop** lets one go. A stop run through ``SlowOp`` joins the custody with
``run(..., retain_failure=True)`` -- the Scheduler, Triggers, Hotkeys, E-mail
Triggers, Webhooks, REST API and USB Sharing stops and both Remote Desktop host
stops pass it; a start never does -- and the WebRTC host's dropped offers and
disconnected sessions keep a stop that failed (a session already gone is not a
failure).

This is a GUI-internal API (it imports ``PySide6``) and is not re-exported by
the package facade; the headless functions a tab calls stay usable without it.

Core panel ownership
--------------------

Auto Click owns its timer and snapshots each background input request. Pending
work does not accumulate across timer ticks. Closing cancels future ticks and
checks cancellation between double-click inputs; an entered native call may finish.
Script Executor owns its editor, file/directory settings and cancellable runs.
Opening a script from elsewhere routes through the registered Script page.

Record owns playback, loaded data and background start/stop/file operations.
Closing stops page-owned work but does not stop the shared recorder. Reopening
reads existing backend capture state; unsupported/custom backends show unknown.
The read-only state does not prove hook health or native input acceptance.
Hiding preserves page state; closing and reopening creates a fresh page.

WebRTC statistics
-----------------

Statistics polling starts without waiting for the network loop. Stopping it
discards late samples and releases the callback owner; a callback already
executing may finish. This does not close the remote session itself.

Remote Desktop lifetime
-----------------------

Closing Remote Desktop releases its page. Reopening creates fresh controls without reattaching shared sessions. Registry TCP/WebSocket sessions remain available to scripts; page-owned WebRTC sessions and audio retire in the background. Pending approvals are denied, and late callbacks are discarded. A file transfer already sending stops at its next chunk when the page closes: ``send_file`` takes ``cancelled=`` and otherwise follows the calling thread's cancellation scope, and once stopped sends a ``cancelled`` end so the host discards the part file.

Execution details
~~~~~~~~~~~~~~~~~

**View → Execution details** (``Ctrl+Shift+D``) expands a scrollable right pane.
It starts collapsed. Diagnostics publishes actual run progress, stop requests,
results and errors, and so does every page that runs background work through a
``TabTask`` (``je_auto_control.gui._tab_task``) -- also when the work belongs to
a panel inside the page: *Running*, *Stopping* while a stopped run unwinds,
then *Completed*, *Cancelled* or *Error* with the error text (a deadline reads
*Took too long and was stopped.*), and progress where the work reports it.
Periodic refreshes, such as the Admin Console's thumbnails, do not publish. A
page that has not run anything shows an explicit unavailable state.
Switching or closing a page disconnects its updates, including queued old results.
The pane does not start work or own cancellation. Use the page's Actions menu.

Embedders can construct ``WorkspaceShell(registry, parent)`` from
``je_auto_control.gui.workspace``. The supplied ``TabRegistry`` remains authoritative,
including direct registry closes. ``AutoControlGUIWidget(parent)`` keeps its import
path, default features and show/hide/list APIs. Hiding retains a page; closing an
owned page rebuilds it on reopening. A registry outliving its shell forgets pages
when Qt destroys them.

Internal Windows image-file observations
--------------------------------------------------------------------------------

The internal process-memory foundation can measure the selected process's current
image file using retained query/read-only leases, bounded hashing and retryable
cleanup. Native process facts and file metadata are rechecked. This produces
observed file evidence, not loaded-code, fixture or launch attestation. No public
memory command is added. Native acceptance and runtime authorization integration
remain pending; injected tests do not establish those guarantees.
