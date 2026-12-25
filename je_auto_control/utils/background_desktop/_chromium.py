"""Chromium windows of a session driven through DevTools; every other window through window messages.

A Chromium page takes posted keys only while its window has the keyboard focus, and pressing its
elements through UI Automation made the browser activate itself for a moment. Through DevTools neither
happens: the page is told it has the focus (focus emulation), and clicks, text and keys are dispatched
to it directly. A point of the window's picture inside the page's content area is turned into the
page's CSS pixels; a point on the browser's own toolbar still goes as a posted click. A capture's page
area is the page as the browser's own compositor draws it, so a browser has a picture even where
Windows composes nothing (a hidden desktop, the display off, the session locked).

Every function here runs on the session's desktop thread.
"""
import ctypes
import io
import sys
from ctypes import wintypes
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from je_auto_control.utils.background_desktop import _controls, _win32, _windows
from je_auto_control.utils.background_desktop._capture import capture_window
from je_auto_control.utils.background_desktop._picture import DesktopCapture, is_blank
from je_auto_control.utils.background_desktop._devtools import MODIFIER_BITS, DevTools
from je_auto_control.utils.background_desktop._worker import check_wanted
from je_auto_control.utils.background_desktop.errors import BackgroundDesktopError
from je_auto_control.utils.logging.logging_instance import autocontrol_logger

if sys.platform != "win32":
    raise ImportError("background desktops need Windows")

BROWSER_CLASS = "Chrome_WidgetWin_1"
CONTENT_CLASS = "Chrome_RenderWidgetHostHWND"


@dataclass(frozen=True)
class Route:
    """A browser window's page: its DevTools session, where its content lies on screen, its pixel ratio."""

    devtools: DevTools
    session: str
    content: Tuple[int, int, int, int]                 # left, top, right, bottom on the screen
    ratio: float

    def page_point(self, screen_x: int, screen_y: int) -> Optional[Tuple[float, float]]:
        """A screen point in the page's CSS pixels, or ``None`` when it is outside the content area."""
        left, top, right, bottom = self.content
        if not (left <= screen_x < right and top <= screen_y < bottom):
            return None
        return (screen_x - left) / self.ratio, (screen_y - top) / self.ratio


def _content_rect(top: int) -> Optional[Tuple[int, int, int, int]]:
    """The screen rectangle of a browser window's content child, if it has one."""
    user32 = _win32.api().user32
    found: List[int] = []

    def collect(hwnd: int, _param: int) -> bool:
        if _win32.window_text(hwnd, class_name=True) == CONTENT_CLASS and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    user32.EnumChildWindows(top, _win32.WNDENUMPROC(collect), 0)
    if not found:
        return None
    rect = wintypes.RECT()
    user32.GetWindowRect(found[0], ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def _guessed_content(top: int, devtools: DevTools, session: str, ratio: float) -> Tuple[int, int, int, int]:
    """Without a content child: the page's viewport at the bottom of the window, its side borders even."""
    size = devtools.call("Runtime.evaluate", {"expression": "[innerWidth, innerHeight]", "returnByValue": True},
                         session)["result"]["value"]
    rect = wintypes.RECT()
    _win32.api().user32.GetWindowRect(top, ctypes.byref(rect))
    width, height = round(size[0] * ratio), round(size[1] * ratio)
    border = max(0, (rect.right - rect.left - width) // 2)
    return rect.left + border, rect.bottom - border - height, rect.left + border + width, rect.bottom - border


def _matching_page(pages: Sequence[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    """The page whose title the window shows (the active tab); the only page when there is just one."""
    named = [page for page in pages if page.get("title") and title.startswith(page["title"])]
    if named:
        return max(named, key=lambda page: len(page["title"]))
    return pages[0] if len(pages) == 1 else None


class ChromiumRoutes:
    """The DevTools connections of the Chromium browsers launched in one session, by profile folder."""

    def __init__(self) -> None:
        self._profiles: List[str] = []
        self._connections: Dict[str, DevTools] = {}

    def add(self, profile: str) -> None:
        """Remember a browser launched with DevTools on, by its profile folder (connected when first used)."""
        self._profiles.append(profile)

    def _connection(self, profile: str) -> Optional[DevTools]:
        if profile not in self._connections:
            try:
                self._connections[profile] = DevTools(profile)
            except (BackgroundDesktopError, OSError) as error:
                autocontrol_logger.debug("no DevTools for %s: %r", profile, error)
                return None
        return self._connections[profile]

    def open_pages(self, profile: str, pages: Sequence[str]) -> None:
        """Open a just-launched browser's pages (``about:blank`` when none), each in a window made in the
        background: a window the browser opens itself at start takes the keyboard focus."""
        devtools = self._connection(profile)
        if devtools is None:
            raise BackgroundDesktopError("the Chromium browser did not open DevTools; is it Chrome, Edge or Chromium?")
        for url in pages or ["about:blank"]:
            devtools.call("Target.createTarget", {"url": url, "newWindow": True, "background": True})

    def route(self, top: int) -> Optional[Route]:
        """The page of a browser window launched in this session, or ``None`` for any other window."""
        if not self._profiles or _win32.window_text(top, class_name=True) != BROWSER_CLASS:
            return None
        title = _win32.window_text(top)
        for profile in self._profiles:
            devtools = self._connection(profile)
            page = _matching_page(devtools.pages(), title) if devtools is not None else None
            if devtools is None or page is None:
                continue
            session = devtools.session_for(page["targetId"])
            ratio = devtools.pixel_ratio(session)
            content = _content_rect(top) or _guessed_content(top, devtools, session, ratio)
            return Route(devtools, session, content, ratio)
        return None

    def _page_point(self, top: int, x: int, y: int) -> Tuple[Optional[Route], Optional[Tuple[float, float]]]:
        route = self.route(top)
        if route is None:
            return None, None
        origin = _windows.window_origin(top)
        return route, route.page_point(origin[0] + x, origin[1] + y)

    def click(self, top: int, x: int, y: int, button: str, double: bool) -> Dict[str, Any]:
        """Click through DevTools inside a browser's page, else by posted messages."""
        route, point = self._page_point(top, x, y)
        if route is None or point is None:
            return _windows.click(top, x, y, button, double)
        check_wanted()
        route.devtools.click(route.session, point[0], point[1], button, 2 if double else 1)
        return {"window": top, "via": "devtools", "page_point": list(point), "button": button, "double": double}

    def type_text(self, top: int, text: str) -> Dict[str, Any]:
        """Type into a browser page's focused element through DevTools, else by posted characters."""
        route = self.route(top)
        if route is None:
            return _windows.type_text(top, text)
        check_wanted()
        route.devtools.insert_text(route.session, text)
        return {"window": top, "via": "devtools", "characters": len(text)}

    def press_key(self, top: int, name: str, virtual_key: int, modifiers: Sequence[str],
                  held: Sequence[int], command: Optional[str] = None) -> Dict[str, Any]:
        """A key or chord through DevTools in a browser's page, else by posted key messages.

        ``command`` is what the chord does to a page's text (``paste``, ``copy``).
        """
        route = self.route(top)
        if route is None:
            return _windows.press_key(top, virtual_key, held)
        check_wanted()
        bits = sum(MODIFIER_BITS[modifier] for modifier in set(modifiers))
        route.devtools.key(route.session, name, virtual_key, bits, [command] if command else None)
        return {"window": top, "via": "devtools", "virtual_key": virtual_key, "modifiers": sorted(set(modifiers))}

    def act(self, top: int, origin: Tuple[int, int], point: Tuple[int, int], text: Optional[str]) -> Dict[str, Any]:
        """``set_text`` / ``invoke`` through DevTools inside a browser's page, else through UI Automation."""
        route, page_point = self._page_point(top, *point)
        if route is None or page_point is None:
            return _controls.act_on_control(top, origin, point, text)
        check_wanted()
        route.devtools.click(route.session, page_point[0], page_point[1])
        if text is None:
            return {"done": "invoke", "via": "devtools", "page_point": list(page_point)}
        route.devtools.key(route.session, "a", ord("A"), MODIFIER_BITS["ctrl"], commands=["selectAll"])
        route.devtools.insert_text(route.session, text)
        return {"done": "set_text", "via": "devtools", "page_point": list(page_point)}

    def capture(self, top: int) -> DesktopCapture:
        """A window's picture; in a browser's, the page as the browser's own compositor draws it.

        Windows may have composed the toolbar and not the page (a hidden desktop, the display off), so
        the page area is always taken from DevTools rather than only when the whole picture is blank.
        """
        picture = capture_window(top)
        route = self.route(top)
        if route is None:
            return picture
        from PIL import Image
        page = Image.open(io.BytesIO(route.devtools.screenshot(route.session))).convert("RGB")
        left, top_edge, right, bottom = route.content
        size = (right - left, bottom - top_edge)
        image = picture.image.copy()
        image.paste(page.resize(size) if page.size != size else page,
                    (left - picture.rect[0], top_edge - picture.rect[1]))
        return DesktopCapture(window=picture.window, image=image, rect=picture.rect,
                              client_rect=picture.client_rect, blank=is_blank(image, picture.client_rect))

    def close(self) -> None:
        """Close every connection."""
        for devtools in self._connections.values():
            devtools.close()
        self._connections = {}
