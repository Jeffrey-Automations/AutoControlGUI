"""A Chromium browser's DevTools protocol, over the port it reports in its profile's ``DevToolsActivePort``.

Input sent this way reaches the page without the browser's window being clicked or focused, so a
Chromium window on a background desktop takes no keyboard focus while an agent types or clicks in it,
and a screenshot comes from the browser's own compositor, which draws whether or not Windows composes
the screen. The port listens on ``127.0.0.1`` only, is chosen at random, and belongs to a browser
started with a profile of its own for this session.
"""
import base64
import json
import os
import time
from typing import Any, Dict, List, Optional, Tuple

from je_auto_control.utils.background_desktop._websocket import WebSocket
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError

#: How long to wait for a browser to write its DevTools port, and for one reply.
CONNECT_WAIT_S = 15.0
REPLY_WAIT_S = 15.0
_PORT_FILE = "DevToolsActivePort"
#: CDP modifier bits.
MODIFIER_BITS = {"alt": 1, "ctrl": 2, "win": 4, "shift": 8}
#: Named keys as the DOM spells them: (key, code); the Windows virtual-key code comes from the key table.
_DOM_KEYS: Dict[str, Tuple[str, str]] = {
    "enter": ("Enter", "Enter"), "return": ("Enter", "Enter"), "tab": ("Tab", "Tab"),
    "escape": ("Escape", "Escape"), "esc": ("Escape", "Escape"), "backspace": ("Backspace", "Backspace"),
    "back": ("Backspace", "Backspace"), "delete": ("Delete", "Delete"), "del": ("Delete", "Delete"),
    "space": (" ", "Space"), "left": ("ArrowLeft", "ArrowLeft"), "right": ("ArrowRight", "ArrowRight"),
    "up": ("ArrowUp", "ArrowUp"), "down": ("ArrowDown", "ArrowDown"), "home": ("Home", "Home"),
    "end": ("End", "End"), "pageup": ("PageUp", "PageUp"), "prior": ("PageUp", "PageUp"),
    "pagedown": ("PageDown", "PageDown"), "next": ("PageDown", "PageDown"), "insert": ("Insert", "Insert"),
    **{f"f{number}": (f"F{number}", f"F{number}") for number in range(1, 25)},
}
_TYPED_TEXT = {"Enter": "\r", " ": " ", "Tab": "\t"}


def dom_key(name: str) -> Tuple[str, str, Optional[str]]:
    """A key name as (DOM ``key``, DOM ``code``, the text it types or ``None``)."""
    lowered = name.lower()
    if lowered in _DOM_KEYS:
        key, code = _DOM_KEYS[lowered]
        return key, code, _TYPED_TEXT.get(key)
    if len(name) == 1:
        if name.isalpha():
            code = f"Key{name.upper()}"
        elif name.isdigit():
            code = f"Digit{name}"
        else:
            code = ""
        return name, code, name
    raise BackgroundDesktopError(f"no DevTools spelling for the key {name!r}")


def read_port_file(profile: str, wait_s: float = CONNECT_WAIT_S) -> Tuple[int, str]:
    """The port and browser path a browser wrote into its profile, waiting for it to appear."""
    path = os.path.join(profile, _PORT_FILE)
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        try:
            with open(path, encoding="utf-8") as handle:
                lines = handle.read().split()
            if len(lines) >= 2:
                return int(lines[0]), lines[1]
        except (OSError, ValueError):
            pass                                        # not written yet, or half written
        time.sleep(0.1)
    raise BackgroundDesktopError(f"the browser wrote no DevTools port into {profile}")


class DevTools:
    """One browser's DevTools connection; every call on the thread that made it."""

    def __init__(self, profile: str) -> None:
        """Connect to the browser whose profile folder is ``profile``."""
        port, path = read_port_file(profile)
        self._socket = WebSocket(port, path, REPLY_WAIT_S)
        self._next_id = 0
        self._sessions: Dict[str, str] = {}

    def call(self, method: str, params: Optional[Dict[str, Any]] = None,
             session: Optional[str] = None) -> Dict[str, Any]:
        """Send one command and return its result (events met on the way are dropped)."""
        self._next_id += 1
        message: Dict[str, Any] = {"id": self._next_id, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = session
        self._socket.send(json.dumps(message))
        while True:
            text = self._socket.receive()
            if text is None:
                raise BackgroundDesktopError("the browser closed its DevTools connection")
            reply = json.loads(text)
            if reply.get("id") != self._next_id:
                continue
            if "error" in reply:
                raise BackgroundDesktopError(f"DevTools {method}: {reply['error'].get('message', reply['error'])}")
            return reply.get("result", {})

    def pages(self) -> List[Dict[str, Any]]:
        """The browser's page targets: ``targetId``, ``title``, ``url``."""
        return [target for target in self.call("Target.getTargets")["targetInfos"] if target["type"] == "page"]

    def session_for(self, target_id: str) -> str:
        """A flat session on a page, made once; the page then behaves as focused (no window activation)."""
        if target_id not in self._sessions:
            session = self.call("Target.attachToTarget", {"targetId": target_id, "flatten": True})["sessionId"]
            self.call("Emulation.setFocusEmulationEnabled", {"enabled": True}, session)
            self._sessions[target_id] = session
        return self._sessions[target_id]

    def click(self, session: str, x: float, y: float, button: str = "left", count: int = 1) -> None:
        """Move to, press and release the mouse at a point of the page (CSS pixels)."""
        self.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y}, session)
        for clicks in range(1, count + 1):
            for kind in ("mousePressed", "mouseReleased"):
                self.call("Input.dispatchMouseEvent",
                          {"type": kind, "x": x, "y": y, "button": button, "clickCount": clicks}, session)

    def insert_text(self, session: str, text: str) -> None:
        """Insert text at the page's focused element, as typing would."""
        self.call("Input.insertText", {"text": text}, session)

    def key(self, session: str, name: str, virtual_key: int, modifiers: int = 0,
            commands: Optional[List[str]] = None) -> None:
        """Press and release one key, with CDP ``modifiers`` bits held."""
        key, code, text = dom_key(name)
        typed = text if text is not None and not modifiers & ~MODIFIER_BITS["shift"] else None
        down: Dict[str, Any] = {"type": "keyDown" if typed else "rawKeyDown", "key": key, "code": code,
                                "windowsVirtualKeyCode": virtual_key, "modifiers": modifiers}
        if typed:
            down["text"] = typed
        if commands:
            down["commands"] = commands
        self.call("Input.dispatchKeyEvent", down, session)
        self.call("Input.dispatchKeyEvent", {"type": "keyUp", "key": key, "code": code,
                                             "windowsVirtualKeyCode": virtual_key, "modifiers": modifiers}, session)

    def screenshot(self, session: str) -> bytes:
        """The page's viewport as PNG bytes, from the browser's own compositor."""
        return base64.b64decode(self.call("Page.captureScreenshot", {"format": "png"}, session)["data"])

    def pixel_ratio(self, session: str) -> float:
        """The page's device pixel ratio: CSS pixels times this are the window's pixels."""
        result = self.call("Runtime.evaluate", {"expression": "window.devicePixelRatio", "returnByValue": True},
                           session)
        return float(result.get("result", {}).get("value") or 1.0)

    def close(self) -> None:
        """Close the connection (the browser itself is ended with the session's job)."""
        self._socket.close()
