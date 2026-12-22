"""A small shared page on which a program publishes its own state, and the checked reading of it."""
from je_auto_control.utils.state_page.page import PageState, StatePage, StatePageError
from je_auto_control.utils.state_page.publisher import StatePublisher, publish_state

__all__ = ["PageState", "StatePage", "StatePageError", "StatePublisher", "publish_state"]
