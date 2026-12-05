"""Regression runs on a background desktop: an agent drives the program unseen, filmed, then checked."""
from je_auto_control.utils.background_regression.driver import AGENT_TOOLS
from je_auto_control.utils.background_regression.errors import BackgroundRegressionError
from je_auto_control.utils.background_regression.runner import run_background_regression
from je_auto_control.utils.background_regression.spec import RegressionSpec, load_spec

__all__ = [
    "AGENT_TOOLS", "BackgroundRegressionError", "RegressionSpec", "load_spec", "run_background_regression",
]
