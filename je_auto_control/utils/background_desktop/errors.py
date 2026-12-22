"""The background desktop's error types."""
from je_auto_control.utils.exception.exceptions import AutoControlException


class BackgroundDesktopError(AutoControlException):
    """A background desktop could not be opened, or a call on one failed."""


class BackgroundDesktopTimeout(BackgroundDesktopError, TimeoutError):
    """A call on a background desktop, or a wait for one of its windows, ran out of time."""
