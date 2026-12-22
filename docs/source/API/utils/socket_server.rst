=============
Socket server
=============

Guide: :doc:`/Eng/doc/socket_driver/socket_driver_doc`, with the protocol for clients in other languages.

.. function:: start_autocontrol_socket_server(host="127.0.0.1", port=9938, *, token=None, require_auth=True, token_path=None)

   Starts the server in the background and returns it.

   :param int port: 0 picks a free one
   :param str token: what clients must send. Without one, ``$JE_AUTOCONTROL_SOCKET_TOKEN`` or a random one. Not used
      when ``JE_AUTOCONTROL_RBAC_USERS`` is set, because every user has their own then
   :param bool require_auth: ``False`` lets everybody in
   :param token_path: where to write the token, by default ``~/.je_auto_control/socket_server_<port>.token``
   :returns: a server with ``token``, ``token_path``, ``is_closed`` and ``server_close()``

.. function:: send_socket_command(command, host="127.0.0.1", port=9938, *, token=None, token_path=None, require_auth=True, timeout=30.0)

   Sends a list of steps, or ``"quit_server"``, and returns the lines of the answer. Without ``token``, it takes the
   one from the environment or from the server's file.

   :raises SocketAuthError: the token was refused

.. function:: read_socket_token(port=9938, token_path=None)

   The token the server on this port wrote to its file.

.. function:: authenticate_connection(connection, stream, token)

   Sends the token on a socket you opened yourself, and reads the answer from ``connection.makefile("rb")``.

   :raises SocketAuthError: the token was refused
