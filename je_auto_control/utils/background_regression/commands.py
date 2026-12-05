"""The ``AC_background_regression`` executor command: a spec (object or file path) in, the run's report out."""
from typing import Any, Callable, Dict, Optional

from je_auto_control.utils.background_regression.runner import run_background_regression


def ac_background_regression(spec: Any, output_directory: Optional[str] = None,
                             update_baseline: Any = False) -> Dict[str, Any]:
    """``AC_background_regression``: launch a program on a background desktop, let the spec's agent drive it
    (or replay a trajectory) while its window is filmed, and check the run; returns the report."""
    return run_background_regression(spec, output_directory, bool(update_baseline))


def executor_handlers() -> Dict[str, Callable[..., Any]]:
    """The background regression's executor command and its handler."""
    return {"AC_background_regression": ac_background_regression}
