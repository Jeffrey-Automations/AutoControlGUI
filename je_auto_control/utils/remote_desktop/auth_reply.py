"""The viewer's side of a host's answer to its login: waiting for it, and reading it."""
import json
import select
import time
from threading import Event
from typing import Any, Dict, Optional, Tuple

from je_auto_control.utils.exception.cancellation import cancellation_checkpoint

#: How long the person at the host may take to accept; its own prompt closes after a minute.
APPROVAL_TIMEOUT_S = 65.0
_POLL_S = 0.25


def wait_for_answer(channel: Any, timeout: float, cancelled: Event) -> None:
    """Wait until the host has answered, for up to ``timeout`` seconds.

    The connect timeout used to cover this as well, so a viewer gave up after
    five seconds while the host was still asking its user. Raises
    :class:`TimeoutError`, or :class:`ConnectionError` once ``cancelled``.
    """
    sock = getattr(channel, "sock", None)
    deadline = time.monotonic() + timeout
    while sock is not None and not _readable(sock):
        cancellation_checkpoint()
        if cancelled.is_set():
            raise ConnectionError("the connection attempt was cancelled")
        if time.monotonic() > deadline:
            raise TimeoutError(f"the host neither accepted nor refused within {timeout:g} s")


def _readable(sock: Any) -> bool:
    pending = getattr(sock, "pending", None)        # TLS may have read the answer already
    if callable(pending) and pending():
        return True
    try:
        return bool(select.select([sock], [], [], _POLL_S)[0])
    except (OSError, ValueError, TypeError):        # closed, or numbered beyond select(): the read says what is wrong
        return True


def auth_ok_body(payload: bytes) -> Dict[str, Any]:
    """The AUTH_OK JSON object; ``{}`` for an empty or unreadable payload."""
    try:
        body = json.loads(payload.decode("utf-8")) if payload else {}
    except (ValueError, RecursionError):   # also the int-digit and nesting limits
        return {}
    return body if isinstance(body, dict) else {}


def text_field(body: Dict[str, Any], name: str) -> Optional[str]:
    """``body[name]`` when it is text."""
    value = body.get(name)
    return value if isinstance(value, str) else None


def resume_info(body: Dict[str, Any]) -> Tuple[Optional[str], Optional[float]]:
    """``(resume_token, resume_ttl)``: what a reconnect may use instead of the token, and for how long."""
    ttl = body.get("resume_ttl")
    try:
        ttl = float(ttl) if isinstance(ttl, (int, float)) else None
    except OverflowError:   # an integer no float can hold
        ttl = None
    return text_field(body, "resume_token"), ttl


__all__ = ["APPROVAL_TIMEOUT_S", "auth_ok_body", "resume_info", "text_field", "wait_for_answer"]
