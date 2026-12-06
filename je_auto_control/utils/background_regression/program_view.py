"""The program under test as one picture: its windows on the run's desktop, composed, driven where they show.

A program shows more than one window: dialogs, menus, owned windows. A run
pictures, films and drives them together:

* **Which windows.** Only those of the program the run launched: on Windows
  the processes of the desktop's job (``BackgroundDesktop.program_windows``),
  on Linux the windows of the run's own Xvfb display. A window of any other
  process is never pictured or touched. The input method's own windows and
  minimized ones are left out.
* **The frame.** The picture's frame is the main window's rectangle, grown to
  take in every other window of the program where it lies on the desktop
  (a side over ``MAX_FRAME_SIDE`` is not grown to: a window that would need it
  is left out). While every window lies over the main one, which is the usual
  case (a dialog centred on its owner; off-screen every window is parked at
  the same place), the frame is the main window's own and so are the x / y.
* **The picture.** A black canvas of the frame's size with each window's own
  picture pasted where it lies, back to front in the desktop's z-order.
* **Where input goes.** A click, ``invoke`` or ``set_text`` at a point of the
  picture goes to the frontmost window shown at that point (tooltips take no
  click), at that point of its own picture. The frame used is the one of the
  last picture the agent was shown, so a point means what it meant on the
  picture the agent read. Keys and typing go to the frontmost titled window in
  front of the main window (an open dialog), else to the main window.
* **The main window closing.** When the main window closes and another window
  of the program remains, the view follows it: the window titled as the spec
  names, else the frontmost titled one. When none remains, the picture is a
  dark one of the last frame's size that says the program's windows are
  closed (``closed``), and every action is refused with that reason, so the
  run goes on and keeps its steps.
"""
import threading
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from je_auto_control.utils.background_regression.errors import BackgroundRegressionError
from je_auto_control.utils.exception.exceptions import AutoControlException
from je_auto_control.utils.logging.logging_instance import autocontrol_logger

#: Window classes the system opens inside a program (the input-method indicator) that nobody sees.
UNSEEN_CLASSES = ("UAC_InputIndicatorOverlayWnd", "UAC Input Indicator")
#: A part of the class name (any case) of windows that are drawn but take no click (tooltips).
NO_CLICK_CLASS = "tooltip"
#: Where Windows puts a minimized top-level window.
MINIMIZED_AT = -32000
#: The longest side the frame grows to.
MAX_FRAME_SIDE = 16384
#: What the picture says once the program shows no window, and how it is drawn.
CLOSED_TEXT = "The program's windows are closed."
CLOSED_SIZE = (640, 360)
CLOSED_MARGIN = 24
CLOSED_FONT_SIZE = 28
CLOSED_INK = (235, 235, 235)
CLOSED_PAPER = (24, 24, 32)
_RECT_SIDES = 4
#: How many times a picture follows a main window that closed while it was taken.
_PICTURE_TRIES = 3
#: What reading one window may raise when it closes under the read.
_WINDOW_ERRORS = (AutoControlException, OSError, RuntimeError, ValueError)


@dataclass(frozen=True)
class Frame:
    """A rectangle of the desktop: ``left``, ``top`` and its size, in the desktop's pixels."""

    left: int
    top: int
    width: int
    height: int

    @property
    def right(self) -> int:
        """One past the right edge."""
        return self.left + self.width

    @property
    def bottom(self) -> int:
        """One past the bottom edge."""
        return self.top + self.height

    def contains(self, x: int, y: int) -> bool:
        """Whether the desktop point lies inside."""
        return self.left <= x < self.right and self.top <= y < self.bottom

    def union(self, other: "Frame") -> "Frame":
        """The smallest frame holding both."""
        left, top = min(self.left, other.left), min(self.top, other.top)
        return Frame(left, top, max(self.right, other.right) - left, max(self.bottom, other.bottom) - top)

    def as_list(self) -> List[int]:
        """``[left, top, width, height]``."""
        return [self.left, self.top, self.width, self.height]


@dataclass(frozen=True)
class ProgramPicture:
    """The program's windows composed into one picture, in ``frame``; ``closed`` once none is left.

    ``main`` is the window the run follows, ``windows`` those pasted, back to front.
    """

    image: Any
    frame: Frame
    main: Optional[int]
    windows: Tuple[int, ...]
    blank: bool
    closed: bool = False

    def describe(self) -> Dict[str, Any]:
        """The picture's facts as JSON-friendly values (no pixels)."""
        return {"window": self.main, "windows": list(self.windows),
                "width": self.frame.width, "height": self.frame.height, "frame": self.frame.as_list(),
                "blank": self.blank, "closed": self.closed}


def rect_of(window: Dict[str, Any]) -> Frame:
    """A listed window's rectangle (``rect`` is ``[left, top, width, height]``)."""
    rect = window.get("rect") or ()
    if len(rect) != _RECT_SIDES:
        return Frame(0, 0, 0, 0)
    left, top, width, height = (int(side) for side in rect)
    return Frame(left, top, width, height)


def _seen(window: Dict[str, Any]) -> bool:
    rect = rect_of(window)
    return (window.get("class_name") not in UNSEEN_CLASSES and rect.width > 0 and rect.height > 0
            and not (rect.left <= MINIMIZED_AT and rect.top <= MINIMIZED_AT))


def _takes_clicks(window: Dict[str, Any]) -> bool:
    return NO_CLICK_CLASS not in str(window.get("class_name") or "").casefold()


def closed_picture(size: Tuple[int, int]) -> Any:
    """A dark picture of ``size`` that says the program's windows are closed."""
    from PIL import Image, ImageDraw, ImageFont
    image = Image.new("RGB", (max(1, size[0]), max(1, size[1])), CLOSED_PAPER)
    font = ImageFont.load_default(size=CLOSED_FONT_SIZE)
    ImageDraw.Draw(image).text((CLOSED_MARGIN, CLOSED_MARGIN), CLOSED_TEXT, fill=CLOSED_INK, font=font)
    return image


def title_match(windows: Sequence[Dict[str, Any]], wanted: Optional[str]) -> Optional[Dict[str, Any]]:
    """The window a spec's title names: an exact title first, else the first containing it; without one,
    the frontmost titled window."""
    titled = [window for window in windows if window.get("title")]
    if wanted is None:
        return next(iter(titled), None)
    exact = next((window for window in titled if window.get("title") == wanted), None)
    return exact or next((window for window in titled if wanted in str(window.get("title"))), None)


class ProgramView:
    """Pictures and drives the program's windows on one desktop as one (see the module's description)."""

    def __init__(self, desktop: Any, wanted_title: Optional[str] = None) -> None:
        self._desktop = desktop
        self._wanted = wanted_title
        self._lock = threading.RLock()
        self._main: Optional[Dict[str, Any]] = None
        self._shown: Optional[Frame] = None
        self._last_size = CLOSED_SIZE
        self.followed: List[Dict[str, Any]] = []

    # --- the program's windows -------------------------------------------

    @property
    def desktop(self) -> Any:
        """The desktop the program runs on."""
        return self._desktop

    def windows(self) -> List[Dict[str, Any]]:
        """The program's windows that can be seen, front to back."""
        lister = getattr(self._desktop, "program_windows", None)
        listed = lister() if callable(lister) else self._desktop.windows()
        return [window for window in listed if _seen(window)]

    def find_main(self) -> Optional[Dict[str, Any]]:
        """The window the spec names, if the program shows it now; it becomes the main window."""
        found = title_match(self.windows(), self._wanted)
        if found is not None:
            with self._lock:
                self._main = found
                self.followed.append({"window": found.get("window"), "title": found.get("title")})
        return found

    @property
    def main(self) -> Dict[str, Any]:
        """The window the run follows now (the first one found, until it closes)."""
        if self._main is None:
            raise BackgroundRegressionError("the program's window has not been found yet")
        return self._main

    def _current(self) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
        """The main window as listed now (followed to another if it closed) and every window, front first."""
        listed = self.windows()
        with self._lock:
            handle = None if self._main is None else self._main.get("window")
            main = next((window for window in listed if window.get("window") == handle), None)
            if main is None and listed and handle is not None:
                main = title_match(listed, self._wanted) or title_match(listed, None) or listed[0]
                autocontrol_logger.info(f"background regression: window {handle} closed; following "
                                        f"{main.get('window')} {main.get('title')!r}")
                self.followed.append({"window": main.get("window"), "title": main.get("title")})
            if main is not None:
                self._main = main
            return main, listed

    @staticmethod
    def _frame(main: Dict[str, Any], listed: Sequence[Dict[str, Any]]) -> Tuple[Frame, List[Dict[str, Any]]]:
        """The frame (see the module's description) and the windows inside it, front first."""
        frame = rect_of(main)
        inside = []
        for window in listed:
            grown = frame.union(rect_of(window))
            if max(grown.width, grown.height) <= MAX_FRAME_SIDE:
                frame = grown
                inside.append(window)
        return frame, inside

    # --- the picture -------------------------------------------------------

    def picture(self, shown: bool = False) -> ProgramPicture:
        """The program's windows as one picture; ``shown`` when it is the one the agent is shown.

        A main window that closes while it is pictured is followed to the next (or the picture says the
        program's windows are closed); one that is still there and gives no picture raises.
        """
        for _attempt in range(_PICTURE_TRIES):
            main, listed = self._current()
            if main is None:
                return self._closed(shown)
            try:
                return self._kept(self._made(main, listed), shown)
            except _WINDOW_ERRORS:
                if any(window.get("window") == main.get("window") for window in self.windows()):
                    raise
        return self._closed(shown)

    def _made(self, main: Dict[str, Any], listed: Sequence[Dict[str, Any]]) -> ProgramPicture:
        frame, inside = self._frame(main, listed)
        if len(inside) == 1:
            return self._single(main, frame)
        return self._composed(frame, inside, main)

    def _kept(self, picture: ProgramPicture, shown: bool) -> ProgramPicture:
        with self._lock:
            self._last_size = picture.image.size
            if shown:
                self._shown = picture.frame
        return picture

    def _closed(self, shown: bool) -> ProgramPicture:
        with self._lock:
            size = self._last_size
            frame = self._shown or Frame(0, 0, size[0], size[1])
            if shown:
                self._shown = frame
        return ProgramPicture(closed_picture(size), frame, None, (), blank=False, closed=True)

    def _shot(self, window: Dict[str, Any]) -> Optional[Any]:
        try:
            return self._desktop.capture(window.get("window"))
        except _WINDOW_ERRORS as error:
            autocontrol_logger.debug(f"background regression: window {window.get('window')} gave no picture: "
                                     f"{error!r}")
            return None

    def _single(self, main: Dict[str, Any], frame: Frame) -> ProgramPicture:
        """The one window's own picture, as it is (its own frame), when it is the program's only one."""
        shot = self._desktop.capture(main.get("window"))
        width, height = shot.image.size
        own = Frame(frame.left, frame.top, width, height)
        handle = int(main.get("window") or 0)
        return ProgramPicture(shot.image, own, handle, (handle,), bool(shot.blank))

    def _composed(self, frame: Frame, inside: Sequence[Dict[str, Any]], main: Dict[str, Any]) -> ProgramPicture:
        from PIL import Image
        canvas = Image.new("RGB", (frame.width, frame.height))
        pasted: List[int] = []
        blank = True
        for window in reversed(inside):                      # back to front
            shot = self._shot(window)
            if shot is None:
                if window is main:
                    raise BackgroundRegressionError(f"the program's window {main.get('window')} gave no picture")
                continue
            rect = rect_of(window)
            canvas.paste(shot.image.convert("RGB"), (rect.left - frame.left, rect.top - frame.top))
            pasted.append(int(window.get("window") or 0))
            blank = blank and bool(shot.blank)
        return ProgramPicture(canvas, frame, int(main.get("window") or 0), tuple(pasted), blank)

    # --- where input goes ----------------------------------------------------

    def _open(self) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
        main, listed = self._current()
        if main is None:
            raise BackgroundRegressionError("the program's windows are closed: there is nothing to act on")
        return main, listed

    def _picture_frame(self, main: Dict[str, Any], listed: Sequence[Dict[str, Any]]) -> Frame:
        with self._lock:
            shown = self._shown
        return shown if shown is not None else self._frame(main, listed)[0]

    def shown_frame(self) -> Frame:
        """The frame of the last picture the agent was shown (of the program as it is now, before one was)."""
        main, listed = self._open()
        return self._picture_frame(main, listed)

    def at_point(self, x: int, y: int) -> Tuple[int, int, int]:
        """The window shown at ``(x, y)`` of the picture, and that point in the window's own picture."""
        main, listed = self._open()
        frame = self._picture_frame(main, listed)
        point = (frame.left + int(x), frame.top + int(y))
        for window in listed:
            rect = rect_of(window)
            if _takes_clicks(window) and rect.contains(*point):
                return int(window["window"]), point[0] - rect.left, point[1] - rect.top
        raise BackgroundRegressionError(f"({x}, {y}) is on no window of the program in the picture "
                                        f"({frame.width}x{frame.height})")

    def keyboard(self) -> int:
        """The window keys go to: the frontmost titled window in front of the main one, else the main one."""
        main, listed = self._open()
        for window in listed:
            if window.get("window") == main.get("window"):
                break
            if window.get("title") and _takes_clicks(window):
                return int(window["window"])
        return int(main["window"])

    def named(self, window: Any) -> int:
        """A window the agent names (a handle, or text of its title), only if it is one of the program's."""
        listed = self.windows()
        if isinstance(window, int) or (isinstance(window, str) and window.isdigit()):
            if any(entry.get("window") == int(window) for entry in listed):
                return int(window)
        else:
            needle = str(window).casefold()
            for entry in listed:
                if needle in str(entry.get("title") or "").casefold():
                    return int(entry["window"])
        raise BackgroundRegressionError(f"{window!r} is not a window of the program under test")

    def act_at(self, act: Callable[..., Dict[str, Any]], x: int, y: int, *rest: Any) -> Dict[str, Any]:
        """Run ``act(window, x, y, *rest)`` on the window shown at ``(x, y)``, at that point of its picture."""
        target, local_x, local_y = self.at_point(x, y)
        result = act(target, local_x, local_y, *rest)
        result = dict(result) if isinstance(result, dict) else {"result": result}
        return {**result, "shown_in": target, "point_in_it": [local_x, local_y]}

    def controls(self, max_depth: int, max_nodes: int) -> List[Dict[str, Any]]:
        """The controls of the program's windows, front window first, rectangles in the picture's pixels."""
        main, listed = self._open()
        frame = self._picture_frame(main, listed)
        found: List[Dict[str, Any]] = []
        failed: Optional[BaseException] = None
        for window in listed:
            if len(found) >= max_nodes:
                break
            try:
                read = self._desktop.controls(window["window"], max_depth, max_nodes - len(found))
            except _WINDOW_ERRORS as error:
                failed = error
                continue
            rect = rect_of(window)
            found += [_moved(control, rect.left - frame.left, rect.top - frame.top, int(window["window"]))
                      for control in read]
        if not found and failed is not None:
            raise failed
        return found


def _moved(control: Dict[str, Any], dx: int, dy: int, window: int) -> Dict[str, Any]:
    """A control with its rectangle and centre moved from its window's picture into the program's."""
    moved = {**control, "window": window}
    rect, center = control.get("rect"), control.get("center")
    if isinstance(rect, (list, tuple)) and len(rect) == _RECT_SIDES:
        moved["rect"] = [rect[0] + dx, rect[1] + dy, rect[2], rect[3]]
    if isinstance(center, (list, tuple)) and len(center) == 2:
        moved["center"] = [center[0] + dx, center[1] + dy]
    return moved
