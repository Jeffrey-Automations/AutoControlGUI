"""What a model is shown of its earlier steps: in the pixels of the picture it sees, with its own notes.

A backend that scales the screenshot down before sending it shows the model
every coordinate of an earlier step (the ``x`` / ``y`` it gave, the centres
of a controls list) divided by the scale, so the numbers it reads match the
picture it acts on; the trajectory keeps them at full size. A controls list
(``{"controls": [...]}``) is shown compactly, one control per line. A step's
note is what the model said it saw and planned when it chose that step.
"""
import json
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

#: Full-size pixels per pixel of the picture the model sees, across and down.
Scale = Tuple[float, float]
UNSCALED: Scale = (1.0, 1.0)
COORDINATES = ("x", "y")
_CONTROL_TEXT = 40
#: The most notes of earlier steps a model is shown (the newest), and the characters kept of each.
NOTES_SHOWN = 8
NOTE_CHARS = 300


def shown(value: Any, factor: float) -> Any:
    """A full-size pixel coordinate in the pixels of the picture the model sees; anything else as it is."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return round(value / factor)
    return value


def shown_arguments(arguments: Mapping[str, Any], scale: Scale) -> Dict[str, Any]:
    """A step's arguments with its ``x`` / ``y`` in the picture's pixels."""
    return {key: shown(value, scale[COORDINATES.index(key)]) if key in COORDINATES else value
            for key, value in arguments.items()}


def _point(pair: Any, scale: Scale) -> str:
    if isinstance(pair, (list, tuple)) and len(pair) == len(COORDINATES):
        return f"({shown(pair[0], scale[0])}, {shown(pair[1], scale[1])})"
    return "(?)"


def control_line(control: Mapping[str, Any], scale: Scale) -> str:
    """One control as the model reads it: role, name, value and its centre in the picture it sees."""
    line = str(control.get("role") or "control")
    for key in ("name", "value"):
        text = str(control.get(key) or "").replace("\n", " ").strip()
        if text:
            line += f" {key}={json.dumps(text[:_CONTROL_TEXT], ensure_ascii=False)}"
    return f"{line} at {_point(control.get('center'), scale)}"


def controls_of(result: Any) -> Optional[List[Mapping[str, Any]]]:
    """The controls list of a step's result, when the result is one."""
    controls = result.get("controls") if isinstance(result, Mapping) else None
    if isinstance(controls, list) and all(isinstance(control, Mapping) for control in controls):
        return controls
    return None


def controls_text(controls: Sequence[Mapping[str, Any]], scale: Scale, budget: int) -> str:
    """A controls list, one compact line each, cut at ``budget`` characters with a count of the rest."""
    lines: List[str] = []
    used = 0
    for index, control in enumerate(controls):
        line = control_line(control, scale)
        if used + len(line) + 1 > budget:
            lines.append(f"... {len(controls) - index} more controls not shown")
            break
        lines.append(line)
        used += len(line) + 1
    return f"{len(controls)} controls, centres in the attached picture's pixels:\n  " + "\n  ".join(lines)


def result_text(step: Any, scale: Scale, budget: int) -> str:
    """A step's outcome as a tool result the model reads: its error, a compact controls list, or the result."""
    if step.error:
        return str(step.error)[:budget]
    controls = controls_of(step.result)
    if controls is not None:
        return controls_text(controls, scale, budget)
    return str(step.result)[:budget]


def note_of(text: Any) -> Optional[str]:
    """A note to keep: the text with its runs of white space made one space, cut to ``NOTE_CHARS``."""
    if not isinstance(text, str):
        return None
    flat = " ".join(text.split())
    if not flat:
        return None
    return flat if len(flat) <= NOTE_CHARS else flat[:NOTE_CHARS] + "..."


def noted_steps(steps: Sequence[Any]) -> List[int]:
    """The positions in ``steps`` whose note the model is shown: the newest ``NOTES_SHOWN`` that have one."""
    noted = [index for index, step in enumerate(steps) if getattr(step, "note", None)]
    return noted[-NOTES_SHOWN:]
