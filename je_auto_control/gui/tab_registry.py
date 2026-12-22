"""Tab registry: what the workspace can open, and when each tab is built.

Every feature tab is described by a :class:`TabSpec` — key, title key,
category and where its widget class lives — and nothing more is loaded until
the tab is opened. :class:`TabEntry` holds one registered tab and builds the
widget on first access to ``widget``. :class:`TabRegistry` owns explicit
open/close operations; close schedules owned panels for deletion so their
destruction hooks release subscriptions and timers. The window no longer imports and
constructs some fifty panels (with the timers and helper threads several of
them start) before it can show the three it opens on.
"""
from __future__ import annotations

import weakref
from dataclasses import dataclass, field
from importlib import import_module
from typing import TYPE_CHECKING, Any, Callable, Optional, Tuple

from je_auto_control.utils.exception.exceptions import AutoControlActionException

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget

MenuActions = Tuple[Tuple[str, Callable[[], Any]], ...]
WidgetFactory = Callable[[], Any]


@dataclass(frozen=True)
class TabSpec:
    """A tab the workspace can open; ``module`` is imported on first use."""

    key: str
    title_key: str
    category: str
    module: str = ""
    class_name: str = ""
    default_visible: bool = False
    #: Label key of the command the page is for; the first one when empty.
    #: ``None`` for a panel that lays out its own commands and gets no command bar.
    primary: Optional[str] = ""


def lazy_factory(module: str, class_name: str) -> WidgetFactory:
    """Return a factory that imports ``module`` and builds ``class_name``."""
    def build() -> Any:
        # reason: both names come from the TAB_SPECS table below, never from user input.
        loaded = import_module(module)  # nosemgrep: python.lang.security.audit.non-literal-import.non-literal-import
        return getattr(loaded, class_name)()
    return build


@dataclass
class TabEntry:
    """One registered tab; the widget is built the first time it is needed."""

    key: str
    title_key: str
    factory: WidgetFactory
    category: str = "core"
    default_visible: bool = False
    actions: MenuActions = ()
    on_build: Optional[Callable[[Any], None]] = None
    retain_on_close: bool = False
    primary: Optional[str] = ""
    _widget: Any = field(default=None, repr=False)

    @property
    def built(self) -> bool:
        """Whether the widget exists yet."""
        return self._widget is not None

    @property
    def widget(self) -> Any:
        """The tab's widget, building it on first access."""
        if self._widget is None:
            self._widget = self.factory()
            self._track_destruction()
            if self.on_build is not None:
                self.on_build(self._widget)
        return self._widget

    def _track_destruction(self) -> None:
        destroyed = getattr(self._widget, "destroyed", None)
        if destroyed is None:
            return
        entry_ref, page_ref = weakref.ref(self), weakref.ref(self._widget)

        def forget() -> None:
            entry = entry_ref()
            if entry is not None and entry._widget is page_ref():
                entry._widget = None
        destroyed.connect(forget)

    def release(self) -> bool:
        """Drop an owned panel and schedule its Qt cleanup, retaining metadata.

        A panel with a ``dispose()`` method has it called first, so it stops its
        timers and threads and drops the listeners it registered. ``False`` when
        there was nothing to release.
        """
        if self._widget is None or self.retain_on_close:
            return False
        page, self._widget = self._widget, None
        dispose = getattr(page, "dispose", None)
        try:
            if callable(dispose):
                dispose()  # pylint: disable=not-callable  # reason: guarded by callable()
        finally:
            page.deleteLater()
        return True


class TabRegistry:
    """Open cached panels and release owned ones on explicit close.

    Metadata stays registered after close, so reopening creates the same
    feature with a new widget. Legacy forms supplied as existing widgets use
    ``retain_on_close``: their owner still exposes their controls to embedders.
    This module imports no Qt until a factory requests it. Use on the GUI thread.
    """

    def __init__(self, entries: list[TabEntry], *,
                 on_close: Optional[Callable[[QWidget], None]] = None) -> None:
        self._entries = entries
        self._on_close = on_close
        self._close_listeners: set[Callable[[QWidget], None]] = set()

    @property
    def entries(self) -> tuple[TabEntry, ...]:
        """Return registered metadata without building any page."""
        return tuple(self._entries)

    def add(self, entry: TabEntry) -> None:
        """Register metadata in this registry's authoritative order."""
        if self._find(entry.key) is not None:
            raise AutoControlActionException(f"Duplicate tab: {entry.key}")
        self._entries.append(entry)

    def subscribe_close(self, callback: Callable[[QWidget], None]) -> Callable[[], None]:
        """Observe accepted closes before release; return an idempotent disconnector."""
        self._close_listeners.add(callback)

        def disconnect() -> None:
            self._close_listeners.discard(callback)
        return disconnect

    def _find(self, key: str) -> Optional[TabEntry]:
        return next((entry for entry in self._entries if entry.key == key), None)

    def open(self, key: str) -> QWidget:
        """Build and return ``key`` without recreating an existing panel."""
        entry = self._find(key)
        if entry is None:
            raise AutoControlActionException(f"Unknown tab: {key}")
        return entry.widget

    def close(self, key: str) -> None:
        """Close a built panel and defer its deletion; respect a refused close.

        Missing/unopened keys do nothing. The workspace detaches the page via
        ``on_close``. Qt releases subscriptions and child timers during deferred
        deletion; callers must return to its event loop to complete cleanup.
        """
        entry = self._find(key)
        if entry is None or not entry.built:
            return
        page = entry.widget
        if not page.close():
            return
        if self._on_close is not None:
            self._on_close(page)
        for callback in tuple(self._close_listeners):
            callback(page)
        entry.release()


_GUI = "je_auto_control.gui"

#: ``(category, title key, English title)`` of each group of tabs, in the order
#: the home page, the command palette and the View > Tabs menu list them. They
#: name what someone comes to do, not how the feature is built.
TAB_CATEGORIES: Tuple[Tuple[str, str, str], ...] = (
    ("script", "nav_cat_script", "Record & script"),
    ("find", "nav_cat_find", "Find on screen"),
    ("automate", "nav_cat_automate", "Run automatically"),
    ("agents", "nav_cat_agents", "AI agents"),
    ("test", "nav_cat_test", "Test & report"),
    ("devices", "nav_cat_devices", "Devices & remote"),
    ("settings", "nav_cat_settings", "Settings & diagnostics"),
)

# Registration order: it is the order inside each category wherever features
# are listed, and of the tab bar. A spec without a module is built by the main
# widget: Remote Desktop needs an optional extra and falls back to a
# placeholder.
TAB_SPECS: Tuple[TabSpec, ...] = (
    TabSpec("auto_click", "tab_auto_click", "script", f"{_GUI}._auto_click_tab", "AutoClickTab"),
    TabSpec("screenshot", "tab_screenshot", "script",
            f"{_GUI}._screenshot_tab", "ScreenshotTab", primary="take_screenshot"),
    TabSpec("record", "tab_record", "script", f"{_GUI}._record_tab", "RecordTab", default_visible=True),
    TabSpec("script_builder", "tab_script_builder", "script",
            f"{_GUI}.script_builder", "ScriptBuilderTab", default_visible=True, primary=None),
    TabSpec("flow_editor", "tab_flow_editor", "script", f"{_GUI}.flow_editor", "FlowEditorTab"),
    TabSpec("script", "tab_script", "script", f"{_GUI}._script_tab", "ScriptTab", primary="execute_script"),
    TabSpec("recording_editor", "tab_recording_editor", "script",
            f"{_GUI}.recording_editor_tab", "RecordingEditorTab", primary="re_load"),
    TabSpec("variables", "tab_variables", "script", f"{_GUI}.variables_tab", "VariablesTab", primary="vars_set_btn"),
    TabSpec("data_source", "tab_data_source", "script", f"{_GUI}.data_source_tab", "DataSourceTab"),
    TabSpec("image_detect", "tab_image_detect", "find",
            f"{_GUI}._image_detect_tab", "ImageDetectionTab", primary="locate_image"),
    TabSpec("ocr_reader", "tab_ocr_reader", "find", f"{_GUI}.ocr_tab", "OCRReaderTab", primary="ocr_dump_region"),
    TabSpec("accessibility", "tab_accessibility", "find", f"{_GUI}.accessibility_tab", "AccessibilityTab"),
    TabSpec("vlm", "tab_vlm", "find", f"{_GUI}.vlm_tab", "VLMTab"),
    TabSpec("self_healing", "tab_self_healing", "find",
            f"{_GUI}.self_healing_tab", "SelfHealingTab", primary="self_heal_locate_btn"),
    TabSpec("window_manager", "tab_window_manager", "find", f"{_GUI}.window_tab", "WindowManagerTab"),
    TabSpec("live_hud", "tab_live_hud", "find", f"{_GUI}.live_hud_tab", "LiveHUDTab"),
    TabSpec("scheduler", "tab_scheduler", "automate", f"{_GUI}.scheduler_tab", "SchedulerTab", primary="sch_add"),
    TabSpec("hotkeys", "tab_hotkeys", "automate", f"{_GUI}.hotkeys_tab", "HotkeysTab", primary="hk_bind"),
    TabSpec("triggers", "tab_triggers", "automate", f"{_GUI}.triggers_tab", "TriggersTab", primary="tr_add"),
    TabSpec("webhooks", "tab_webhooks", "automate", f"{_GUI}.webhooks_tab", "WebhooksTab", primary="wh_register"),
    TabSpec("email_triggers", "tab_email_triggers", "automate",
            f"{_GUI}.email_triggers_tab", "EmailTriggersTab", primary="eml_register"),
    TabSpec("dag_runner", "tab_dag_runner", "automate", f"{_GUI}.dag_tab", "DagTab", primary="dag_run_btn"),
    TabSpec("chatops", "tab_chatops", "automate", f"{_GUI}.chatops_tab", "ChatOpsTab", primary="chatops_send_btn"),
    TabSpec("webrunner", "tab_webrunner", "automate", f"{_GUI}.webrunner_tab", "WebRunnerTab", primary="web_run_btn"),
    TabSpec("background_desktop", "tab_background_desktop", "automate",
            f"{_GUI}.background_desktop_tab", "BackgroundDesktopTab"),
    TabSpec("llm_planner", "tab_llm_planner", "agents", f"{_GUI}.llm_planner_tab", "LLMPlannerTab"),
    TabSpec("computer_use", "tab_computer_use", "agents", f"{_GUI}.computer_use_tab", "ComputerUseTab"),
    TabSpec("agent_tasks", "tab_agent_tasks", "agents", f"{_GUI}.agent_tasks_tab", "AgentTasksTab"),
    TabSpec("test_suite", "tab_test_suite", "test", f"{_GUI}.test_suite_tab", "TestSuiteTab", primary="suite_run"),
    TabSpec("assertions", "tab_assertions", "test", f"{_GUI}.assertions_tab", "AssertionsTab"),
    TabSpec("flakiness", "tab_flakiness", "test", f"{_GUI}.flakiness_tab", "FlakinessTab"),
    TabSpec("a11y_audit", "tab_a11y_audit", "test", f"{_GUI}.a11y_audit_tab", "A11yAuditTab"),
    TabSpec("media_checks", "tab_media_checks", "test", f"{_GUI}.media_checks_tab", "MediaChecksTab"),
    TabSpec("run_history", "tab_run_history", "test", f"{_GUI}.run_history_tab", "RunHistoryTab"),
    TabSpec("report", "tab_report", "test", f"{_GUI}._report_tab", "ReportTab", primary="generate_html_report"),
    TabSpec("trace_replay", "tab_trace_replay", "test", f"{_GUI}.trace_replay_tab", "TraceReplayTab"),
    TabSpec("profiler", "tab_profiler", "test", f"{_GUI}.profiler_tab", "ProfilerTab"),
    TabSpec("remote_desktop", "tab_remote_desktop", "devices", default_visible=True, primary=None),
    TabSpec("presence", "tab_presence", "devices", f"{_GUI}.presence_tab", "PresenceTab"),
    TabSpec("admin_console", "tab_admin_console", "devices", f"{_GUI}.admin_console_tab", "AdminConsoleTab"),
    TabSpec("mobile", "tab_mobile", "devices", f"{_GUI}.mobile_tab", "MobileTab", primary="mob_run"),
    TabSpec("device_matrix", "tab_device_matrix", "devices", f"{_GUI}.device_matrix_tab", "DeviceMatrixTab"),
    TabSpec("usb_devices", "tab_usb_devices", "devices", f"{_GUI}.usb_devices_tab", "UsbDevicesTab"),
    TabSpec("usb_browser", "tab_usb_browser", "devices", f"{_GUI}.usb_browser_tab", "UsbBrowserTab"),
    TabSpec("usb_share", "tab_usb_share", "devices", f"{_GUI}.usb_passthrough_panel", "UsbPassthroughPanel"),
    TabSpec("inspector", "tab_inspector", "devices", f"{_GUI}.inspector_tab", "InspectorTab"),
    TabSpec("secrets", "tab_secrets", "settings", f"{_GUI}.secrets_tab", "SecretsTab"),
    TabSpec("plugins", "tab_plugins", "settings", f"{_GUI}.plugins_tab", "PluginsTab", primary="pl_load"),
    TabSpec("rest_api", "tab_rest_api", "settings", f"{_GUI}.rest_api_tab", "RestApiTab"),
    TabSpec("config_sync", "tab_config_sync", "settings",
            f"{_GUI}.config_sync_tab", "ConfigSyncTab", primary="config_sync_sync"),
    TabSpec("audit_log", "tab_audit_log", "settings", f"{_GUI}.audit_log_tab", "AuditLogTab"),
    TabSpec("diagnostics", "tab_diagnostics", "settings",
            f"{_GUI}.diagnostics_tab", "DiagnosticsTab", primary="diag_run"),
)
