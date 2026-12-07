"""PaddleOCR backend — Baidu's deep-learning OCR with best-in-class CJK.

PaddleOCR's PP-OCR models are still the strongest open-source option
for Chinese and Japanese text. Unlike EasyOCR it ships separate
detector + recognizer models so first-call latency is higher but
per-frame throughput on a CPU is comparable.

Install with ``pip install paddlepaddle paddleocr`` (the
``paddlepaddle`` wheel is large — ~150 MB — and pulls platform-
specific BLAS, so most users will only want this backend on a CJK-
heavy machine).
"""
from __future__ import annotations

from threading import Lock
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from je_auto_control.utils.ocr.backends.base import (
    OCRBackendNotAvailableError,
)

if TYPE_CHECKING:  # pragma: no cover
    from je_auto_control.utils.ocr.ocr_engine import TextMatch


_paddle = None
_readers: Dict[str, object] = {}
_reader_lock = Lock()


def _load() -> Any:
    """Lazily import paddleocr. Raises a clear error if missing."""
    global _paddle
    if _paddle is not None:
        return _paddle
    try:
        from paddleocr import PaddleOCR  # noqa: F401
    except ImportError as error:
        raise OCRBackendNotAvailableError(
            "paddleocr backend needs both 'paddlepaddle' and "
            "'paddleocr'. Install with: pip install paddlepaddle paddleocr "
            "(first run downloads ~50 MB of detector + recognizer models).",
        ) from error
    _paddle = PaddleOCR
    return PaddleOCR


# Map AutoControl's canonical lang codes to PaddleOCR's.
PADDLEOCR_LANG = {
    "eng": "en", "en": "en",
    "chi_sim": "ch", "ch_sim": "ch", "zh-CN": "ch", "ch": "ch",
    "chi_tra": "chinese_cht", "ch_tra": "chinese_cht", "zh-TW": "chinese_cht",
    "jpn": "japan", "ja": "japan", "japan": "japan",
    "kor": "korean", "ko": "korean", "korean": "korean",
    "fra": "fr", "fr": "fr",
    "ger": "german", "de": "german",
}


def _resolve_lang(lang: str) -> str:
    """Translate to PaddleOCR's lang code; default to English."""
    return PADDLEOCR_LANG.get(lang, lang or "en")


def _build_reader(paddle_cls: Any, code: str) -> Any:
    """Construct a PaddleOCR reader compatible with both 2.x and 3.x kwargs."""
    attempts = (
        {"use_angle_cls": True, "lang": code, "show_log": False},
        {"use_textline_orientation": True, "lang": code},
        {"lang": code},
    )
    last_error: Optional[Exception] = None
    for kwargs in attempts:
        try:
            return paddle_cls(**kwargs)
        except (TypeError, ValueError) as error:
            last_error = error
    assert last_error is not None
    raise last_error


def _get_reader(lang: str) -> Any:
    """Build + cache one PaddleOCR Reader per language."""
    code = _resolve_lang(lang)
    with _reader_lock:
        reader = _readers.get(code)
        if reader is not None:
            return reader
        # PaddleOCR is the upstream class name; keep the case to match
        # the library's public API.
        PaddleOCR = _load()  # NOSONAR python:S117  # reason: third-party class name
        reader = _build_reader(PaddleOCR, code)
        _readers[code] = reader
        return reader


def _box_to_match(box: Any, text_raw: Any, conf_raw: Any, threshold: float) -> Optional[TextMatch]:
    from je_auto_control.utils.ocr.ocr_engine import TextMatch
    conf = float(conf_raw)
    text = str(text_raw).strip()
    if conf < threshold or not text:
        return None
    if len(box) == 4 and not isinstance(box[0], (list, tuple)) and not hasattr(box[0], "__len__"):
        x, y, x2, y2 = int(box[0]), int(box[1]), int(box[2]), int(box[3])
        return TextMatch(text=text, x=x, y=y, width=max(0, x2 - x), height=max(0, y2 - y),
                         confidence=conf * 100.0)
    xs = [int(p[0]) for p in box]
    ys = [int(p[1]) for p in box]
    x, y = min(xs), min(ys)
    return TextMatch(
        text=text,
        x=x, y=y,
        width=max(xs) - x, height=max(ys) - y,
        confidence=conf * 100.0,
    )


def _entry_to_match(entry: Any, threshold: float) -> Optional[TextMatch]:
    """Convert one PaddleOCR 2.x row into a ``TextMatch`` or ``None`` to skip."""
    if not entry or len(entry) < 2:
        return None
    box, text_conf = entry[0], entry[1]
    if not isinstance(text_conf, (list, tuple)) or len(text_conf) < 2:
        return None
    return _box_to_match(box, text_conf[0], text_conf[1], threshold)


def _v3_page_matches(page: Any, threshold: float) -> Optional[List[TextMatch]]:
    """Decode PaddleOCR 3.x dict/OCRResult pages, or return ``None`` if not v3."""
    getter = page.get if isinstance(page, dict) else lambda key, default=None: getattr(page, key, default)
    texts = getter("rec_texts")
    scores = getter("rec_scores")
    polys = getter("rec_polys") or getter("dt_polys") or getter("rec_boxes")
    if texts is None or scores is None or polys is None:
        return None
    matches: List[TextMatch] = []
    for box, text_raw, conf_raw in zip(polys, texts, scores):
        converted = _box_to_match(box, text_raw, conf_raw, threshold)
        if converted is not None:
            matches.append(converted)
    return matches


def _run_ocr(reader: Any, frame: Any) -> Any:
    """Invoke PaddleOCR 2.x (``ocr(frame, cls=True)``) or 3.x (``ocr(frame)`` / ``predict(frame)``)."""
    ocr_fn = getattr(reader, "ocr", None)
    if callable(ocr_fn):
        try:
            return ocr_fn(frame, cls=True)
        except TypeError:
            return ocr_fn(frame)
    return reader.predict(frame)


class PaddleOCRBackend:
    """Backend wrapping :mod:`paddleocr` for best-quality CJK OCR."""

    name = "paddleocr"

    def __init__(self) -> None:
        try:
            _load()
            self._available = True
        except OCRBackendNotAvailableError:
            self._available = False

    @property
    def available(self) -> bool:
        return self._available

    def image_to_matches(self, image: Any, lang: str,
                         min_confidence: float) -> List[TextMatch]:
        import numpy as np

        reader = _get_reader(lang)
        frame = image if isinstance(image, np.ndarray) else np.array(image)
        threshold = max(0.0, float(min_confidence) / 100.0)
        result = _run_ocr(reader, frame)
        if not result:
            return []
        first = result[0]
        v3 = _v3_page_matches(first, threshold)
        if v3 is not None:
            return v3
        page = first if isinstance(first, list) else result
        matches = []
        for entry in page or []:
            converted = _entry_to_match(entry, threshold)
            if converted is not None:
                matches.append(converted)
        return matches


__all__ = ["PaddleOCRBackend", "PADDLEOCR_LANG"]
