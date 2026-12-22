"""Connect to a session's own X display with its own cookie, leaving the process's environment alone.

python-Xlib finds the cookie of a display in the file ``XAUTHORITY`` names. Pointing that at a session's file
while it connects would do so for the whole process: another thread that connects to the user's display just
then is refused, and of two sessions opening at once the second would put the first one's file back, for good.
So python-Xlib is taught, once, to ask here first; every other display is looked up as before.
"""
import threading
from typing import Any, Callable, Dict, Tuple

from je_auto_control.utils.background_desktop._x11_names import COOKIE_NAME

_Lookup = Callable[..., Tuple[bytes, bytes]]
_cookies: Dict[int, bytes] = {}         # by display number, while a session connects to the display it started
_teaching = threading.Lock()


def own_cookies_first(look_up: _Lookup) -> _Lookup:
    """``look_up`` (python-Xlib's ``get_auth``), but the local displays being opened here have their own cookie."""
    def get_auth(sock: Any, dname: str, protocol: Any, host: str, dno: int) -> Tuple[bytes, bytes]:
        cookie = None if host else _cookies.get(dno)
        return look_up(sock, dname, protocol, host, dno) if cookie is None else (COOKIE_NAME, cookie)
    return get_auth


def open_display(number: int, cookie: bytes) -> Any:
    """A connection to local display ``number``, which accepts ``cookie``."""
    import Xlib.display
    from Xlib.support import connect
    with _teaching:
        if getattr(connect.get_auth, "__module__", "") != __name__:
            connect.get_auth = own_cookies_first(connect.get_auth)
    _cookies[number] = cookie
    try:
        return Xlib.display.Display(f":{number}")
    finally:
        del _cookies[number]
