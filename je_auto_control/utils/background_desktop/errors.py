"""The background desktop's error types."""
from je_auto_control.utils.exception.exceptions import AutoControlException


class BackgroundDesktopError(AutoControlException):
    """A background desktop could not be opened, or a call on one failed."""


class BackgroundDesktopBusy(BackgroundDesktopError):
    """As many background desktops are open on this machine as it allows; one that closes makes room."""


class BackgroundDesktopTimeout(BackgroundDesktopError, TimeoutError):
    """A call on a background desktop, or a wait for one of its windows, ran out of time."""


class BackgroundDesktopClipboard(BackgroundDesktopError):
    """The clipboard, which the user shares, could not be used and given back whole; it was left as it was."""
