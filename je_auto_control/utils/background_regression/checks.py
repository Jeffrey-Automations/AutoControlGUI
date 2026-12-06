"""What a finished background regression run is held to: its film, the program's controls, its steps, its pictures.

Each check answers ``{name, passed, detail}``. The film is read back from the
file, so a run whose video cannot be played fails even when every capture
worked. Pictures are compared with a baseline folder of goldens
(``final.png``, and ``step-NN.png`` when every step is compared); a run made
with ``update_baseline`` writes that folder instead, together with the
trajectory a later ``replay`` run plays again.
"""
import json
import shutil
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

from je_auto_control.utils.background_regression.recorder import RecordingStats, decoded_frames
from je_auto_control.utils.background_regression.spec import CheckSpec, RecordSpec

#: The file name of a trajectory in a run's folder and in a baseline.
TRAJECTORY_FILE = "trajectory.jsonl"
#: The file name of the last picture of a run, and of its golden.
FINAL_FRAME = "final.png"
#: How far the film's played-back length may fall short of the frames written (a codec's last frame).
_FRAME_SLACK = 1


def check(name: str, passed: bool, detail: str) -> Dict[str, Any]:
    """One check's result."""
    return {"name": name, "passed": bool(passed), "detail": str(detail)}


def step_frame(index: int) -> str:
    """The file name of the picture taken after step ``index`` (from 1)."""
    return f"step-{index:02d}.png"


def film_checks(stats: RecordingStats, record: RecordSpec) -> List[Dict[str, Any]]:
    """The film was written, plays back whole, was not blank, and shows motion where that is asked."""
    played = decoded_frames(stats.path) if stats.frames else 0
    results = [
        check("film_frames", stats.frames >= record.min_frames and played >= stats.frames - _FRAME_SLACK,
              f"{stats.frames} frames written, {played} played back (at least {record.min_frames} wanted); "
              f"{stats.failures} captures failed"),
        check("film_not_blank", stats.blank_ratio <= record.max_blank_ratio,
              f"{stats.blank} of {stats.captures} captures blank ({stats.blank_ratio:.0%}; at most "
              f"{record.max_blank_ratio:.0%} allowed)"),
    ]
    if record.min_motion is not None:
        results.append(_motion_check(stats.path, record.min_motion, played))
    return results


def _motion_check(path: str, min_motion: float, played: int) -> Dict[str, Any]:
    from je_auto_control.utils.media_assert.media import video_segment_motion
    if played < 2:
        return check("film_motion", False, f"{played} frame(s) played back; motion needs two")
    motion = video_segment_motion(path)
    return check("film_motion", motion >= min_motion, f"mean frame-to-frame change {motion:.3f} "
                 f"(at least {min_motion} wanted)")


def _control_text(controls: Sequence[Mapping[str, Any]]) -> str:
    return "\n".join(f"{control.get('name') or ''}\n{control.get('value') or ''}" for control in controls)


def controls_check(controls: Sequence[Mapping[str, Any]], wanted: Sequence[str]) -> Dict[str, Any]:
    """Every wanted text is the name or value (or part of one) of some control of the window."""
    text = _control_text(controls)
    missing = [entry for entry in wanted if entry not in text]
    return check("controls_contain", not missing,
                 f"missing {missing} among {len(controls)} controls" if missing
                 else f"all {len(wanted)} found among {len(controls)} controls")


def trajectory_check(trajectory: Sequence[Mapping[str, Any]], rubric: Mapping[str, Any]) -> Dict[str, Any]:
    """The steps the run took meet the spec's rubric (see :mod:`~je_auto_control.utils.trajectory_eval`)."""
    from je_auto_control.utils.trajectory_eval import evaluate_trajectory
    scored = [{"action": (step.get("action") or {}).get("tool") or "stop",
               "args": (step.get("action") or {}).get("input"),
               "observation": json.dumps(step.get("result"), ensure_ascii=False, default=str)}
              for step in trajectory]
    verdict = evaluate_trajectory(scored, rubric)
    failed = [entry["detail"] for entry in verdict["checks"] if not entry["passed"]]
    return check("trajectory", verdict["passed"], f"score {verdict['score']:.2f}" + (f": {failed}" if failed else ""))


def _masks(spec: CheckSpec) -> List[Any]:
    from je_auto_control.utils.visual_regression.compare import MaskRegion
    return [MaskRegion(*mask) for mask in spec.masks]


def _compared(frame: Path, golden: Path, spec: CheckSpec, run_folder: Path) -> Dict[str, Any]:
    from PIL import Image
    from je_auto_control.utils.visual_regression.compare import compare_to_golden
    name = f"baseline:{frame.name}"
    if not frame.is_file():
        return check(name, False, "the run kept no such picture (its window was gone)")
    if not golden.is_file():
        return check(name, False, f"no golden {golden}; run once with update_baseline to record it")
    with Image.open(frame) as picture:
        result = compare_to_golden(golden, actual=picture.convert("RGB"), tolerance=spec.tolerance_pct,
                                   per_pixel_threshold=spec.per_pixel_threshold, masks=_masks(spec))
    if not result.matched and result.diff_image is not None:
        result.write_diff(run_folder / f"diff-{frame.name}")
    return check(name, result.matched, result.summary)


def _frames_to_compare(spec: CheckSpec, run_folder: Path, steps: int) -> List[Path]:
    frames = [run_folder / step_frame(index) for index in range(1, steps + 1)] if spec.compare == "steps" else []
    return [frame for frame in frames if frame.is_file()] + [run_folder / FINAL_FRAME]


def baseline_checks(spec: CheckSpec, run_folder: Path, steps: int) -> List[Dict[str, Any]]:
    """Each picture of the run matches its golden in the baseline folder."""
    if spec.baseline is None:
        return []
    baseline = Path(spec.baseline)
    results = [_compared(frame, baseline / frame.name, spec, run_folder)
               for frame in _frames_to_compare(spec, run_folder, steps)]
    if spec.compare == "steps":
        goldens = len(list(baseline.glob("step-*.png")))
        results.append(check("baseline:steps", goldens == steps,
                             f"{steps} steps taken, {goldens} in the baseline"))
    return results


def record_baseline(spec: CheckSpec, run_folder: Path, steps: int) -> List[Dict[str, Any]]:
    """Make the run's pictures and trajectory the baseline; the run's folder keeps its own copies."""
    if spec.baseline is None:
        return [check("baseline", False, "update_baseline needs checks.baseline, the folder to write")]
    baseline = Path(spec.baseline)
    baseline.mkdir(parents=True, exist_ok=True)
    for stale in baseline.glob("step-*.png"):
        stale.unlink()
    written = []
    for source in _frames_to_compare(spec, run_folder, steps) + [run_folder / TRAJECTORY_FILE]:
        if source.is_file():
            shutil.copyfile(source, baseline / source.name)
            written.append(source.name)
    return [check("baseline", True, f"recorded {', '.join(written)} in {baseline}")]


def drive_check(succeeded: bool, message: Optional[str], errors: Sequence[str], note: str = "") -> Dict[str, Any]:
    """The agent said the goal was met (or the replay ran every step without an error); ``note`` says why not."""
    detail = message or ("finished" if succeeded else "did not finish")
    if note:
        detail = f"{note}: {detail}"
    if errors:
        detail += f"; {len(errors)} step error(s): {list(errors)[:3]}"
    return check("drive", succeeded, detail)


def program_exited(windows: Sequence[Mapping[str, Any]], processes: Sequence[Mapping[str, Any]]) -> bool:
    """Whether the program shows no window and none of the processes the run launched still runs."""
    return not windows and not any(process.get("running") for process in processes)


def exit_check(wanted: bool, windows: Sequence[Mapping[str, Any]],
               processes: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """``program_exits``: the program had exited by the end (``wanted``), or was still running."""
    exited = program_exited(windows, processes)
    if exited:
        codes = [process.get("exit_code") for process in processes]
        detail = "the program exited" + (f" (exit codes {codes})" if codes else "")
    else:
        running = [process.get("pid") for process in processes if process.get("running")]
        detail = f"the program still runs: {len(windows)} window(s) shown, process(es) {running} running"
    wanted_text = "wanted it to have exited" if wanted else "wanted it still running"
    return check("program_exits", exited == wanted, f"{detail}; {wanted_text}")
