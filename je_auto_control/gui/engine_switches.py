"""Start and stop the engines that work in the background: hotkeys, the scheduler, triggers.

The Tools menu could only start them; stopping meant knowing which page has the
command. :class:`EngineSwitches` holds both directions for the menu and the
home page. Stopping joins the engine's thread, so it runs off the GUI thread.
"""
from importlib import import_module
from typing import Any, Dict, Optional, Tuple

from PySide6.QtCore import QObject, Signal

from je_auto_control.gui._slow_op import SlowOp

_ENGINES: Dict[str, Tuple[str, str]] = {
    "hotkeys": ("je_auto_control.utils.hotkey.hotkey_daemon", "default_hotkey_daemon"),
    "scheduler": ("je_auto_control.utils.scheduler.scheduler", "default_scheduler"),
    "triggers": ("je_auto_control.utils.triggers.trigger_engine", "default_trigger_engine"),
}

#: The engines in the order they are listed; each key is also the key of the engine's tab.
ENGINE_KEYS: Tuple[str, ...] = tuple(_ENGINES)


def engine(key: str) -> Any:
    """The process-wide engine named ``key``, imported on first use."""
    module, name = _ENGINES[key]
    # reason: both names come from the _ENGINES table above, never from user input.
    loaded = import_module(module)  # nosemgrep: python.lang.security.audit.non-literal-import.non-literal-import
    return getattr(loaded, name)


class EngineSwitches(QObject):
    """One on/off switch per engine, following whoever else starts or stops it."""

    #: An engine was started, or has finished stopping.
    changed = Signal()
    #: An engine could not be started: the reason.
    failed = Signal(str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._stops = {key: SlowOp(self) for key in ENGINE_KEYS}

    def running(self, key: str) -> bool:
        """Whether the engine works now; one that is still stopping counts as stopped."""
        return bool(engine(key).is_running) and not self._stops[key].busy

    def busy(self, key: str) -> bool:
        """Whether the engine is still stopping."""
        return self._stops[key].busy

    def switch(self, key: str, on: bool) -> None:
        """Start or stop the engine ``key``; does nothing while it is still stopping."""
        if self._stops[key].busy or on == self.running(key):
            return
        if on:
            try:
                engine(key).start()
            except (OSError, RuntimeError) as error:        # NotImplementedError is a RuntimeError
                self.failed.emit(str(error))
            self.changed.emit()
            return
        self._stops[key].run(engine(key).stop, on_done=self._stopped, on_error=self._stopped, retain_failure=True)
        self.changed.emit()

    def _stopped(self, _outcome: object = None) -> None:
        self.changed.emit()


__all__ = ["ENGINE_KEYS", "EngineSwitches", "engine"]
