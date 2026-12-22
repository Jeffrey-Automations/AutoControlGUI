"""Where a REST server started from the command line leaves its token.

``start-rest`` made up a random token and told nobody, so no client could call
the server it had started. The token now goes into a file only this user can
read, as the TCP socket server does (:mod:`..socket_server.socket_auth`), and
the file is removed when the server stops. Under RBAC users have tokens of
their own and the shared one is refused, so nothing is written.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Iterator, Optional

from je_auto_control.utils.socket_server.socket_auth import remove_token_file, write_token_file

if TYPE_CHECKING:
    from je_auto_control.utils.rest_api.rest_server import RestApiServer

#: Names the token when none is given on the command line.
TOKEN_ENV = "AC_TOKEN"  # nosec B105  # reason: an environment variable name, not a credential


def default_token_path(port: int) -> Path:
    """``~/.je_auto_control/rest_server_<port>.token``, resolved when called."""
    return Path.home() / ".je_auto_control" / f"rest_server_{int(port)}.token"


@contextmanager
def published_token(server: RestApiServer, path: Optional[Path] = None) -> Iterator[Optional[Path]]:
    """Keep the running ``server``'s token in an owner-only file; ``None`` under RBAC."""
    if server.user_store is not None:
        yield None
        return
    written = write_token_file(path or default_token_path(server.address[1]), server.token)
    try:
        yield written
    finally:
        remove_token_file(written, server.token)
