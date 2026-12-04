背景桌面（Windows）
===================

背景桌面是一個沒有人在看的第二個 Windows 桌面。在上面啟動的程式會把視窗開在那裡；
AutoControl 看得到這些視窗，並用視窗訊息操作它們，所以 AI agent 可以手動測試應用程式，
而電腦前的人照常工作，游標、鍵盤焦點與前景視窗都不會被動到。

不需要虛擬機、Windows 沙箱或第二個工作階段，Windows 家用版也能用。其他平台上
``background_desktop_support()`` 會說明為什麼不能用（Linux 請改在 Xvfb 下執行應用程式）。

運作方式
--------

* ``CreateDesktopW`` 在互動式視窗站裡建立桌面，程式透過 ``STARTUPINFO.lpDesktop`` 在上面啟動。
  啟動的一切都收進 job object，關閉桌面時連同子程序一起結束。
* 有一條執行緒附著在這個桌面上（``SetThreadDesktop``），所有碰到它視窗的呼叫都在那裡執行。
* 輸入以訊息投遞給視窗：點擊位置底下的視窗收到滑鼠移動與按鍵、文字用 ``WM_CHAR``、
  具名按鍵用 ``WM_KEYDOWN``／``WM_KEYUP``。絕不使用 ``SendInput``：它只會送到使用者正在看的桌面。
* 視窗畫面來自 ``PrintWindow``。絕不以 ``BitBlt`` 複製視窗的 DC：在沒有顯示的桌面上，
  那會讀到使用者真正的螢幕。
* 控制項透過 UI Automation 讀取：角色、名稱、值、是否啟用，以及在畫面座標中的矩形與中心點。

限制
----

* **空白畫面。** Qt、Chromium、Electron 等透過自己的 GPU 表面繪製的視窗，在隱藏桌面上不會為
  ``PrintWindow`` 繪製。擷取結果會標示（``blank``），請改讀視窗的控制項，這些工具組都會回應。
  Win32、WinForms 與 Tk 視窗可以正常擷取。
* **有些工具組忽略點擊。** Tk 的按鈕會忽略投遞的點擊（它檢查真正的指標），請用 ``tab``
  移動焦點再按 ``space``。
* **不支援組合鍵。** 投遞的按鍵訊息不會改變鍵盤狀態，所以送不出 ``ctrl+s``；請改用應用程式的選單，
  或不帶修飾鍵的按鍵。
* 堅持使用使用者正在看的桌面的程式（自己呼叫 ``SendInput`` 或擷取螢幕）在那裡無法運作。

在 Python 中使用
----------------

.. code-block:: python

    import je_auto_control as ac

    with ac.BackgroundDesktop() as desk:
        desk.launch(["notepad.exe"])
        window = desk.windows()[0]["window"]          # 等視窗出現
        desk.type_text(window, "hello from a hidden desktop")
        picture = desk.capture(window)                 # picture.image 是 Pillow 影像
        controls = desk.controls(window)
        for control in controls:
            print(control["role"], control["name"], control["center"])
        button = next(c for c in controls if c["role"] == "button")
        desk.click(window, *button["center"])          # 畫面座標
        desk.press_key(window, "enter")

session 函式讓桌面在多次呼叫之間保持開啟，以 ``session`` 命名：``open_background_desktop``、
``background_launch``、``background_windows``、``background_capture``、``background_click``、
``background_type``、``background_press_key``、``background_controls``、
``list_background_desktops`` 與 ``close_background_desktop``。直譯器結束時仍開著的桌面會在那時關閉。

``window`` 參數可以是視窗清單中的 handle、標題包含的文字，或省略以選最前面有標題的視窗。
只會選到該桌面上的視窗，所以任何輸入都到不了使用者自己的視窗。

動作檔
------

.. code-block:: json

    [
      ["AC_background_desktop_open", {"name": "notes-test"}],
      ["AC_background_desktop_launch", {"session": "notes-test", "argv": ["notepad.exe"]}],
      ["AC_background_desktop_type", {"session": "notes-test", "text": "typed unseen"}],
      ["AC_background_desktop_capture", {"session": "notes-test", "file_path": "notes.png"}],
      ["AC_background_desktop_close", {"session": "notes-test"}]
    ]

指令有 ``AC_background_desktop_open``、``_close``、``_list``、``_launch``、``_windows``、
``_capture``、``_click``、``_type``、``_key`` 與 ``_controls``。Script Builder 把它們列在
**Background Desktop** 分類下。

MCP
---

同樣的十個操作也是 MCP 工具，名稱為 ``ac_background_desktop_*``。
``ac_background_desktop_capture`` 以影像區塊回傳畫面、以文字回傳資訊，畫面空白時會提示改讀控制項。
啟動、點擊、輸入、按鍵與關閉都標為破壞性操作，會確認這類呼叫的客戶端會先詢問。

GUI
---

**背景桌面** 分頁（自動化引擎）持有一個桌面。它的「操作」選單可以開啟與關閉桌面、啟動分頁中輸入的命令列、
重新整理視窗清單、擷取選取的視窗、讀取控制項，以及輸入分頁中的文字或按下分頁中的按鍵。
點擊畫面就會在視窗的那個位置點一下。關閉分頁會一併關閉它的桌面。
