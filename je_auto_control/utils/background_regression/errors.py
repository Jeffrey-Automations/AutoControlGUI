"""The background regression's error type."""
from je_auto_control.utils.exception.exceptions import AutoControlException


class BackgroundRegressionError(AutoControlException):
    """A regression spec is wrong, or a run could not be set up."""
