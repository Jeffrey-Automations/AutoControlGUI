背景桌面（Windows 與 Linux）
============================

背景桌面讓 AI agent 手動測試應用程式，同時電腦前的人照常工作。AutoControl 在那裡啟動程式、
看得到它的視窗，並用視窗訊息與 UI Automation 操作它們；不會用到使用者的游標與鍵盤焦點。

不需要虛擬機、Windows 沙箱或第二個工作階段，Windows 家用版也能用；Linux 上透過 Xvfb 運作（見下方「在 Linux 上」）。
其他平台上 ``background_desktop_support()`` 會說明為什麼不能用。

兩種模式
--------

**hidden（預設）。** ``CreateDesktopW`` 在互動式視窗站裡建立第二個桌面，程式透過
``STARTUPINFO.lpDesktop`` 在上面啟動。沒有人在看它，所以那裡的任何東西都碰不到使用者：
完全不碰使用者的畫面，也不會拿走焦點。但 Windows 只合成螢幕上的那個桌面：
Win32、WinForms、Tk 視窗可以正常擷取，透過自己的 GPU 表面繪製的視窗（Qt、Chromium、Electron、
遊戲）在那裡沒有畫面，擷取結果是空白。請改讀它的控制項（這些工具組都會回應），或改用 ``offscreen``。

**offscreen。** 給以 GPU 繪製的應用程式，所有視窗都擷取得到。程式跑在使用者自己的桌面上，
畫面因此存在，而它的視窗被移到看不到的地方：

* 程式以最小化、不啟用的狀態啟動，第一個視窗在移動期間套上空的視窗區域，
  直接還原到所有螢幕右緣之外的位置：從來不會畫到螢幕上。視窗事件 hook 會把它在螢幕上建立、
  或移進螢幕的任何視窗移出去，每秒五次的巡檢會抓到沒有事件通知的視窗。
* 它的視窗若拿走前景，前景會立刻還給使用者原本的視窗，之後兩秒內持續檢查。
* 它的視窗不會出現在工作列上。
* session 開著時，螢幕不會自動關閉。螢幕關閉時 Windows 不合成任何東西，以 GPU 繪製的視窗擷取會是空白。
  ``screen_state()`` 會說明原因（``display``：on、off 或 dimmed；``session_locked`` 取自工作階段自己的鎖定旗標），
  offscreen 的擷取結果也以 ``screen`` 附上。以 ``wake_display=True`` 開啟時，會用一個不移動游標的滑鼠事件
  把關閉的螢幕打開；使用者的桌面會因此顯示出來，所以預設不開。
* 使用者的工作階段鎖定時（實際鎖定這台電腦量測）：視窗保留鎖定前的畫面，但 GPU 程式在鎖定期間畫的新畫面
  不會送到（會動的 OpenGL 視窗擷取為黑色，螢幕是開著的）。其他都照常：兩種模式下輸入文字、點擊、按鍵、
  控制項、``set_text`` 與 ``invoke`` 都送到了程式，透過 DevTools 操作的瀏覽器與 Electron App 畫面也照常。

在 Windows 11 上用另一個行程監看的實測：有 OpenGL 區域的 Qt 視窗從未畫到螢幕上、也從未拿著前景。
以 ``chromium=True`` 啟動、透過 DevTools（見下文）操作的 Edge，在兩種模式下都從未出現在螢幕上、也從未拿走前景。

兩種模式中啟動的一切都收進 job object，關閉 session 會連同子程序一起結束；
所有碰到視窗的呼叫都由同一條執行緒以實體像素執行。

觀看與操作
----------

* **畫面**\ 來自 ``PrintWindow``。絕不以 ``BitBlt`` 複製視窗的 DC：在沒有顯示的桌面上，
  那會讀到使用者真正的螢幕。``blank`` 表示客戶區只有一種顏色。
* **控制項**\ 透過 UI Automation 讀取：角色、名稱、值、是否啟用，以及在畫面座標中的矩形與中心點。
* **點擊、文字與按鍵**\ 以訊息投遞給視窗：點擊位置的滑鼠移動與按鍵、文字用 ``WM_CHAR``、
  具名按鍵用 ``WM_KEYDOWN``／``WM_KEYUP``。絕不使用 ``SendInput``：它只會送到使用者正在看的桌面。
  文字與按鍵送到持有鍵盤焦點的控制項；從未啟用過的視窗（offscreen）沒有焦點，
  所以送到上一次點擊的位置，並先告訴它已取得焦點。
* **組合鍵**\ （``ctrl+s``、``alt+f4``、``ctrl+shift+tab`` 等）把修飾鍵按在程式自己的鍵盤狀態裡：
  這條執行緒的輸入狀態接到程式的輸入狀態上（``AttachThreadInput``），只在程式處理組合鍵時把鍵標成按下
  （``SetKeyboardState``），不碰使用者實際打字的鍵盤。之前投遞給程式的訊息會先處理完，
  所以剛輸入的文字不會被當成按著 Ctrl：送出與投遞數量相同的空訊息，因為程式每取一則訊息就會先處理一則送來的訊息。
* **set_text** 與 **invoke** 改用 UI Automation：在畫面上的某一點設定輸入框的值，
  或按下按鈕、切換核取方塊、選取項目。不輸入也不點擊，所以在輸入無效的地方也能用
  （Chromium 網頁只在視窗有焦點時接受投遞的按鍵），點擊時會自己啟用的程式也會留在背景。
* **Chromium 瀏覽器**\ （Chrome、Edge、Chromium）以 ``chromium=True`` 啟動時，透過它們的 DevTools
  協定操作，不需要 offscreen 模式，也不需要使用者的螢幕：

  - 未指定 ``--user-data-dir`` 時使用自己的設定檔（關閉時刪除）；否則使用者已開著的瀏覽器會接走請求，
    在使用者的螢幕上顯示出來。
  - 啟動時沒有視窗（``--no-startup-window``），給它的網頁之後透過 DevTools 在背景建立的視窗中開啟，
    所以連啟動時都不會拿走鍵盤焦點。
  - 在這些視窗裡，網頁範圍內的點擊、文字與按鍵透過 DevTools 直接送給網頁（網頁被告知它有焦點）：
    沒有任何視窗被點擊、啟用或取得焦點。那裡的 ``set_text`` 與 ``invoke`` 會點擊該位置，
    設定文字時再全選並插入新文字。點在瀏覽器自己的工具列上，仍是投遞的點擊。
  - 擷取結果的網頁範圍是瀏覽器自己的合成器畫出的網頁，所以在隱藏桌面、螢幕關閉或工作階段鎖定時，
    瀏覽器都有完整的畫面。
  - DevTools 在 ``127.0.0.1`` 上以隨機埠聆聽，埠號寫在設定檔的 ``DevToolsActivePort``；
    session 開著時，同一台電腦上的其他程式也可以連上它，就像任何除錯埠一樣。瀏覽器唯一的設定檔是這個
    session 自己的。改用管道而不用埠行不通：瀏覽器啟動時會以新行程重新啟動自己，管道留在舊行程。
  - 網頁也會開放給 UI Automation，沒有被顯示時仍持續繪製。

* **Electron App**\ （VS Code、Discord、GitHub Desktop 等）以 ``electron=True`` 啟動時，同樣透過 DevTools 操作：
  自己的 DevTools 埠與自己的設定檔（只允許單一執行個體的 App，否則會把這次啟動交給使用者已開著的那一個），
  之後網頁的輸入與畫面都和上面一樣。App 會自己開視窗，所以不以無視窗方式啟動；請用 hidden 模式，
  在那裡它從不出現在螢幕上：offscreen 模式下 Electron 視窗會自己決定位置並顯示，啟動時可能短暫被看到。
  已用最小的 Electron 37 App 驗證：透過 DevTools 輸入文字、按 Enter 與 ``ctrl+s``，擷取到 WebGL 畫布，
  兩種模式都沒有拿走焦點。

在 Linux 上
-----------

Linux 上的 session 是一個專屬的 Xvfb 顯示器（在那裡 ``BackgroundDesktop()`` 會建立 ``XvfbDesktop``）。
Xvfb 是把畫面畫在記憶體裡的 X 伺服器：

* 在 session 中啟動的程式會拿到它的 ``DISPLAY``，即使在 Wayland 桌面上也被要求使用 X11
  （``GDK_BACKEND``、``QT_QPA_PLATFORM``、``SDL_VIDEODRIVER``、Chromium 的 ``--ozone-platform``），
  所以視窗開在那裡。每個程式都在自己的行程群組中啟動；關閉 session 會結束這些群組與伺服器。
* 軟體 OpenGL 也畫在同一塊記憶體裡，所以以 GPU 繪製的程式也有畫面：Linux 沒有 offscreen 模式，
  ``mode`` 必須是 ``hidden``。
* 畫面來自 X 伺服器（``GetImage``；會先把視窗提到最上層，因為 X 不保留被遮住部分的畫面）。
  點擊、文字與按鍵來自它的 XTEST 擴充：是這個顯示器自己的指標與鍵盤，從來不是使用者的。
  鍵盤對照表沒有的字元，會暫時把一個空的鍵碼設成它的 keysym 來輸入（和 ``xdotool`` 的做法一樣）。
  組合鍵在那裡按住真正的修飾鍵。
* 這個顯示器只接受持有隨機 cookie 的用戶端，cookie 寫在只有使用者能讀的檔案裡（``-auth``），
  也不聆聽任何 TCP 埠，所以同一台電腦上的其他程式看不到它、也無法對它輸入。
* 控制項透過 AT-SPI 讀取與操作，而且只限行程屬於 session 所啟動之行程群組的應用程式；
  矩形是畫面座標（每個控制項在視窗中的位置減去框架的位置，因為 GTK 4 不提供螢幕座標）。
  GTK 程式由 ``GTK_MODULES`` 接上，Qt 由 ``QT_LINUX_ACCESSIBILITY_ALWAYS_ON`` 接上。
  控制項需要無障礙匯流排（使用者 D-Bus session 上的 ``at-spi2-core``）；畫面與輸入不需要。
* 需要 ``Xvfb`` 程式（Debian、Ubuntu：``xvfb``）與 python-Xlib。

已在 Debian 容器中驗證：python-Xlib 程式的畫面、點擊、輸入與 ``ctrl+s``；沒有 cookie 的用戶端被拒絕；
``glxgears`` 連同 OpenGL 畫面一起擷取；zenity（GTK 4）透過 AT-SPI 讀取、設定輸入框並觸發 OK 按鈕。

限制
----

* **有些工具組忽略點擊。** Tk 的按鈕對投遞的點擊與 UI Automation 的 invoke 都沒有反應：
  請用 ``tab`` 移動焦點再按 ``space``，或用它綁定的快捷鍵。
* **鎖定的工作階段**\ 中，GPU 程式（透過 DevTools 的瀏覽器與 Electron 除外）在使用者解鎖前不會有新畫面；
  輸入與控制項照常運作。這時只有注入程式碼到該程式裡才能讀到它的畫面，本函式庫不這樣做。
* 堅持使用使用者正在看的桌面的程式（自己呼叫 ``SendInput`` 或擷取螢幕）在 hidden 模式下無法運作。
* macOS 沒有背景桌面。

在 Python 中使用
----------------

.. code-block:: python

    import je_auto_control as ac

    with ac.BackgroundDesktop(mode="offscreen") as desk:
        desk.launch(["my_qt_app.exe"])
        window = desk.windows()[0]["window"]          # 等視窗出現
        picture = desk.capture(window)                 # picture.image 是 Pillow 影像
        controls = desk.controls(window)
        field = next(c for c in controls if c["role"] == "edit")
        desk.set_text(window, *field["center"], "hello")
        button = next(c for c in controls if c["role"] == "button")
        desk.invoke(window, *button["center"])         # 或 desk.click(...)：畫面座標

session 函式讓桌面在多次呼叫之間保持開啟，以 ``session`` 命名：
``open_background_desktop(name=None, mode="hidden")``、``background_launch``、
``background_windows``、``background_capture``、``background_click``、``background_type``、
``background_press_key``、``background_set_text``、``background_invoke``、``background_controls``、
``list_background_desktops`` 與 ``close_background_desktop``。直譯器結束時仍開著的桌面會在那時關閉。

``window`` 參數可以是視窗清單中的 handle、標題包含的文字，或省略以選最前面有標題的視窗。
只會選到該 session 的視窗（它的桌面，或 offscreen 模式下它的程式），所以任何輸入都到不了使用者自己的視窗。

動作檔
------

.. code-block:: json

    [
      ["AC_background_desktop_open", {"name": "notes-test", "mode": "offscreen"}],
      ["AC_background_desktop_launch", {"session": "notes-test", "argv": ["notepad.exe"]}],
      ["AC_background_desktop_type", {"session": "notes-test", "text": "typed unseen"}],
      ["AC_background_desktop_capture", {"session": "notes-test", "file_path": "notes.png"}],
      ["AC_background_desktop_close", {"session": "notes-test"}]
    ]

指令有 ``AC_background_desktop_open``、``_close``、``_list``、``_launch``、``_windows``、
``_capture``、``_click``、``_type``、``_key``、``_set_text``、``_invoke`` 與 ``_controls``。
Script Builder 把它們列在 **Background Desktop** 分類下。

MCP
---

同樣的十二個操作也是 MCP 工具，名稱為 ``ac_background_desktop_*``。
``ac_background_desktop_capture`` 以影像區塊回傳畫面、以文字回傳資訊，畫面空白時會附上提示。
啟動、點擊、輸入、按鍵、設定文字、觸發與關閉都標為破壞性操作，會確認這類呼叫的客戶端會先詢問。

GUI
---

**背景桌面**\ 分頁（自動化引擎）持有一個桌面，以分頁中選的模式開啟。它的「操作」選單可以開啟與關閉桌面、
啟動分頁中輸入的命令列（勾選 Chromium 時加上它需要的參數）、重新整理視窗清單、擷取選取的視窗、
讀取控制項、輸入分頁中的文字或按下分頁中的按鍵，以及對清單中選取的控制項設定文字或觸發它。
點擊畫面就會在視窗的那個位置點一下。關閉分頁會一併關閉它的桌面。
