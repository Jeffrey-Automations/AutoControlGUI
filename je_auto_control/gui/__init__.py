"""GUI package — kept import-light so individual tabs can be loaded without
pulling in the full main window (which transitively requires the optional
``webrtc`` extra). The launcher imports its dependencies lazily inside
:func:`start_autocontrol_gui` so::

    from je_auto_control.gui.profiler_tab import ProfilerTab

works in environments that have not installed PyAV / aiortc.
"""


def start_autocontrol_gui() -> None:
    """Open the AutoControl GUI; pulls in PySide6 + WebRTC stack lazily.

    While the window runs, cyclic garbage is collected on the GUI thread only
    (:class:`~je_auto_control.gui._gui_thread_gc.GuiThreadCollector`), so a
    worker thread never reaches a Qt object PySide would then delete late.
    """
    import sys

    from PySide6.QtWidgets import QApplication

    from je_auto_control.gui import _gui_thread_gc
    from je_auto_control.gui.language_wrapper.multi_language_wrapper import language_wrapper
    from je_auto_control.gui.main_window import AutoControlGUIUI
    from je_auto_control.gui.theme import prepare_application
    from je_auto_control.gui.workspace_session import startup_language
    from je_auto_control.gui.workspace_settings import default_settings

    app = QApplication(sys.argv)
    prepare_application(app)
    collector = _gui_thread_gc.GuiThreadCollector(app)
    app.aboutToQuit.connect(collector.stop)
    settings = default_settings()
    language_wrapper.reset_language(startup_language(settings))
    window = AutoControlGUIUI(settings=settings)
    window.show()
    sys.exit(app.exec())
