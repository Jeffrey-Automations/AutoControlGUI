Home Page: Features on Category Cards
=====================================

The main window no longer has a navigation panel down its left side. It opens
on a **Home** tab that shows every registered feature as a button on the card
of its category, so the whole feature set is visible at once and the tabs get
the full width of the window.

What Home shows
---------------

* **One card per category** — Core, Editing, Detection & Vision, Automation
  Engines and System, in that order. The number beside a card's title is how
  many features it holds; while a search hides some it reads ``shown / total``.
* **One button per feature**, open or not. A feature already open in the
  workspace is outlined and written in the accent colour. Clicking a button
  opens the feature's tab (building it the first time) and brings it forward;
  clicking an open one just brings it forward.
* **As many columns as fit**, up to three. Each card needs about 300 px, so a
  narrow window shows two columns, then one, and the page scrolls when the
  cards are taller than the window.

Home is pinned in front of every other tab and has no close button. Closing
every other tab leaves it, and a feature opened from it is placed after it.

Finding a feature
-----------------

Type in the search box at the top of Home. Every word must appear in a
feature's title, its key as written in scripts (``live_hud``) or its category's
name; any case. Cards with no match are hidden, and a message replaces them
when nothing matches. **Return** opens the first match, **Down** moves to it.

=====================  =====================================================
Shortcut               What it does
=====================  =====================================================
``Ctrl+K``             Go to Home and put the cursor in its search box
                       (**View → Search Features...**).
``Alt+Home``           Go to Home (**View → Home**).
``Ctrl+Shift+D``       Show or hide the execution details
                       (**View → Execution details**, or the button at the
                       right end of the tab bar).
=====================  =====================================================

``Ctrl+B`` and **View → Navigation Panel** are gone with the panel, and so is
the rail of icons narrow windows showed. The execution details still dock
beside the tabs at 1,200 px and wider and open as a drawer over the tabs below
that.

Saved preferences
-----------------

``workspace/navigation_visible`` and ``workspace/navigation_width`` are still
read, validated, synced between machines and saved back on close, unchanged,
so a machine running an older version keeps its own panel as it was. Nothing on
screen uses them any more.
