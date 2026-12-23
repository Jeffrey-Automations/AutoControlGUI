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
Win32、WinForms、Tk 視窗可以正常擷取，透過自己的 GPU 表面繪製的視窗在那裡沒有畫面。
以 OpenGL、Direct3D 9 到 12 或 Vulkan 繪製的程式，這時改從程式內部取得畫面（見下方「從程式內部取得畫面」）；
仍然擷取為空白的視窗，請改讀它的控制項（這些工具組都會回應），或改用 ``offscreen``。
以 GDI 繪製的視窗（包括 Qt Widgets）照常擷取得到。

**offscreen。** 給以 GPU 繪製的應用程式，所有視窗都擷取得到。程式跑在使用者自己的桌面上，
畫面因此存在，而它的視窗被移到看不到的地方：

* 程式以最小化、不啟用的狀態啟動，第一個視窗在移動期間套上空的視窗區域，
  直接還原到所有螢幕右緣之外的位置：從來不會畫到螢幕上。視窗事件 hook 會把它在螢幕上建立、
  或移進螢幕的任何視窗移出去，每秒五次的巡檢會抓到沒有事件通知的視窗。
  視窗有了真正的大小與位置之後才會列出來。虛擬環境的 ``python.exe`` 是個啟動器，不會把啟動方式傳給子行程，
  所以改為直接啟動基底直譯器並告訴它屬於哪個虛擬環境，做法與 ``multiprocessing`` 相同。
* 它的視窗若拿走前景，前景會立刻還給使用者原本的視窗，之後兩秒內持續檢查。同時開多個 offscreen session 時，
  不論在同一個或不同行程，都分得出哪些是彼此的程式、哪些是使用者的視窗：實測兩個 session 的程式每秒各搶八次前景，
  最久只拿到 45 毫秒。
* 它的視窗不會出現在工作列上。
* session 開著時，螢幕不會自動關閉。螢幕關閉時 Windows 不合成任何東西，以 GPU 繪製的視窗擷取會是空白，除非是從程式內部取得畫面（見下文）。
  ``screen_state()`` 會說明原因（``display``：on、off 或 dimmed；``session_locked`` 取自工作階段自己的鎖定旗標），
  offscreen 的擷取結果也以 ``screen`` 附上。以 ``wake_display=True`` 開啟時，會用一個不移動游標的滑鼠事件
  把關閉的螢幕打開；使用者的桌面會因此顯示出來，所以預設不開。
* 使用者的工作階段鎖定時（實際鎖定這台電腦量測）：程式照常繪製（OpenGL 迴圈在鎖定期間畫的每一格都讀回得到），
  鎖定前就存在的視窗也持續擷取得到新畫面。鎖定期間才建立的視窗不會被合成，擷取為空白；
  若它以 GPU 繪製，就改從程式內部取得畫面（見下文）。兩種模式下輸入文字、點擊、按鍵、
  控制項、``set_text`` 與 ``invoke`` 都送到了程式，透過 DevTools 操作的瀏覽器與 Electron App 畫面也照常。

在 Windows 11 上用另一個行程監看的實測：有 OpenGL 區域的 Qt 視窗從未畫到螢幕上、也從未拿著前景。
以 ``chromium=True`` 啟動、透過 DevTools（見下文）操作的 Edge，在兩種模式下都從未出現在螢幕上、也從未拿走前景。

兩種模式中啟動的一切都收進 job object，關閉 session 會連同子程序一起結束；
所有碰到視窗的呼叫都由同一條執行緒以實體像素執行。

觀看與操作
----------

* **畫面**\ 來自 ``PrintWindow``。絕不以 ``BitBlt`` 複製視窗的 DC：在沒有顯示的桌面上，
  那會讀到使用者真正的螢幕。``blank`` 表示客戶區只有一種顏色。Windows 會縮放的程式
  （沒有宣告每台螢幕 DPI 感知、而螢幕縮放大於 100%）以自己較小的尺寸繪製：
  擷取時以它自己的 DPI 感知請它繪製，再把畫面放大到它實際佔的像素，點擊也換算成它自己的座標投遞，
  所以每個程式的畫面與點擊都是實體像素。
* **控制項**\ 透過 UI Automation 讀取：角色、名稱、值、是否啟用，以及在畫面座標中的矩形與中心點。
* **點擊、文字與按鍵**\ 以訊息投遞給視窗：點擊位置的滑鼠移動與按鍵、文字用 ``WM_CHAR``、
  具名按鍵用 ``WM_KEYDOWN``／``WM_KEYUP``。絕不使用 ``SendInput``：它只會送到使用者正在看的桌面。
  文字與按鍵送到持有鍵盤焦點的控制項；從未啟用過的視窗（offscreen）沒有焦點，
  所以送到上一次點擊的位置，並先告訴它已取得焦點。
* **組合鍵**\ （``ctrl+s``、``alt+f4``、``ctrl+shift+tab`` 等）把修飾鍵按在程式自己的鍵盤狀態裡：
  這條執行緒的輸入狀態接到程式的輸入狀態上（``AttachThreadInput``），只在程式處理組合鍵時把鍵標成按下
  （``SetKeyboardState``），不碰使用者實際打字的鍵盤。之前投遞給程式的訊息會先處理完，
  所以剛輸入的文字不會被當成按著 Ctrl：送出與投遞數量相同的空訊息，因為程式每取一則訊息就會先處理一則送來的訊息。
* **點擊的滑鼠鍵**\ 也以同樣方式，在程式處理按下訊息時標成按著，放開訊息之前放掉：讀滑鼠鍵狀態而不讀訊息的工具組
  （Tk 以 ``GetKeyState`` 產生 ButtonPress）因此看得到按下與放開，投遞的點擊按得動 Tk 的按鈕。
* **彈出選單。** 背景桌面上真正的游標不在任何視窗上，所以要求在滑鼠離開時通知它的視窗（\ ``TrackMouseEvent``\ ）
  會立刻收到「已離開」。Qt 在按下時就提出這個要求，``QMenu`` 若在放開前收到這個離開，就會忘了剛才按住的項目，
  放開時只把選單關掉。所以點擊在按下與放開之間，會先投遞一個偏一個像素、按鍵仍按著的移動，並和放開訊息一起排進佇列：
  這個移動讓指標回到項目上，它再引發的離開通知則排在放開之後。``QMenu.exec()`` 或工具按鈕下拉開出的 Qt 彈出選單，
  投遞的點擊點下項目就會執行它的動作。
* **標題列與視窗框。** 點擊先由視窗自己做命中測試（\ ``WM_NCHITTEST``\ ）。落在工作區就照上面的方式點；
  標題列的按鈕改送它代表的系統命令（\ ``WM_SYSCOMMAND``\ ：``SC_CLOSE``、``SC_MINIMIZE``、``SC_MAXIMIZE``
  或 ``SC_RESTORE``），所以點標題列的 X 會像使用者要求關閉一樣關掉視窗；在標題列上連按兩下會最大化或還原，
  在系統選單圖示上連按兩下會關閉。工作區外的選單列或捲軸收到非工作區的按鍵訊息（\ ``WM_NCLBUTTONDOWN``／``UP``
  帶命中碼）。在標題列或可拖曳的邊框上單按什麼都不按，也不投遞（沒有真的滑鼠可跟，它只會開始移動或調整大小）。
  結果會寫出點到的 ``area`` 與送出的 ``command``。
* **Qt 的快捷鍵**\ （``QShortcut`` 與 ``QAction`` 預設的 ``Qt::WindowShortcut``，Qt 只對自己的作用中視窗處理）
  對投遞的按鍵會觸發：在桌面上啟動的 Qt 視窗在自己的程式裡是作用中的；程式的另一個視窗關閉、讓它沒有作用中視窗時，
  按鍵前投遞的 ``WM_SETFOCUS`` 會讓 Qt 重新把視窗當成作用中。實測過 Ctrl、Alt、Shift 組合鍵、功能鍵、
  Escape、空白鍵與數字鍵，兩種模式都一樣。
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

從程式內部取得畫面
------------------

Windows 不合成的視窗（隱藏桌面上的所有視窗、鎖定期間才建立的視窗、螢幕關閉時的所有視窗）沒有畫面可以複製，
但程式其實照常在繪製。這時 AutoControl 在程式把畫面交給 Windows 之前，從程式內部讀取：

* **OpenGL**：包住 ``SwapBuffers`` 與 ``wglSwapBuffers``，以 ``glReadPixels`` 讀取後緩衝區；
  讀完後還原程式原本的讀取 framebuffer、pixel pack buffer 與 pack 狀態。
* **Direct3D 9**：包住 ``IDirect3DDevice9::Present``、``IDirect3DDevice9Ex::PresentEx`` 與
  ``IDirect3DSwapChain9::Present``；多重取樣的後緩衝區先解析到一般的 render target（``StretchRect``），
  再複製到系統記憶體（``GetRenderTargetData``）。一般的 Direct3D 9 裝置遵循舊的「裝置遺失」規則：
  桌面沒有顯示時（隱藏桌面、工作階段鎖定），核心回報桌面已切換，``CreateDevice`` 失敗，每次 ``Present`` 都會遺失裝置。
  這時 ``Direct3DCreate9`` 改回傳 ``Direct3DCreate9Ex`` 物件，它建出的是到哪裡都能執行的 9Ex 裝置；
  9Ex 裝置與一般裝置不同的地方，都調整成一般裝置的樣子：MANAGED 的材質、立體材質、立方體材質改在 DEFAULT pool
  以 ``D3DUSAGE_DYNAMIC`` 建立（仍可鎖定），MANAGED 的頂點與索引緩衝區改在 DEFAULT pool 建立，
  ``S_PRESENT_OCCLUDED`` 改回傳 ``S_OK``。``Direct3DCreate9`` 在 d3d9.dll 載入時就包住，程式還來不及呼叫。
  桌面有顯示的程式完全不受影響。
* **Direct3D 11**：包住 DXGI swap chain 的 ``Present`` 與 ``Present1``，經由 staging texture 複製後緩衝區
  （flip 與 blit 兩種 swap chain）。
* **Direct3D 12**：同樣的包裝把當下的後緩衝區複製到 readback buffer。複製在程式自己的 direct queue 上執行
  （最近一次執行 ``ExecuteCommandLists`` 的那條，這個函式也被包住），所以排在程式畫完之後；以 fence 等待完成。
* **Vulkan**：程式透過向 loader 要來的函式指標呼叫驅動程式，包裝攔不到，所以改用 AutoControl 自己的 Vulkan layer
  （``VK_LAYER_AUTOCONTROL_frame_hook``）在 ``vkQueuePresentKHR`` 回應同樣的請求。它在 surface 允許時為
  swap chain 的影像加上 ``TRANSFER_SRC`` 用途，在程式 present 所等的 semaphore 之後，於同一條 queue
  把要 present 的影像複製到主機可讀的緩衝區，再改用複製完成時發出的 semaphore 去 present。

**HDR。** 超過 8 位元的後緩衝區在程式內部轉成 8 位元 sRGB：10 位元 SDR 取每個色版的高 8 位元；
HDR10（PQ、BT.2020）解碼成光線、轉成 BT.709，SDR 白色訂在 203 nits（ITU-R BT.2408），高光柔和地收進白色；
16 位元浮點（scRGB）是線性光線，同樣處理。swap chain 的色彩空間取程式設定的（包住 ``SetColorSpace1``；
Vulkan 取 ``imageColorSpace``），沒有的話，Direct3D 取它所在螢幕當下的色彩空間。

**32 位元程式**\ 使用為它們建置的程式庫（``ac_frame_hook_x86.dll``、``ac_vk_layer_x86.dll``）。
64 位元的 Python 透過該程式自己的 ``LoadLibraryW`` 載入，位址從 32 位元 kernel32 的匯出表讀出。
暫停中剛建立的 32 位元程式還沒有 kernel32，只有 32 位元的 ntdll（從它的映像對應中找出）：
先在那個 ntdll 的 ``RtlExitUserThread`` 執行一條它自己的執行緒，啟動整個程序後結束，
再於程式自己的執行緒仍暫停時載入程式庫。

**載入時機。** session 啟動的程式在執行自己的第一行之前就載入程式庫：64 位元程式仍在暫停時，
由它自己的一條執行緒載入（這條執行緒也會啟動整個程序，所以程式的靜態匯入都已就位），設定好之後才讓程式繼續，
最多等五秒；32 位元程式在依上述方式啟動程序後同樣處理。所以程式一開始告訴 swap chain 的事，包括 HDR10 色彩空間，
都看得到。程式庫不會替程式載入任何 GPU 模組：每個 API 在它的模組出現時才包住，依 loader 的通知
（``LdrRegisterDllNotification``）。session 的 job 裡其他程式（它啟動的程式的子程序）在擷取結果空白時才載入。
透過 DevTools 擷取的 Chromium 瀏覽器與 Electron App 不載入。

**Vulkan layer** 是 explicit layer，只有被指名的地方才會載入：session 啟動的每個程式都拿到指名它的環境變數
（``VK_LOADER_LAYERS_ENABLE``、``VK_INSTANCE_LAYERS``）以及它的位置（``VK_ADD_LAYER_PATH``）；
``ac_vk_layer_x64.json`` 與 ``ac_vk_layer_x86.json`` 兩份 manifest 讓各個 loader 取用自己架構的程式庫
（``library_arch``）。不在電腦上註冊任何東西，除非 session 以系統管理員身分執行：loader 在提權的程式裡會忽略
環境變數指定的 layer 路徑（session 啟動的程式只有在它的 Python 提權時才會提權），這時 session 持有期間會把
manifest 登錄在 ``HKLM\SOFTWARE\Khronos\Vulkan\ExplicitLayers``\ （32 位元的登錄在 32 位元檢視），
這個程序最後一個 session 關閉時，移除它自己加上的項目。

**函式的包裝方式**\ （``native/ac_hook.h``）。x86 與 x64 使用 inline hook（MinHook，原封不動收錄，附 BSD 授權），
所以用 ``GetProcAddress`` 查函式位址的程式也攔得到。MinHook 不支援 ARM64，所以 ARM64 程式庫建立在不修改程式碼的
可攜後端上（``ac_hook_portable.c``）：替換虛擬函式表的欄位（程式建立的每一類裝置、swap chain、queue 的表），
並在每個模組的匯入表（模組載入時再補）以及 ``GetProcAddress`` 的回傳值中換成包裝函式。原生 ARM64 程式取得
``ac_frame_hook_arm64.dll``，以及 ``native/arm64/`` 裡的 ARM64 Vulkan layer（x64 與 ARM64 程式的 loader 都讀
``library_arch`` 為 "64" 的 manifest，所以 session 依程式執行檔的架構指定資料夾）。程式的架構和這個 Python
不同時，``LoadLibraryW`` 與 ``RtlExitUserThread`` 從程式自己記憶體中的 kernel32 與 ntdll 匯出表讀出：32 位元程式
的這些檔案在 x64 Windows 上來自 ``SysWOW64``，在 ARM64 Windows 上來自 ``SyChpe32``。

**以最小化啟動的視窗**\ （offscreen 模式讓每個程式以最小化啟動，避免閃現在螢幕上）在 OpenGL 為它建立繪圖表面前，
先還原到停放位置：包住 ``SetPixelFormat`` 與 ``wglCreateContext``，停放位置由 session 告訴程式庫。
有些 OpenGL 驅動（實測：AMD）以當下的視窗大小建立繪圖表面，最小化視窗的 0 × 0 就一直不變；
這類程式之前在 offscreen 模式下什麼都畫不出來。
只有被要求時才複製一格畫面，其他時候程式沒有額外負擔；等待畫面期間會請視窗重畫
（只在被要求時才繪製的程式，例如 Qt，否則永遠不會交換緩衝區）。
請求與畫面經由只有這位使用者的程序能開啟的 section（``Local\AutoControlFrameHook_<pid>``）傳遞；
section 只保留位址，寫入畫面時才提交所需的分頁。

使用時機：擷取結果是空白，或在隱藏桌面上、程式已載入 GPU API（Windows 在那裡把這類視窗畫成白色）。
一秒內沒有畫出新畫面的視窗，之後就照原本方式擷取。只會載入 session 自己 job 裡的程式，
絕不載入使用者自己執行的程式。``AUTOCONTROL_NO_FRAME_HOOK=1`` 可全部關閉。

實測（64 位元與 32 位元，隱藏桌面與 offscreen 模式）：OpenGL（包括透過 ``ctypes`` 繪製、沒有可改寫匯入表的程式，
以及有 OpenGL 區域的 Qt 視窗）；Direct3D 9 與 9Ex，含多重取樣，以及在隱藏桌面上使用 MANAGED 材質的一般 Direct3D 9 程式；Direct3D 11 的 flip 與 blit swap chain、
``Present`` 與 ``Present1``、10 位元、HDR10 與 16 位元浮點後緩衝區；Direct3D 12；Vulkan，含 10 位元，
函式取自 ``vkGetDeviceProcAddr``。每一個都擷取到程式畫的顏色，螢幕開著時每次 0.1 到 0.2 秒
（擷取要等程式 present 下一格；螢幕關閉時 Windows 把測試程式放慢到約 0.7 秒 present 一次）。
Vulkan 的 HDR10 與 16 位元浮點 swap chain 是在測試時暫時開啟 Windows HDR 後實測的（否則 surface 不提供 HDR 格式）。
也以系統管理員身分實際跑過：session 開著時 layer 登錄在 HKLM（兩種檢視），關閉後移除，
提權的 64 與 32 位元 Vulkan 程式都經由它擷取到畫面。

在 ARM64 Windows 上，所有程式都使用可攜後端，它只改寫表格中的項目，不改寫程式碼：原生程式使用 ARM64 程式庫，
由 Windows 模擬執行的 x64 與 x86 程式使用 ``native/emulated/`` 裡的程式庫。後兩者也在 x64 電腦上實測過
（``AUTOCONTROL_FRAME_HOOK_DIR`` 指定的資料夾裡的程式庫會優先使用）：上述所有情況在兩種模式下都擷取到正確顏色。
CI 在 ARM64 電腦上執行原生與 32 位元程式。

程式庫由 ``python scripts/build_frame_hook.py`` 用 MSVC 建置（``native/ac_frame_hook.c``、``ac_frame_d3d9.c``、
``ac_frame_d3d9ex.c``、``ac_frame_convert.c``、``ac_hook_minhook.c`` 或 ``ac_hook_portable.c`` 與 ``ac_vk_layer.c``；
x64、x86，以及裝有 Visual Studio ARM64 建置工具時的 ARM64），隨套件發佈；所需的 Vulkan 標頭檔
（Khronos，Apache-2.0 或 MIT）收錄在 ``native/vulkan/``。

限制
----

* **投遞的輸入做得到什麼。** 兩種模式都實測過：點擊 Win32、WinForms、Tk 與 Qt 的控制項；標題列的按鈕與在標題列上連按兩下；
  工作區外的選單列與捲軸；Qt 彈出選單的項目；文字、具名按鍵與組合鍵，包括 Qt 的視窗快捷鍵。
  做不到的：拖曳標題列移動視窗、拖曳邊框調整大小（在那裡單按什麼都不投遞）；懸停、拖放與滾輪
  （session 的輸入只有點擊、文字、按鍵、``set_text`` 與 ``invoke``）；以及不讀訊息、改讀真正游標位置
  （\ ``GetCursorPos``\ ）的程式。
* **Tk 的 UI Automation invoke。** Tk 的按鈕沒有能按下它的 invoke 模式：請直接點擊它。
* **Windows 內建的軟體 OpenGL**\ （``GDI Generic``：沒有 GPU 驅動的電腦，例如 CI 執行機）只畫視窗在螢幕上的部分，
  所以停放在螢幕外的 OpenGL 視窗一直是黑的，從程式內部讀到的也是；這種情況請改用 hidden 模式，那裡擷取得到。
* **在 ARM64 Windows 上**\ ，可攜後端攔不到在程式庫載入前就保存了函式位址的呼叫者；session 啟動的程式會在執行前就載入程式庫。
  以系統管理員身分同時執行 x64 與 ARM64 Vulkan 程式的 session，會把兩份 manifest 登錄在同一個登錄檢視，
  loader 可能取到另一份。
* **防毒軟體**\ 可能不允許把程式庫載入其他程序；若是如此，請以 ``AUTOCONTROL_NO_FRAME_HOOK=1`` 關閉。
* 堅持使用使用者正在看的桌面的程式（自己呼叫 ``SendInput`` 或擷取螢幕）在 hidden 模式下無法運作。
* macOS 沒有背景桌面。

回歸測試
--------

``run_background_regression``\ （\ ``AC_background_regression`` 指令、``ac_background_regression``
MCP 工具，或分頁「操作」選單裡的「從規格檔執行回歸測試」）在自己開的背景桌面上跑完一整輪測試，完全不碰使用者的桌面：

1. 以規格指定的模式開啟桌面，在上面啟動待測程式；
2. 整輪都從那個桌面錄下程式的視窗（合成一張畫面，見下文「程式的視窗」），依實際時間寫成 ``recording.mp4``，每一步完成時在影片上標記；
3. 由 agent 操作程式：可以是模型（拿到目標與程式的每張畫面），也可以是寫好的 ``decisions``；或是重播先前某次執行寫下的 trajectory。agent 只拿得到背景桌面的視窗工具
   （看畫面、讀控制項、點擊、打字、按鍵、設定文字、觸發），而且綁定在這次的桌面與程式的視窗上；
   開桌面、啟動程式和其他所有指令一律拒絕，記成那一步的錯誤；
4. 檢查這一輪：agent 說目標已達成（見下文「agent 的判定」）；影片能完整播放、不是空白（設了 ``min_motion`` 時還要有變化）；
   程式的控制項含有預期的文字；步驟符合 ``trajectory`` rubric（見 ``evaluate_trajectory``）；
   最後的畫面，或每一步之後的畫面，與 baseline 資料夾裡的 golden 相符；有給 ``program_exits`` 時，
   程式在結束時已經關閉（\ ``true``\ ）或仍在執行（\ ``false``\ ）；
   有給 ``state``\ （``{"saved": true}``）時，程式公開的狀態必須是這些值（見「讀取程式自己的狀態」），最多等十秒；
5. 這一輪的資料夾裡有 ``steps.mp4``\ （每一步的畫面加上說明，依成敗標成綠色或紅色）、``trajectory.jsonl``、
   ``step-NN.png``、``final.png``、每張不相符畫面的 ``diff-*.png``，以及 ``report.json``\ （呼叫也會回傳它）；
   最後關閉桌面，在上面啟動的程式一併結束。

.. code-block:: json

    {
      "name": "editor-typing",
      "mode": "hidden",
      "launch": {"argv": ["python", "editor.py"]},
      "window": "My Editor",
      "agent": {"goal": "Type hello into the editor and press Enter",
                "backend": "anthropic", "max_steps": 15},
      "record": {"fps": 4, "max_blank_ratio": 0.2},
      "checks": {"controls_contain": ["hello"],
                 "trajectory": {"required_actions": ["AC_background_desktop_type"]},
                 "baseline": "baseline", "compare": "steps", "tolerance_pct": 1.0,
                 "masks": [[0, 0, 40, 20]]}
    }

寫好的 ``decisions`` 和模型的回答同一個形狀：工具呼叫可以附 ``note``，停止時附上判定。
下面這份規格關閉程式，並要求結束時程式已經關掉：

.. code-block:: json

    {
      "name": "editor-quits",
      "launch": {"argv": ["python", "editor.py"]},
      "window": "My Editor",
      "agent": {"goal": "Quit the editor",
                "decisions": [
                  {"tool": "AC_background_desktop_key", "input": {"key": "ctrl+q"},
                   "note": "the File menu says Ctrl+Q quits"},
                  {"stop": true, "success": true, "message": "the editor closed"}]},
      "checks": {"program_exits": true}
    }

模型預設透過它自己的命令列工具以非互動模式詢問，而不是 API（要用 API 才寫 ``"via": "api"``）：
``"backend": "anthropic"``\ （沒有 ``decisions`` 的 agent 預設就是它）執行 Claude Code（\ ``claude -p``，
畫面以影像區塊送出，不給它任何工具）；``"openai"`` 在唯讀沙箱裡執行 ``codex exec --image``；
``"google"`` 以 plan 模式執行 Google 的 Antigravity CLI（\ ``agy -p``），禁止它執行指令與寫檔，畫面是它以自己的檔案檢視器打開的檔案。每個 CLI 用它自己的登入，
所以要先安裝並登入一次（不在 ``PATH`` 上時以 ``executable`` 指定；``model`` 與 ``timeout_s`` 會一併傳下去）。
每一步執行一次 CLI，給它目標、工具、目前為止的步驟與視窗畫面，模型回一個 JSON 決定；
超過 1280 像素的畫面會先縮小，回答裡的 ``x``／``y`` 再換算回來。CLI 失敗時（沒登入、用量上限、逾時），
這一輪就此結束，``drive`` 檢查會帶上它的訊息，已經做過的步驟仍會錄影並寫進報告。
``"via": "api"`` 則改用 Anthropic 或 OpenAI 的 API 與金鑰。

第一次以 ``update_baseline=true`` 執行時，會把畫面和 trajectory 寫進 baseline 資料夾，而不是拿來比對。
之後把規格裡的 ``agent`` 換成 ``"replay": "baseline/trajectory.jsonl"``，就能不用模型把同樣的步驟再跑一次，
這就是每次改動都該跑的回歸測試；錄製時就被拒絕的步驟，重播時不算失敗。規格檔裡的相對路徑以規格檔所在的資料夾為準；規格裡的每個路徑（baseline、replay、工作資料夾）都必須在規格檔所在的資料夾、目前的工作資料夾或暫存資料夾之內，因為一輪測試會寫入並清空 baseline，而規格也可能來自 MCP 客戶端。
``masks``\ （\ ``[left, top, right, bottom]``）把畫面中會自己變的部分排除在比對之外，例如閃爍的游標或時鐘。

程式的視窗
~~~~~~~~~~

一輪測試跟著它啟動的程式的所有視窗，而不是只跟一個：程式的對話框、選單與附屬視窗都在 agent 看到的畫面與影片裡，輸入也送得到它們。

* **哪些視窗。** 只有這個程式的：Windows 上是這一輪啟動的行程（桌面的 job，\ ``program_windows()``\ ）的視窗，
  Linux 上是這一輪自己的 Xvfb 畫面上的視窗。其他行程的視窗絕不會被拍進畫面或被操作，agent 指名的 ``window``
  也必須是這個程式的。輸入法自己的視窗與最小化的視窗不算在內。
* **主視窗。** 規格的 ``window`` 指的視窗：標題完全相同者優先，否則取第一個標題包含它的（沒有 ``window`` 時取最前面有標題的視窗）。
  它關閉而程式還有別的視窗時，就改跟那個視窗（標題符合規格者優先，否則取最前面有標題的）；``report.json`` 的 ``windows`` 列出跟過的視窗。
* **畫框。** 畫面的範圍是主視窗的矩形，再擴大到把程式的其他視窗在桌面上的位置都包進來。其他視窗都疊在主視窗上時
  （對話框置中在父視窗上；off-screen 模式下每個視窗都停在同一個位置），畫框就是主視窗自己的，``x``／``y`` 與以前一樣是主視窗畫面的座標。
  每個視窗依桌面上的前後順序由後往前貼在它所在的位置，擴大出來的其餘部分是黑色。影片維持第一張畫面的大小：
  大小不同的畫面會保持比例縮放到放得下。
* **輸入送到哪裡。** 在某一點的點擊、``invoke`` 或 ``set_text`` 會送到在那一點顯示的最前面的視窗（tooltip 不接受點擊），
  換算成它自己畫面上的那一點，結果會標明是哪個視窗（\ ``shown_in``\ ）。座標是以 agent 最後看到的那張畫面的畫框來讀的。
  按鍵與打字送到主視窗前面最前方有標題的視窗（開著的對話框），沒有時送到主視窗。``AC_background_desktop_controls``
  列出所有視窗的控制項（最前面的視窗先列），座標是畫面上的像素；``AC_background_desktop_windows`` 會附上每個視窗在畫面中的位置（\ ``in_picture``\ ）。
* **程式關閉。** 程式不再顯示任何視窗後，它的畫面是一張寫著程式的視窗已關閉的深色畫面（影片不把它算成空白），
  每個動作都以這個理由被拒絕並記成那一步的錯誤，這一輪照樣繼續做檢查，所有步驟都保留。
  目標就是關閉程式的情境，用 ``"checks": {"program_exits": true}`` 就能通過：結束時程式已沒有任何視窗，
  而且這一輪啟動的行程都已結束（最多等十秒讓它結束）。``"program_exits": false`` 則要求相反的結果。

agent 的判定
~~~~~~~~~~~~

只有 agent 說目標已達成時，``drive`` 檢查才通過。模型以 ``{"stop": true, "success": true, "message": "..."}`` 結束，
或以 ``"success": false`` 說明為什麼達不到目標；系統提示與 CLI 後端的回答規則都會要求這個欄位，trajectory 的停止紀錄也會記下它（\ ``"success"``\ ）。
模型停止時沒有給 ``success`` 一律算未達成，``drive`` 檢查的說明會寫明原因。API 後端（\ ``"via": "api"``\ ）在模型不呼叫工具而直接回答時停止：
會從回答裡找這個 JSON 物件，``success`` 是 JSON 布林值時就帶上。沒寫 ``success`` 的 ``decisions`` 停止時照舊算通過；
寫了 ``"success": false`` 的則不通過。以程式碼傳入的 backend（\ ``backend=``\ ）依規格的 ``agent.backend`` 套用同樣的規則。
重播則是每一步都沒有新的錯誤就通過。

CLI 後端給模型看的「目前為止的步驟」，座標都是它收到的那張畫面的像素：畫面縮小過時，先前步驟的 ``x``／``y``
與控制項清單的中心點都跟著縮放。最新的一份控制項清單每個控制項一行（角色、名稱、值、中心點），上限 4,000 字元，
其他結果則截在 300 字元；trajectory 與報告保留原始大小的完整結果。Anthropic API 後端（\ ``"via": "api"``\ ）
對它依模型影像上限縮小過的畫面也這樣做：控制項清單以同樣精簡的形式、畫面像素的座標當工具結果回給模型，
重開歷史時的步驟摘要也一樣。OpenAI API 後端送的是原尺寸畫面，所以控制項本來就是畫面像素，同樣改成精簡形式。

每個決定可以帶一段簡短的 ``note``：模型看到了什麼、接下來打算做什麼。CLI 後端的回答規則要求它寫，
因為每一回合都重新執行 CLI，否則模型只看得到先前的工具與結果，看不到自己當時的想法
（載入畫面已經等了多久、數到哪裡、目標的哪一部分已經完成）。agent 迴圈把它記在那一步上
（\ ``AgentStep.note``，最多 500 字元），提示在對應步驟旁顯示最新的八則筆記（每則 300 字元），
trajectory 則記在每一筆的 ``note``。API 後端裡，模型在工具呼叫旁寫的文字就是那一步的筆記：
OpenAI 的對話本來就保留它，Anthropic 後端重開歷史時的摘要也以同樣方式顯示最新的筆記。

在 Python 中使用
----------------

.. code-block:: python

    import je_auto_control as ac

    with ac.BackgroundDesktop(mode="offscreen") as desk:
        desk.launch(["my_qt_app.exe"])
        window = desk.wait_window("My App")["window"]["window"]
        picture = desk.capture(window)                 # picture.image 是 Pillow 影像
        controls = desk.controls(window)
        field = next(c for c in controls if c["role"] == "edit")
        desk.set_text(window, *field["center"], "hello")
        button = next(c for c in controls if c["role"] == "button")
        desk.invoke(window, *button["center"])         # 或 desk.click(...)：畫面座標

session 函式讓桌面在多次呼叫之間保持開啟，以 ``session`` 命名：
``open_background_desktop(name=None, mode="hidden")``、``background_launch``、``background_wait``、``background_state``、
``background_windows``、``background_capture``、``background_click``、``background_type``、
``background_press_key``、``background_paste``、``background_copy``、``background_set_text``、``background_invoke``、``background_controls``、
``list_background_desktops`` 與 ``close_background_desktop``。直譯器結束時仍開著的桌面會在那時關閉。

``window`` 參數可以是視窗清單中的 handle、標題包含的文字，或省略以選最前面有標題的視窗。
只會選到該 session 的視窗（它的桌面，或 offscreen 模式下它的程式），所以任何輸入都到不了使用者自己的視窗。

等待視窗
--------

程式多久才顯示視窗，取決於電腦當時還在忙什麼，所以要等的是視窗，不是秒數。``background_wait``
（``AC_background_desktop_wait``、``BackgroundDesktop.wait_window``）每隔 ``poll`` 秒看一次，直到：

* 視窗出現，而且它的程式會回應訊息，接著送出的操作才會被處理（``window`` 可以是 handle、標題包含的文字，
  或省略代表任何視窗）；
* 加上 ``gone`` 時，這個視窗不再顯示；
* 給了 ``control_text`` 時，視窗裡有控制項的名稱或值包含這段文字；同時加上 ``gone`` 則是不再有這樣的控制項。

它回傳 ``waited``、``window`` 與 ``control``。超過 ``timeout`` 秒（預設 10 秒）會引發
``BackgroundDesktopTimeout``，訊息說明當時顯示了哪些視窗，以及啟動的程式還在執行或怎麼結束的。

讀取程式自己的狀態
------------------

畫面和控制項說的是程式「顯示」了什麼。你能修改的程式，還可以用幾個有名字的欄位直接說出自己的狀態，
等待這些欄位最可靠：

.. code-block:: python

    from je_auto_control import publish_state

    publish_state({"screen": "editor", "saved": True}, schema="my-editor", version=1)

在背景桌面上啟動的每個程式，都能從環境變數找到一小塊共享記憶體（狀態頁），上面的呼叫就是寫到那裡。
用其他方式啟動時沒有狀態頁，呼叫什麼都不做並回傳 ``False``，所以可以一直留在程式裡。
沒有安裝 AutoControl 的程式只要複製一個檔案：Python 用 ``je_auto_control/utils/state_page/publisher.py``
（只用標準函式庫），C 與 C++ 用同一個資料夾的 ``ac_state_page.h``：

.. code-block:: c

    static ac_state_page page;
    ac_state_open(&page, "my-game", 1);
    ac_state_publish(&page, "{\"screen\":\"map\",\"saved\":false}");

``background_state``\ （``AC_background_desktop_state``、``BackgroundDesktop.state``）回傳 ``schema``、``version``、
``revision``、``program``\ （寫入的行程）與 ``fields``。給了 ``expect`` 就等到這些欄位的值和型別都完全相符，
超過 ``timeout`` 秒則引發 ``BackgroundDesktopTimeout``：

.. code-block:: json

    ["AC_background_desktop_state", {"session": "notes-test", "expect": {"saved": true}, "timeout": 20}]

* 讀到的一定是完整的一份狀態：序號與校驗碼能看出還沒寫完的內容，這時會重新讀取。狀態每變一次，``revision``
  就加一，所以 ``revision`` 相同就是同一份狀態。
* 寫入的行程還在執行時，狀態才算數；行程結束後讀取會引發 ``StatePageError``。
* 同一個桌面上有好幾個程式公開狀態時，用 ``program``\ （啟動時回傳的 ``pid``）指定要讀哪一個。
* 最多 64 個欄位，每個是文字、整數、true、false 或 null，合計不超過 64 KiB。不要公開密碼或權杖：
  同一位使用者的其他程式讀得到這塊記憶體。
* 狀態頁是暫存資料夾裡的檔案，只有該使用者能開啟，關閉 session 時會刪除。

寫入程式的指令
--------------

會讀取「控制頁」的程式，可以在雙方同意下不經鍵盤被操作。狀態頁是程式在「說」，控制頁是程式在「聽」：程式自己
開放這塊頁、宣告哪些欄位可被寫、各自的範圍，並只採用符合的欄位——主機從不更改程式的記憶體，只寫到一塊程式自己
選擇去讀的共享頁：

.. code-block:: python

    from je_auto_control import ControlSubscriber, ControlSpec

    control = ControlSubscriber(ControlSpec({"speed": {"type": "int", "min": 0, "max": 10},
                                             "mode": {"type": "text", "choices": ["slow", "fast"]},
                                             "paused": {"type": "bool"}}))
    command = control.read()            # 主機尚未寫入時為 None，之後是最新的完整指令
    if command is not None and command.revision != applied:
        apply(command.fields)           # 這裡只會有 spec 允許的欄位；最終由程式自己決定
        applied = command.revision
    publish_state({"applied": applied, "speed": speed})     # 寫在狀態頁上的回覆

用其他方式啟動時沒有這塊頁，``read`` 永遠回傳 ``None``，所以這段迴圈可以一直留在程式裡。沒有安裝 AutoControl 的
程式只要複製一個檔案：Python 用 ``je_auto_control/utils/state_page/subscriber.py``\ （只用標準函式庫），
C 與 C++ 用同一個資料夾的 ``ac_control_page.h``：

.. code-block:: c

    static ac_control_page control;
    static char text[AC_CONTROL_TEXT];
    ac_control_command command;
    int64_t speed;
    ac_control_open(&control);
    if (ac_control_read(&control, &command, text, sizeof text) && command.revision != applied) {
        if (ac_control_int(text, "speed", 0, 10, &speed))   /* 不在 0 到 10 之間時為 0 */
            set_speed(speed);
        applied = command.revision;
    }

``background_control``\ （``AC_background_desktop_control``、``BackgroundDesktop.control``）把一組指令當成一次投遞寫入，
並回傳它的 ``revision``。程式公開自己最後套用的 ``revision``，就等於回覆了那一筆指令，兩塊頁合起來便是一來一回的溝通：

.. code-block:: python

    told = ac.background_control("game-test", {"speed": 7, "paused": False})
    state = ac.background_state("game-test", expect={"applied": told["revision"]}, timeout=20)
    assert state["fields"]["speed"] == 7

.. code-block:: json

    ["AC_background_desktop_control", {"session": "game-test", "fields": {"speed": 7, "paused": false}}]

受管任務可以用一個步驟做完同樣的事，見 ``docs/AGENT_TASKS.md`` 的 ``write``。

* 主機一次送出要同時生效的具名值；程式只保留它宣告可寫、且落在宣告範圍內的欄位，其餘丟棄（``command.rejected``
  會說明各欄位被丟棄的原因）。
* 規格裡無法用來檢查的界限（例如文字欄位的 ``max``、不是整數的 ``min``），在程式建立 ``ControlSpec`` 時就會引發
  ``ValueError``。
* 每次寫入都是一次新投遞：不論欄位有沒有變，``revision`` 都加一，程式便能分辨這是新指令還是已套用過的。
* 同一桌面上有好幾個程式時，用 ``program``\ （啟動時回傳的 ``pid``）指定；用 ``schema`` 與 ``version`` 指定程式要核對的契約。
* 最多 64 個欄位，每個是文字、整數、true、false 或 null，合計不超過 64 KiB。控制頁是暫存資料夾裡的檔案，只有該
  使用者能開啟，關閉 session 時刪除。
* 不讀自己控制頁的程式不受影響；這寫的是一塊共享頁，絕不是程式的記憶體。

讀取不公開狀態的程式
--------------------

你無法修改的程式不會公開狀態。如果你知道它把某個值放在哪裡（例如從 map 檔或除錯符號得知），在 Windows 上可以用
「程式探針」讀出來。探針是一個 JSON 檔，說明某個程式的某一個版本裡，幾個有名字的欄位各在什麼位置：

.. code-block:: json

    {
      "program_probe": 1,
      "version": 1,
      "executable": {
        "name": "editor.exe",
        "sha256": "5f0c6a1e9b7d4c3288e1f0a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6"
      },
      "fields": {
        "document": {"offset": "0x3000", "type": "u32"},
        "title": {"offset": "0x3008", "pointers": [16, 8], "type": "utf8", "size": 64}
      }
    }

``offset`` 從程式執行檔在記憶體中的開頭算起。有 ``pointers`` 時，先讀出那裡的指標，加上第一個數字，再讀下一個指標，
依此類推；最後加出來的位置就是值的所在。型別有 ``bool``、``i8`` 到 ``i64``、``u8`` 到 ``u64``、``utf8`` 與 ``utf16``；
文字要另外給 ``size``\ （位元組數），讀到第一個零為止。指標是零時，欄位的值是 ``null``。
``certutil -hashfile editor.exe SHA256`` 會印出雜湊值。

把它存成 ``~/.je_auto_control/program_probes`` 裡的 ``editor.json``\ （可用 ``JE_AUTOCONTROL_PROGRAM_PROBES`` 改用其他資料夾），
啟動程式時加上 ``unmodified``，再把探針的名稱交給讀取狀態的指令：

.. code-block:: json

    [
      ["AC_background_desktop_launch", {"session": "notes-test", "argv": ["editor.exe"], "unmodified": true}],
      ["AC_background_desktop_state", {"session": "notes-test", "probe": "editor", "expect": {"document": 7}}]
    ]

在 Python 裡，``background_state(session, probe="editor")`` 的作用相同；``load_program_probe(path)`` 可以從任何位置讀取探針檔。

* **只讀這個 session 啟動的程式**，而且執行檔的名稱與 SHA-256 都要和探針相符。程式更新後會被拒絕，直到你為新版本寫好探針。
  被讀的也可以是啟動的程式再開的程式；有好幾個相符時，用 ``program`` 指定。
* **不寫入，也不搜尋。** 指令只能用檔名選擇探針，不能給路徑或位址，所以誰能在那個資料夾放檔案，就決定了什麼能被讀。
  不要用探針描述密碼或權杖。
* ``unmodified`` 啟動程式時，不載入從程式內部擷取畫面的函式庫。用其他方式啟動的程式，以及由它再開的程式，都會被拒絕。
  用 GPU 繪圖的視窗在隱藏桌面上因此沒有畫面。
* **各欄位可能來自不同時刻**：讀取時程式仍在執行，所以可能一個欄位已是新值，另一個還是舊值。接下來要用到的欄位都要
  放進 ``expect``，不要只等最後才變的那一個。``revision`` 也因此是 ``null``，受管任務不會拿這些欄位當作完成的證明。
  ``publish_state`` 沒有這兩個問題。
* 最多 32 個欄位，每個最多八層指標，文字最多 1024 位元組；``u64`` 最大讀到 2\ :sup:`63` - 1。無法描述程式的 DLL 裡的值，也不支援浮點數。

貼上與複製
----------

Windows 的所有桌面共用一個剪貼簿，所以隱藏桌面上的程式一複製，就會蓋掉你複製的內容。輸入文字通常用不到剪貼簿：
``background_set_text`` 與 ``background_type`` 都不經過它。只能用貼上輸入的程式，或只能用複製取出文字的程式，
可以用下面兩個呼叫，用完會把你的剪貼簿還原：

.. code-block:: json

    [
      ["AC_background_desktop_paste", {"session": "notes-test", "text": "line one\nline two"}],
      ["AC_background_desktop_copy", {"session": "notes-test"}]
    ]

``background_paste``\ （``AC_background_desktop_paste``、``BackgroundDesktop.paste_text``）按下 ``ctrl+v``，
或 ``key`` 指定的按鍵。``background_copy``\ （``AC_background_desktop_copy``、``BackgroundDesktop.copy_text``）
按下 ``ctrl+c``，回傳程式複製的 ``text``。

* 整台電腦同一時間只有一個 session 使用剪貼簿，其他的會等。一次約三分之一秒；讀取剪貼簿時沒有表明身分的程式
  （``read_by`` 為 ``unknown``）會多花一秒。
* 確定程式讀完文字才還原你的內容，不是猜一段時間。你如果剛好在這段時間貼上，會貼到給程式的那段文字。
* 你在這段時間複製的新內容會留在剪貼簿上，結果會註明 ``newer copy kept``。
* 文字、HTML、圖片、複製的檔案等純資料格式都會還原，上限 256 MB。有內容無法還原時（程式私有的 handle、
  沒有路徑的檔案），會在更動剪貼簿之前就引發 ``BackgroundDesktopClipboard``。原程式沒有交出資料的格式會列在
  ``not_restored``。在 Excel「剪下」的儲存格會變成「複製」，因為只有 Excel 知道那是剪下。
* 程式在 ``timeout`` 秒（預設 5 秒）內沒有貼上或複製，會引發 ``BackgroundDesktopTimeout``。
* 用按鍵指令送 ``ctrl+c``，或程式自行複製，仍然會蓋掉你的內容；那次操作的結果會註明 ``clipboard_replaced``。
* 在 Linux 上每個 session 有自己的剪貼簿，這兩個呼叫需要 ``xclip`` 或 ``xsel``。

同時使用多個桌面
----------------

每個 session 有自己的桌面、自己的執行緒和自己的程式，所以一個動作檔可以同時操作好幾個：讓 ``AC_parallel`` 的
每個分支各用一個 session。一個行程最多同時開八個，
整台電腦最多十六個（可用 ``JE_AUTOCONTROL_BACKGROUND_DESKTOPS`` 更改）。

一個 session 做什麼都不會拖住別的：開啟某一個時，其他 session 的呼叫照常進行；程式停止回應時，只影響它自己的
session。一次呼叫最多等 30 秒，之後引發 ``BackgroundDesktopTimeout``\ （既是 ``BackgroundDesktopError``，
也是 ``TimeoutError``）。之後即使程式恢復，這次呼叫也不會再做任何事；在它返回之前，同一個 session 的其他呼叫
會立刻被拒絕。這種狀態下仍可以關閉 session，並結束它的程式。停止執行時，等待中的呼叫約十分之一秒內就會結束。

擷取速度受限於整台電腦，而不是 session 數量：每個 session 一個 1000x700 的視窗時，量到一個 session 每秒約
51 張，八個合計約 92 張。

``background_glance(session)`` 回報一個 session 目前的情況，不會排在它的其他呼叫後面等： ``status`` 是 ``ready``、
``busy`` 或 ``stuck``\ （那裡有程式沒有回應）；就緒時另外附上最前面視窗的標題和一張小圖。

對資料檔執行批次
----------------

``run_background_batch`` 對資料的每一列各執行一次動作清單，每列各用一個自己的隱藏桌面，同時只開幾個：

.. code-block:: python

    from je_auto_control import run_background_batch

    fill_form = [
        ["AC_background_desktop_launch", {"session": "${session}", "argv": ["editor.exe"]}],
        ["AC_background_desktop_wait", {"session": "${session}", "window": "Editor"}],
        ["AC_background_desktop_type", {"session": "${session}", "text": "${row.name}"}],
        ["AC_background_desktop_key", {"session": "${session}", "key": "ctrl+s"}],
        ["AC_background_desktop_wait", {"session": "${session}", "window": "saved"}],
    ]
    report = run_background_batch(fill_form, "people.csv", max_parallel=4, record_path="people.jsonl")
    for entry in report.failures:
        print(entry.row, entry.error)

動作用 ``${row.欄位}`` 與 ``${row_number}``\ （從 0 起算）讀取該列資料，用 ``${session}`` 指定該列的桌面。
動作與資料都可以給清單或檔案：動作檔，以及 ``.csv``、 ``.json`` 或 ``.xlsx`` 檔； ``load_rows`` 支援的資料來源也都能用。
每一列從呼叫端當時的變數開始，自己設定的變數只留在自己這一列。做完就關閉它的桌面，並結束在那裡啟動的程式。
可開的桌面都被占用時，該列會等空位，最多十分鐘。

一列失敗不會停下其他列，報告會列出哪幾列失敗與原因。所有動作都沒有錯誤就算通過，所以必須成立的事要在動作裡檢查
（等某個視窗出現、等程式的狀態）。

``record_path`` 指定一個新檔案，逐行記下每列何時開始、結果如何。用同一份資料、同一個檔案再加上 ``only_failed=True``
執行，就會略過已通過的列，只做其餘的：失敗的、還沒輪到的，以及停止時正在執行的。最後這種做到哪裡並不知道，
所以動作要能安全地重做，或先檢查過。檔案不含各列的資料，但錯誤訊息可能會引用到。資料改過之後，這份檔案會被拒絕。

用一個把名字存成檔案的小表單實測：一百列、同時四個，37 秒做完。故意弄壞的三列都列出了原因，第二次執行也只動到那三列。

動作檔
------

.. code-block:: json

    [
      ["AC_background_desktop_open", {"name": "notes-test", "mode": "offscreen"}],
      ["AC_background_desktop_launch", {"session": "notes-test", "argv": ["notepad.exe"]}],
      ["AC_background_desktop_wait", {"session": "notes-test", "window": "Notepad"}],
      ["AC_background_desktop_type", {"session": "notes-test", "text": "typed unseen"}],
      ["AC_background_desktop_capture", {"session": "notes-test", "file_path": "notes.png"}],
      ["AC_background_desktop_close", {"session": "notes-test"}]
    ]

指令有 ``AC_background_desktop_open``、``_close``、``_list``、``_launch``、``_wait``、``_state``、``_windows``、
``_capture``、``_click``、``_type``、``_key``、``_paste``、``_copy``、``_set_text``、``_invoke``、``_controls``、
``_glance`` 與 ``_batch``。
``AC_background_regression`` 則跑完一整輪回歸測試（見上文）。Script Builder 把它們列在 **Background Desktop** 分類下。

受管任務
--------

受管任務可以有自己的隱藏桌面：由目標設定檔（ ``"kind": "background_desktop"`` ）指定程式，
任務只拿得到操作這個程式的視窗指令。不同設定檔的任務可以同時執行，各在自己的行程裡，
所以一個程式卡死不會影響其他任務。設定檔寫法與限制見 ``docs/AGENT_TASKS.md`` 第 7 節。

程式會公開狀態時，設定檔可以改為列出具名步驟：每個步驟需要什麼狀態、送出什麼、之後應該變成什麼狀態。
任務只要給步驟名稱；狀態已經改變就什麼都不送，並以程式之後公開的狀態證明任務完成。

MCP
---

同樣的十八個操作也是 MCP 工具，名稱為 ``ac_background_desktop_*``。
``ac_background_desktop_capture`` 以影像區塊回傳畫面、以文字回傳資訊，畫面空白時會附上提示。
啟動、點擊、輸入、按鍵、貼上、複製、設定文字、觸發、關閉與執行批次都標為破壞性操作，會確認這類呼叫的客戶端會先詢問。
``ac_background_regression`` 跑完一整輪回歸測試，回傳報告與最後一張畫面；它也標為破壞性操作。

GUI
---

**背景桌面**\ 分頁（自動化引擎）列出這個行程開啟的所有桌面，包括腳本與批次開的：各有一張小圖、目前是就緒、操作中還是
沒有回應，以及有幾個程式在執行。小圖輪流更新，合計每秒約四張，分頁沒有顯示時就不更新；開著八個桌面、其中一個卡死時，
視窗仍和沒開桌面時一樣順。受管任務的桌面在它們自己的行程裡，所以不會列出。

指令作用在選取的那個桌面。「操作」選單可以用分頁中選的模式再開一個桌面、關閉選取的桌面、
啟動分頁中輸入的命令列（勾選 Chromium 時加上它需要的參數）並等它的第一個視窗、重新整理視窗清單、擷取選取的視窗、
讀取控制項或程式公開的狀態（在分頁填了探針名稱時，改讀探針找到的欄位；啟動程式時要勾選「不在程式裡載入任何東西」）、輸入或貼上分頁中的文字、按下分頁中的按鍵、把程式複製的文字放進分頁的文字欄，以及對清單中選取的控制項設定文字或觸發它。
點擊畫面就會在視窗的那個位置點一下。「從規格檔執行回歸測試」會在另開的桌面上跑一輪，然後顯示結果、存放錄影與報告的資料夾，以及最後一張畫面。「對資料檔執行批次」會詢問動作檔、資料檔、同時開幾個桌面與紀錄檔，
執行期間分頁照常可用；「停止批次」可以中途結束。關閉分頁會停止它的批次，並關閉在這個分頁開啟的桌面。
