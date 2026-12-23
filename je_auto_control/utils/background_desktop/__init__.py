"""Background desktops where agents launch, see and drive applications without touching the user's desktop."""
from je_auto_control.utils.background_desktop.batch import (
    BackgroundBatchReport, BackgroundBatchRow, run_background_batch,
)
from je_auto_control.utils.background_desktop.desktop import BackgroundDesktop, background_desktop_support
from je_auto_control.utils.background_desktop.errors import (
    BackgroundDesktopBusy, BackgroundDesktopClipboard, BackgroundDesktopError, BackgroundDesktopTimeout,
)
from je_auto_control.utils.background_desktop.sessions import (
    background_capture, background_click, background_control, background_controls, background_copy,
    background_glance, background_invoke, background_launch, background_paste, background_press_key,
    background_set_text, background_state, background_type, background_wait, background_windows,
    close_all_background_desktops, close_background_desktop, list_background_desktops, open_background_desktop,
)

__all__ = [
    "BackgroundBatchReport", "BackgroundBatchRow",
    "BackgroundDesktop", "BackgroundDesktopBusy", "BackgroundDesktopClipboard", "BackgroundDesktopError",
    "BackgroundDesktopTimeout", "background_capture", "background_click", "background_control",
    "background_controls", "background_copy",
    "background_desktop_support", "background_glance", "background_invoke", "background_launch", "background_paste",
    "background_press_key", "background_set_text", "background_state",
    "background_type", "background_wait", "background_windows",
    "close_all_background_desktops", "close_background_desktop", "list_background_desktops",
    "open_background_desktop", "run_background_batch",
]
