"""A small shared page on which a program publishes its own state or reads the commands its host writes."""
from je_auto_control.utils.state_page.control import ControlPage, ControlPageError
from je_auto_control.utils.state_page.page import PageState, StatePage, StatePageError
from je_auto_control.utils.state_page.publisher import StatePublisher, publish_state
from je_auto_control.utils.state_page.subscriber import (
    ControlCommand, ControlSpec, ControlSubscriber, read_control,
)

__all__ = ["ControlCommand", "ControlPage", "ControlPageError", "ControlSpec", "ControlSubscriber", "PageState",
           "StatePage", "StatePageError", "StatePublisher", "publish_state", "read_control"]
