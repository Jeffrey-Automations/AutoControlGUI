選單驅動 GUI:Actions 選單取代分頁內按鈕
=========================================

主視窗改以選單列與低按鈕分頁版面重新設計。分頁只保留輸入欄位、表格與
結果/狀態檢視;每個分頁的指令移到一個可預期的位置——會隨當前分頁動態
重建的視窗層級 **Actions** 選單。

Actions 選單
------------

獨立分頁，包括自動點擊、錄製、腳本執行器、截圖、影像偵測與報告，
提供 ``menu_actions()`` 方法，回傳 ``[(label_key, handler), ...]``。
選單列查詢當前分頁並呈現其指令；嵌入者仍可透過註冊資料宣告動作。

51 個已註冊分頁中有 49 個以此方式呈現指令。**Script Builder** 與
**Remote Desktop** 刻意保留其互動式面板版面,Actions 選單在這兩頁顯示
佔位訊息。視窗層級選單無法取代的控制項則維持原位:堆疊觸發器表單內的
逐頁瀏覽按鈕、隨可見性切換的資料來源瀏覽按鈕,以及有狀態的自動更新
核取方塊。

導覽面板
--------

.. note::
   導覽面板之後已由首頁分頁的分類卡片取代，見 :doc:`v225_features_doc`。

視窗左側依同樣五個分類列出每一個已註冊的分頁,不論是否已開啟;已開啟的以粗體
顯示。點一下就開啟該功能(已開啟則切到最前面)。搜尋框會隨輸入過濾清單——比對
標題、鍵名( ``usb_devices`` )或分類——按 **Return** 開啟第一個符合的項目。
``Ctrl+K`` ( **View → Search Features...** ) 從任何地方把游標移到搜尋框,
``Ctrl+B`` ( **View → Navigation Panel** ) 隱藏或顯示面板。

凡是在 widget 之外還握有東西的分頁都實作了 ``dispose()``:排程、觸發器、熱鍵、
E-mail 觸發器、Webhooks、REST API、Presence、Live HUD、Inspector、Profiler、
Run History、Admin Console、USB Devices、USB Sharing、Config Sync 與遠端桌面,
以及每一個會在背景執行指令的分頁(Script Builder、VLM、OCR、LLM Planner、
Computer Use、DAG、Self Healing、Test Suite、Assertions、Device Matrix、Mobile、
Media Checks、WebRunner、ChatOps、USB Browser、Accessibility、A11y Audit)。
它會停掉分頁的計時器、取消背景工作、把監聽從 presence registry 移除、歸還 USB
watcher 的持有、把 log tail 從 logger 拿掉,並關閉自己開的 loopback——在呼叫當下
完成,而不是等 Qt 之後刪除 widget。背景工作的取消方式,與稍後刪除分頁時會發生的
相同:腳本會被停止,Computer Use 或 DAG 的執行會被要求停止,無法中斷的工作(模型
請求、裝置清單)會跑完,但結果被丟棄。分頁只是顯示的後端(排程器、REST 伺服器、
遠端桌面 host)會繼續執行。新的分頁用 ``je_auto_control.gui._dispose`` 的
``release_resources(self, *releases)`` 一行就能做到;已註冊的分頁若建立 ``QTimer``、
註冊監聽或啟動背景工作卻沒有這個方法,``test_gui_tab_dispose.py`` 會失敗。

遠端桌面的 ``dispose()`` 會逐一呼叫它的五個面板。面板開啟的 TCP 或 WebSocket host
與連線會繼續執行:它們屬於 registry,腳本(``AC_remote_*``)與其他面板仍看得到、
也能停止它們;被放掉的只有面板自己的計時器、尚未回應的連線嘗試與彈出視窗。WebRTC
的 host 與連線只屬於它的面板——面板不在了就沒有人能停止它,host 會在沒有人看得到的
情況下繼續分享畫面——所以放掉分頁時會結束它,和 Stop 指令一樣在背景進行。

交給背景工作的回呼是弱參照:請傳分頁的方法(或它的 ``functools.partial``),不要傳
把分頁包進去的 lambda 或巢狀函式。工作的 handle 是分頁的子物件,若回呼讓分頁活著,
handle 就成了一個沒有其他人參照的分頁的最後持有者——分頁於是在自己子物件的解構子裡
被銷毀。``je_auto_control.gui._weak_call`` 的 ``weak_slot`` 會做出接到 handle 訊號的
slot;新增強參照回呼時 ``test_gui_weak_callbacks.py`` 會失敗。

View 選單
---------

* **View → Tabs** 可依分類(核心 / 編輯 / 偵測與視覺 / 自動化引擎 / 系統)
  顯示或隱藏任一已註冊分頁。預設版面只開啟錄製、Script Builder 與遠端
  桌面;其餘分頁一個選單點擊即可叫出。分頁可關閉——關閉等同於在 View
  選單取消勾選。
* **View → Theme** 在深色與淺色主題之間切換。兩者都出自 ``gui/theme.py`` 的同一組
  設計 token;視窗不再使用 ``qt-material``。
* **View → Text Size** 提供自動(依螢幕高度)與預設字級,即時套用在目前的主題上。

工作區尺寸與設定
----------------

內容的最小版面超過視窗時，分頁可水平與垂直捲動。分頁註冊表與嵌入使用的
``tabs.widget/indexOf/currentWidget`` API 仍使用原始頁面，包含隱藏後重新開啟。
關閉鈕直接以目前的 palette 繪製向量，不載入圖檔。

關閉視窗時，主題、字級、導覽面板的顯示與寬度透過 QSettings 保存到
``~/.je_auto_control/gui.ini``。刪除此檔可重設設定。嵌入程式與測試可傳入
``AutoControlGUIUI(settings=QSettings(...))`` 指定獨立設定檔。家目錄在建立視窗時
解析，測試套件會將它導向暫存家目錄。``gui`` extra 只需要 PySide6；
直接使用 ``qt_material`` 的應用程式應自行宣告該相依。

契約測試
--------

``test/unit_test/headless/test_actions_menu_gui.py`` 守護此契約:每個已
註冊分頁都必須透過註冊宣告或 ``menu_actions()`` 掛鉤呈現指令(兩個豁免
分頁除外),且每個項目都必須是非空的 ``label_key`` 字串搭配可呼叫物件。
新分頁若忘了掛鉤會直接讓 CI 失敗,而不是默默出貨一個沒有任何可觸及指令
的分頁。探測程序在子行程中建構完整 widget,使 Qt 生命週期不會影響無頭
測試套件的其餘部分。

``test/unit_test/headless/test_gui_feature_parity.py`` 守其餘的部分:視窗以三個
工作流程分頁開啟、每個已註冊分頁都能從導覽面板開啟並填入 Actions 選單、640×420
的視窗會捲動而不是裁切、混合 DPI 的座標換算與 100% + 125% 桌面的實測一致。

量測 GUI
--------

兩支腳本輸出 JSON 報告,而且不會顯示視窗(使用 Qt 的 ``offscreen`` 平台,也不碰
GUI 設定檔):

.. code-block:: bash

   python benchmarks/gui_startup.py --runs 5 --output after.json
   python benchmarks/gui_workloads.py --output workloads.json
   python benchmarks/gui_startup.py --compare before.json after.json

``gui_startup.py`` 在全新的直譯器裡啟動視窗,回報 ``startup_ms``(從第一行到畫出
第一個畫面)、各階段時間與行程的記憶體。``gui_workloads.py`` 把每個分頁各開一次
(每個分頁的 ``first_open_ms``)、再切回去、在搜尋框輸入、切換主題,同時有一個 5 ms
的計時器在跳;``event_loop_p95_ms`` 就是那些 tick 晚到多久。``theme_switch_ms`` 是
切換主題時卡住的時間,``theme_deferred_ms`` 是之後把未選取分頁重新套用樣式總共花的
時間,``theme_deferred_longest_turn_ms`` 是其中最長的一輪。``--compare`` 把兩份
報告並排,工作量或環境不同時拒絕比較。

要用同一個直譯器比較另一份 checkout,從那份 checkout 執行它自己的腳本,並把 ``PYTHONPATH``
設為它的根目錄:editable 安裝的 finder 排在路徑項目之後,所以載入的是那份 checkout 的套件。

分頁裡的背景工作
----------------

需要等待網路對端或裝置的分頁,透過 ``je_auto_control.gui.tab_task_controller``
啟動工作,而不是自己開執行緒:

.. code-block:: python

   from je_auto_control.gui.tab_task_controller import CancellationToken, task_controller

   def fetch(url: str, token: CancellationToken) -> dict:
       token.raise_if_cancelled()
       return download(url, timeout=token.remaining(default=10.0))

   url = self._url_edit.text()                      # 先把 widget 的值讀出來
   handle = task_controller().submit(
       functools.partial(fetch, url), owner=self, timeout_s=30.0)
   handle.result.connect(self._show)                # 在 GUI 執行緒發出
   handle.error.connect(self._show_error)           # 例外物件本身
   handle.finished.connect(self._enable_button)     # 無論結果如何都只發一次

相較於單純的 worker,它多了這些:

* **取消會傳到後端。** 工作會收到 ``CancellationToken``:以
  ``raise_if_cancelled()`` / ``wait()`` 輪詢、把 ``remaining()`` 交給接受逾時的
  後端,並用 ``on_cancel()`` 登記如何釋放手上的資源。``handle.cancel()`` 會在
  呼叫取消的執行緒上立刻執行那些釋放動作。經 ``TabTask`` 啟動的工作在取消範圍內執行,
  按下停止或超過期限都會取消它,網路輔助函式也會遵守:``http_client.perform_call`` 取消後不會送出,
  取消後才到的回應也不會交出去;信令等待(``wait_for_answer``／``wait_for_offer``,也接受 ``cancelled=``\ )
  會在約 0.1 秒內結束。
* **有型別的結果。** ``result`` 帶回傳值、``error`` 帶例外、``progress`` 帶
  ``token.report_progress()`` 傳入的內容。逾時回報為 ``TaskTimeout``,取消回報為
  ``TaskCancelled``。
* **擁有者消失。** handle 是 ``owner`` 的子物件。分頁被銷毀時工作會被取消,之後
  才到的結果交給 ``discard=``\ (關掉已經沒人要用的工作階段),絕不會送到已銷毀
  widget 的 slot。
* **worker 不碰 widget。** 工作若是 widget 的方法,或閉包裡抓著 widget,會在啟動
  前以 ``TaskUsageError`` 拒絕。

會 join 執行緒的 Stop 走 ``je_auto_control.gui._slow_op``,它建立在同一個 controller
上。``SlowOp(self).run(backend.stop, on_done=..., on_error=...)`` 一次只跑一個這樣的
呼叫:前一個還沒回來時回傳 ``False``\ (第二次點擊不做任何事),結果回來之前 ``busy``
為 true——分頁這時顯示「正在停止…」——而 ``on_done`` 會在 ``busy`` 變回 false 之後於
GUI 執行緒執行,原本接在阻塞呼叫後面的程式碼就放在這裡。排程、觸發器、熱鍵、E-mail
觸發器、Webhooks、REST API、USB Sharing 分頁與遠端桌面的 host 面板都這樣停止(需要
先停再啟動的也這樣啟動),Quick Connect 的「開始主持」／「停止」也一樣,期間狀態顯示「正在啟動…」／
「正在停止…」。WebRTC 面板則是立刻放掉工作階段,把它的關閉交給
``StopQueue``,所以舊的還在關閉時就能開始下一個;Quick Connect 與 Viewer 分頁的「中斷連線」
現在也經 ``registry.detach`` 這樣做,新的連線會先在自己的 worker 上關掉被取代的工作階段再連線。回呼以弱參照持有:請傳方法與
``args=``,不要傳 ``functools.partial`` 或閉包抓著分頁的 lambda。

交給 ``StopQueue`` 的關閉若丟出例外,不再只記錄日誌:``je_auto_control.gui._stop_custody.stop_custody()``
會在應用程式存續期間保留它、它的錯誤以及排入時擷取的權限——物件已不在面板手上,但它持有的資源可能仍未關閉。
``stop_each`` 仍會執行每個停止,之後丟出列出每個失敗停止的 ``StopsFailed``,讓每一個都分別保留。
診斷分頁從保管者的快照列出它們(快照不執行任何東西、也不等待原生鎖);\ **重試失敗的停止**\ 會在 worker
上以原權限再次執行每一個並釋放成功的,\ **放棄所選的失敗停止**\ 則放掉一個。經 ``SlowOp`` 執行的停止以
``run(..., retain_failure=True)`` 加入保管——排程、觸發器、熱鍵、E-mail 觸發器、Webhooks、REST API 與 USB Sharing
的停止以及兩個遠端桌面 host 的停止都會傳入;啟動則從不傳入——WebRTC host 丟棄的 offer 與中斷的工作階段停止失敗時
也會保留(已經不存在的工作階段不算失敗)。

這是 GUI 內部 API(會 import ``PySide6``),套件 facade 不會重新匯出;分頁所呼叫的
無頭函式不需要它也能使用。

影像偵測分頁在開啟時才建立，獨立持有樣板、門檻、繪圖選項與滑鼠按鍵選擇。
比對使用輸入快照，透過 ``TabTask`` 在背景執行。**Actions > Stop run** 可取消待完成工作。
關閉分頁會丟棄晚到結果，重新開啟會重設輸入；隱藏則保留輸入。
``locate_and_click`` 在開始偵測以及移動、點擊前檢查取消，但已進入的原生呼叫仍可能完成。
裁切仍為互動操作，繪圖選項沿用後端的視覺化行為。

核心分頁生命週期
----------------

自動點擊、錄製與腳本執行分頁以 ``menu_actions()`` 提供自己的動作，
首次開啟時才建立。自動點擊持有計時器與輸入快照，不累積尚未完成的點擊工作；
關閉會停止後續計時，雙擊之間檢查取消，但已進入的原生呼叫仍可能完成。
腳本執行分頁持有編輯器、路徑與可取消執行；外部開檔會交給已登錄的腳本分頁。

錄製分頁持有播放、載入資料與背景開始／停止／檔案工作。
關閉不會停止共用錄製器，重開後讀取既有後端狀態；不支援查詢的後端顯示未知。
此唯讀狀態不證明原生掛鉤健康或輸入已被接受。隱藏保留狀態，關閉後重開則建立新分頁。

WebRTC 統計
-----------

統計輪詢啟動時不等待網路迴圈。停止會捨棄晚到樣本並釋放回呼擁有者；
已經開始執行的回呼仍可完成。停止統計本身不會關閉遠端連線。

Remote Desktop 生命週期
-----------------------

關閉 Remote Desktop 會釋放頁面；重新開啟會建立新控制項，不自動接回共用連線。Registry 的 TCP／WebSocket 連線仍可供腳本使用；頁面擁有的 WebRTC 連線與音訊在背景停止。待處理核准會拒絕，延遲回呼會丟棄。已在傳送中的檔案傳輸會在頁面關閉時於下一個區塊停止：``send_file`` 接受 ``cancelled=``，未提供時依呼叫執行緒的取消範圍；停止後送出 ``cancelled`` 結尾，主機便丟棄 part 檔。

執行詳情
~~~~~~~~

**View → 執行詳情** （``Ctrl+Shift+D``）展開可捲動的右側詳情，初始為收合。
診斷分頁提供實際執行進度、停止要求、結果與錯誤；其他透過 ``TabTask``\ （``je_auto_control.gui._tab_task``\ ）
執行背景工作的分頁也會提供，工作屬於頁面內的子面板時亦同：*執行中*、已停止但仍在收尾時為 *停止中*，
之後為 *完成*、*已取消* 或附錯誤文字的 *錯誤*\ （超過期限顯示「Took too long and was stopped.」的對應翻譯），
工作有回報進度時一併顯示。週期性更新（例如 Admin Console 的縮圖）不會發布。尚未執行過工作的分頁會明確顯示沒有詳情。
切換或關閉分頁會斷開更新，包含已排隊的舊結果。詳情不啟動工作，也不持有取消權限；
操作仍使用分頁的 Actions 選單。

嵌入程式可從 ``je_auto_control.gui.workspace`` 建立 ``WorkspaceShell(registry, parent)``。
傳入的 ``TabRegistry`` 是唯一的分頁資料來源，直接呼叫 registry 關閉也會移除畫面。
``AutoControlGUIWidget(parent)`` 保留匯入路徑、預設功能與 show/hide/list API。
隱藏會保留分頁；關閉擁有的分頁後，重開會重新建立。Registry 若比工作區存活更久，
會在 Qt 銷毀頁面時清除該快取。

內部 Windows 映像檔觀測
--------------------------------------------------------------------------------

行程記憶體的內部基礎可透過保留的查詢／唯讀 handle 量測指定行程目前的映像檔，
使用有界雜湊並保留失敗清理供重試，同時重新核對原生行程事實及檔案 metadata。
結果是觀測到的檔案證據，不是已載入程式碼、fixture 或啟動身分的證明。
沒有新增公開記憶體指令。原生驗收與 runtime 授權整合仍待完成，注入測試不代表這些保證。
