"""Film one background window while a run drives it: captures paced to real time, written to a video file.

The window is captured from the background desktop itself, never from the
user's screen, so what is filmed is what the program drew there. Frames are
written in real time: a capture slower than the frame rate repeats the last
picture, so the film lasts as long as the run did and a step's mark lands at
its moment. Every frame is fitted to the first picture's size, because a
video writer drops frames of another size without a word: a picture of
another size (a dialog reaching past the main window grows the program's
picture) is scaled to fit, its shape kept, and centred on black.
"""
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from je_auto_control.utils.exception.exceptions import AutoControlException

#: ``capture()`` answers ``(picture, blank)``: a PIL image and whether the window drew nothing.
Capture = Callable[[], Tuple[Any, bool]]
#: ``writer_factory(path, fps, (width, height))`` answers an object with ``write(frame)`` and ``release()``.
WriterFactory = Callable[[str, float, Tuple[int, int]], Any]
_JOIN_SECONDS = 10.0


@dataclass
class RecordingStats:
    """What the film holds: frames written, captures made, which were blank or failed, and the step marks."""

    path: str
    fps: float
    frames: int = 0
    captures: int = 0
    blank: int = 0
    failures: int = 0
    size: Optional[Tuple[int, int]] = None
    marks: List[Dict[str, Any]] = field(default_factory=list)
    last_error: Optional[str] = None

    @property
    def blank_ratio(self) -> float:
        """The share of captures in which the window drew nothing."""
        return self.blank / self.captures if self.captures else 1.0

    def to_dict(self) -> Dict[str, Any]:
        """The stats as JSON-friendly data."""
        return {"path": self.path, "fps": self.fps, "frames": self.frames, "captures": self.captures,
                "blank": self.blank, "blank_ratio": round(self.blank_ratio, 4), "failures": self.failures,
                "size": list(self.size) if self.size else None, "marks": list(self.marks),
                "last_error": self.last_error}


def _bgr(picture: Any) -> Any:
    import numpy as np
    return np.asarray(picture.convert("RGB"))[:, :, ::-1].copy()


def _fitted(frame: Any, size: Tuple[int, int]) -> Any:
    """``frame`` in a film frame of ``size``: scaled to fit with its shape kept, centred on black."""
    width, height = size
    if (frame.shape[1], frame.shape[0]) == size:
        return frame
    import cv2
    import numpy as np
    scale = min(width / frame.shape[1], height / frame.shape[0])
    inner_width = min(width, max(1, round(frame.shape[1] * scale)))
    inner_height = min(height, max(1, round(frame.shape[0] * scale)))
    canvas = np.zeros((height, width, 3), dtype=frame.dtype)
    left, top = (width - inner_width) // 2, (height - inner_height) // 2
    canvas[top:top + inner_height, left:left + inner_width] = cv2.resize(frame, (inner_width, inner_height))
    return canvas


def default_writer_factory(path: str, fps: float, size: Tuple[int, int]) -> Any:
    """An OpenCV MPEG-4 writer, refused when it did not open (an unwritable path wrote nothing silently)."""
    import cv2
    writer = cv2.VideoWriter(path, cv2.VideoWriter.fourcc(*"mp4v"), float(fps), size)
    if not writer.isOpened():
        writer.release()
        raise OSError(f"could not open a video writer for {path!r}")
    return writer


class WindowRecorder:
    """Films a window on its own thread from :meth:`start` to :meth:`stop`; :meth:`mark` notes a step."""

    def __init__(self, capture: Capture, path: str, fps: float,
                 writer_factory: Optional[WriterFactory] = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._capture = capture
        self._writer_factory = writer_factory or default_writer_factory
        self._clock = clock
        self._interval = 1.0 / float(fps)
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._writer: Any = None
        self._last: Any = None
        self._started = 0.0
        self._thread: Optional[threading.Thread] = None
        self.stats = RecordingStats(path=path, fps=float(fps))

    def start(self) -> None:
        """Begin filming; the first picture fixes the film's size."""
        self._started = self._clock()
        self._take_one()
        self._thread = threading.Thread(target=self._run, name="background-regression-recorder", daemon=True)
        self._thread.start()

    def mark(self, label: str) -> Dict[str, Any]:
        """Note a moment of the run (a step done) at the film's current frame and time."""
        with self._lock:
            entry = {"label": str(label), "frame": self.stats.frames,
                     "seconds": round(self._clock() - self._started, 3)}
            self.stats.marks.append(entry)
        return entry

    def stop(self) -> RecordingStats:
        """Stop filming, write the last picture up to the run's end and close the file."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(_JOIN_SECONDS)
        self._take_one()
        with self._lock:
            if self._writer is not None:
                self._writer.release()
                self._writer = None
        return self.stats

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            self._take_one()

    def _take_one(self) -> None:
        try:
            picture, blank = self._capture()
        except (AutoControlException, OSError, RuntimeError, ValueError) as error:
            # A window that closed or failed one capture is counted and filmed as its last picture;
            # the run's checks say what it means.
            with self._lock:
                self.stats.failures += 1
                self.stats.last_error = f"{type(error).__name__}: {error}"
            self._write_up_to_now(None)
            return
        with self._lock:
            self.stats.captures += 1
            self.stats.blank += int(bool(blank))
        self._write_up_to_now(_bgr(picture))

    def _write_up_to_now(self, frame: Any) -> None:
        with self._lock:
            if frame is not None:
                if self.stats.size is None:
                    self.stats.size = (int(frame.shape[1]), int(frame.shape[0]))
                self._last = _fitted(frame, self.stats.size)
            if self._last is None or self.stats.size is None:
                return
            if self._writer is None:
                self._writer = self._writer_factory(self.stats.path, self.stats.fps, self.stats.size)
            due = int((self._clock() - self._started) / self._interval) + 1
            while self.stats.frames < due:
                self._writer.write(self._last)
                self.stats.frames += 1


def decoded_frames(path: str) -> int:
    """How many frames the written film really plays back."""
    import cv2
    capture = cv2.VideoCapture(path)
    try:
        count = 0
        while capture.isOpened():
            ok, _frame = capture.read()
            if not ok:
                break
            count += 1
        return count
    finally:
        capture.release()
