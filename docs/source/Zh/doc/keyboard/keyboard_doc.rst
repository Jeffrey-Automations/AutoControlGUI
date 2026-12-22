====
鍵盤
====

.. code-block:: python

   import je_auto_control as ac

   ac.write("Any text, with Capitals")
   ac.type_keyboard("enter")
   ac.hotkey(["ctrl", "shift", "s"])

``write`` 輸入文字，``type_keyboard`` 按一個鍵，``hotkey`` 依序按住多個鍵，再以相反的順序放開，也可以寫成 ``"ctrl+shift+s"``。

按鍵名稱
========

以下名稱在每個平台都能使用：``ctrl``、``shift``、``alt``、``enter``、``esc``、``tab``、``space``、``backspace``、``up``、``down``、
``left``、``right``、``home``、``end``、``pageup``、``pagedown``、``help``、英文字母、數字，以及 ``f1`` 到 ``f20``。其他名稱只屬於某些平台，
例如 macOS 的 ``command`` 與其他平台的 ``win``。

``ac.keyboard_keys_table`` 有你這台電腦接受的所有名稱，:doc:`/API/special/keyboard_keys` 依平台列出。要把鍵碼換回名稱：

.. code-block:: python

   print(ac.keyboard_key_name(27))     # Windows 上是 "escape"

輸入文字
========

``write`` 會照原樣輸入大寫、換行與 Tab。在 Windows 與 X11 上，不論使用哪種鍵盤配置，任何字元都能輸入，包含中文與表情符號。

``write`` 會把文字寫進紀錄檔與測試報告，並傳回該文字。密碼請用 ``write_secret``：紀錄檔只會有長度，錯誤訊息也不會出現任何字元。

.. code-block:: python

   import os

   ac.write_secret(os.environ["APP_PASSWORD"])

``write_secret`` 需要能直接輸入字元的鍵盤後端，目前只有 Windows 具備。在其他平台上，它會在輸入任何字之前就拒絕。

按住按鍵
========

.. code-block:: python

   ac.press_keyboard_key("shift")
   ac.click_mouse("mouse_left", x=500, y=300)
   ac.release_keyboard_key("shift")

   ac.hold_key("down", 1.5)              # 按住 1.5 秒
   print(ac.check_key_is_press("a"))     # 現在有人按著它嗎？

``is_shift=True`` 會在 ``type_keyboard``、``press_keyboard_key``、``hotkey`` 與 ``write`` 的每個鍵期間按住 Shift。

在 JSON 檔中
============

.. code-block:: json

   [
     ["AC_write", {"write_string": "Hello"}],
     ["AC_type_keyboard", {"keycode": "enter"}],
     ["AC_hotkey", {"key_code_list": ["ctrl", "s"]}]
   ]

另外還有 ``AC_press_keyboard_key``、``AC_release_keyboard_key``、``AC_check_key_is_press`` 與 ``AC_write_secret`` （參數是
``secret``）。

鍵盤配置
========

Windows 上有八個名稱代表 *字元*，而不是按鍵：``slash``、``backslash``、``semicolon``、``quote``、``backquote``、``bracketleft``、
``bracketright`` 與 ``equal``。AutoControl 會向最前面視窗的鍵盤配置詢問哪個鍵能輸入該字元。如果該配置要加 Shift 才能輸入，例如德文鍵盤的
``/``，就按下美式鍵盤位置的鍵。``oem_1`` 到 ``oem_8`` 一律代表位置。

在 X11 上，``write`` 依伺服器目前的配置決定每個字元的按鍵：德文鍵盤的 ``@`` 是 AltGr 加 ``q``。沒有任何按鍵能輸入的字元，會暫時放到沒有使用的鍵上。
設定 ``JE_AUTOCONTROL_LINUX_BACKEND=uinput`` 時無法這樣做，這類字元會拋出 ``AutoControlKeyboardException``。

錯誤
====

按鍵名稱不存在時，拋出 ``AutoControlCantFindKeyException``。

另請參閱
========

- :doc:`/Zh/doc/new_features/v122_features_doc` 經由剪貼簿輸入，適合會漏掉按鍵的程式。
- :doc:`/Zh/doc/new_features/v210_features_doc` 在輸入後檢查欄位。
- :doc:`/Zh/doc/new_features/v208_features_doc` 說明中文與日文輸入法。
