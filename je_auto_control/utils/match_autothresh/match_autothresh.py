"""Derive a template-match threshold from the scores of one frame.

Every call to ``match_template_all`` forces the caller to guess ``min_score``: too low
returns look-alikes, too high drops scaled / re-themed targets, and the right value
differs per asset and per screen. This module derives it: the best score near each
place of the frame is taken, and the threshold goes into the widest gap between two
of those scores -- the targets above it, everything else below.

Only the best score near each place counts. A target is a few pixels of the score map
and the rest is background, so a split of *all* its values (Otsu, as this used to do)
only divides the background: the threshold came out near 0 whether or not the target
was there. On 141 crops of this program's own windows the gap left no look-alike in
92% of the searches, the split in 11%, and neither lost a target.

``separability`` says how wide the gap is, so the caller knows when there is probably
no target. The ``haystack`` is injectable (ndarray / path / PIL). OpenCV + NumPy are
imported lazily. Imports no ``PySide6``.
"""
from typing import Any, Dict, List, Optional, Sequence, Tuple

from je_auto_control.utils.visual_match.visual_match import (
    Match, _score_map, _score_map_with_origin,
)
from je_auto_control.utils.visual_match.image_source import ImageSource


#: How many targets a frame may have before the gap is looked for among more places.
_MAX_TARGETS = 20


def _place_scores(score_map: Any, height: int, width: int) -> Any:
    """The best score of each place, highest first; places are at least about half a template apart."""
    import cv2
    import numpy as np
    window = np.ones((max(3, height | 1), max(3, width | 1)), np.uint8)
    best = score_map[score_map >= cv2.dilate(score_map, window)]
    # Correlating the wrong way round is no more of a match than not correlating at all.
    return np.sort(np.clip(best, 0.0, None))[::-1]


def _gap_threshold(score_map: Any, height: int, width: int) -> Tuple[float, float]:
    """``(threshold, separability)``: the middle of the widest gap, and its share of the score range (0..1)."""
    import numpy as np
    places = _place_scores(score_map, height, width)
    if len(places) < 2:
        return (float(places[0]) / 2 if len(places) else 0.0), 0.0
    # Below the targets the scores thin out again; a gap down there separates nothing of interest.
    last = min(len(places) - 1, max(_MAX_TARGETS, len(places) // 2))
    gaps = places[:last] - places[1:last + 1]
    widest = int(np.argmax(gaps))
    spread = float(places[0] - places[last])
    threshold = float(places[widest] + places[widest + 1]) / 2
    return threshold, (float(gaps[widest]) / spread if spread > 1e-9 else 0.0)


def auto_threshold(template: ImageSource, *, haystack: Optional[ImageSource] = None,
                   region: Optional[Sequence[int]] = None,
                   method: str = "ccoeff_normed") -> Optional[Dict[str, Any]]:
    """Return the accept cut-off this frame suggests for ``template``, or ``None``.

    ``{threshold, separability, n_above}`` -- ``n_above`` is the number of places at or
    above the threshold. ``separability`` is the share of the score range the gap takes:
    around 0.35 for a target that is there, below 0.25 for most frames without it, 0 for
    a frame without any difference. A low one means the threshold should not be trusted.
    """
    import numpy as np
    score_map, tmpl = _score_map(template, haystack, region=region, method=method)
    if score_map is None:
        return None
    threshold, separability = _gap_threshold(score_map, *tmpl.shape[:2])
    above = _blob_peaks(score_map, (score_map >= threshold).astype(np.uint8))
    return {"threshold": round(threshold, 4), "separability": round(separability, 4), "n_above": len(above)}


def _blob_peaks(score_map: Any, mask: Any) -> List[Tuple[int, int, float]]:
    """``(x, y, score)`` of the highest score inside each connected blob.

    Searched within the blob itself: its bounding box can hold another blob,
    and the box search returned that blob's peak twice and lost this one's.
    """
    import cv2
    import numpy as np
    _count, labels = cv2.connectedComponents(mask, connectivity=8)
    rows, cols = np.nonzero(labels)
    of, scores = labels[rows, cols], score_map[rows, cols]
    # By blob, then best score, then scan order: the first of each blob is its
    # peak. One masked pass over the whole map per blob took 18 s at 4K.
    order = np.lexsort((np.arange(len(of)), -scores, of))
    firsts = order[np.r_[True, np.diff(of[order]) != 0]] if len(order) else order
    return [(int(cols[at]), int(rows[at]), float(scores[at])) for at in firsts]


def match_auto(template: ImageSource, *, haystack: Optional[ImageSource] = None,
               region: Optional[Sequence[int]] = None, floor: float = 0.5,
               method: str = "ccoeff_normed", max_results: int = 20) -> List[Match]:
    """Return one match per above-threshold region (auto cut-off clamped by ``floor``).

    The cut-off is ``max(floor, threshold)``, with the threshold of :func:`auto_threshold`,
    so a frame without the target cannot drag it below a sane floor. Each connected above-threshold region yields
    a single peak (its highest score), avoiding the duplicate hits a raw pixel scan +
    NMS leaves on a wide correlation peak. Ordered by score, capped at ``max_results``.
    """
    import numpy as np
    score_map, tmpl, origin_x, origin_y = _score_map_with_origin(
        template, haystack, region=region, method=method)
    if score_map is None:
        return []
    height, width = tmpl.shape[:2]
    threshold, _ = _gap_threshold(score_map, height, width)
    cutoff = max(float(floor), threshold)
    mask = (score_map >= cutoff).astype(np.uint8)
    matches = [Match(px + origin_x, py + origin_y, width, height, round(score, 4), 1.0)
               for px, py, score in _blob_peaks(score_map, mask)]
    matches.sort(key=lambda m: m.score, reverse=True)
    return matches[:int(max_results)]
