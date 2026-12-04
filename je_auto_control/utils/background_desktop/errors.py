"""The background desktop's error type."""
from je_auto_control.utils.exception.exceptions import AutoControlException


class BackgroundDesktopError(AutoControlException):
    """A background desktop could not be opened, or a call on one failed."""
