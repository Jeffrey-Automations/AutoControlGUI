"""Notice a peer that vanished: a pulled cable, a suspended laptop, a lost VPN."""
import socket
import sys
from typing import List, Tuple

from je_auto_control.utils.logging.logging_instance import autocontrol_logger

#: Quiet seconds before the first probe, seconds between probes, and probes that may go unanswered.
_IDLE_S, _INTERVAL_S, _PROBES = 10, 5, 3
#: How long written data may stay unacknowledged.
_UNACKNOWLEDGED_S = _IDLE_S + _INTERVAL_S * _PROBES
#: ``TCP_RXT_CONNDROPTIME`` from macOS's <netinet/tcp.h>, which Python does not name.
_MACOS_CONNDROPTIME = 0x80


def drop_dead_peer(sock: socket.socket) -> None:
    """Have the system end ``sock`` within half a minute of its peer vanishing.

    Nothing tells a TCP connection that the other machine is gone. An idle one
    stayed connected for good, holding its viewer slot, and one with data on
    its way took a quarter of an hour. Options a platform lacks are left out.
    """
    options: List[Tuple[int, int, int]] = [(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)]
    for name, value in (("TCP_KEEPIDLE", _IDLE_S), ("TCP_KEEPALIVE", _IDLE_S), ("TCP_KEEPINTVL", _INTERVAL_S),
                        ("TCP_KEEPCNT", _PROBES), ("TCP_USER_TIMEOUT", _UNACKNOWLEDGED_S * 1000)):
        if hasattr(socket, name):
            options.append((socket.IPPROTO_TCP, getattr(socket, name), value))
    if sys.platform == "darwin":
        options.append((socket.IPPROTO_TCP, _MACOS_CONNDROPTIME, _UNACKNOWLEDGED_S))
    for level, option, value in options:
        try:
            sock.setsockopt(level, option, value)
        except (OSError, AttributeError) as error:     # AttributeError: a stand-in for a socket
            autocontrol_logger.debug("remote_desktop: socket option %s not set: %r", option, error)


__all__ = ["drop_dead_peer"]
