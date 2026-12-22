=============
Socket 伺服器
=============

socket 伺服器經由一般的 TCP 連線，替任何語言寫的程式執行流程。啟動它：

.. code-block:: bash

   je_auto_control start-server --port 9938

.. code-block:: python

   import je_auto_control as ac

   server = ac.start_autocontrol_socket_server(host="127.0.0.1", port=9938)     # 在背景執行
   print(server.token_path)

它只接受這台電腦的連線。需要 HTTP 時，請改用 REST 伺服器：:doc:`/Zh/doc/cli/cli_doc`。

從 Python 送出流程
==================

.. code-block:: python

   import je_auto_control as ac

   print(ac.send_socket_command([["AC_screen_size"]], port=9938))
   ac.send_socket_command("quit_server", port=9938)              # 停止伺服器

``send_socket_command`` 會從這台電腦上的伺服器權杖檔找到權杖。伺服器在另一台電腦時，請傳入 ``token="..."``。權杖被拒絕時，拋出 ``SocketAuthError``。

從其他語言送出流程
==================

每個連線傳送一個流程：

1. 送出 ``AUTH <token>`` 與換行。伺服器回答 ``AUTH_OK``。
2. 送出 JSON 格式的流程與換行。
3. 逐行讀取，直到 ``Return_Data_Over_JE``。每個結果一行。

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

內容都是 UTF-8，JSON 可以縮排。用 ``quit_server`` 代替流程會停止伺服器，沒有回答。

權杖
====

伺服器依序從 ``--token``、``JE_AUTOCONTROL_SOCKET_TOKEN`` 取得權杖，都沒有時就隨機產生。它把權杖寫到
``~/.je_auto_control/socket_server_<port>.token``，只有你的帳號能讀取，停止時會刪除這個檔案。

使用使用者與角色時（``JE_AUTOCONTROL_RBAC_USERS``，請看 :doc:`/Zh/doc/operations_layer/operations_layer_doc`），只接受使用者的權杖，也不會寫入檔案。
流程以該使用者的權限執行：第一個步驟之前就會檢查整個流程。停止伺服器需要 ``manage_hosts``。

用戶端有 10 秒與三次機會送出正確的權杖。同一個位址一分鐘內送出八次錯誤的權杖後，伺服器會拒絕之後的錯誤權杖；正確的權杖永遠有效。

舊的用戶端
==========

在加入權杖之前寫的用戶端會收到 ``authentication required``，流程不會執行。請先送出 ``AUTH`` 這一行。如果用戶端無法修改，``--no-auth`` 會接受沒有權杖的流程；
這樣一來，任何連得到這個連接埠的程式都能控制電腦。

Driver 程式
===========

GitHub 上的每個版本都附有 ``AutoControlDriver``，它是包含這個伺服器的單一檔案，供沒有 Python 的電腦使用。它沒有視窗：請從上述檔案讀取權杖，並用 ``quit_server``
停止它。自行建置：

.. code-block:: bash

   python -m pip install nuitka==4.3.5 zstandard==0.25.0
   python autocontrol_driver/build_driver.py --output-dir dist
