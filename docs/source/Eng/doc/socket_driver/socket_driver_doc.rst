=============
Socket server
=============

The socket server runs flows for programs written in any language, over a plain TCP connection. Start it:

.. code-block:: bash

   je_auto_control start-server --port 9938

.. code-block:: python

   import je_auto_control as ac

   server = ac.start_autocontrol_socket_server(host="127.0.0.1", port=9938)     # runs in the background
   print(server.token_path)

It listens on this computer only. For HTTP, use the REST server instead: :doc:`/Eng/doc/cli/cli_doc`.

Send a flow from Python
=======================

.. code-block:: python

   import je_auto_control as ac

   print(ac.send_socket_command([["AC_screen_size"]], port=9938))
   ac.send_socket_command("quit_server", port=9938)              # stops the server

``send_socket_command`` finds the token in the file of the server on this computer. Pass ``token="..."`` for a server on
another computer. A refused token raises ``SocketAuthError``.

Send a flow from another language
=================================

Each connection carries one flow:

1. Send ``AUTH <token>`` and a newline. The server answers ``AUTH_OK``.
2. Send the flow as JSON and a newline.
3. Read lines until ``Return_Data_Over_JE``. There is one line per result.

.. code-block:: python

   import json
   import pathlib
   import socket

   token = (pathlib.Path.home() / ".je_auto_control" / "socket_server_9938.token").read_text().strip()

   with socket.create_connection(("127.0.0.1", 9938)) as connection:
       connection.sendall(f"AUTH {token}\n".encode())
       connection.sendall((json.dumps([["AC_screen_size"]]) + "\n").encode())
       reply = b""
       while b"Return_Data_Over_JE" not in reply:
           block = connection.recv(8192)
           if not block:
               break
           reply += block
   print(reply.decode())

Everything is UTF-8. The JSON may be indented. ``quit_server`` instead of a flow stops the server and has no answer.

The token
=========

The server takes the token from ``--token``, else from ``JE_AUTOCONTROL_SOCKET_TOKEN``, else it makes a random one. It
writes it to ``~/.je_auto_control/socket_server_<port>.token``, which only your account can read, and removes the file
when it stops.

With users and roles (``JE_AUTOCONTROL_RBAC_USERS``, see :doc:`/Eng/doc/operations_layer/operations_layer_doc`), only the
tokens of the users are accepted and no file is written. A flow runs with the rights of its user: the whole flow is checked
before the first step. Stopping the server needs ``manage_hosts``.

A client has 10 seconds and three attempts to send the right token. After eight wrong tokens in a minute from one address,
the server refuses further wrong ones; the right token always works.

Older clients
=============

A client written before the token was introduced gets ``authentication required``, and its flow does not run. Send the
``AUTH`` line first. If the client cannot be changed, ``--no-auth`` accepts flows without a token; any program that can
reach the port can then control the computer.

The driver program
==================

Each release on GitHub has ``AutoControlDriver``, a single file that is this server, for computers without Python. It has
no window: read the token from the file above, and stop it with ``quit_server``. To build it yourself:

.. code-block:: bash

   python -m pip install nuitka==4.3.5 zstandard==0.25.0
   python autocontrol_driver/build_driver.py --output-dir dist
