# AutoControl 架構全覽（architecture_explore）

根套件與遠端桌面套件的公開匯出按項目載入既有來源模組。具體型別宣告產生執行期對照表，
CI 以 `python scripts/generate_facade_exports.py --check` 檢查一致性。六個私有模組保留遠端
選用功能原有的整組失敗語意；`registry` 仍提前綁定共用實例，以維持同名子模組的既有行為。
這項匯入變更不代表 Linux 原生服務或完整程序樹退場已交付。

> 本文件為全專案架構掃描結果，逐層記錄每個模組的職責。
>
> **掃描方法**：以 AST 走訪 `je_auto_control/`、`autocontrol-lsp/`、`autocontrol_driver/`、`AutoControl/`、`exe/`、`benchmarks/`，
> 擷取每個模組的 docstring 與頂層公開名稱；統計數字取自實際檔案，非估算。
> 指令數與公開 API 數以 `executor.known_commands()` 與 `je_auto_control.__all__` 在工作樹上實測取得。
>
> **掃描時間**：2026-12-05　**版本**：`pyproject.toml` version `1.2.0`　**分支**：`dev`

---

## 1. 專案定位與規模

`test/fixtures/process_memory_fixture.py` 由子程序持有固定 payload 與 sequence 緩衝區，
以有界管線提供已知語意狀態及更新。bootstrap 的位置由父程序給的標頭挑戰綁定到被讀的行程；實際跨行程讀回驗收仍未完成。

`je_auto_control` 是一套跨平台 GUI 自動化框架，涵蓋 Windows（Win32 API）、macOS（pyobjc/Quartz）、
Linux X11（python-Xlib）與 Linux Wayland（libei / ydotool），並延伸到 Android（ADB / uiautomator2）與
iOS（WebDriverAgent）。核心能力是滑鼠／鍵盤控制、影像辨識、螢幕擷取、動作腳本化與報表產生；
在此之上長出了 AI agent、遠端桌面、USB 直通、MCP／REST／TCP 伺服器、可觀測性與測試治理等子系統。

| 指標 | 數值 |
| --- | ---: |
| Python 模組總數（含周邊子專案） | 1,728 |
| 程式碼總行數 | 274,878 |
| `je_auto_control/utils/` 子套件數 | 315 |
| `AC_*` 動作指令數（`known_commands()` 實測） | 934 |
| 套件門面 `__all__` 公開名稱數 | 1558 |
| GUI 分頁數（`main_widget` 註冊） | 52 |
| MCP 工具數（`build_default_tool_registry()` 實測） | 843 |
| `test_*.py` 測試檔／測試函式 | 846 / 8,825 |
| 範例腳本 | 45 |

**技術基線**：Python ≥ 3.11、MIT 授權、必要相依只有 `je_open_cv`／`opencv-python`／`pillow`／`mss`／
`defusedxml`／`cryptography`（加上各平台專屬的 pyobjc、python-Xlib）；其餘全部是選用 extras
（`gui`、`webrtc`、`signaling`、`discovery`、`pdf`、`office`、`fuzzy`、`s3`、`locale`、`audio`）。
大量子系統刻意只用標準庫實作（REST 伺服器、JSON Schema、JWT、TOTP、WebSocket 框架、ACME、
USB/IP 協定、Prometheus 指標），以維持這條輕相依基線。

---

## 2. 分層架構

```
┌──────────────────────────────────────────────────────────────────────────┐
│  介面層 Entry Points                                                      │
│  cli.py (je_auto_control 指令) │ __main__.py (argparse) │ gui/ (PySide6)  │
│  utils/socket_server (TCP)     │ utils/rest_api (HTTP)  │ utils/mcp_server │
│  utils/chatops (Slack)         │ utils/pytest_plugin    │ autocontrol-lsp  │
└───────────────────────────────┬──────────────────────────────────────────┘
                                │  全部只呼叫下面這一層，不含業務邏輯
┌───────────────────────────────▼──────────────────────────────────────────┐
│  執行核心 Execution Core                                                  │
│  utils/executor/action_executor.py  ── Executor.event_dict（774 個 AC_*） │
│  utils/executor/flow_control.py     ── 34 個區塊指令（迴圈/分支/try/巨集） │
│  utils/script_vars ── ${var} 插值   │ utils/json ── action 檔 I/O          │
└───────────────────────────────┬──────────────────────────────────────────┘
                                │
┌───────────────────────────────▼──────────────────────────────────────────┐
│  能力層 utils/（315 個子套件，全部無 Qt 相依）                             │
│  影像辨識 │ OCR │ 無障礙樹 │ 定位自癒 │ AI/Agent │ 遠端桌面 │ USB         │
│  報表觀測 │ 資料 │ 安全 │ 韌性 │ 系統整合 │ 排程觸發 │ 網路協定           │
└───────────────────────────────┬──────────────────────────────────────────┘
                                │
┌───────────────────────────────▼──────────────────────────────────────────┐
│  平台無關 API  wrapper/                                                   │
│  auto_control_mouse / keyboard / screen / image / record / window         │
│  platform_wrapper.py ── 依 sys.platform 載入唯一後端                      │
└───────────────────────────────┬──────────────────────────────────────────┘
                                │
┌───────────────────────────────▼──────────────────────────────────────────┐
│  平台後端 Platform Backends（僅載入當前 OS）                              │
│  windows/ (ctypes Win32 + Interception 驅動)                              │
│  osx/ (pyobjc Quartz)                                                     │
│  linux_with_x11/ (python-Xlib + 選用 uinput)                              │
│  linux_wayland/ (libei via portal/EIS + ydotool/wtype + 擷取工具分層)     │
│  android/ (ADB + uiautomator2)  │  ios/ (WebDriverAgent)                  │
└──────────────────────────────────────────────────────────────────────────┘
```

**三條不可違反的架構約束**（由 CLAUDE.md 定義、CI 測試強制）：

1. **`import je_auto_control` 絕不載入 PySide6**。GUI 進入點在 `start_autocontrol_gui()` 內延遲匯入。
   （已於工作樹實測確認：匯入門面後 `sys.modules` 無任何 PySide6。）
2. **每個功能都必須同時有無頭 API 與 GUI 介面**。業務邏輯一律住在 `utils/` 或 `wrapper/`，
   Qt widget 只是把使用者輸入翻譯成對無頭核心的呼叫。
3. **每個功能都要接上 `AC_*` 指令**，讓它自動可從 JSON 動作檔、TCP 伺服器、排程器、
   MCP 伺服器與視覺化腳本編輯器使用，不需要寫任何 Python 膠水碼。

---

## 3. 核心設計模式

| 模式 | 落點 | 說明 |
| --- | --- | --- |
| **Strategy** | `wrapper/platform_wrapper.py` | 依 `sys.platform` 只匯入當前 OS 的 `keyboard`／`mouse`／`screen`／`recorder` 實作；Linux 再細分 Wayland／X11，Wayland 後端不可用時自動退回 XWayland 並記警告。新增平台不需要改 wrapper。 |
| **Facade** | `je_auto_control/__init__.py` | 把 1558 個公開名稱集中再匯出，使用者只 `import je_auto_control`。`api/core.py` 另提供一個小而穩定的版本化門面（7 個名稱）給新整合使用。 |
| **Command** | `utils/executor/action_executor.py` | `Executor.event_dict` 是字串 → callable 的分派表；JSON 動作檔即指令序列，因此可錄製、序列化、重播、簽章。 |
| **Observer** | `utils/callback/`、`utils/observer/`、`utils/triggers/` | 動作完成後觸發回呼；畫面出現／消失／變化與外部事件（webhook／IMAP／檔案）驅動腳本。 |
| **Template Method** | `utils/generate_report/` | HTML／JSON／XML 三個產生器共用「收集紀錄 → 格式化 → 寫檔」骨架，各自實作渲染。 |
| **Adapter / Backend seam** | `accessibility/backends/`、`ocr/backends/`、`vision/backends/`、`llm/backends/`、`agent/backends/`、`hotkey/backends/`、`usb/passthrough/*_backend.py`、`usbip/backend.py` | 每個外部能力都有抽象基底 + 具體實作 + null fallback，讓無相依環境仍可載入與測試。 |
| **Adapter（螢幕擷取）** | `utils/cv2_utils/screen_grabber.py` | 全框架唯一決定「這台機器怎麼讀螢幕」的地方。平台後端若發布 `grab_image`（目前只有 Wayland 需要），就把它包成呼叫端已在用的形狀（`ImageGrab` 或 `mss`）；否則原樣交還真正的函式庫，Windows／macOS／X11 行為完全不變。後端另可發布 `layout_origin`，由 `backend_layout_origin()` 轉給需要把畫面上的點換回螢幕座標的路徑（`grab_logical`、mss shim 的 monitor 矩形）。 |
| **Registry / Singleton** | `remote_desktop/registry.py`、`rest_api/rest_registry.py`、`profiler`、`run_history`、`secrets` | 行程級單例，讓 `AC_*` 指令能操作長生命週期的伺服器與狀態。 |

---

## 4. 三條主要執行路徑

Agent 單指令經 `Executor.execute_one` → `executor/dispatch.py` → 既有 `_run_one_action`；
保留原始結果、嚴格錯誤、授權、取消與 journal。巢狀指令於插值後執行交集式 context guard。

**A. JSON 動作腳本（最主要路徑）**

```
action.json ─► utils/json/json_file.read_action_json
            ─► utils/executor/action_schema.validate_actions   （結構驗證，拒絕未知指令）
            ─► Executor.execute_action
                 ├─ _resolve_runtime_args  ── ${var}/${secrets.*} 插值（巢狀 body 延後解析）
                 ├─ flow_control BLOCK_COMMANDS ── AC_loop / AC_if_* / AC_try / AC_retry …
                 └─ event_dict[name](**args) ── 呼叫 wrapper 或 utils 的實作
            ─► default_profiler.measure + observability 指標
            ─► 執行紀錄 dict（每個動作一筆，重複動作加序號後綴）
```

錯誤處理原則：`AutoControlException` 家族在此被「收納」成紀錄而非中止整份腳本；
家族之外的錯誤（`cv2.error`、`sqlite3.Error`、外掛自訂的例外）在最內層動作由 `containment.call_contained`
包成 `AutoControlForeignException`（原例外是 `__cause__`），所以同樣被記成該動作的失敗，`AC_try`／`AC_retry`／`AC_parallel` 也照常處理；
但 `AutoControlAssertionException`（`AC_assert_*` 失敗）與外掛自己的 `AssertionError` 即使在 `raise_on_error=False` 下仍會往上拋，
確保斷言不會被靜默吃掉；迴圈訊號、停止、取消與 `KeyboardInterrupt`／`SystemExit` 也從不收納。從磁碟執行動作檔的路徑（`execute_files`、CLI、排程器、觸發器、熱鍵、
webhook、MCP 執行工具、GUI）都經 `read_executable_action_json` 載入：檔案只讀一次，
設定 `JE_AUTOCONTROL_REQUIRE_SIGNED_ACTIONS` 時就以這份位元組對 `.sig` 驗簽，再解析同一份位元組。

**B. 錄製 → 重播 → 產碼**

```
wrapper/auto_control_record.record ─► 平台 listener（win32/x11/osx）
   ─► stop_record / record_to_json ─► action list
   ─► utils/semantic_recording.enrich  （加語義錨點，可換機重播）
   ─► utils/recording_edit             （裁切／過濾／縮放）
   ─► utils/codegen                    （產生 pytest / python / robot 程式碼）
```

**C. 遠端與外部驅動**

```
TCP socket_server ─┐
REST rest_api     ─┤
MCP mcp_server    ─┼─► execute_action（同一個全域 Executor 實例）
ChatOps chatops   ─┤
Scheduler/Triggers─┘
```

所有伺服器預設綁 `127.0.0.1`；REST 有 Bearer token + 限流，MCP 有稽核與限流，
socket server 每條連線先要 `AUTH <token>`（10 秒期限、每連線 3 次、每位址失敗限流；RBAC 下只收使用者
token），另有 8 MiB 讀取上限與 30 秒 handler timeout。

---

## 5. 逐層模組清單

### 5.1 套件入口與公開介面

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `je_auto_control/__init__.py` | 2,820 | **套件門面**。按首次存取解析 1558 個公開名稱，具體型別宣告與 `__all__` 保留原始來源及順序。 |
| `je_auto_control/_lazy_exports.py` | 29 | 公開名稱的來源屬性／模組繫結與首次存取解析；保留並行的明確指派。 |
| `je_auto_control/_export_bindings.py` | 1,901 | 由具體型別宣告產生的公開名稱來源查表；CI 檢查產生結果與順序。 |
| `je_auto_control/__main__.py` | 107 | 舊版 argparse 進入點：`-e` 執行單檔、`-d` 執行整個目錄、`--execute_str` 執行 JSON 字串、`-c` 建立專案。 |
| `je_auto_control/cli.py` | 495 | **主 CLI**（`je_auto_control` console script）。子命令：`run`（含 `--var`／`--dry-run`／`--journal`）、`journal`（依 run 篩選與有界遮罩快照）、`validate`／`lint`、`list-commands`、`fmt`、`record`、`codegen`、`failure-bundle`、`list-jobs`、`start-server`（`--token`／`--token-file`／`--no-auth`）、`start-rest`、`version`。所有子命令延遲匯入，確保不碰 Qt。 |
| `je_auto_control/api/__init__.py` | 100 | 版本化整合進入點。 |
| `je_auto_control/api/core.py` | 73 | **穩定無頭 API 門面**：暴露 `execute_action`、`execute_action_with_vars`、`generate_code`、`run_diagnostics`、`create_failure_bundle`、`failure_bundle_on_error`、`FailureBundleOptions`，另提供 `BackendContext`／`CapabilityStatus`／`CapabilitySnapshot`／`probe_capabilities`，以及 `CancellationToken`／`TaskProgress`／`cancellation_scope`。mypy 型別契約以此為起點，現已擴到整包（見「設定基線」）。 |
| `je_auto_control/utils/claude_models.py` | 74 | 各 Claude 模型的差異，由模型 id 判讀：電腦操作工具版本、輸出上限、未完成的 `stop_reason`。agent、規劃器與視覺定位共用，不匯入任何東西。 |
| `je_auto_control/utils/cli_output.py` | 44 | 本套件命令列工具與 stdio 伺服器的標準串流：不論碼頁一律 UTF-8。 |
| `je_auto_control/utils/deprecation.py` | 35 | 公開 API 的一致性棄用警告。 |
| `je_auto_control/utils/http_headers.py` | 307 | 本套件各伺服器共用的防禦式輔助：綁定、標頭、內文、回應與日誌。 |
| `je_auto_control/utils/sqlite_support.py` | 113 | 選用標準函式庫 `sqlite3` 的取用點：`require_sqlite3()`／`sqlite3_available()`／`SQLITE_ERRORS`。十個以 SQLite 存放狀態的子系統都經由這裡，所以 FreeBSD 這種把 `sqlite3` 另外包成 `databases/py-sqlite3` 的 Python 仍然 import 得起門面。 |
| `je_auto_control/utils/timeouts.py` | 33 | 把使用者給的逾時換成截止時間：`deadline_after()` 拒絕 NaN（`json` 接受它，而 `clock() >= NaN` 永遠不成立，輪詢迴圈會永遠跑下去），負值與無限大維持原意；`clamp_poll_interval()` 把背景迴圈的輪詢間隔夾在 0.05 秒到 1 小時之間（`Event.wait(inf)` 在 Windows 會丟 `OverflowError`）。 |

### 5.2 wrapper 抽象層

平台無關 API，所有上層（executor、GUI、伺服器）只呼叫這裡，不直接碰後端。

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `wrapper/platform_wrapper.py` | 138 | **Strategy 樞紐**。依 `sys.platform` 匯入唯一後端並匯出 `keyboard`、`keyboard_check`、`keyboard_keys_table`、`mouse`、`mouse_keys_table`、`special_mouse_keys_table`、`screen`、`recorder`；八個名稱都帶著 `backend_contract` 的型別出去，其中 `keyboard`／`mouse` 因為四個分支綁的是三種互不相容的形狀，先落在私有的 `_keyboard`／`_mouse`（`Any`）上再標合約；載入失敗直接拋 `AutoControlException`（fail fast）；X11 的 `keyboard_keys_table` 透過明確存取才取得真正 dict，其他後端保留原有表。 |
| `wrapper/backend_contract.py` | 256 | 平台縫的型別合約：`ScreenBackend`／`KeyboardCheckBackend`／`RecorderBackend` 三個跨平台 Protocol，加上 `keyboard`／`mouse` 各自的三份——`Win32*`（SendInput 與 Interception）、`Darwin*`（Quartz）、`X11Unix*`（XTest／uinput／Wayland／BSD），因為這兩個名稱的呼叫形狀真的因平台而異；`KeyboardBackend`／`MouseBackend` 依 `sys.platform` 別名到其中一組，所以呼叫端被檢查的是它真的會走到的簽章。四個 `_platform_*` 組裝模組各自標注自己綁的是什麼，少一個成員就在該後端自己的檔案裡紅掉，而不是在三層之上的呼叫點。 |
| `wrapper/capabilities.py` | 317 | 無副作用的 immutable context／input-capture metadata；不載入原生依賴或要求授權，XWayland 範圍明示。 |
| `wrapper/_platform_windows.py` | 376 | Windows 後端組裝：Win32 ctypes 模組 + 虛擬鍵表（含 OEM 鍵與 `keyboard_key_aliases` 別名表）+ 選用 Interception 驅動。 |
| `wrapper/_platform_osx.py` | 162 | macOS 後端組裝（Quartz 事件 + osx 虛擬鍵表）。 |
| `wrapper/_platform_linux.py` | 167 | X11 後端組裝（python-Xlib + 選用 uinput）。鍵盤／滑鼠共用延後選擇的輸入後端；匯入不探測 uinput，鍵碼表只在明確存取時解析成共用 dict。 |
| `wrapper/_platform_wayland.py` | 63 | Wayland 後端組裝（libei／ydotool／grim）。 |
| `wrapper/_input_observer.py` | 30 | Optional context-local native input announcements; legacy callers remain unaffected. |
| `wrapper/auto_control_mouse.py` | 606 | 滑鼠 API：位置讀寫、按下／放開／點擊、捲動、座標前處理、送訊息給指定視窗。 |
| `wrapper/auto_control_keyboard.py` | 617 | 鍵盤 API：鍵表查詢、`keyboard_key_name` 反查標準鍵名（不回別名）、按下／放開／敲擊、`write` 字串、`hotkey` 組合鍵、按鍵狀態偵測。**`type_keyboard` 與 `hotkey` 的放開走 `finally`**（見下）。 |
| `wrapper/auto_control_screen.py` | 115 | 螢幕 API：`screen_size`、`screenshot`（可指定區域）、`get_pixel`。 |
| `wrapper/auto_control_image.py` | 89 | 影像 API：`locate_all_image`、`locate_image_center`、`locate_and_click`。 |
| `wrapper/auto_control_record.py` | 147 | 錄製 API：`record`／`stop_record`／`record_to_json`（支援 stop event 與逾時）。 |
| `wrapper/auto_control_window.py` | 338 | 視窗管理門面：列舉、尋找、聚焦、等待、關閉、顯示狀態、幾何、所屬行程 PID、依行程列舉／最小化視窗、不搶焦點的投遞式輸入（目前僅 Windows 實作）。 |
| `wrapper/window_backends/` | 1,200 | 視窗管理的平台縫（`base` / `windows_backend` / `x11_backend` / `macos_backend` / `null_backend`）。放在 `wrapper/` 而不是 `utils/`，因為它必須 import `windows/`、`linux_with_x11/`、`osx/`，而 `utils/` 在分層上在那三者之上。 |

### 5.3 平台後端

#### Windows（`windows/`，24 檔／2,497 行）

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `core/utils/win32_ctype_input.py` | 76 | `SendInput` 的 ctypes 結構定義與送出。 |
| `core/utils/win32_vk.py` | 211 | Windows 虛擬鍵碼對照表。 |
| `core/utils/win32_keypress_check.py` | 34 | `GetAsyncKeyState` 按鍵狀態查詢。 |
| `mouse/win32_ctype_mouse_control.py` | 224 | 滑鼠事件產生（含多螢幕絕對座標換算）。 |
| `keyboard/win32_ctype_keyboard_control.py` | 111 | 鍵盤事件產生。 |
| `record/win32_input_hook.py` | 320 | 單一一組低階鍵鼠 hook（`WH_KEYBOARD_LL`／`WH_MOUSE_LL`）＋訊息迴圈，產生帶時間戳的事件時間軸；停止時以 `PostThreadMessageW(WM_QUIT)` 收掉執行緒，不會每錄一次就漏一條。 |
| `record/win32_record.py` | 41 | 把 `win32_input_hook` 的時間軸轉成 action list（含按鍵放開、滾輪與間隔）；整形本體與 macOS 共用 `utils/input_macro/recorder_base.py`。 |
| `screen/win32_screen.py` | 171 | 螢幕尺寸與像素讀取。**每支 Win32 函式都明寫 argtypes/restype**（HDC 是指標寬度，走預設的 c_int 會截斷，錯誤會沉默地擴散到 GetPixel／ReleaseDC），並持有自己的 user32／gdi32 handle。import 時呼叫 `SetProcessDPIAware()`——**行程層級且不可還原**，實體↔邏輯座標換算請走 `utils/monitor_layout`。 |
| `window/windows_window_manage.py` | 566 | 視窗列舉／聚焦／關閉／最小化／幾何／所屬行程 PID／投遞式輸入（`auto_control_window` 的實作）。**每支 Win32 函式都明寫 argtypes/restype**，並持有自己的 user32 handle，避免把原型外溢到別的模組；hwnd 一律是 int。 |
| `message/window_message.py` | 111 | 直接對視窗送 `WM_*` 訊息（背景輸入）。 |
| `interception/_dll.py` | 254 | `interception.dll` 的延遲 ctypes 載入與結構定義。 |
| `interception/keyboard.py` | 70 | 經 Interception 驅動的鍵盤輸入（繞過部分反自動化偵測）。 |
| `interception/mouse.py` | 160 | 經 Interception 驅動的滑鼠輸入。 |

#### macOS（`osx/`，17 檔／1,011 行）

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `core/utils/osx_vk.py` | 119 | macOS 虛擬鍵碼表。 |
| `mouse/osx_mouse.py` | 216 | Quartz `CGEvent` 滑鼠事件。 |
| `keyboard/osx_keyboard.py` | 144 | Quartz 鍵盤事件。 |
| `keyboard/osx_keyboard_check.py` | 24 | 按鍵狀態查詢。 |
| `listener/osx_listener.py` | 268 | 專屬執行緒上的 listen-only `CGEventTap`＋自己的 `CFRunLoopRunInMode` 切片；不在 import 時建 `NSApplication`，也不用會卡住呼叫緒的 `AppHelper.runEventLoop()`。修飾鍵由 `flagsChanged` 的旗標還原成 press／release，座標取 `CGEventGetLocation`（左上原點，與重播送出的座標同一空間）。 |
| `record/osx_record.py` | 41 | 錄製。捕捉後的整形（舊版按下事件 Queue、時間軸、只錄滑鼠／只錄鍵盤）走共用的 `utils/input_macro/recorder_base.py`。 |
| `screen/osx_screen.py` | 143 | 螢幕擷取與尺寸（含 Retina 座標處理）。 |
| `pid/pid_control.py` | 53 | 以 PID 操作應用程式。 |

#### Linux X11（`linux_with_x11/`，22 檔／1,668 行）

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `core/utils/x11_linux_display.py` | 29 | Own the lazily acquired shared X11 operation display. |
| `core/utils/x11_serialized.py` | 63 | Let several threads share one python-xlib connection. |
| `core/utils/x11_linux_vk.py` | 231 | Resolve X11 key symbols on explicit table or legacy constant access. |
| `core/utils/x11_keymap.py` | 58 | Find the key, and the modifiers held with it, that type a character under the server's keymap. |
| `mouse/x11_linux_mouse_control.py` | 166 | XTest 滑鼠事件。 |
| `keyboard/x11_linux_keyboard_control.py` | 118 | XTest 鍵盤事件。 |
| `keyboard/x11_spare_keys.py` | 101 | Type characters the X keymap has no key for, by lending them a key the keyboard lacks. |
| `listener/x11_linux_listener.py` | 269 | Acquire and own an independent X11 RECORD connection on first observation. |
| `record/x11_linux_record.py` | 99 | X11 錄製：把 RECORD 回報的事件轉成共用的錄製格式。 |
| `screen/x11_linux_screen.py` | 76 | 螢幕尺寸與擷取。 |
| `uinput/_device.py` | 246 | `/dev/uinput` 封裝（核心層輸入，選用）。 |
| `uinput/keyboard.py` | 44 | uinput 鍵盤後端，介面與 X11 版一致。 |
| `uinput/mouse.py` | 130 | uinput 滑鼠後端。 |

#### Linux Wayland（`linux_wayland/`，25 檔／4,520 行）

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `_detect.py` | 77 | Wayland session 偵測與 CLI 工具探測。 |
| `_ydotool_cli.py` | 134 | 判定安裝的是哪一代 ydotool 命令列，擋掉會靜默失效的 0.1.x（對本專案送的 argv 回傳 0 卻不送任何事件）。 |
| `_ctypes_bind.py` | 75 | libei／liboeffis 共用的 ctypes 載入與 prototype 綁定。 |
| `_dbus_client.py` | 24 | 只用標準函式庫的 D-Bus session bus 客戶端（連線／認證／`Hello`／`AddMatch`／一次方法呼叫／等訊號）。portal 的回應是**指名送給發出呼叫的那條連線**,所以訂閱與呼叫必須同一條連線——這是 `gdbus monitor` + `gdbus call` 兩個行程做不到的事。 |
| `_input_state.py` | 47 | 不含 Qt／原生載入的失敗中繼資料與有界 cause 分類；先保留取消，再阻止權限拒絕改走 CLI。 |
| `_capture_owner.py` | 40 | 受管操作內的擷取：前後各核對同一操作仍有效且未撤權，否則丟棄影像。 |
| `_select_input.py` | 106 | 決定使用原生 libei 或 CLI shim；`active_backend()` 是 keyboard／mouse 的唯一入口，`emitted()` 僅容許未分類的選用後端缺席退回 CLI；明確原生選擇、權限／裝置／協定拒絕保持失敗。 |
| `_layout.py` | 83 | 版面原點的共用查詢。擷取與輸入不是同一個座標空間,差的就是這個原點:libei 的 region offset 是 `uint32`（描述不了負原點）,`ydotool mousemove --absolute` 的原點是合成器夾取的那個角落——兩條路都要減掉它,所以放在這裡而不是各自複製。讀數快取一秒——擷取那一側刻意不快取,但 ydotool 每次絕對移動都會問,不快取等於每次移動多開一個 `wlr-randr` 行程。 |
| `oeffis.py` | 230 | liboeffis 綁定：跑完 RemoteDesktop portal 交握，交出 EIS fd；請求後的拒絕／逾時／失敗保留明確狀態。 |
| `libei.py` | 688 | libei 綁定、撤銷閂鎖與只快取中繼資料的失敗狀態；完整握手（seat 綁定能力 → 由事件取得 device → start_emulating → 每次發送後 frame）。公開預設存取轉交 ei_default；直接建構仍在程序內。另負責絕對指標的座標空間:讀回裝置的 region,把版面座標映射進去,沒有任何 region 涵蓋就以 failed 拒絕，停止隱含 CLI 備援與後續點擊（不撤銷 sender）。  快取觀測不讀事件，完整就緒涵蓋全部請求的事件種類。 |
| `ei_protocol.py` | 116 | 有界事件批次與版本封包，嚴格驗證事件與數值。 |
| `ei_worker.py` | 161 | 子程序原生 EI 擁有者；逐請求回覆與輸入清理。 |
| `ei_transport.py` | 255 | 共用 owned channel 的 EI 客戶端；期限、取消、ACK 鎖內驗證與失敗保留。 |
| `ei_default.py` | 121 | 預設 EI 客戶端快取、被動診斷與明確重設。 |
| `mouse.py` | 390 | 滑鼠後端：移動、按鈕與捲動都 libei 優先，僅選用缺席時退回 ydotool；權限／裝置拒絕不重送；送往 libei 時垂直捲動軸取負（kernel `REL_WHEEL` 與 `wl_pointer` 正負號相反）。退到 ydotool 的絕對移動會先減掉版面原點（`--absolute` 是相對於版面左上角,不是版面座標的 `(0, 0)`),並依 `pointer_accel_mode()` 處理指標加速度——倍率讀不回來,只有操作者知道,所以由 `JE_AUTOCONTROL_WAYLAND_POINTER_ACCEL` 宣告:未設定＝每個行程警告一次後照送、`flat`＝已關掉加速度故靜靜送出、`strict`＝拒絕這次移動。 |
| `keyboard.py` | 209 | 鍵盤後端：按鍵／組合鍵 libei 優先，權限拒絕不改走 CLI；中斷時逐一釋放原後端已按下的鍵。文字仍用 wtype。 |
| `keymap.py` | 155 | 友善鍵名 → evdev key code。 |
| `capture.py` | 258 | 擷取分層：操作者自訂指令 → grim → gnome-screenshot → spectacle → portal。 |
| `portal.py` | 234 | `org.freedesktop.portal.Screenshot` 最後備援，直接講 D-Bus；未完成請求在原始 bus 上限時 Request.Close，保留原始控制，已完成 Response 不重複關閉。只需 session bus，不需 gdbus。 |
| `screen.py` | 296 | 螢幕後端；發布 `grab_image` 與 `layout_origin`（擷取畫面左上角的版面座標，有螢幕在主螢幕左側／上方時為負），全框架的擷取都經由它。 |
| `listener.py` / `record.py` | 60 / 45 | 監聽與錄製 stub（Wayland 限制）。 |

#### 行動裝置

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `android/adb_client.py` | 352 | `adb` CLI 的薄封裝。 |
| `android/client.py` | 129 | `uiautomator2.Device` 的延遲封裝。 |
| `android/find.py` | 111 | uiautomator2 widget 樹的元素查詢。 |
| `ios/client.py` | 126 | `facebook-wda`（WebDriverAgent）封裝。 |
| `ios/find.py` | 97 | XCUITest 無障礙查詢。 |
| `ios/input.py` | 94 | iOS 觸控與按鍵原語。 |
| `ios/screen.py` | 85 | iOS 裝置螢幕擷取與尺寸。 |

### 5.4 能力層 `utils/`（316 個子套件）

以下依主題分組。每個子套件都是獨立可匯入的無頭模組，不含任何 Qt 相依。


### 5.4.1 執行引擎與腳本資產

> 25 個套件、約 20,519 行。

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `utils/action_lint/` | 431 | action 檔 linter 與 JSON Schema 產生器；block 與一般指令共用巢狀 body 走訪（CI 用 `python -m` 進入點） |
| `utils/action_signing/` | 1,099 | action 檔 HMAC-SHA256 簽章與 Fernet 加密，`execute_files` 會強制驗簽 |
| `utils/checkpoint/` | 129 | 流程檢查點與續跑，讓長 action list 具持久性 |
| `utils/codegen/` | 1,363 | 由 action list 或結構化日誌產生 pytest／Python／Robot 候選；來源清單、靜態／乾跑驗證與原子 ZIP 審閱匯出。 |
| `utils/dag/` | 1,383 | 跨主機動作／受管任務 DAG；權限及停止傳遞、目的地完成／釋放驗證、去重與未知結果審閱 |
| `utils/decision_table/` | 112 | DMN 風格決策表：規則 + 命中策略，把分支外部化 |
| `utils/deterministic/` | 116 | 決定性執行控制：固定亂數種子 + 凍結時鐘 |
| `utils/action_journal/` | 866 | 結構化動作日誌：schema v1、寫入前遮罩、跨行程排序／尾端復原、executor 明確 scope 擷取與本機 parallel／DAG parent 傳遞；門面、AC／MCP、Script Builder 與 CLI 擷取／有界查閱；observer／路徑政策隨巢狀根與 workers 保留，Run History 查閱與手動 history 關聯共用相同來源。 |
| `utils/executor/` | 11,326 | **核心**。`Executor` 指令分派表（774 個 `AC_*`）、參數插值、乾跑、逐步 callback；`flow_control` 提供 34 個區塊指令（迴圈／分支／try／巨集／變數） |
| `utils/flow_debugger/` | 166 | action list 的單步除錯器與追蹤器 |
| `utils/input_macro/` | 490 | 定時輸入事件：錄製結果的整形（`timeline`／`InputRecorder`，Windows 與 macOS 共用）、重播與宣告式輸入序列 DSL |
| `utils/json/` | 112 | action JSON 檔讀寫與正規化格式化（`fmt --check` 的後端） |
| `utils/json_store/` | 435 | JSON 字典檔持久化的共用小工具（內部管線） |
| `utils/loop_guard/` | 158 | 機械式卡死迴圈偵測（agent loop 用） |
| `utils/plugin_loader/` | 147 | 掃描外部 Python 外掛目錄並註冊其 `AC_` callable |
| `utils/plugin_sdk/` | 80 | 外掛 SDK：透過 entry points 發佈／載入第三方 `AC_*` 指令 |
| `utils/project/` | 228 | 專案腳手架：建立目錄結構與範本 action 檔 |
| `utils/recording_edit/` | 165 | 不重錄的前提下裁切／過濾／縮放已錄製的 action list |
| `utils/saga/` | 115 | Saga 協調器：失敗時以 LIFO 補償動作回滾 |
| `utils/script_vars/` | 452 | 執行期變數作用域、插值與 context-local vault guard；受管操作拒絕隱式秘密存取 |
| `utils/skill_library/` | 145 | 具名可重用 action 序列（skill）的持久化倉庫 |
| `utils/state_machine/` | 314 | 宣告式有限狀態機驅動 action JSON；預設動作跨狀態共享單次執行範圍 |
| `utils/stubs/` | 325 | 為 `AC_*` 指令面產生型別 stub |
| `utils/test_record/` | 72 | 全域測試紀錄單例，記錄每個動作的參數與例外 |
| `utils/work_queue/` | 290 | 交易式工作佇列（dispatcher／performer），支撐大量批次執行 |

### 5.4.2 框架基礎設施

> 15 個套件、約 7,585 行。

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `utils/callback/` | 217 | Observer 模式：`callback_executor` 以字串名觸發功能；trigger 與 callback 共用秘密遮罩至錯誤處理結束 |
| `utils/config_bundle/` | 438 | 使用者設定的單檔匯出／匯入 |
| `utils/critical_exit/` | 132 | 監看緊急停止鍵的守護執行緒，用於中止失控腳本 |
| `utils/diagnostics/` | 370 | 跨子系統的「一切正常嗎」健檢，附 `python -m` 進入點 |
| `utils/dbus_client/` | 827 | 只用標準函式庫的 D-Bus session bus 客戶端。原本在 `linux_wayland/` 為 portal 交握而寫，AT-SPI 無障礙後端成為第二個使用者後搬到這裡（`utils/` 在分層上在各 OS 套件之上） |
| `utils/exception/` | 406 | **例外階層根**。框架錯誤繼承 `AutoControlException`（影像搜尋的「不在畫面上」是 `ImageNotFoundException`，輸入不能用是同層的 `ImageSearchInputException`；executor 收納家族外錯誤用的是 `AutoControlForeignException`）；`control_signals.py` 共用無 executor 相依的取消載體／分類，保留 MCP 與 history 舊匯入別名；`cancellation.py` 提供 Qt-free 協作式 token 與 immutable progress；另有集中式錯誤訊息（`exception_tags`）。 |
| `utils/failure_bundle/` | 232 | 可攜、已遮蔽的失敗診斷 ZIP（截圖 + 診斷 + log 尾段） |
| `utils/file_process/` | 40 | 目錄檔案列舉（`execute_dir` 的後端） |
| `utils/logging/` | 388 | `autocontrol_logger`、共用 handler、executor／CLI／REST／MCP／背景 run 的 vault 值遮罩與持久化診斷快照 |
| `utils/package_manager/` | 198 | 動態載入套件並把 executor 注入其中；載入前先過套件閘門（允許清單加上只能從 Python 呼叫的開關，工作區 X-12） |
| `utils/path_guard/` | 267 | 命令列及伺服器的路徑邊界、客戶端根目錄隔離與受管任務來源政策紀錄 |
| `utils/platform_id/` | 62 | 作業系統家族的單一判定點。`sys.platform` 原本在一百多處跟字面清單比對，而那些清單都沒有 BSD；`is_x11_unix()` 問的是「這是不是 X11 unix」，這才是守衛一直想問的問題 |
| `utils/process_memory/` | 3,596 | 內部受審 probe 的有界語意觀察、typed Windows provider、獨立映像檔觀測、自有啟動加釘選雜湊的 attestor 與失敗 handle 回收；`located_probe.py` 是以資料描述欄位位置的程式探針，供背景桌面使用；檔案證據不等於載入程式碼身分，原生驗收及 runtime 整合待完成 |
| `utils/shell_process/` | 376 | `ShellManager`：以 argv list 執行外部命令（禁用 `shell=True`） |
| `utils/start_exe/` | 36 | 啟動另一個執行檔行程 |

### 5.4.3 排程、觸發與背景監看

> 11 個套件、約 4,643 行。

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `utils/hotkey/` | 925 | 全域熱鍵守護行程，把 OS 層熱鍵綁到 action 檔（Win/macOS/X11 三後端） |
| `utils/idle_keepawake/` | 245 | 偵測使用者閒置時間並在無人值守執行期間阻止系統睡眠 |
| `utils/lock_session/` | 200 | 鎖定工作站、等待解鎖並分類鎖定狀態轉換 |
| `utils/observer/` | 276 | 反應式畫面觀察者；每條規則涵蓋 predicate／handler 的秘密遮罩與隔離 |
| `utils/recurrence/` | 482 | RFC 5545 重複規則解析與發生時間展開 |
| `utils/scheduler/` | 524 | 間隔式與 cron 式的 action JSON 排程器 |
| `utils/session_guard/` | 62 | 驅動輸入前先偵測工作階段是否已鎖定／非互動 |
| `utils/triggers/` | 1,498 | 事件驅動觸發引擎：影像／視窗／像素／檔案／webhook／IMAP 郵件 |
| `utils/voice/` | 109 | 語音指令路由：把辨識到的語句對應到 `AC_*` action list |
| `utils/watchdog/` | 232 | 背景彈窗／中斷看門狗；每條規則涵蓋 matcher／action 與錯誤日誌的秘密遮罩 |
| `utils/watcher/` | 90 | 無頭輪詢原語：滑鼠位置、像素顏色、log tail |

### 5.4.4 輸入模擬與動作品質

> 22 個套件、約 3,015 行。

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `utils/act_in_view/` | 86 | 先把目標捲進視野，待其可操作後再動作 |
| `utils/act_modes/` | 69 | actionability 閘門之上的 trial／force 動作模式 |
| `utils/action_effect/` | 109 | 判定一個動作是否真的產生效果，並歸因到目標區域 |
| `utils/action_grounding/` | 83 | 動作前的接地守衛（邊界檢查 + 吸附到元素） |
| `utils/actionability/` | 199 | 動作前就緒閘門（可見 + 穩定 + 啟用 + 未被遮擋） |
| `utils/ensure_state/` | 74 | 冪等地把控制項／設定帶到期望狀態 |
| `utils/field_entry/` | 79 | 清空再輸入的欄位填寫慣用法（Playwright `fill`） |
| `utils/gamepad/` | 335 | 虛擬遊戲手把後端（Windows ViGEmBus 驅動） |
| `utils/humanize/` | 210 | 擬人輸入：貝茲曲線滑鼠路徑 + 抖動打字節奏 |
| `utils/ime_state/` | 150 | 讀取即時 IME 組字／轉換狀態，確保 CJK 輸入安全 |
| `utils/key_hold/` | 117 | 按住按鍵一段時間，或以固定頻率自動重複 |
| `utils/modifier_state/` | 81 | 跨一組動作按住修飾鍵，並保證安全釋放 |
| `utils/mouse_path/` | 110 | 多路徑點滑鼠手勢（沿折線移動或拖曳） |
| `utils/mouse_relative/` | 59 | 相對位移滑鼠移動 |
| `utils/postcondition/` | 157 | 宣告式的動作預期結果規格，對照畫面驗證 |
| `utils/step_repair/` | 136 | 失敗／無效動作的修復策略（自我修正迴圈） |
| `utils/table_grid_fill/` | 189 | 以 OCR 文字填滿格線表格，取得可定址的表格 |
| `utils/input_reach/` | 111 | 送出去的輸入到不到得了：桌面鎖定查詢（免費）＋ 實際送一個 F13 確認沒有被過濾（有副作用，只給診斷用） |
| `utils/keyboard_layout/` | 182 | 向系統問「這個鍵盤配置下每個鍵印出什麼字」（`ToUnicodeEx`），問不到退回 US 對照表 |
| `utils/text_unicode/` | 173 | 輸入任意 Unicode（emoji／CJK／重音字）：優先送字元按鍵事件，不支援時退回剪貼簿貼上 |
| `utils/tween_drag/` | 188 | 沿曲線的緩動插值拖曳；`_drag_through` 是它與 `drag_path` 共用的按下／移動／放開（`step_delay_s`、`settle_s` 節奏，失敗時在 `finally` 裡於最後到達點放開） |
| `utils/verify_field/` | 118 | 打字後讀回欄位，確認內容確實落地 |

### 5.4.5 影像辨識與畫面分析

> 37 個套件、約 6,862 行。

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `utils/annotate/` | 192 | 截圖標註：畫框、highlight、箭頭、標籤；`fonts.py` 為非 ASCII 文字挑選已安裝字型（影片字幕共用） |
| `utils/barcode/` | 75 | 一維條碼（EAN／UPC）解碼，解碼器可注入 |
| `utils/color_match/` | 152 | 在 HSV 通道上做顏色感知的樣板比對 |
| `utils/color_region/` | 106 | 以顏色定位畫面區域（遮罩 + 連通元件） |
| `utils/color_stats/` | 103 | 區域顏色統計：平均色與主色 |
| `utils/coordinate_space/` | 93 | 模型網格座標與實體像素之間的座標空間對映 |
| `utils/cv2_utils/` | 1,162 | OpenCV 基礎層：擷取後端選擇（`screen_grabber`，Pillow／mss 或平台後端）、截圖、`[left, top, right, bottom]` 區域擷取（`region_capture`，Windows 經 `grab_logical` 涵蓋所有螢幕）、樣板比對（走 `grab_logical`，涵蓋所有螢幕）、螢幕錄影、影片錄製（兩者都經 `frame_clock` 依 fps 配速）、連通元件、影像堆疊的取用口（`optional`，Windows arm64 沒有 wheel 時語意報錯）、非 ASCII 路徑也讀寫得到的影像檔存取（`image_file`） |
| `utils/edge_lines/` | 131 | 以 Hough 轉換偵測線條／格線／分隔線 |
| `utils/edge_match/` | 118 | 邊緣形狀（Chamfer／距離轉換）樣板比對 |
| `utils/feature_match/` | 149 | ORB 特徵比對：在旋轉／縮放／主題變更下定位樣板 |
| `utils/hsv_segment/` | 103 | HSV 色彩空間分割（抗光照的顏色遮罩 + blob 框） |
| `utils/icon_classify/` | 151 | 從像素形狀判斷一個框是哪一類元件 |
| `utils/image_dedup/` | 100 | 感知雜湊影像去重（Pillow aHash/dHash） |
| `utils/image_quality/` | 81 | 在 OCR／比對前評分影像品質（銳利度／對比／亮度） |
| `utils/img_histogram/` | 112 | 顏色直方圖指紋與變化偵測（抗光照） |
| `utils/marks_layout/` | 175 | Set-of-Marks 標籤的不重疊排版與可讀配色 |
| `utils/match_autothresh/` | 121 | 由畫面各處最佳分數的最大落差決定門檻，免去手動調 `min_score` |
| `utils/match_ensemble/` | 66 | 多樣板共識比對（多張參考圖投票到同一位置） |
| `utils/match_stability/` | 69 | 比對前的靜止閘門與跨影格的比對持續性 |
| `utils/match_trust/` | 154 | 樣板比對可信度評分（次峰比 + peak-to-sidelobe） |
| `utils/monitor_layout/` | 565 | 多螢幕／虛擬桌面幾何（在哪個螢幕、位置、重映射）＋ `logical_frame` 以滑鼠座標空間擷取畫面 |
| `utils/motion_regions/` | 77 | 兩影格間的局部變化／活動偵測（absdiff） |
| `utils/perceptual_diff/` | 203 | 感知式（YIQ）影像差異，抑制反鋸齒邊緣誤報 |
| `utils/preprocess/` | 276 | OCR／比對前的影像前處理（灰階、二值化、去傾斜…） |
| `utils/qr/` | 85 | 從影像或螢幕區域解碼 QR code（OpenCV） |
| `utils/rotated_match/` | 203 | 容忍旋轉與縮放的樣板比對（尺度空間 × 角度掃描） |
| `utils/saliency/` | 113 | 頻譜殘差視覺顯著性：顯著圖與排序後的顯著區域 |
| `utils/scale_detect/` | 105 | 偵測樣板實際渲染的顯示縮放／視覺 DPI |
| `utils/screen_grid/` | 146 | 供 VLM 接地用的粗粒度標號網格（點 ↔ 格對映） |
| `utils/set_of_marks/` | 201 | Set-of-Marks 疊圖：為畫面元素編號供 VLM 指認 |
| `utils/shape_locator/` | 108 | 以邊緣／輪廓偵測定位元件（矩形／形狀，免樣板） |
| `utils/ssim/` | 163 | 結構相似度比較：感知分數 + 變化區域 |
| `utils/subpixel_match/` | 108 | 以二次曲面擬合做次像素級比對精修 |
| `utils/theme_normalize/` | 94 | 主題無關的影像正規化，讓亮色樣板能配對深色模式 |
| `utils/video_report/` | 184 | 影片步驟疊圖報告：把截圖加字幕串成操作導覽影片 |
| `utils/visual_match/` | 577 | 會回傳信心值的樣板比對（分數、多尺度、find-all + NMS）；擷取走 `grab_logical`，命中座標已加回虛擬桌面原點，單色樣板直接拒收；`image_source.py` 是比對與影像分析模組共用的 `ImageSource` 別名（型別契約允許的 numpy 陣列 `Any` 邊界，列在 `SDK_ANY_ADAPTERS`） |
| `utils/visual_regression/` | 241 | 桌面 GUI 的視覺回歸測試（黃金圖比對） |

### 5.4.6 OCR 與文字理解

> 19 個套件、約 3,961 行。

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `utils/bidi_check/` | 138 | 雙向文字 QA（bidi 控制碼、巢狀平衡、Trojan-source 掃描） |
| `utils/column_layout/` | 167 | 從垂直空白推斷欄位，處理無框線表格 |
| `utils/confusables/` | 146 | 易混淆／同形字偵測（Unicode 欺騙骨架） |
| `utils/form_fields/` | 160 | 多方向關聯表單標籤與值，並讀取核取方塊狀態 |
| `utils/fuzzy/` | 111 | 模糊字串比對與去重（預設 difflib，有 rapidfuzz 則優先） |
| `utils/grid_locator/` | 103 | 以 (row, column) 從邊界框定址表格／網格儲存格 |
| `utils/guardrail/` | 117 | 針對畫面／OCR 文字的啟發式 prompt-injection 防護 |
| `utils/heading_segment/` | 71 | 判定 OCR 行是標題或內文，建出文件大綱 |
| `utils/near_dup/` | 108 | 近似重複文字偵測（SimHash／MinHash） |
| `utils/ocr/` | 1,450 | OCR 引擎門面 + 三個後端（Tesseract／EasyOCR／PaddleOCR）、版面結構化與跨詞比對（`text_span`）、Tesseract 的尋找／設定／健康檢查（`tesseract_setup`） |
| `utils/pii_text/` | 174 | 自由文字中的 PII 偵測與遮蔽（email／電話／SSN／卡號／IP／IBAN） |
| `utils/readability/` | 140 | 可讀性評分（Flesch、Flesch-Kincaid、Gunning Fog、SMOG、ARI） |
| `utils/reading_flow/` | 165 | 以遞迴 XY-cut 推導欄位感知的閱讀順序 |
| `utils/search_index/` | 183 | 記憶體內 BM25／TF-IDF 全文檢索 |
| `utils/text_blocks/` | 89 | 把 OCR 行組成段落與項目符號／編號清單 |
| `utils/text_diff/` | 215 | unified diff 產生、套用與三方合併 |
| `utils/text_normalize/` | 84 | Unicode 正規化與 slug 產生 |
| `utils/text_regions/` | 168 | 免模型的畫面文字區域偵測（MSER）：區域與行 |
| `utils/text_similarity/` | 172 | 字串距離度量（文字比對用） |

### 5.4.7 無障礙樹與原生控制項

> 16 個套件、約 5,244 行。

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `utils/a11y_audit/` | 362 | 以無障礙樹 + OCR 進行無障礙與 i18n 稽核 |
| `utils/accessibility/` | 3,686 | 跨平台無障礙樹定位與錄製；Windows UIA／macOS AX／null 三後端。支援限定視窗（換搜尋起點，不是過濾）、逐節點可中斷走訪、`IUIAutomation2` 連線逾時、名稱子字串比對與排序、`control_get_state` 一次讀完值／勾選／選取／數值（密碼欄位不回內容） |
| `utils/ax_events/` | 35 | 反應式 UIA 事件等待（focus-changed） |
| `utils/ax_props/` | 44 | 讀取豐富 UIA 屬性（enabled／offscreen／help／status／快捷鍵） |
| `utils/ax_text/` | 105 | 透過 UIA TextPattern 取得原生文字（讀取／尋找／選取／屬性） |
| `utils/ax_tree_walk/` | 119 | 可讀、可定址的無障礙樹後處理（角色名 + 節點路徑） |
| `utils/contrast_map/` | 131 | 取樣實際顏色以評定畫面文字的可讀性（WCAG） |
| `utils/control_patterns/` | 91 | 延伸 UIA 控制項模式動作（Expand／Select／Range／Scroll） |
| `utils/cvd_simulate/` | 140 | 模擬色覺缺陷並標示在該狀況下會撞色的顏色 |
| `utils/element_repository/` | 118 | 原生 UI 元素的具名定位器倉庫（object repository） |
| `utils/focus_order/` | 124 | 鍵盤焦點順序：預期 Tab 序列、WCAG 稽核與設定焦點 |
| `utils/legacy_accessible/` | 45 | MSAA 橋接，處理 UIA 無法建模的舊控制項 |
| `utils/selection_view/` | 60 | 容器選取狀態與檢視切換（Selection／MultipleView 模式） |
| `utils/table_pattern/` | 68 | 原生表格的表頭與儲存格定址（UIA TablePattern／GridItem） |
| `utils/transform_window/` | 73 | 以 UIA Transform／Window 模式移動、調整大小與視窗狀態 |
| `utils/virtualized/` | 43 | 實體化虛擬化清單／網格中的離屏項目 |

### 5.4.8 元素定位、自我修復與智慧等待

> 23 個套件、約 6,369 行。

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `utils/ab_locator/` | 389 | A/B 定位器框架：同時競速 N 種策略並記錄各自勝率 |
| `utils/adaptive_timeout/` | 92 | 由觀測到的步驟耗時推導等待逾時，而非硬猜 |
| `utils/anchor_locator/` | 477 | 錨點定位器：以空間關係組合 影像／OCR／VLM／a11y 四種來源 |
| `utils/app_idle/` | 113 | 等應用程式不再忙碌，再驅動下一步 |
| `utils/change_localize/` | 83 | 把畫面變化歸因到實際改變的元素框 |
| `utils/critic_features/` | 88 | 每步的 critic 特徵集合與規則式步驟評分 |
| `utils/element_diff/` | 94 | 跨影格的幾何感知元素比對（穩定 ID、移動追蹤） |
| `utils/element_parse/` | 127 | 融合並排序畫面元素框（IoU、合併、多來源融合、閱讀順序） |
| `utils/element_proposal/` | 92 | 免樣板、免模型地從原始像素提出乾淨元素清單 |
| `utils/element_scoring/` | 105 | 加權候選評分（角色 + 名稱相似度 + 鄰近度 + 啟用狀態） |
| `utils/expect_poll/` | 153 | 反覆取值直到符合條件（Playwright `expect.poll` 風格） |
| `utils/grounding_consensus/` | 174 | 對同一目標的多個接地提案做自我一致性投票 |
| `utils/heal_analytics/` | 120 | 自癒事件記錄的分析（治癒率、脆弱定位器） |
| `utils/locator_chain/` | 112 | 可組合／可過濾的候選定位器（chained-locator 慣用法） |
| `utils/locator_repair/` | 147 | 自癒回寫：把修正後的定位器持久化 |
| `utils/observation/` | 90 | 供 VLM／agent 接地用的 token 預算內、帶索引的 a11y 文字觀察 |
| `utils/observation_delta/` | 122 | token 預算內的觀察差異：兩個 UI 影格之間變了什麼 |
| `utils/screen_state/` | 191 | 語義畫面狀態：快照／差異與結構化畫面描述 |
| `utils/scroll_find/` | 103 | 捲動直到目標影像／文字可見 |
| `utils/self_healing/` | 2,242 | 執行時自癒定位與固定 PNG 版本比較、明確母體／延遲／來源報告 |
| `utils/semantic_recording/` | 513 | 為錄製內容加上語義錨點，支援換機重播與自癒重播 |
| `utils/settle_detector/` | 79 | 以純函式介面判定 UI 是否已靜止 |
| `utils/smart_waits/` | 663 | 智慧等待：以影格差異取代 `time.sleep` |

### 5.4.9 AI / Agent / LLM

> 14 個套件、約 63,753 行。

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `utils/a2a/` | 92 | A2A（agent-to-agent）agent card 產生 |
| `utils/agent/` | 2,853 | 閉環 Computer-Use Agent 主迴圈 + Anthropic／OpenAI／Computer-Use 三後端 |
| `utils/agent_runtime/` | 35,159 | 受管任務、服務、控制權世代、結果驗證與本機推論；所有入口共用執行層。 |
| `utils/agent_memory/` | 178 | agent 的持久化情節記憶（goal → trajectory → outcome） |
| `utils/agent_replay/` | 67 | 可攜的 agent 軌跡追蹤（記錄 observation→action 並重播） |
| `utils/agent_trace/` | 172 | agent 可觀測性：OpenTelemetry GenAI 慣例的 LLM span |
| `utils/cost_telemetry/` | 386 | 每次呼叫的 LLM 成本遙測：token 數 + 估算美金 |
| `utils/cua_action/` | 204 | 標準化 computer-use 動作結構（Anthropic／OpenAI → `AC_*`） |
| `utils/llm/` | 413 | 自然語言 → action list 規劃器 + Anthropic／null 後端；規劃執行隔離頂層變數並沿用巢狀範圍 |
| `utils/mcp_registry/` | 97 | MCP registry `server.json` 資訊清單產生（可被發現） |
| `utils/mcp_server/` | 23,092 | **無頭 MCP 伺服器**（預設註冊 843 個工具＝824 個 `ac_*` + 19 個別名）：stdio + HTTP 傳輸、工具工廠與處理器、資源、prompt、稽核、限流、外掛熱重載 |
| `utils/tool_use_schema/` | 194 | 把 `AC_*` 指令匯出成 Claude／OpenAI 的 tool-use schema |
| `utils/trajectory_eval/` | 132 | agent 軌跡評估：依評分規準為一次執行打分 |
| `utils/vision/` | 714 | VLM 元素定位器（依描述找元素）+ Anthropic／OpenAI／null 後端 |

### 5.4.10 遠端桌面與 USB

> 6 個套件、約 34,453 行。

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `utils/admin/` | 505 | 多主機管理主控台：平行輪詢 N 個 AutoControl REST 端點 |
| `utils/config_sync/` | 8,669 | 持久化設定與條件交易：`contract.py` 管理有限 JSON 與協定例外；`store.py` 以 SQLite 原子比較版本／記錄重送收據；`routes.py` 提供第二版 HTTP 與明確盲寫相容；`commands.py` 共用 AC／MCP／Builder；`client.py` 條件提交，另有因果模型、peer ledger 與本機 SQLite outbox；第三版 /causal 交易已接上確認／退休／回收與刪除憑證；client／outbox 已接上原請求重送、有界 CAS 重合併及原子快照確認；持久化控制、原子本機 full-resync／舊待送退役與歷史收據已接上。本機資產工具另提供 manifest、整版雜湊驗證與不可變目錄發布；七種來源 adapters 保存可攜因果 profiles；workspace INI 與 GUI 共用偏好正規化。來源／outbox 與原子 full-resync 基準已由 SyncWorkspace 協調；引用資產以不可變分塊／完整 hash 收據、具驗證 HTTP 與完整 profile 串流發布接上；Sync UI 仍屬 C3。 |
| `utils/device_matrix/` | 245 | 行動裝置矩陣：同一 action list 於多台裝置平行執行 |
| `utils/remote_desktop/` | 18,355 | **遠端桌面子系統**：TCP／WebSocket／WebRTC 三條傳輸路徑、主機與檢視端、訊令伺服器、TURN／中繼、多檢視者、錄影、信任清單、TOTP、稽核鏈；私有選用功能模組保留整組匯入結果。 |
| `utils/usb/` | 5,558 | 跨平台 USB 列舉／熱插拔／裝置直通（WinUSB、IOKit、libusb 後端 + ACL + WebRTC DataChannel 通道） |
| `utils/usbip/` | 1,121 | USB/IP 線路協定主機端（協定封包、TCP 伺服器、libusb URB 後端） |

> **2026-10-09 第三輪新增的模組**（各自的子套件列在 §5.4 的原表格裡，這裡只列檔名與職責）：
> `utils/executor/run_control.py`（可停止的執行：`StopToken`、`stoppable_run`、`AC_run_stoppable`／`AC_stop_execution`／`AC_list_executions`）、
> `utils/config_sync/{bucket,merge,device,blobs}.py`（由 `client.py` 拆出的 bucket 與合併、裝置 id、資產 blob 儲存）、
> `utils/remote_desktop/input_send_queue.py`（viewer 輸入的有界送出佇列）、`utils/codegen/candidate_diff.py`（候選腳本與現有內容的 diff）、
> `utils/mcp_server/{_http_responses,_http_origin}.py`（由 `http_transport.py` 拆出）、`utils/action_signing/_private_file.py`（私鑰檔只給目前使用者；`write_private_text` 也供 TURN 設定與 socket token 原子寫入）、
> `wrapper/{capability_probes,capability_states}.py`（Windows／macOS 的唯讀能力探測）、`gui/remote_desktop/connection_recent.py`（Quick Connect 的 Recent 清單）。
> **2026-10-09 第四輪新增的模組**：`utils/thread_bound.py`（只在設定它的執行緒上有效的 context 變數，RBAC 身分、裝置綁定、自愈標記與 stop token 共用）、
> `utils/accessibility/backends/windows_automation.py`（每個執行緒的 COM apartment 與 UIAutomation 物件）、
> `gui/_weak_call.py`（弱參照持有的工作回呼）、`gui/_qt_typed.py`（對真實 Qt 型別檢查用的小工具）。
> 之後新增：`gui/script_builder/one_time_dialog.py`（Script Builder 的一次性值對話框，值只留在記憶體）、`gui/_authorize.py`（分頁呼叫特權功能前先問 RBAC，拒絕顯示在分頁中而不是從 slot 拋出）、`gui/_secret_field.py`（預設遮蔽、可切換顯示與複製的 token／密碼欄）、`gui/_latest_decoder.py`（在各檢視自己的執行緒解碼最新影像，較新的來源取代尚未解碼的）、`gui/_i18n_cells.py`（文字來自語言檔的表格與清單儲存格，切換語言時以新語言重繪）。
> `utils/executor/result_hook.py`（每次執行、每個執行緒的指令結果掛鉤，巢狀指令也回報）。

### 5.4.11 伺服器、網路協定與外部整合

> 24 個套件、約 8,873 行。

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `utils/acme_v2/` | 634 | 完整 ACME v2 用戶端（RFC 8555），不依賴 certbot |
| `utils/chatops/` | 1,127 | Chat-ops bot：接收 Slack／Discord／webhook 的 slash 指令並路由到動作 |
| `utils/cookie_jar/` | 203 | RFC 6265 cookie jar |
| `utils/email_send/` | 138 | SMTP 寄信（email 觸發器的發送端搭檔） |
| `utils/events/` | 106 | 對外 CloudEvents 發送（執行生命週期事件） |
| `utils/http_cassette/` | 258 | 錄製／重播 HTTP 互動，做離線決定性 API 測試 |
| `utils/http_client/` | 543 | 零依賴 HTTP(S) 用戶端，供 action 步驟呼叫 API |
| `utils/http_conditional/` | 150 | 條件式 HTTP 請求與快取驗證器 |
| `utils/http_content/` | 158 | HTTP 內容協商與回應解壓縮 |
| `utils/http_problem/` | 122 | RFC 9457 problem+json 解析 |
| `utils/jwt/` | 278 | JWT（HMAC 家族）編碼、解碼與 claim 驗證 |
| `utils/link_header/` | 176 | RFC 8288 Link header 解析與分頁 |
| `utils/multipart/` | 224 | multipart/form-data 建構與解析 |
| `utils/notify/` | 108 | 跨平台桌面通知 |
| `utils/notify_channels/` | 105 | 對外聊天／webhook 通知（Slack／Discord／Teams／raw） |
| `utils/otp/` | 37 | TOTP 一次性密碼產生（自動化 2FA 登入） |
| `utils/outbox/` | 208 | 交易式 outbox，保證至少一次的事件投遞 |
| `utils/pytest_plugin/` | 286 | pytest 外掛 + BDD step library（`pytest11` entry point） |
| `utils/rest_api/` | 2,313 | 純標準庫 REST 前端：路由、Bearer 驗證、限流、Prometheus 指標、OpenAPI 3.1 產生 |
| `utils/socket_server/` | 674 | 先以 `AUTH <token>` 驗證、再執行 action JSON 的執行緒式 TCP 指令伺服器與用戶端（預設綁 127.0.0.1） |
| `utils/sse_client/` | 145 | Server-Sent Events 用戶端解析 |
| `utils/tls_acme/` | 478 | TLS 自動化：HTTP-01 挑戰伺服器、金鑰／CSR、自動續期 |
| `utils/url_canon/` | 194 | RFC 3986 URL 正規化與查詢字串工具 |
| `utils/webrunner_bridge/` | 208 | 把 action JSON 橋接到 WebRunner（`je_web_runner`） |

### 5.4.12 報表、可觀測性與測試治理

> 34 個套件、約 8,078 行。

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `utils/anomaly/` | 114 | 單一序列異常偵測 |
| `utils/approval/` | 131 | Approval testing：以核可基準線驗證產出物 |
| `utils/assertion/` | 914 | 斷言 DSL：畫面狀態驗證 + 組合子 |
| `utils/baggage/` | 123 | W3C Baggage 傳遞 |
| `utils/canonical_log/` | 96 | canonical log line 與結構化 JSON 日誌 |
| `utils/ci_annotations/` | 65 | 由執行結果輸出 CI 工作流程註記（GitHub Actions） |
| `utils/compliance/` | 166 | 合規：把治理證據對應到 SOC2／ISO 27001 控制項 |
| `utils/failure_hooks/` | 417 | 失敗 → 工單自動化：開 Jira／Linear／GitHub issue |
| `utils/failure_signature/` | 76 | 把錯誤訊息正規化成穩定的 SHA-256 失敗簽章並分群 |
| `utils/flake_cluster/` | 112 | 以共同失敗 Jaccard 相似度為易碎測試分群 |
| `utils/flakiness/` | 151 | 以執行歷史分析不穩定測試 |
| `utils/generate_report/` | 342 | HTML／JSON／XML 三種報表產生器（Template Method） |
| `utils/media_assert/` | 291 | 媒體斷言：音訊活動與影片動態檢查 |
| `utils/observability/` | 715 | Prometheus 格式指標 + OpenTelemetry 相容 trace + `/metrics` 匯出伺服器 |
| `utils/otlp_export/` | 114 | OTLP/JSON span 匯出 |
| `utils/percentiles/` | 119 | 可合併的串流延遲摘要與精確百分位數 |
| `utils/process_doc/` | 108 | 由錄製的 action list 產生逐步 SOP 文件 |
| `utils/process_mining/` | 131 | 流程探勘：從動作日誌挖掘可自動化的候選 |
| `utils/profiler/` | 466 | 逐動作效能剖析器 + 資源剖析器 |
| `utils/quarantine/` | 204 | 易碎測試隔離區，讓套件執行器跳過已知不穩定案例 |
| `utils/run_diff/` | 143 | 兩次執行軌跡的差異（LCS 對齊：新增／移除／狀態翻轉／退化） |
| `utils/run_history/` | 706 | 執行歷史、產出物與非擁有式 journal 連結；明確手動 scope 與既有 owner 的 context 傳入本機 workers，清理 history 不刪日誌檔 |
| `utils/sarif/` | 187 | 以 SARIF 2.1.0 匯出發現項，供 GitHub／Azure code scanning |
| `utils/slo/` | 115 | SLO 評估：SLI、錯誤預算與多視窗燃燒率告警 |
| `utils/smoothing/` | 67 | 數列移動平均平滑 |
| `utils/soft_assert/` | 81 | 軟斷言：累積檢查並在區塊結束時一次拋出 |
| `utils/stats/` | 238 | 描述統計與 A/B 顯著性檢定（純標準庫） |
| `utils/step_timeline/` | 87 | 每次執行的步驟瀑布圖與瓶頸（關鍵路徑）步驟排名 |
| `utils/test_select/` | 134 | 以執行歷史做風險導向的測試選取 |
| `utils/test_shard/` | 106 | 以耗時為權重的套件切分與分片結果合併 |
| `utils/test_suite/` | 560 | QA 套件編排：把扁平 action list 評分為測試案例 + CI 報表 |
| `utils/time_travel/` | 398 | 錄製 session 的時光回溯除錯（控制器 + 播放器） |
| `utils/timeseries/` | 177 | 時間序列轉換（rate／降採樣／重採樣） |
| `utils/trace_context/` | 224 | W3C Trace Context 傳遞 |

### 5.4.13 資料來源、結構驗證與 i18n

> 24 個套件、約 5,316 行。

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `utils/checksum/` | 160 | 檢查碼演算法：Luhn、Verhoeff、Damm、ISO 7064 MOD 97-10 |
| `utils/config_schema/` | 144 | 型別化設定結構驗證 |
| `utils/data_drift/` | 151 | 分布漂移偵測 |
| `utils/data_profile/` | 169 | 資料剖析與結構推斷 |
| `utils/data_quality/` | 232 | 資料品質：列結構驗證、欄位擷取、遮蔽 |
| `utils/data_source/` | 241 | 資料驅動執行：從 CSV／JSON／SQLite／Excel 載入資料列 |
| `utils/dataset_diff/` | 116 | 表格資料列差異比對（CDC 風格） |
| `utils/gettext_catalog/` | 376 | GNU gettext 目錄 I/O（解析 .po、編譯／讀取 .mo、訊息查詢） |
| `utils/i18n_test/` | 235 | 國際化／在地化測試輔助 |
| `utils/json_contract/` | 158 | JSON 契約／快照比對：`match_json`、`diff_json`、`snapshot_json` |
| `utils/json_patch/` | 352 | JSON Pointer（6901）、JSON Patch（6902）與 Merge Patch（7386） |
| `utils/json_schema/` | 666 | JSON Schema（Draft 2020-12 子集）驗證 |
| `utils/jsonpath/` | 361 | 精簡 JSONPath 查詢 |
| `utils/list_format/` | 82 | 地區感知清單格式化（CLDR 風格的「A、B 和 C」） |
| `utils/locale_collation/` | 139 | 地區感知字串排序（決定性多層排序鍵） |
| `utils/locale_parse/` | 99 | 地區感知數字／貨幣／日期解析與格式化（選用 babel） |
| `utils/message_format/` | 389 | ICU-lite MessageFormat（plural／select／selectordinal） |
| `utils/office/` | 233 | Office 文件無頭讀寫（Excel／Word／PowerPoint） |
| `utils/pdf/` | 125 | PDF 讀取與斷言（選用 pypdf 後端） |
| `utils/referential/` | 83 | 跨資料集的參照完整性檢查 |
| `utils/schema_compat/` | 207 | JSON Schema 相容性分級 |
| `utils/sql/` | 88 | 對 SQLite 的臨時唯讀 SQL 查詢 |
| `utils/test_data/` | 211 | 帶種子的合成測試資料產生（純標準庫） |
| `utils/xml/` | 299 | XML 檔讀寫與結構變更（`defusedxml`） |

### 5.4.14 安全、機密與合規

> 13 個套件、約 5,000 行。

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `utils/config_redaction/` | 86 | 設定結構與 log 字串的機密遮蔽 |
| `utils/egress/` | 173 | 無頭 HTTP 用戶端的網路外連允許清單守衛 |
| `utils/governance/` | 263 | 治理：maker-checker 核准閘門與即時憑證租約 |
| `utils/license_policy/` | 287 | 以 SBOM 元件評估 SPDX 授權允許／拒絕政策 |
| `utils/provenance/` | 126 | SLSA 建置來源證明（in-toto v1） |
| `utils/rbac/` | 2,073 | 角色型存取控制：使用者與權杖驗證、REST／MCP／executor 的能力政策，`deferred.py` 將背景工作綁定註冊者並在觸發時重新驗證來源 store；不保存 bearer token。；MCP 的 tool_classification.py 擁有明確畫面／呼叫者資料清單、標準別名與混合參數權限；未知唯讀提示要求 read_data；command_review.py 記錄 `COMMAND_CAPABILITIES` 以外每個 `AC_*` 指令的審查（只需提交入口的 drive_input），新指令未分類時 CI 失敗 |
| `utils/redaction/` | 573 | 截圖遮蔽層：規則偵測 + 政策 + 協調器（上傳 VLM 前先遮） |
| `utils/sbom/` | 170 | SBOM（CycloneDX）產生 |
| `utils/secret_ref/` | 242 | URI scheme 形式的值參照解析 |
| `utils/secrets/` | 383 | 加密機密儲存庫，供 `${secrets.NAME}` 解析 |
| `utils/secrets_scan/` | 138 | 掃描 action JSON／資料中應入庫卻硬編碼的機密 |
| `utils/vex/` | 178 | OpenVEX 陳述撰寫與漏洞分類處置 |
| `utils/vuln_scan/` | 308 | 以 OSV 比對 SBOM 元件的漏洞（純標準庫） |

### 5.4.15 韌性、流量控制與設定

> 14 個套件、約 2,213 行。

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `utils/artifact_store/` | 148 | S3 相容產出物儲存（報表／截圖／錄影） |
| `utils/assets/` | 208 | 環境範圍的型別化資產／設定儲存（UiPath Assets 風格） |
| `utils/bulkhead/` | 141 | Bulkhead 併發隔離 + 伺服器限流標頭解析 |
| `utils/chaos/` | 153 | 決定性混沌實驗（穩態假說 + 故障注入） |
| `utils/dedup_window/` | 72 | 時間視窗內的訊息去重 |
| `utils/dotenv/` | 222 | `.env` 檔解析與序列化 |
| `utils/feature_flags/` | 191 | 功能旗標評估，含目標規則與決定性灰度 |
| `utils/idempotency/` | 158 | 冪等鍵儲存與已存回應重放 |
| `utils/layered_config/` | 114 | 分層設定解析 |
| `utils/optimistic/` | 137 | 樂觀併發的版本化儲存 |
| `utils/rate_limit/` | 234 | 用戶端限流：token bucket、滑動視窗、throttle |
| `utils/resilience/` | 166 | 韌性原語：退避重試與斷路器 |
| `utils/retry_budget/` | 175 | 重試預算：以牆鐘期限與 full jitter 約束重試 |
| `utils/sequence_gap/` | 94 | 逐串流的序號缺口偵測 |

### 5.4.16 系統、視窗與剪貼簿

> 19 個套件、約 12,536 行。

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `utils/background_desktop/` | 7,720 | Background desktops where agents launch, see and drive applications without touching the user's desktop.（兩種模式：`hidden` 以 `CreateDesktopW` 另開桌面、程式以 `lpDesktop` 啟動；`offscreen` 給 GPU 繪製的程式，跑在使用者桌面上，`_offscreen.py` 的 `WindowParker` 以視窗事件 hook 把 job 內程式的視窗停到所有螢幕之外（以最小化啟動、空區域下還原、`SWP_ASYNCWINDOWPOS` 移動）、搶走前景時立刻還回、移出工作列、session 期間保持螢幕開啟——Windows 只合成螢幕上的桌面，其他地方的 GPU 視窗沒有畫面；`_screen.py` 以電源通知追蹤螢幕開關、判斷工作階段是否鎖定，可選擇喚醒螢幕。Windows 不合成畫面時（隱藏桌面、鎖定期間才建立的視窗），`_framehook.py` 把 `native/ac_frame_hook_x64.dll`（`ac_frame_hook.c` 加收錄的 MinHook，`scripts/build_frame_hook.py` 以 MSVC 建置）載入 job 內的 64 位元程式，在 `SwapBuffers`／`wglSwapBuffers` 或 DXGI `Present`／`Present1` 前讀一格畫面（Direct3D 12 另包 `ExecuteCommandLists` 取得程式的 direct queue；Vulkan 由 `native/ac_vk_layer_<arch>.dll` 這個 layer 在 `vkQueuePresentKHR` 讀取，經環境變數只在 session 啟動的程式裡啟用，提權的 session 另登錄於 HKLM，見 `_vk_layer.py`；Direct3D 9 在 `ac_frame_d3d9.c`，一般 Direct3D 9 在桌面未顯示時改用 9Ex 裝置在 `ac_frame_d3d9ex.c`，HDR 轉換在 `ac_frame_convert.c`；攔截經 `ac_hook.h`（x86/x64 用 MinHook，ARM64 用改虛擬函式表與匯入表的 `ac_hook_portable.c`，ARM64 的 Vulkan layer 在 `native/arm64/`）；`_inject.py` 以程式自己的 `LoadLibraryW` 載入 64 或 32 位元程式庫，64 位元程式在暫停時就載入），經 `Local\AutoControlFrameHook_<pid>` section 傳回；`_capture.py` 以視窗自己的 DPI 感知擷取，被 Windows 縮放的程式放大成實體像素。組合鍵以 `AttachThreadInput` + `SetKeyboardState` 只在程式自己的鍵盤狀態按住修飾鍵，之前投遞的訊息先以送出的空訊息排空；點擊的滑鼠鍵同樣只在處理按下時標成按著（Tk 由 `GetKeyState` 讀），點擊先以 `WM_NCHITTEST` 命中測試，標題列按鈕改送 `WM_SYSCOMMAND`，按下後再投遞一個按著鍵、偏一像素的移動並與放開一起排入佇列，讓 Qt 選單收到的離開通知排在放開之後。以 `chromium=True` 啟動的 Chromium 瀏覽器與以 `electron=True` 啟動的 Electron App 由 `_chromium.py` 經 DevTools 操作（`_devtools.py` 協定、`_websocket.py` 標準函式庫 RFC 6455 用戶端，只連 127.0.0.1）：無視窗啟動、在背景視窗開網頁、網頁內的點擊／文字／按鍵直接送給網頁、擷取的網頁區由瀏覽器自己的合成器提供。Linux 上 `BackgroundDesktop()` 建立 `_xvfb.XvfbDesktop`：專屬 Xvfb（隨機 cookie、不開 TCP），程式在各自的行程群組中以 X11 啟動，`GetImage` 擷取畫面（含 OpenGL）、`_xinput.py` 以 XTEST 輸入、`_xcontrols.py` 以 AT-SPI 讀取並操作 session 自己行程的控制項；`_x11_names.py`、`_choose.py`、`_picture.py` 為跨平台的純資料與共用型別。啟動的一切收進 job object；輸入一律是投遞給視窗的訊息，`set_text`／`invoke` 走 UI Automation；畫面用 `PrintWindow`，絕不 `BitBlt` 視窗 DC；`sessions.py` 是 executor／MCP／GUI 共用的具名 session；`_slots.py` 以鎖檔計算整台電腦開著的桌面數；`program_view.py`、`window_tools.py` 由回歸測試與受管任務共用；`_guardian.py` 在擁有者被強制結束時收掉 Linux session 的行程；`_venv.py` 讓離屏模式略過虛擬環境的啟動器、直接啟動基底直譯器；`_xcookie.py` 讓 session 用自己的 cookie 連線而不改行程的環境變數；`_states.py` 給每個啟動的程式一塊狀態頁並讀取它；`_probes.py` 以程式探針讀取不公開狀態的程式（Windows、以 `unmodified` 啟動），`_members.py` 找出 job 裡執行該執行檔的行程；`_clipboard_turn.py` 讓一個 session 借用所有桌面共用的剪貼簿並還給使用者） |
| `utils/background_regression/` | 1,238 | Regression runs on a background desktop: an agent drives the program unseen, filmed, then checked.（`spec.py` 讀 JSON 規格：啟動的程式、hidden／offscreen、agent（scripted／anthropic／openai／google）或 replay 既有的 trajectory、錄影與檢查設定；`background_desktop/program_view.py` 的 `ProgramView` 只取本次啟動的程式的視窗（Windows 為 job 內行程，`program_windows()`；Linux 為 session 自己的 Xvfb），依前後順序合成一張畫面（主視窗的範圍，延伸到包含超出它的視窗），某一點的輸入送到那裡顯示的視窗、按鍵送到開著的對話框，主視窗關閉時改跟程式的其他視窗，程式全關後畫面標明已關閉、動作記為步驟錯誤而這一輪繼續；`background_desktop/window_tools.py` 的 `BackgroundTools` 是 agent 唯一能用的工具——背景桌面的視窗工具，綁定本次的桌面與程式的視窗，開桌面、啟動程式與其他 executor 指令一律拒絕；`recorder.py` 的 `WindowRecorder` 從背景桌面擷取程式畫面、依實際時間寫入 `recording.mp4` 並標記每一步（大小不同的畫面保持比例縮放）；`checks.py` 檢查 agent 說目標已達成（模型停止時須帶 `success: true`）、影片可完整播放且非空白（可選動態量）、控制項文字、trajectory rubric、與 baseline 資料夾的 golden 比對（可只比最後畫面或每一步，`update_baseline` 改為寫入 baseline 與 trajectory）、可選的 `program_exits`；`runner.py` 串起整輪並寫出 `steps.mp4`（每步附說明與成敗色帶）、`trajectory.jsonl`、`report.json`；`commands.py` 是 `AC_background_regression`） |
| `utils/clipboard/` | 455 | 跨平台無頭剪貼簿存取（文字 + 影像）＋ `win32_clipboard_api.py`：**所有剪貼簿格式共用的 Win32 原型與 open/alloc/lock 流程**（`open_clipboard()` 會等過短暫被別的行程佔住的剪貼簿——Win32 一次只允許一個行程開啟，別人正在複製就必然失敗）（`argtypes` 只宣告一半曾讓四支 writer 在 64 位元上必然丟 `OverflowError`，見 CHANGELOG）。`set_clipboard_image` 同時接受 PNG 位元組與檔案路徑——先前這個名字在本子套件裡有**兩份不同簽章的實作**（`clipboard.py` 吃 bytes、`clipboard_image.py` 吃路徑），匯錯來源只會在執行期才炸，已合併成一支 |
| `utils/clipboard_files/` | 118 | 剪貼簿檔案清單（CF_HDROP）：純 DROPFILES 封裝 + Win32 存取 |
| `utils/clipboard_formats/` | 156 | 檢視與分類剪貼簿可用格式（純分類／差異 + Win32 列舉） |
| `utils/clipboard_history/` | 114 | 剪貼簿歷史：環形緩衝 + 背景輪詢器 |
| `utils/clipboard_rich_formats/` | 384 | 豐富剪貼簿格式 — RTF 與 CSV/TSV 編解碼 + Windows 存取 |
| `utils/file_assoc/` | 98 | 解析哪個應用程式被註冊來開啟某副檔名 |
| `utils/file_dialog/` | 94 | 驅動原生檔案 開啟／儲存／資料夾選擇 對話框 |
| `utils/file_drop/` | 124 | 以 WM_DROPFILES 把檔案拖放到視窗 |
| `utils/rich_clipboard/` | 133 | 豐富剪貼簿格式 — HTML（CF_HTML）建構／解析／存取 |
| `utils/shell_open/` | 99 | Open files with their registered applications and delegate URLs to WebRunner. |
| `utils/state_page/` | 712 | A small shared page on which a program publishes its own state or reads the commands its host writes.（程式端 `publisher.py`（發佈狀態）與 `subscriber.py`（讀取控制頁指令）只用標準函式庫，可整檔複製，C／C++ 用同資料夾的 `ac_state_page.h` 與 `ac_control_page.h`；主機端 `page.py` 讀狀態、`control.py` 寫指令，皆以序號、CRC-32 與一次性權杖確認只讀到／寫到啟動的那個程式的完整一份） |
| `utils/system_volume/` | 252 | 讀取與控制系統主音量與靜音狀態 |
| `utils/trash/` | 93 | 把檔案移到系統資源回收筒（可復原刪除） |
| `utils/window_capture/` | 445 | 逐視窗截圖、視窗版面儲存／還原、貼齊與排列 |
| `utils/window_geometry/` | 87 | 視窗客戶區幾何（外框內縮、client→screen 對映） |
| `utils/window_layout/` | 137 | 視窗拼貼／版面規劃器（左右半、四象限、網格、層疊） |
| `utils/window_zorder/` | 77 | 視窗 z 序控制（最上層／移到最前／送到最後） |

### 5.4.17 大型子系統的檔案級剖析

上表以子套件為單位；以下把行數最大的幾個子系統展開到檔案層。

#### `utils/process_memory/`（3,596 行／19 檔）

| 檔案 | 行數 | 職責 |
| --- | ---: | --- |
| `__init__.py` | 1 | Internal reviewed process observations; no native provider or public command registration. |
| `background_ops.py` | 427 | Typed background-only observe/act/verify contract and document adapter. |
| `background_profile.py` | 214 | Reviewable M0 routing profile: which background channel serves an operation, never desktop input. |
| `fixture_probe.py` | 92 | Version-one fixture decoding and challenge-bound resolution for reviewed launches. |
| `image_guard.py` | 43 | Check pinned executable bytes through the same bounded resolver view as semantic data. |
| `located_probe.py` | 278 | Program probes: files that say where a program keeps a few fields, for programs that publish no state. |
| `models.py` | 209 | Closed identities, reviewed probes and safe semantic observation results. |
| `noninterference.py` | 229 | Whether background work disturbed the person at the desktop, told apart from what that person did. |
| `pe_image.py` | 312 | Derive complete executable-range checks from a pinned, supported PE32 or PE32+ baseline. |
| `reader.py` | 336 | Adapter-owned semantic observations with bounded reads and retained cleanup ownership. |
| `resource_probe.py` | 131 | Bounded handle and working-set stability checks for repeated background cycles. |
| `windows.py` | 194 | Owned Windows read handles with measured native facts and reviewed application attestation. |
| `windows_facts.py` | 55 | Measure native birth, session and architecture through a retained process handle. |
| `windows_image.py` | 327 | Observe an image file while retaining its process and deny-write/delete file leases. |
| `windows_image_native.py` | 62 | Typed process-image filename and read-only file acquisition calls. |
| `windows_image_trust.py` | 266 | Refuse a pinned image another local account could redirect or plant code beside. |
| `windows_launch.py` | 242 | Attest a process this host launched itself, from an image file pinned by SHA-256. |
| `windows_native.py` | 113 | Typed Win32 query/read bindings and caller-sized memory information layouts. |
| `windows_window.py` | 65 | Query a specified HWND's current owner and child windows without activation or input. |

#### `utils/executor/`（11,326 行）— 執行核心

| 檔案 | 行數 | 職責 |
| --- | ---: | --- |
| `action_executor.py` | 8,732 | `Executor` 類別與 `event_dict` 分派表（774 個指令），另含數百個把 utils 能力接成指令的 adapter 函式；全域單例 `executor` 與 `add_command_to_executor()` 擴充點。 |
| `flow_control.py` | 730 | 真正的流程控制：`AC_loop`／`AC_for_each`／`AC_while_*`／`AC_if_*`／`AC_try`／`AC_retry`／`AC_parallel`／`AC_define_macro`／`AC_call_macro`／變數指令（`AC_set_var`／`AC_get_var`／`AC_inc_var`）。`LoopBreak`／`LoopContinue` 以例外實作。34 個區塊指令的分派表 `BLOCK_COMMANDS` 也在這裡，含下一列匯入的資料來源指令。 |
| `child_executor.py` | 28 | 為平行分支、裝置矩陣、可續跑與追蹤執行建立變數各自獨立、但認得同樣指令與巨集的執行器。 |
| `flow_data_commands.py` | 276 | `AC_*_to_var` 資料來源與轉換指令：shell、時鐘、亂數、PDF、TOTP、SQL、檔案、HTTP、OCR，加上 `AC_assert_var`／`AC_assert_db`／`AC_assert_duration`／`AC_transform_var`。都不執行巢狀 action list，所以沒有迴圈／分支語意。 |
| `action_schema.py` | 225 | action list 的結構驗證：形狀、參數型別、未知指令拒絕。單一走訪同時支援兩種消費方式：`validate_actions()` 遇到第一個問題就拋、`unknown_command_names()` 收齊全部不認得的名字（REST `/execute` 用它回 400）。 |
| `action_redaction.py` | 268 | 記錄與紀錄鍵用的遮蔽：`AC_secret_*` 的參數（金庫通行碼、機密值）在寫進 log、當成結果紀錄的鍵之前換成 `***`，巢狀在區塊指令裡的也一樣；結果中名稱敏感的欄位與 `RESULT_SECRETS` 列出的欄位（`AC_resolve_ref` 的 `value`、`AC_resolve_refs` 的 `resolved`）也遮蔽。 |
| `adapter_args.py` | 34 | executor adapter 共用的參數檢查：JSON 字串必須解成清單、門檻必須是有限數字。 |
| `mouse_aliases.py` | 40 | 單鍵點擊別名（`AC_click_left` 等），executor 與 callback executor 共用。 |
| `containment.py` | 35 | Bring an error from outside the framework family into the executor's per-action containment. |
| `flags.py` | 19 | 旗標讀取 `as_bool`：依拼法（`"true"`／`"yes"`／`"on"`／`"1"`）而非 Python 真值判斷，所以 JSON、CLI、MCP 傳來的 `"false"` 是關；所有 adapter 與流程指令共用。 |
| `registrant_authority.py` | 97 | 存下的動作清單只在註冊者與目前呼叫端都允許時執行：`registrant_and_caller()` 以 command guard 逐步檢查語音指令與 macro 的每一步（含巢狀與 `AC_parallel` 分支）；`define_macro()` 拒絕一個身分重新定義另一個身分的 macro（受信任的本機程式碼除外）。 |
| `named_registry.py` | 78 | `AC_cas_*`／`AC_dedup_check`／`AC_idempotency_*`／`AC_bulkhead_run`／`AC_sequence_observe`／`AC_outbox_*` 背後的全程序具名表，各自最多 `MAX_REGISTRY_NAMES`（1,024）個名稱；新名稱超過上限拋 `RegistryFullError`，既有名稱照常運作，永不淘汰。 |
| `document_commands.py` | 51 | `AC_generate_sop`／`AC_generate_code` 的 adapter：寫出的文件保留機密參照，已知 `${var}` 照常代換，`${secrets.*}` 與尚未綁定的名稱照原樣保留。 |
| `ref_commands.py` | 61 | `AC_resolve_ref`／`AC_resolve_refs` 的 adapter：回傳參照的值，但 `env://` 的值登記到本次執行的機密遮罩，不以明文進日誌、journal 與 MCP 稽核。 |

#### `utils/mcp_server/`（23,092 行，843 個工具）— 最大子系統

| 檔案 | 行數 | 職責 |
| --- | ---: | --- |
| `tools/_factories.py` | 9,402 | 工具工廠：每個函式回傳一個領域的 `MCPTool` 清單（把 `AC_*` 能力包成 MCP 工具）。 |
| `tools/_handlers.py` | 574 | 把 MCP 工具呼叫橋接到 AutoControl 無頭 API 的 adapter；主題模組拆完之後這裡留的是資料／文字／HTTP 那一類與 WebRunner 橋接。 |
| `tools/_handlers_qa.py` | 619 | 同一種 adapter，QA 主題：斷言 DSL、資料驅動、SQL／PDF／郵件／HTTP 步驟、codegen、視覺回歸、狀態機、flaky 偵測與隔離、suite runner、無障礙稽核、裝置矩陣、媒體斷言。從 `_handlers.py` 依主題拆出的第一塊（750 行上限）；兩者互不引用。 |
| `tools/_handlers_input.py` | 221 | 同一種 adapter，輸入主題：滑鼠、鍵盤、虛擬手把（ViGEm）。 |
| `tools/_handlers_screen.py` | 321 | 同一種 adapter，螢幕主題：擷取、像素、影像與文字搜尋、螢幕錄影。 |
| `tools/_handlers_system.py` | 599 | 同一種 adapter，桌面工作階段：視窗（狀態操作依正規化的後端成敗回覆）、行程與 shell、開檔、閒置與睡眠、音量、鎖定、輸入法狀態、欄位驗證與重試、色彩對比、變更排序、元件分類、剪貼簿。 |
| `tools/_handlers_runs.py` | 124 | 同一種 adapter，執行主題：executor、執行歷史、錄製、動作檔。 |
| `tools/_template_candidates.py` | 91 | 五個候選樣板工具，含縮圖、固定樣本驗證、路徑根目錄與取消。 |
| `tools/_healing_source.py` | 41 | 原始步驟唯讀查閱工具，含進度、取消與目前路徑政策。 |
| `tools/_healing_run.py` | 39 | 明確自癒操作與操作後驗證工具，保留受控失敗狀態。 |
| `tools/_healing_evaluation.py` | 40 | 固定影像比較工具與報告匯出。 |
| `tools/_handlers_journal.py` | 75 | 日誌擷取與查閱 adapter：進度、合作式取消及保留執行資料的受控失敗。 |
| `_tool_notifications.py` | 44 | Publish tool-list changes to the live HTTP session streams owned by one transport. |
| `disclosure.py` | 213 | Session-local availability and bounded opaque cursors; disclosure never grants execution authority. |
| `_disclosure_server.py` | 170 | Bind tool availability to transport lifetimes while retaining the existing dispatcher gates. |
| `stdio.py` | 23 | Lazy stdio entry point with optional host-configured tool availability. |
| `discovery.py` | 141 | Bounded, authority-filtered tool summaries and detached schemas from one registry snapshot. |
| `tools/_discovery.py` | 73 | Small discovery tools query the active server registry instead of constructing another catalogue. |
| `tools/_background_desktop.py` | 427 | 背景桌面 MCP 工具：開啟（hidden／offscreen）／啟動（可加 Chromium 參數）／列視窗／擷取（回影像區塊，空白時附提示）／點擊／打字／按鍵／設定文字／觸發／控制項／關閉，以及 `ac_background_regression`（整輪背景回歸，回傳報告與最後畫面）。 |
| `tools/_capabilities.py` | 40 | 唯讀能力 MCP schema 與共用 headless adapter；拒絕外部 context／授權資料。 |
| `tools/_diagnostics.py` | 51 | 主動唯讀診斷 MCP；共用 report、request-owned 取消與進度，拒絕外部 token／授權資料。 |
| `tools/_handlers_scheduling.py` | 200 | 同一種 adapter，排程主題：排程器、觸發器、熱鍵常駐。 |
| `tools/_handlers_remote.py` | 69 | 同一種 adapter，遠端桌面的 host 與 viewer。 |
| `tools/_handlers_accessibility_executor.py` | 383 | 35 個領域委派；保留函式內 executor 匯入、參數預設與轉送契約，使用 strict typing。 |
| `tools/_handlers_automation_executor.py` | 236 | 33 個領域委派；保留函式內 executor 匯入、參數預設與轉送契約，使用 strict typing。 |
| `tools/_handlers_data_executor.py` | 428 | 70 個領域委派；保留函式內 executor 匯入、參數預設與轉送契約，使用 strict typing。 |
| `tools/_handlers_desktop_executor.py` | 225 | 35 個領域委派；保留函式內 executor 匯入、參數預設與轉送契約，使用 strict typing。 |
| `tools/_handlers_mobile_executor.py` | 135 | 10 個領域委派；保留函式內 executor 匯入、參數預設與轉送契約，使用 strict typing。 |
| `tools/_handlers_vision_executor.py` | 564 | 70 個領域委派；保留函式內 executor 匯入、參數預設與轉送契約，使用 strict typing。 |
| `tools/_handlers_locators.py` | 449 | 同一種 adapter，定位主題：無障礙樹、智慧等待、自我修復、螢幕觀察、座標空間、視覺與 OCR、影像去重、元件倉庫、A/B 定位。 |
| `tools/_handlers_operations.py` | 709 | 同一種 adapter，營運主題：agent 與其記憶／追蹤、治理與合規、成本與遙測、失敗掛鉤、看門狗、速率限制、檢查點、核可、產物與資產、測試選擇與分片、佇列與 saga。 |
| `server.py` | 676 | JSON-RPC 2.0 over stdio 的最小 MCP 伺服器：連線範圍狀態、行內／併發分派、resource／prompt 處理器；`tools/call` 的准入、執行與稽核在 `_tool_calls.py`；握手時代的方法表（`_run_method`），兩個協定時代的逐請求分派在 `_stateless.py`；工具清單／session profile 在 `_disclosure_server.py`。 |
| `_tool_calls.py` | 239 | `tools/call` 路徑（`ToolCallMixin`）：請求、RBAC、揭露目錄、schema、參數政策、限流與破壞性確認的准入，以 `ToolCallContext` 執行、寫稽核並轉成結果；失敗截圖在呼叫時才向 `server` 取 `_capture_error_screenshot`。 |
| `http_transport.py` | 678 | MCP 的 HTTP 傳輸；宣告 2026-07-28 的請求走 `_http_stateless.py` 的標頭規則，不發 session。伺服器本身是 resource sink：`resources/updated` 只送給仍存活、有 GET 串流的 session。 |
| `_http_disconnect.py` | 83 | 用戶端關閉連線時取消執行中的 `tools/call`（只限 2026-07-28）；以 MSG_PEEK 觀察 socket，TLS 只看紀錄標頭、不解密。 |
| `_http_stateless.py` | 185 | MCP 2026-07-28 在 Streamable HTTP 上的規則：`MCP-Protocol-Version`／`Mcp-Method`／`Mcp-Name` 必須與 body 相符（`=?base64?…?=` 先解碼），不符是 400＋`HeaderMismatch`；版本與中繼資料錯誤 400、未知方法 404。純函式，由 `http_transport.py` 回覆。 |
| `http_sessions.py` | 301 | MCP 的 HTTP 傳輸用的 session 身分:`Mcp-Session-Id` 註冊表,以及每個 session 那條常駐的 server→client SSE 串流。 |
| `_call_authority.py` | 31 | Bind anonymous MCP sessions to operator authority across direct and nested tool calls. |
| `_call_run.py` | 58 | 每次帶伺服器上下文的工具呼叫都是一個可停止的 executor 執行（`mcp-…`）；`notifications/cancelled` 停掉它並回 `OperationCancelledError`。 |
| `_origin_policies.py` | 114 | Connection-local roots and live task ceilings retire with their owning MCP authority. |
| `_client_requests.py` | 281 | 伺服器主動送出的請求：`roots/list`／`elicitation/create`／`sampling/createMessage`,對應表與回應路由,以及破壞性工具的確認交握。只屬於握手時代：無狀態請求裡送出會丟例外。 |
| `_stateless.py` | 267 | MCP 2026-07-28 無狀態版本，與以 `initialize` 握手的版本並存：逐請求的 `_meta`（版本、client 能力、`logLevel`）、`server/discover`、結果的 `resultType`／`serverInfo`／快取提示、`-32020`～`-32022` 錯誤碼，以及兩個時代逐請求分派的 mixin。 |
| `_input_required.py` | 162 | 多輪往返請求（MRTR）：`input_required` 結果，與 HMAC 簽章、會過期、只兌換一次的 `requestState`；破壞性工具確認在無狀態請求裡的形式。 |
| `_subscriptions.py` | 348 | 變更通知：握手時代的 `resources/subscribe`／`unsubscribe`（以連線為鍵；HTTP 上屬於發出它的 session，更新經傳輸註冊的 resource sink 送到該 session 的常駐 GET 串流，沒有 session 的請求回 -32600）與未經訂閱的 `resources/updated`、`tools/list_changed`（不送給無狀態的對端）；2026-07-28 的 `subscriptions/listen`：確認、以訂閱 id 標記的通知、取消與伺服器結束時的完成回覆。 |
| `_protocol.py` | 243 | JSON-RPC 線路格式：版本與識別常數、`_MCPError`、決定失敗工具行為的錯誤 tuple、envelope 產生器、工具回傳值轉 `content` 區塊。不碰伺服器狀態。 |
| `resources.py` | 308 | MCP resource 提供者。 |
| `prompts.py` | 220 | MCP prompt 目錄。 |
| `fake_backend.py` | 187 | CI／無頭測試用的記憶體內假後端。 |
| `plugin_watcher.py` | 176 | 檔案變更時熱重載外掛工具的背景 watcher。 |
| `tools/_base.py` | 258 | 工具註冊表的共用型別與輔助；JSON 相容的 MCPToolResult 分離受控失敗旗標與資料。 |
| `tools/_readonly.py` | 32 | Read-only registry variants with enforced argument restrictions. 預設／外部／動態目錄共用篩選及呼叫限制。 |
| `tools/_validation.py` | 124 | MCP 工具用到的 JSON Schema 子集驗證器。 |
| `tools/plugin_tools.py` | 150 | 把外掛載入的 `AC_*` callable 包成 `MCPTool`。 |
| `log_bridge.py` | 118 | 把 Python logging 記錄橋接成 MCP `notifications/message`；2026-07-28 的請求只收到自己設了 `logLevel` 時產生的記錄。 |
| `audit.py` | 129 | MCP 工具呼叫稽核記錄。 |
| `context.py` | 81 | 傳給 opt-in 工具處理器的每次呼叫上下文，含取消（同時停掉該次呼叫的 `StopToken`）、進度與伺服器路徑政策。 |
| `rate_limit.py` | 48 | 工具呼叫的 token bucket 限流。 |
| `__main__.py` | 126 | `je_auto_control_mcp` console script 進入點。 |

#### `utils/remote_desktop/`（18,355 行／83 檔）

三條傳輸路徑並存：**TCP**（JPEG 影格）、**WebSocket**（同協定換傳輸）、**WebRTC**（aiortc 視訊 + DataChannel）。
`_export_bindings.py` 保存產生的來源對照；`_optional/` 分別管理 WebRTC、錄影、多檢視者、
麥克風上傳、檔案傳輸與硬體編碼的選用匯入。各組 `ImportError` 產生整組 `None`，
其他例外仍向外傳遞；不在門面內持有跨匯入鎖。

| 檔案 | 行數 | 職責 |
| --- | ---: | --- |
| `webrtc_host.py` | 750 | WebRTC 主機：串流螢幕視訊並接受檢視端輸入;session 生命週期、DataChannel 接線、檔案收發。 |
| `webrtc_viewer.py` | 750 | WebRTC 檢視端：接收視訊並送出輸入。 |
| `webrtc_retirement.py` | 191 | 序列化 peer 世代、保留未完成的停止 future，區分待完成與失敗清理。 |
| `webrtc_media_owners.py` | 249 | 保留 peer 媒體建構失敗及未完成子資源，提供快取的 slot 清理結果。 |
| `webrtc_peer_cleanup.py` | 168 | 逐項清理 host／viewer 的原始資源，保留失敗項目並等候影格任務結束。 |
| `host.py` | 591 | TCP 主機：生命週期、token／分享碼／TOTP 驗證、音訊與剪貼簿廣播、檔案推送、單次 token。 |
| `host_admission.py` | 343 | TCP 主機的連線准入：驗證中連線的上限與認證期限。`ConnectionAdmissionMixin`（接受迴圈、每連線握手執行緒、TLS 包裝）與 `PendingAdmission`；驗證中的連線（`max_pending_handshakes`，預設 8，超過在 accept 時拒絕）在 `auth_timeout`（預設 10 秒，最多 60）內要完成 TLS、WebSocket 升級與挑戰回應，身分驗證通過後才占用 `max_clients` 名額。 |
| `viewer.py` | 742 | TCP 檢視端。 |
| `host_service.py` | 628 | 無頭 WebRTC 主機執行器 + 多平台服務安裝器。 |
| `host_client.py` | 632 | TCP 主機的每連線處理器：一個檢視端一個實例,擁有它的認證交換、sender／audio／receiver 三條執行緒,以及入站訊息的路由表。 |
| `registry.py` | 601 | `AC_remote_*` 指令使用的行程級單例。 |
| `webrtc_transport.py` | 453 | 共用 WebRTC 管線：asyncio 橋接執行緒、螢幕視訊軌、設定。 |
| `multi_viewer.py` | 569 | 每個連入檢視端各跑一個 `WebRTCDesktopHost` 的協調器。 |
| `signaling_server.py` | 393 | WebRTC SDP rendezvous、持久化設定及具驗證的資產 chunk／blob 路由；CLI 提供 config／asset store 路徑與明確舊版寫入相容。 |
| `audit_log.py` | 417 | SQLite 雜湊鏈稽核記錄。 |
| `host_capture.py` | 358 | TCP 主機的影格與游標產生：螢幕列舉、監視器索引轉擷取區域、預設 JPEG／游標 provider,以及 `FrameProductionMixin`（游標輪詢、擷取迴圈、上線編碼、差分編碼的 backlog 與限速的關鍵影格要求）。 |
| `delta_frames.py` | 146 | 差分編碼（H.264／HEVC）TCP 串流的關鍵影格感知傳送：共用 8 個封包的 `DeltaFrameHistory`、每個檢視端的 `DeltaFrameGate`（丟過影格就等到下一個關鍵影格）與整個主機每秒最多一次的 `KeyframeRequests`。 |
| `ws_protocol.py` | 346 | 最小 RFC 6455 WebSocket 框架與握手。 |
| `file_transfer.py` | 527 | 分塊檔案傳輸。 |
| `relay.py` | 381 | NAT 穿透失敗時的 TCP 中繼。 |
| `fingerprint.py` | 269 | TOFU 主機指紋驗證。 |
| `turn_config.py` | 256 | coturn 設定產生器。 |
| `presence.py` | 240 | 多檢視者的執行緒安全在場註冊表。 |
| `jpeg_recorder_encrypted.py` | 238 | AES-GCM 加密版 session 錄影。 |
| `address_book.py` | 229 | 檢視端的主機通訊錄。 |
| `audio.py` / `webrtc_audio.py` / `webrtc_mic.py` | 256 / 303 / 195 | 音訊擷取播放、音訊軌、麥克風上行。 |
| `audio_retirement.py` | 132 | 保留單一音訊串流世代、准入中的操作與無法確認的清理結果。 |
| `media_retirement.py` | 89 | 區分媒體資源釋放與最終化狀態，傳遞失敗或取消時仍需保留的擁有者。 |
| `webrtc_file_commit.py` | 355 | Confirm native file publication with bounded authenticated probes and transfer/hash/size receipt matching. |
| `webrtc_file_callbacks.py` | 38 | Notify native file path and frozen receipt listeners while preserving original interruption objects. |
| `webrtc_file_receive.py` | 101 | Bind file receivers to one authenticated peer and channel, retiring partial bytes when ownership ends. |
| `webrtc_file_write.py` | 209 | Bounded observable DataChannel writes preserve caller cancellation and serialize file producers. |
| `webrtc_file_tasks.py` | 147 | Run remote inbox pushes outside the event loop while preserving connection ownership and cooperative cancellation. |
| `webrtc_files.py` | 422 | 專屬 DataChannel 的分塊檔案傳輸、可選校驗與原子發布確認。 |
| `webrtc_host_auth.py` | 259 | 檢視端認證與核准：token 檢查、信任清單／IP 白名單自動放行、手動接受／拒絕、SAS、逾時關閉。 |
| `lan_discovery.py` | 387 | mDNS／Zeroconf 區網探索。 |
| `video_codec.py` | 250 | TCP／WS 路徑的可插拔視訊編解碼；`is_keyframe_packet` 由位元流判斷關鍵影格，`request_keyframe` 讓 `H264CodecProvider` 下一格輸出 IDR。 |
| `webrtc_host_media.py` | 285 | 重新協商與 recvonly 軌管理。aiortc 沒有 `removeTransceiver`,所以開／關不對稱——開是加軌重新 offer,關只能設 inactive 並停掉 receiver。 |
| `hw_codec.py` | 218 | 硬體 H.264 編碼偵測與啟用。 |
| `webrtc_stats.py` | 226 | 以單一 future 擁有 aiortc 統計輪詢；啟停不等待網路，停止後拒絕晚到樣本並釋放回呼。 |
| `connect_coordinator.py` | 158 | 由使用者輸入的目標決定該用哪條傳輸。 |
| `adaptive_bitrate.py` | 151 | 依統計調整主機擷取 FPS。 |
| `signaling_client.py` | 194 | 純標準庫的訊令用戶端。 |
| `trust_list.py` | 139 | 自動接受的檢視端信任清單。 |
| `webrtc_inspector.py` | 138 | 行程級的 `StatsSnapshot` 滾動視窗。 |
| `input_dispatch.py` | 161 | 在主機端套用輸入訊息。 |
| `session_recorder.py` | 197 | 以 PyAV 把 WebRTC 影格錄成 mp4。 |
| `totp.py` | 159 | RFC 6238 TOTP（零外部相依）。 |
| `file_receipts.py` | 29 | Immutable local publication receipts keep received bytes distinct from later edits to their target path. |
| `clipboard_delivery.py` | 62 | Deliver clipboard data under its captured local authority and concrete connection owner. Once-bound ClipboardReceiver weakly pins the origin; queued deliveries keep the concrete peer alive without a registration self-cycle. |
| `file_sync.py` | 388 | 內容摘要鏡像、固定接收收據、離線重試、停止工作擁有權與不可變交接基準。 |
| `auth_reply.py` | 67 | The viewer's side of a host's answer to its login: waiting for it, and reading it. |
| `upload_receipts.py` | 91 | What became of a viewer's upload, as the host reports it. |
| `socket_liveness.py` | 37 | Notice a peer that vanished: a pulled cable, a suspended laptop, a lost VPN. |
| `bounded_writer.py` | 93 | Bound a socket's blocking writes, over TLS as well, without touching its receive side. |
| `transport.py` | 159 | 可插拔的型別化訊息傳輸。 |
| `host_access.py` | 112 | TCP 主機的檢視端核准與存取控制：`PendingViewer`、權限字串、分享碼的 TOTP 候選值、IP 白名單。`host` 與 `host_client` 共用,所以獨立成模組。 |
| `protocol.py` | 99 | 長度前綴的 TCP 框架。 |
| `resume_tokens.py` / `session_quality_cache.py` / `rate_limit.py` | 94 / 85 / 84 | 快速重連 token、每 session 品質快取、檢視端限流。 |
| `host_id.py` / `viewer_id.py` | 83 / 79 | 主機與檢視端的持久身分。 |
| `permissions.py` / `clipboard_sync.py` / `wake_on_lan.py` / `session_actions.py` / `auth.py` | 64 / 139 / 56 / 40 / 28 | 逐 session 權限、剪貼簿同步、WOL、SAS 注入與螢幕遮蔽、HMAC 挑戰回應。 |
| `ws_host.py` / `ws_viewer.py` / `jpeg_recorder.py` | 41 / 30 / 146 | WebSocket 傳輸變體與 TCP 路徑錄影。 |

#### `utils/usb/`（5,558 行）與 `utils/usbip/`（1,121 行）

| 檔案 | 行數 | 職責 |
| --- | ---: | --- |
| `usb/passthrough/session.py` | 655 | 逐 peer 的 USB 直通 session。 |
| `usb/passthrough/session_frames.py` | 185 | 直通協定的純分派器與訊框輔助函式。 |
| `usb/passthrough/session_worker.py` | 273 | 逐 session 的工作執行緒，讓阻塞的 USB 工作離開 WebRTC 事件迴圈；每個 claim 一條 FIFO。 |
| `usb/passthrough/viewer_client.py` | 552 | 檢視端的直通協定用戶端。 |
| `usb/passthrough/backend.py` | 488 | 後端 ABC + libusb 實作。 |
| `usb/passthrough/winusb_backend.py` | 488 | Windows WinUSB 後端（ctypes）。 |
| `usb/passthrough/acl.py` | 615 | 逐裝置 ACL。 |
| `usb/passthrough/iokit_backend.py` | 221 | macOS IOKit 後端。 |
| `usb/passthrough/webrtc_channel.py` | 242 | 把直通協定橋到 WebRTC `usb` DataChannel。 |
| `usb/passthrough/loopback.py` | 159 | 行程內 loopback 傳輸（測試用）。 |
| `usb/passthrough/protocol.py` | 177 | 線路框格式。 |
| `usb/passthrough/descriptor.py` | 134 | USB 標準裝置描述元解析。 |
| `usb/passthrough/key_provider.py` | 125 | ACL 的可插拔 HMAC 金鑰來源。 |
| `usb/passthrough/commands.py` | 150 | 無頭直通指令（單一真實來源）。 |
| `usb/usb_devices.py` | 310 | 跨平台 USB 裝置列舉。 |
| `usb/usb_watcher.py` | 333 | 輪詢式 USB 熱插拔監看。 |
| `usbip/protocol.py` | 342 | USB/IP 線路格式封裝／解析。 |
| `usbip/server.py` | 288 | USB/IP 主機端 TCP 伺服器。 |
| `usbip/urb_workers.py` | 120 | Run one USB/IP client's URBs, each endpoint on a thread of its own. |
| `usbip/libusb_backend.py` | 224 | 以 PyUSB／libusb 執行 URB 的正式後端。 |
| `usbip/backend.py` | 87 | 可插拔 URB 執行後端。 |

#### `utils/rest_api/`（2,313 行）

| 檔案 | 行數 | 職責 |
| --- | ---: | --- |
| `rest_server.py` | 730 | HTTP 前端主體；相容 check-only gate，RBAC 必須帶使用者身分。 |
| `rest_handlers.py` | 539 | 端點實作。 |
| `rest_openapi.py` | 507 | 走訪路由表產生 OpenAPI 3.1 規格。 |
| `rest_auth.py` | 252 | Bearer token 驗證 + 逐 client 限流閘門。 |
| `rest_metrics.py` | 75 | Prometheus 曝露端點。 |
| `rest_registry.py` | 91 | 保存執行中 REST 伺服器的行程級單例，狀態包含 RBAC 模式並隱去停用的共用 token。 |
| `token_file.py` | 39 | 從命令列啟動 REST 伺服器時，把 token 寫在只有本人可讀的檔案，停止時刪除。 |
| `__main__.py` | 66 | `python -m je_auto_control.utils.rest_api` 進入點。 |

#### `utils/socket_server/`（674 行）

| 檔案 | 行數 | 職責 |
| --- | ---: | --- |
| `auto_control_socket_server.py` | 405 | Threaded TCP command server that runs action JSON (binds 127.0.0.1 by default). 每條連線先 `AUTH <token>` → `AUTH_OK`，再讀一條指令；RBAC 使用者的角色套用到每個指令，`quit_server` 需 `manage_hosts`。 |
| `socket_auth.py` | 175 | Who may talk to the TCP socket server: its token, its file and the RBAC users. 伺服器 token、`~/.je_auto_control/socket_server_<port>.token`（僅擁有者可讀）、沿用 `RestAuthGate` 的失敗限流。 |
| `socket_client.py` | 94 | Client for the TCP socket server: authenticate, send one command, read the reply. `send_socket_command`／`read_socket_token`／`authenticate_connection`。 |

#### `utils/cv2_utils/`（1,162 行）— 擷取、影像與共用定位 frame

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `utils/cv2_utils/__init__.py` | 0 | Internal image/capture utilities. |
| `utils/cv2_utils/blobs.py` | 34 | Connected-component bounding boxes from a binary mask. |
| `utils/cv2_utils/frame_clock.py` | 50 | Pace a screen recorder to the frame rate its file header declares. |
| `utils/cv2_utils/image_file.py` | 47 | Read and write image files with OpenCV at any path, including non-ASCII ones. |
| `utils/cv2_utils/locator_frame.py` | 150 | Lazy run-local capture and provenance shared by image and VLM locators. |
| `utils/cv2_utils/optional.py` | 36 | Name the missing image-stack wheel instead of raising ``ModuleNotFoundError``. |
| `utils/cv2_utils/region_capture.py` | 64 | Capture a ``[left, top, right, bottom]`` screen region on whichever monitor holds it. |
| `utils/cv2_utils/screen_grabber.py` | 229 | One place that decides how this platform's pixels are read. |
| `utils/cv2_utils/screen_record.py` | 127 | Internal image/capture utilities. |
| `utils/cv2_utils/screenshot.py` | 95 | Internal image/capture utilities. |
| `utils/cv2_utils/template_detection.py` | 254 | Locate a template image on screen, in the coordinates the mouse takes. |
| `utils/cv2_utils/video_recording.py` | 76 | Internal image/capture utilities. |

#### `utils/config_sync/`（8,669 行）— 持久化、因果模型與本機重送

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `utils/config_sync/__init__.py` | 81 | 設定、因果模型與本機 outbox 的無頭匯出；HTTP 整合範圍明確分開。 |
| `utils/config_sync/client.py` | 357 | 既有 HTTP／第二版 CAS 與時間戳合併；提供因果 transport 共用的覆寫式衝突分類掛鉤。 |
| `utils/config_sync/contract.py` | 57 | 共用有限 JSON、識別碼／版本與平坦例外契約。 |
| `utils/config_sync/database.py` | 49 | 延後解析路徑、按操作持有與釋放的可選 SQLite 連線。 |
| `utils/config_sync/store.py` | 177 | bucket CAS 交易、歷史操作收據、帳號容量與明確盲寫相容。 |
| `utils/config_sync/routes.py` | 89 | 可選 signaling 的私有第二版設定路由、專用 commit 與第三版路由註冊；舊讀取拒絕因果帳號。 |
| `utils/config_sync/commands.py` | 37 | 本機設定庫 v2／因果 v3 get／commit 共用 AC／MCP／Builder，保留根目錄與取消檢查。 |
| `utils/config_sync/versions.py` | 155 | 因果版本向量、雙方衝突保存、封存 JSON 與明確觀察後的解決。 |
| `utils/config_sync/peers.py` | 132 | 可序列化 peer 確認／退休／full-resync epoch 與刪除回收資格判斷。 |
| `utils/config_sync/outbox_models.py` | 193 | 操作身分／來源封存、端點正規化、重試預算與投遞報告。 |
| `utils/config_sync/outbox_schema.py` | 119 | 辨識自有 outbox SQLite application/schema，驗證並原子遷移版本 1／2→3，拒絕修改外來資料庫。 |
| `utils/config_sync/outbox.py` | 417 | 本機持久化佇列、固定準備請求、有界退避／取消與 lease；成功收據與完整伺服器快照原子確認。 |
| `utils/config_sync/causal_commands.py` | 79 | 純資料合併／peer 轉換與私有佇列 enqueue／status；不連線或套用設定。 |
| `utils/config_sync/causal_models.py` | 145 | 明確 actor、完整衝突 alternatives 與不保留舊 payload 的永久刪除憑證。 |
| `utils/config_sync/causal_merge.py` | 68 | 確定性多值 frontier、因果支配、操作分叉拒絕與刪除憑證合併。 |
| `utils/config_sync/causal_state.py` | 137 | 封存帳號快照、獨立 peer ledger、完整衝突視圖與確認後的 payload 回收。 |
| `utils/config_sync/causal_legacy.py` | 41 | 可辨識舊 bucket 的無時間到期轉換；不透明欄位要求明確遷移。 |
| `utils/config_sync/causal_validation.py` | 113 | 交易內驗證 actor／epoch／確認、禁止丟失替代值並由伺服器分配 change revision。 |
| `utils/config_sync/causal_store.py` | 47 | 共用 C1 CAS／收據交易的第三版因果設定庫與獨立請求快照。 |
| `utils/config_sync/causal_routes.py` | 53 | 可選 signaling 的獨立第三版 GET／PUT 路由與 full-resync 拒絕回應。 |
| `utils/config_sync/causal_wire.py` | 65 | 共用既有 HTTP egress／redirect 限制的第三版 transport，嚴格區分過期版本與操作 ID 衝突。 |
| `utils/config_sync/asset_models.py` | 130 | 可攜資產名稱、精確大小／SHA-256 與第一版不可變 manifest。 |
| `utils/config_sync/assets.py` | 305 | 整版暫存驗證後一次發布不可變目錄；精確重驗快取與取消清理。 |
| `utils/config_sync/asset_commands.py` | 52 | 私有本機 manifest／資產版本命令，共用即時 roots 與取消檢查。 |
| `utils/config_sync/outbox_batch.py` | 106 | Atomically enqueue a bounded namespace batch while checking current generation and pending resync barriers. |
| `utils/config_sync/blob_models.py` | 86 | Bounded content-addressed chunk descriptors and portable profile asset references contain no local paths. |
| `utils/config_sync/blob_schema.py` | 42 | Identify an owned immutable asset-chunk database before creating account quotas or verified blob receipts. |
| `utils/config_sync/blob_store.py` | 219 | Durable account-isolated chunks publish a blob receipt only after every byte, size and full hash verify. |
| `utils/config_sync/blob_codec.py` | 25 | Canonical bounded base64 chunks keep binary asset traffic inside the existing authenticated JSON body limit. |
| `utils/config_sync/blob_binding.py` | 148 | Capture explicitly named source assets and stream complete inert profile bundles from verified content caches. |
| `utils/config_sync/blob_http.py` | 139 | Resumable asset HTTP reuses bounded egress, refreshes live credentials and preserves cancellation. |
| `utils/config_sync/blob_routes.py` | 66 | Authenticated bounded asset routes expose account-isolated chunks and complete hash-verified blob receipts. |
| `utils/config_sync/workspace_assets.py` | 72 | Bind causal definitions to immutable asset uploads and durable profile downloads under live authority. |
| `utils/config_sync/workspace_options.py` | 33 | Cheap workspace/asset network option validation resolves no credential and opens no connection. |
| `utils/config_sync/workspace_models.py` | 68 | Typed workspace outcomes and strict portable frontier validation precede any caching or prepared request. |
| `utils/config_sync/workspace_schema.py` | 12 | Workspace lease, binding and resync-baseline tables belong to the owned outbox transaction. |
| `utils/config_sync/workspace_config.py` | 151 | Validate private multi-domain workspace descriptors without opening source files, credentials or databases. |
| `utils/config_sync/workspace_store.py` | 229 | Durable workspace leases and pre-resync fingerprints share the outbox's atomic control-intent transaction. |
| `utils/config_sync/workspace_transport.py` | 70 | Strict workspace HTTP requests refresh live credentials, authority and lease checkpoints before every RPC. |
| `utils/config_sync/workspace_sync.py` | 405 | Coordinate seven inert definition profiles with durable causal outboxes, recovery baselines and bounded HTTP. |
| `utils/config_sync/workspace_commands.py` | 99 | Route private workspace JSON operations through the same lazy coordinator and live path/cancellation authority. |
| `utils/config_sync/adapter_references.py` | 332 | Portable adapter references never resolve vault values or serialize local machine bindings. |
| `utils/config_sync/adapter_schema.py` | 211 | Validate portable domain definitions without importing a backend or activating synchronized behavior. Numeric range checks precede finite conversion, so extreme integers fail with typed errors before storage. |
| `utils/config_sync/workspace_preferences.py` | 115 | Read and render a portable whitelist of native workspace preferences without importing Qt. |
| `utils/config_sync/workspace_review.py` | 35 | Resolve canonical workspace preferences only from the exact conflict-free heads explicitly reviewed. |
| `utils/config_sync/profile_load.py` | 91 | Load an explicitly reviewed immutable generation into a separate native working copy with no runtime activation. |
| `utils/config_sync/profile_native.py` | 184 | Validate complete native profile generations against sealed portable heads before native working-copy loading. |
| `utils/config_sync/profile_bindings.py` | 96 | Match native generation values to exact portable heads and rebind verified asset references to a working root. |
| `utils/config_sync/profile_runtime.py` | 88 | Construct disabled native hotkey and trigger objects without registering listeners or polling a backend. |
| `utils/config_sync/profile_models.py` | 123 | Own an explicitly loaded native working snapshot without changing global engines, sources or active preferences. |
| `utils/config_sync/profile_commands.py` | 28 | Private native-profile loading commands share exact manifest review and current path/cancellation authority. |
| `utils/config_sync/adapter_sources.py` | 129 | Capture actual domain sources as data, excluding runtime enablement, counters, credentials and device handles. |
| `utils/config_sync/adapter_ledger.py` | 171 | Atomic adapter head merging preserves source baselines, parallel branches and compact operation receipts. |
| `utils/config_sync/adapter_state.py` | 283 | Lazy owned SQLite adapter profiles keep causal heads and private source baselines across restarts. |
| `utils/config_sync/adapter_protocol.py` | 32 | Data-only adapter protocol shared by source capture and inert profile materialization. |
| `utils/config_sync/adapters.py` | 277 | Concrete source adapters persist causal inbox profiles without changing a live script, locator or daemon. |
| `utils/config_sync/adapter_profiles.py` | 121 | Materialize complete inert adapter profiles through the verified asset-generation publisher. |
| `utils/config_sync/adapter_factory.py` | 202 | Build private local adapter profiles from explicit JSON source descriptors with live path/cancellation authority. |
| `utils/config_sync/adapter_commands.py` | 59 | Private JSON command adapters capture, merge, resolve and materialize inert causal definition profiles. |
| `utils/config_sync/control_models.py` | 127 | 固定控制意圖、穩定 RPC 操作 ID 與控制結果。 |
| `utils/config_sync/control_store.py` | 294 | 持久化控制 lease、固定請求與精簡歷史收據。 |
| `utils/config_sync/control_adoption.py` | 85 | 收據確認時原子採用本機世代、快照並封存待送舊編輯。 |
| `utils/config_sync/control_delivery.py` | 156 | 明確 peer 控制投遞、有界過期重合併與原請求重送。 |
| `utils/config_sync/outbox_lease.py` | 15 | 共用持久化 due／lease 到期判定。 |
| `utils/config_sync/causal_client.py` | 197 | 明確因果 fetch／push、原準備請求優先重送、有界 CAS 重合併與同步取消檢查。 |
| `utils/config_sync/causal_receipt.py` | 37 | 原操作收據與最新完整伺服器快照，拒絕未提交資料、未來確認及已解析憑證。 |
| `utils/config_sync/http_commands.py` | 113 | 私有 HTTP AC／MCP／Builder 共用轉接；即時憑證環境參照、有界 policy 與路徑限制。 |

#### `utils/codegen/`（1,363 行）— 動作列表與日誌候選產碼

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `utils/codegen/__init__.py` | 17 | 產碼、候選模型與原子審閱匯出的公開入口。 |
| `utils/codegen/codegen.py` | 293 | 既有 pytest／Python／Robot renderer；calls 與 actions 風格。 |
| `utils/codegen/candidate_models.py` | 48 | 候選程式、動作、來源與警告；封存完整審閱內容，拒絕事後變更。 |
| `utils/codegen/journal_source.py` | 111 | 有界位元組快照、嚴格 JSON／schema／順序、來源行索引與目前路徑限制。 |
| `utils/codegen/journal_steps.py` | 75 | 合併開始／完成紀錄，驗證 parent、來源一致性、重複與循環。 |
| `utils/codegen/candidate_validation.py` | 190 | 原始參數形狀、秘密參照、命令／簽名、產物 AST 與不派送動作的乾跑。 |
| `utils/codegen/journal_selection.py` | 143 | 保留控制來源與重試、標示已觀察路徑、記錄排除原因；不推造平行順序。 |
| `utils/codegen/journal_import.py` | 100 | 指定 run 的產碼流程、來源／產物雜湊與驗證清單。 |
| `utils/codegen/candidate_archive.py` | 90 | 審閱內容／目前根目錄驗證，以及程式、動作、manifest 的單一 ZIP 原子匯出。 |
| `utils/codegen/journal_commands.py` | 13 | 日誌候選的 JSON executor 轉接與明確匯出。 |
| `utils/codegen/journal_cli.py` | 26 | CLI --from-log 模式、JSON 審閱輸出與可選 ZIP。 |

#### `utils/self_healing/`（2,242 行）— 執行時定位與固定影像比較

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `utils/self_healing/__init__.py` | 57 | 定位、比較模型、策略與報告的公開介面。 |
| `utils/self_healing/locator.py` | 395 | 樣板／VLM 定位、明確點擊後驗證；取消與 assertion 原樣傳遞。 |
| `utils/self_healing/requests.py` | 109 | 不可變操作與驗證請求；嚴格欄位與區域驗證。 |
| `utils/self_healing/verification.py` | 51 | 點擊前檢查後端、點擊後隔離舊影像並驗證。 |
| `utils/self_healing/commands.py` | 74 | 巢狀 JSON 請求、路徑政策與明確失敗的指令轉接。 |
| `utils/self_healing/source_inspection.py` | 31 | 原始日誌步驟的有界唯讀查閱與 JSON 指令轉接。 |
| `utils/self_healing/template_models.py` | 86 | 不可變候選狀態、縮圖、驗證與檔案轉換結果。 |
| `utils/self_healing/template_images.py` | 61 | 有界 PNG／JPEG／BMP 解碼、目標格式編碼與預覽縮圖。 |
| `utils/self_healing/template_bundle.py` | 167 | 不可變原始／候選版本包、雜湊驗證與目前內容狀態。 |
| `utils/self_healing/template_candidates.py` | 164 | 固定樣本驗證、明確接受與 byte-exact 回復；鎖與內容比較保護變更。 |
| `utils/self_healing/template_commands.py` | 55 | 有界候選 PNG 檔案輸入與五個 JSON 指令轉接。 |
| `utils/self_healing/runtime_evidence.py` | 108 | 不觸發截圖的執行時身份、版本、操作及策略遙測。 |
| `utils/self_healing/heal_log.py` | 141 | 相容既有格式的 JSONL 記錄與執行中秘密遮蔽。 |
| `utils/self_healing/evaluation_models.py` | 236 | 不可變影像樣本、候選、母體與來源模型。 |
| `utils/self_healing/evaluation.py` | 175 | 固定 frame 比較；標註、驗證、誤判、成本及延遲分開統計。 |
| `utils/self_healing/frame_locators.py` | 144 | 純影像比對與明確 VLM backend；共用區域、原點與縮放換算。 |
| `utils/self_healing/evaluation_io.py` | 188 | 有界且受路徑政策限制的本機資料集、原子 JSON／HTML 報告。 |

#### `utils/agent_runtime/`（35,159 行／249 檔）

| 檔案 | 行數 | 職責 |
| --- | ---: | --- |
| `__init__.py` | 51 | Managed computer tasks with explicit authority, fenced input and verified outcomes. |
| `__main__.py` | 24 | Explicit service entry point; no native target is operated during startup. |
| `activity.py` | 66 | Physical activity gates with explicit idle acquisition and manual takeover semantics. |
| `activity_windows.py` | 108 | Owned Win32 presence-only hooks; no key values, coordinates or input contents are retained. |
| `android_action_result.py` | 59 | Decode complete Android command phases without claiming input retirement or task completion. |
| `android_adapter.py` | 205 | Bridge checked Android sessions into the owned worker only with explicit trusted device-control leases. |
| `android_commands.py` | 189 | Compile finite Android inputs behind same-connection identity checks; never dispatch raw model shell. |
| `android_control.py` | 64 | Trusted Android control leases require real device fencing and independent per-command settlement. |
| `android_geometry.py` | 99 | Exact half-open Android touch-region coverage for whole pointer paths, including swipe interiors. |
| `android_getevent.py` | 140 | Report physical Android input from the kernel's evdev stream; injected input never reaches it. |
| `android_helper_client.py` | 142 | Speak protocol version 1 to the device-side helper; every reply has a closed schema or is refused. |
| `android_helper_provider.py` | 178 | The trusted Android control provider: device-side fencing and settlement through the helper. |
| `android_hierarchy.py` | 287 | Parse bounded Android app hierarchies with explicit host text grants and private freshness signatures. |
| `android_input_evidence.py` | 223 | Bind current Android dispatcher geometry and keyguard evidence without granting input authority. |
| `android_input_windows.py` | 127 | Decode pinned AOSP input-window records without retaining foreign names or raw window dumps. |
| `android_profile.py` | 55 | Host-reviewed Android target profiles: closed settings and the fixed helper-backed worker argv. |
| `android_scope.py` | 88 | Validate bounded Android device, boot and focused-app evidence without publishing raw dumps. |
| `android_session.py` | 147 | Pin Android identity, propose finite commands and dispatch only exact checked proposals. |
| `android_transport.py` | 264 | Bounded no-replay ADB smart-socket transport; never starts, kills or upgrades a server. |
| `android_worker.py` | 53 | Owned Android remote worker for one host-reviewed profile, driven through the device helper. |
| `api.py` | 231 | Public service-backed task functions; imports never start services or operate targets. |
| `background_desktop_native_target.py` | 98 | The host's side of the ``background_desktop`` targets: one helper process, and a lock of its own. |
| `background_desktop_profile.py` | 113 | What a ``background_desktop`` target profile holds: the one program its tasks drive, and how it starts. |
| `background_desktop_steps.py` | 319 | The named steps of a ``background_desktop`` profile: what to send, when, and what the program then says. |
| `background_desktop_target.py` | 217 | A managed task's program on a hidden desktop of its own, inside the task's helper process. |
| `background_desktop_worker.py` | 69 | The helper process of one ``background_desktop`` task: it opens the desktop and drives the program there. |
| `background_state_target.py` | 158 | A managed task on a program that says how it is: read its state, run one step, read the state again. |
| `background_workflows.py` | 252 | Compile and run background-only workflows without foreground activation or desktop input. |
| `browser_commands.py` | 168 | Closed browser commands operate only inside an owned WebRunner helper session. |
| `browser_environment.py` | 80 | Closed browser Python dependency reports; probing never starts Playwright or a browser. |
| `browser_readonly_scope.py` | 35 | Narrow a frozen browser to a host-admitted verification scope without replacing input authority. |
| `browser_retirement.py` | 51 | Exact live SDK retirement descriptions; serialized context IDs never grant authority. |
| `browser_secrets.py` | 66 | Keep text a page marks `data-secret` out of a browser observation. |
| `browser_target.py` | 225 | Own a WebRunner SDK session inside a managed helper, without importing browser engines. |
| `browser_transfers.py` | 101 | Rooted file snapshots and atomic publication around WebRunner-owned browser transfers. |
| `browser_validation.py` | 35 | Pure browser text and URL bounds shared without loading SDK or command dispatch. |
| `browser_verification.py` | 91 | Pinned browser completion clauses use fresh bounded SDK reads, never agent claims or previews. |
| `browser_workflows.py` | 182 | Compile rooted CSV forms and captured field transfers into reviewed WebRunner task actions. |
| `budget_clock.py` | 35 | Persistent monotonic task budgets that cannot be extended by wall-clock rollback or restart. |
| `capture_checkpoint.py` | 32 | Check scope at every step of a read-only capture and the full runtime state at a bounded rate. |
| `capture_metadata.py` | 65 | Validate source provenance and capture intervals without claiming field completeness. |
| `cli.py` | 132 | Managed-task CLI parsing; the existing CLI owns terminal output. |
| `client.py` | 93 | Shared local service client for GUI, CLI, MCP and Python task operations. |
| `commands.py` | 135 | One command catalogue shared by executor, MCP and the visual script editor. |
| `completion_contract.py` | 63 | Shared completion evidence and retirement checks without service or DAG transport dependencies. |
| `completion_recovery.py` | 672 | Explicit post-effect completion review with private lineage and permanent read-only targets. |
| `context.py` | 79 | Host-owned operation context shared with local workers, never serialized model authority. |
| `control_admission.py` | 29 | Closed runtime stop requests share a bounded reserve separate from ordinary HTTP polling. |
| `dag_admission.py` | 80 | Trusted local DAG admission records bind original ownership, caller authority and a live attempt. |
| `dag_batch_recording.py` | 93 | Durable dispatch claims and independent destination verification for one managed DAG batch. |
| `dag_batches.py` | 402 | Owner-scoped graph lifecycle and runtime-owned task/artifact host adapters. |
| `dag_continuation.py` | 345 | Whole-graph review and one-shot continuation approval never replay a possible delivery. |
| `dag_continuation_evidence.py` | 171 | Bounded read-only destination evidence for explicit whole-batch continuation decisions. |
| `dag_continuation_plan.py` | 91 | Explicit per-node decisions preserve graph scope and never reset a possible delivery claim. |
| `dag_jobs.py` | 144 | Service-owned durable DAG deliveries never replay an interrupted coordinator attempt. |
| `dag_local.py` | 98 | Closed local-node transport admits claimed DAG work under the original owner's authority. |
| `dag_retention.py` | 127 | Expire settled DAG records while retaining unresolved input and referenced recovery evidence. |
| `dag_service_client.py` | 55 | Runtime-bound batch coordination and destination calls refresh both approving and original owners. |
| `dag_transfer_checks.py` | 100 | Durable provisional consent blocks dispatch until fresh remote proof passes outside the local writer. |
| `dag_transfer_stop.py` | 111 | Fence a failed remote adoption and request bounded pause only for its genuinely accepted dependents. |
| `delegation.py` | 43 | Short-lived, authenticated principal forwarding across the local service boundary. |
| `dialog_scope.py` | 54 | Pause managed desktop work at unsaved-content or unrecognized modal windows. |
| `document_launch.py` | 46 | Bounded document handoff runs outside the disposable native input helper's process tree. |
| `dom_observation.py` | 196 | Normalize host-declared DOM fields of a managed browser session into the shared observation report. |
| `errors.py` | 31 | Typed failures for managed tasks, observations and control ownership. |
| `evidence.py` | 261 | Service-owned task provenance, redacted artifacts and thirty-day metadata retention. |
| `evidence_cache.py` | 95 | Database-bound evidence paths never turn historical journal references into filesystem ownership. |
| `evidence_handoff.py` | 376 | Explicit revocable evidence-only grants preserve ordinary task ownership and input isolation. |
| `file_dialog_scope.py` | 62 | Bind the existing file-dialog executor to one task-owned window and rooted absolute path. |
| `file_target.py` | 35 | A noninteractive target for rooted archive workflows, separate from desktop input. |
| `fixture_commands.py` | 157 | Ground one owned fixture command in reviewed memory evidence and strict IPC receipts. |
| `fixture_control.py` | 141 | Owned fixture RPC transport with bounded requests and retained process retirement. |
| `fixture_deployment.py` | 51 | Load a bounded, independently pinned host deployment for the fixed schema-one fixture. |
| `fixture_launch.py` | 52 | Measure an owned fixture channel's launch handle before binding its private bootstrap. |
| `fixture_native_target.py` | 36 | Bind a managed fixture profile to one fixed worker and its pinned deployment bootstrap. |
| `fixture_observations.py` | 57 | Corroborate reviewed fixture memory with its retained launch-bound read-only IPC source. |
| `fixture_probe.py` | 151 | Own bounded static fixture inspections through shutdown and failed helper retirement. |
| `fixture_target.py` | 287 | Own pinned fixture startup, guarded semantic reads and retryable resource retirement. |
| `fixture_worker.py` | 107 | Private host-launched worker for a pinned Windows fixture, with no task-selected launch settings. |
| `handoff_records.py` | 116 | Fixed-family handoff records and host-only access to explicitly granted evidence. |
| `helper_environment.py` | 56 | Host-reviewed browser Python environments and bounded owned dependency-probe helpers. |
| `helper_owner_linux.py` | 452 | Linux owner-service channel: one lease per helper, relayed JSON lines, fenced close. |
| `images.py` | 42 | Bounded redacted JPEG validation is shared by point grounding, previews and persistence. |
| `input_journal.py` | 96 | Durable resource witnesses prevent input transfer after an unreviewed host crash. |
| `input_ledger.py` | 88 | Host-owned press announcements and acknowledged releases survive helper termination. |
| `ios_adapter.py` | 298 | Bridge a WebDriverAgent session into the owned remote worker only with an explicit trusted control provider. |
| `jobs.py` | 149 | Durable background dispatch over the existing fenced WorkQueue implementation. |
| `local_evidence.py` | 29 | Bind server-side batch evidence to its owning runtime without global client discovery. |
| `manifest_evidence.py` | 51 | Independently re-read archive manifests and their scoped files at task completion. |
| `memory_target.py` | 145 | Bind a managed semantic target to one reviewed reader and background command owner. |
| `model_tools.py` | 79 | Local-model schemas expose observation references without changing legacy executor signatures. |
| `models.py` | 216 | Detached JSON contracts for managed computer tasks and their evidence. |
| `native_channel.py` | 290 | Bounded JSON IPC to an owned helper, with cancellable writes, replies and retirement. |
| `native_control.py` | 59 | Generation-bound negative-only takeover notices with retained coarse cleanup failure diagnostics. |
| `native_errors.py` | 62 | Encode helper failures without disclosing memory or service details. |
| `native_job.py` | 235 | Own a Windows helper process tree through a kill-on-close Job Object. |
| `native_recovery.py` | 36 | Host-only input recovery checks never replay persisted keys or signal persisted PIDs. |
| `native_scope.py` | 111 | Scope native window and control targets before their existing backend performs an action. |
| `native_target.py` | 314 | Native desktop proxy with private IPC, host input ledger and cross-database ownership. |
| `native_worker.py` | 422 | Private native helper entry point; stdout is a bounded owner-only JSON protocol. |
| `observation_refs.py` | 157 | Resolve observation-local elements and thumbnail points into host-checked native coordinates. |
| `observation_report.py` | 174 | Preserve bounded source disagreement without granting incomplete observations action authority. |
| `ollama.py` | 83 | Local-only Ollama decisions over bounded HTTP, without an SDK or remote fallback. |
| `origin_policy.py` | 193 | Live origin path ceilings remain restrictive across accepted tasks, workers and service processes. |
| `owned_channel_factory.py` | 203 | Choose each helper's owned channel: local pipes, or the Linux owner service the host bound. |
| `owned_channel_launch.py` | 126 | Retain one pinned process channel through measurement, publication and failed retirement. |
| `owner_service_nested.py` | 67 | The nested grant a Linux owner-service helper receives once on fd 4. |
| `owner_service_wire.py` | 119 | Exact-size frames of the Linux owner service: the client half of native_service.h. |
| `ownership.py` | 96 | Fenced input ownership; running dispatch must retire before ownership transfers. |
| `parent_watch.py` | 25 | POSIX helpers retire their own live process group when the owning parent disappears. |
| `partial_observation.py` | 57 | Keep successful scalar fields and explicit per-field failures without action authority. |
| `path_identity.py` | 32 | Resolve a path for identity checks without mistaking Windows' extended-length spelling for a redirect. |
| `pinned_deployment.py` | 90 | Validate bounded host-pinned deployment bytes before following artifact references. |
| `policy.py` | 140 | Explicit task scopes, rooted data paths and secret-safe durable payloads. |
| `presence_broker.py` | 182 | Private bounded-RPC presence broker; source ownership is chosen internally, never by task fields. |
| `presence_channel_darwin.py` | 305 | Own authenticated macOS stream channels and protected listeners, with the Linux lease owner. |
| `presence_channel_linux.py` | 464 | Own authenticated Linux packet channels, bounded leases and protected listeners. |
| `presence_endpoint_darwin.py` | 113 | Own protected macOS socket paths, reusing the Linux identity checks where POSIX allows. |
| `presence_endpoint_linux.py` | 226 | Own protected Linux socket paths without stale-path reuse or recursive cleanup. |
| `presence_endpoint_wire.py` | 29 | Carry a presence endpoint through owned launches, choosing the Linux or macOS shape by the metadata itself. |
| `presence_evdev.py` | 259 | Wayland physical presence: kernel evdev devices that are not virtual, plus logind lock state. |
| `presence_evdev_grab.py` | 89 | Recognise hosts where another program may hold a physical input device for itself. |
| `presence_frames.py` | 137 | Closed, finite JSON byte frames for presence-only helper connections. |
| `presence_handshake.py` | 77 | Fresh bounded byte challenges bind presence peers to query-only native process handles. |
| `presence_host.py` | 115 | Lazy host-owned source lifetimes and fixed per-helper capabilities, never task-selected authority. |
| `presence_messages_linux.py` | 103 | Authenticate each Linux packet and retire every received descriptor before delivery. |
| `presence_native_types.py` | 16 | Resource-free native structure views shared by presence observation and pipe security. |
| `presence_owner.py` | 38 | Closed owner-only line envelopes shared by private presence helpers, with no task authority fields. |
| `presence_peer_darwin.py` | 220 | Retain macOS connected-process evidence only; no desktop session or input authority. |
| `presence_peer_linux.py` | 218 | Retain Linux connected-process evidence only; no desktop session or input authority. |
| `presence_pipe_darwin.py` | 142 | macOS presence transport behind the Windows pipe's interface; its endpoint arrives only through the owned launch. |
| `presence_pipe_linux.py` | 220 | Linux presence transport behind the Windows pipe's interface; its endpoint arrives only through the owned launch. |
| `presence_pipe_windows.py` | 215 | Secured local message pipes; blocking byte operations belong only inside owned helpers. |
| `presence_platform.py` | 78 | Pick the physical presence API for this helper's platform; a platform without a trusted source refuses. |
| `presence_pool.py` | 404 | Host-only shared presence ownership; task cancellation never cancels another runtime's source. |
| `presence_protocol.py` | 74 | Per-connection presence sequences and token ownership; source lifetime remains separate. |
| `presence_quartz.py` | 165 | macOS physical presence: a listen-only session event tap that counts hardware events, plus console lock state. |
| `presence_reader.py` | 246 | Fresh presence checks inside owned input helpers, with bounded callers and an independent watchdog. |
| `presence_security_windows.py` | 220 | Query-only connected-process identity and current-user/System pipe security; no input APIs. |
| `presence_server.py` | 182 | One owned presence source with bounded authenticated connections and connection-only token cleanup. |
| `presence_session_windows.py` | 83 | Query-only current physical-console support checks; remote or unknown sessions fail closed. |
| `presence_state.py` | 159 | Presence-only monotonic state; source leases never substitute for native input ownership. |
| `presence_win32.py` | 255 | Header-only Raw Input observation for the dedicated presence helper, never GUI input injection. |
| `presence_windows.py` | 255 | A presence-only source actor; native observation stays on its dedicated helper thread. |
| `presence_worker.py` | 88 | Fixed owned source worker; bootstrap and first-instance ownership precede native observation. |
| `presence_x11.py` | 185 | X11 physical presence: XInput2 raw events from real devices, never from XTEST, plus logind lock state. |
| `readiness.py` | 110 | Passive readiness of the desktop, presence source, devices, browser and models; never a grant or evidence. |
| `readonly_target.py` | 157 | Fresh isolated completion observations with live scope checks and permanent no-input helper contracts. |
| `readonly_worker.py` | 96 | Permanently read-only owned helper: observation never upgrades to native input or task execution. |
| `receipts.py` | 84 | Owner-reviewed uncertain outcomes and per-row workflow reports without blind replay. |
| `recovery_authorization.py` | 99 | Review replacement origin ceilings for explicitly reauthorized successor tasks. |
| `remote_effect.py` | 75 | Bracket trusted SDK calls with durable host ACKs and explicit remote settlement evidence. |
| `remote_journal.py` | 170 | Fence remote effects durably; retiring a local writer never certifies a remote device idle. |
| `remote_target.py` | 178 | Internal owned remote-helper lifecycle, without assuming ADB or WDA retirement guarantees. |
| `remote_worker.py` | 215 | Owned remote SDK worker with closed RPC, refreshed authority and ACK-gated finite effects. |
| `resume_gate.py` | 88 | A task's first action waits until a fresh observation passes every declared resume condition. |
| `retained_browser.py` | 148 | Bounded effect-task ownership of actual permanently read-only browser helper processes. |
| `retained_browser_runtime.py` | 91 | Connect actual browser retirement to existing runtime leases and private completion bindings. |
| `retained_browser_target.py` | 98 | Closed transient read borrowers; the runtime collection owns the original helper lifetime. |
| `retention.py` | 86 | Thirty-day cleanup of stopped tasks and exclusively owned runtime artifacts. |
| `routes.py` | 165 | Authenticated REST adapters for the runtime explicitly owned by a server. |
| `runner.py` | 119 | Autonomous skill/local-model driver over exactly the external task operations. |
| `runtime.py` | 695 | Shared managed-task lifecycle with fenced dispatch and evidence-based completion. |
| `runtime_lock.py` | 86 | Cross-process ownership for one runtime database; imports never acquire locks. |
| `runtime_stop.py` | 180 | Emergency stop of every visible task; a busy DAG batch is fenced in the background, never awaited. |
| `scoped_uia.py` | 294 | Read explicit fields beneath one retained-process window inside its owned helper. |
| `semantic_native_target.py` | 85 | Owned semantic helper proxy that refuses every desktop input event. |
| `semantic_snapshot.py` | 100 | Closed complete semantic snapshots shared by single-source and reconciled observations. |
| `semantic_target.py` | 145 | Trusted semantic target dispatch with versioned snapshots and stable grounding. |
| `semantic_verification.py` | 92 | Compare fresh semantic readback with a confirmed operation's original target witness. |
| `semantic_worker.py` | 83 | Validate grounded helper requests against the worker's immutable task scope. |
| `service.py` | 120 | Explicit local runtime service lifecycle over the existing authenticated REST server. |
| `service_deployment.py` | 66 | Load a closed service deployment while keeping profile construction free of file access. |
| `service_entrypoint.py` | 80 | Serve a pinned service deployment through the fixed background worker lifecycle. |
| `service_native_target.py` | 133 | Pin service helper evidence to one background process and same-user service lease. |
| `service_observation.py` | 121 | Bind best-effort service reports and acceptance receipts to one retained owner. |
| `service_operations.py` | 80 | Bound service requests and retain acceptance receipts without claiming completion. |
| `service_scope.py` | 96 | Derive same-user service ownership from reviewed service keys, folding case with the OS table. |
| `service_status.py` | 106 | Represent the latest SCM service report without granting operation authority. |
| `service_target.py` | 204 | Apply managed task authority to one host-selected retained service controller. |
| `service_verification.py` | 47 | Verify a post-acceptance SCM report without inferring atomicity, health or causality. |
| `service_worker.py` | 66 | Validate service-specific bootstrap, configuration and observed helper dispatch. |
| `skill_completion.py` | 129 | Private read-only evidence for skill recording and publication preserves original workflow identity. |
| `skill_execution.py` | 115 | Exact original skill effects across real reviewed recovery, without granting input or replacing trials. |
| `skill_parameters.py` | 110 | Explicit typed parameter slots modify data values without widening a skill's authority. |
| `skill_reauthorization.py` | 107 | Review origin renewal into a new immutable candidate without inheriting skill publication. |
| `skill_recording.py` | 107 | Semantic skill drafts retain verified actions, original scope and independent completion evidence. |
| `store.py` | 432 | Transactional task metadata, durable action receipts and input ownership. |
| `submission.py` | 40 | Admission witnesses bind tagged DAG requests before live scope normalization, without granting authority. |
| `target_config.py` | 269 | Immutable host-reviewed target configuration, distinct from untrusted task options. |
| `target_continuity.py` | 16 | Require a live UI target context before trusting a finite skill's verified prefix. |
| `target_dispatch.py` | 65 | Dispatch explicit service evidence separately from existing semantic and ordinary targets. |
| `target_factory.py` | 51 | Create inert managed adapters from host profiles; SDKs and native resources stay lazy. |
| `target_profiles.py` | 231 | Durable target profiles, live controls and explicit dependency diagnostics separate from native evidence. |
| `targets.py` | 199 | Explicit target adapters; native imports occur only during requested operations. |
| `task_authority.py` | 322 | Trusted source-owner recovery admission and live owner/reviewer authority checks. |
| `task_handoff.py` | 82 | Real non-DAG source identity for explicit completion evidence, without fabricated admission. |
| `task_recovery.py` | 498 | Review stopped tasks and create one explicitly approved successor without replay. |
| `task_skills.py` | 377 | Immutable managed skill candidates require a verified trial and explicit version publication. |
| `task_triggers.py` | 272 | Durable preauthorized task bindings with owner refresh, bounded backlog and event deduplication. |
| `transfer_adoption.py` | 28 | Convert a fresh registered source proof without borrowing foreign task-read or input authority. |
| `transfer_cache.py` | 34 | One runtime-derived private blob cache never accepts a public path or configuration account selector. |
| `transfer_destination_scope.py` | 33 | Injected destination profiles and live origin ceilings confine reviewed import directories. |
| `transfer_evidence.py` | 230 | Source-owned portable grants reuse actual private recovery proof and never export local principals. |
| `transfer_evidence_contract.py` | 108 | Closed portable completion envelopes carry hashes and finite verification, never local authority. |
| `transfer_evidence_management.py` | 85 | Closed management projections validate portable evidence consent without importing foreign authority. |
| `transfer_files.py` | 111 | Bounded source-file descriptors and verified chunks remain private until export consent commits. |
| `transfer_host.py` | 207 | Host-injected source authority and destination scope keep task policy out of transfer leaves. |
| `transfer_import.py` | 342 | Destination-owned consent and fenced recovery bind source manifests to immutable local files profiles. |
| `transfer_import_contract.py` | 83 | Closed destination management envelopes carry opaque foreign paths without forwarding local authority. |
| `transfer_import_files.py` | 127 | Verified import chunks and owned generations reuse existing asset publication and verification. |
| `transfer_import_jobs.py` | 98 | An explicitly started runtime service owns import workers independently of GUI observers. |
| `transfer_import_ledger.py` | 200 | Destination delivery generations bind durable import intents to exact existing WorkQueue claims. |
| `transfer_lineage.py` | 156 | Bind artifact authority to real bounded recovery ancestry and original accepted DAG admission. |
| `transfer_management.py` | 103 | Closed management envelopes validate foreign source and destination replies before retaining consent. |
| `transfer_models.py` | 191 | Portable criterion selections and immutable descriptors for reviewed outcome transfers. |
| `transfer_operations.py` | 7 | Closed management names shared by public transfer surfaces, without peer-read operations. |
| `transfer_privacy.py` | 53 | Exclude actual host private stores and evidence roots without reserving ordinary output basenames. |
| `transfer_protocol.py` | 180 | Runtime-owned transfer serialization coordinates source consent and service-owned destination imports. |
| `transfer_records.py` | 292 | Private transfer reservations bind consent and retain capacity until owned cleanup is confirmed. |
| `transfer_routing.py` | 136 | Coordinator-owned routed consent persists exact approval before forwarding source or destination creation. |
| `transfer_selection.py` | 136 | Resolve only source-owned passed file criteria and their explicitly selected manifest names. |
| `transfer_source.py` | 274 | Explicitly reviewed source artifacts publish immutable blobs under live host-derived authority. |
| `transfer_staging.py` | 171 | Journal exclusive staging objects and retire only their verified identities without recursive deletion. |
| `transfer_transport.py` | 151 | Bounded source reads and management replies use an injected adapter without foreign task authority. |
| `transport.py` | 144 | Bounded HTTP requests; cancellation discards late inference replies before any input. |
| `trigger_config.py` | 69 | Validate durable trigger schedules and rooted file-version notifications without side effects. |
| `trigger_history.py` | 89 | Renewed trigger lineages share accepted event tombstones and outstanding-task limits. |
| `trigger_reauthorization.py` | 150 | Explicitly replace a trigger's unavailable origins while retaining its event history and template. |
| `trigger_registration.py` | 21 | Insert normal and explicitly renewed trigger templates through one bounded transaction contract. |
| `uia_channel.py` | 80 | Receive one correlated UI-fixture startup without writing commands or input acknowledgments. |
| `uia_deployment.py` | 41 | Load the fixed UI fixture deployment without granting task-selected launch settings. |
| `uia_launch.py` | 95 | Bind a private UI-fixture HWND to the independently attested retained launch. |
| `uia_native_target.py` | 43 | Bind a zero-action UI profile to its fixed worker and exact deployment bootstrap. |
| `uia_owner.py` | 100 | Retain pinned UI fixture resources before acquisition and through failed retirement. |
| `uia_target.py` | 143 | Expose scoped UI fixture observations under managed authority without granting actions. |
| `uia_worker.py` | 74 | Serve one pinned UI fixture deployment through a permanently read-only semantic worker. |
| `verification.py` | 178 | Deterministic completion evidence with explicit passed, failed and unknown states. |
| `window_pixels.py` | 118 | Capture only an identified Windows window, with no desktop-pixel fallback. |
| `windows_service.py` | 72 | Expose separate query-only and host-scoped control façades over retained service ownership. |
| `windows_service_native.py` | 118 | Bind the fixed SCM query and selected control functions without acquiring handles. |
| `windows_service_session.py` | 227 | Own one retained service handle, serialized queries and non-replayed control attempts. |
| `wire_data.py` | 46 | Resource-free bounded JSON and budget primitives shared by host models and owned transports. |
| `workflow_desktop.py` | 70 | Reviewed semantic control and document operations within the current task's application scope. |
| `workflow_files.py` | 128 | Rooted, bounded and idempotent download/archive operations for managed workflows. |
| `workflow_specs.py` | 258 | Compile four reviewed workflows into inspectable, bounded managed-task specifications. |
| `workflow_values.py` | 92 | Resolve receipt-backed workflow variables and compare explicit per-step expectations. |
| `workflow_wait.py` | 31 | Bounded, cancellable semantic read-back polling never repeats an input operation. |
| `workspace_scope.py` | 36 | Bounded workspace bootstrap only focuses explicitly approved application windows. |

#### `utils/dag/`（1,383 行／8 檔）

| 檔案 | 行數 | 職責 |
| --- | ---: | --- |
| `__init__.py` | 33 | Cross-host DAG orchestrator. |
| `batch_contract.py` | 77 | Canonical whole-graph identities and destination-only tags for durable managed batches. |
| `batch_execution.py` | 96 | Initial execution of a registered graph with durable pre-delivery claims and verified receipts. |
| `graph.py` | 168 | DAG types: nodes, definition, topological ordering, cycle detection. |
| `inspection.py` | 166 | Inspect keyed DAG requests without submitting work or granting continuation. |
| `managed_tasks.py` | 348 | Bounded task and artifact transports preserve registered-host authority and completion contracts. |
| `runner.py` | 468 | DAG runner: schedule nodes with parallel execution + skip cascade. |
| `task_contract.py` | 27 | Closed immutable managed-task payloads for existing DAG surfaces. |

#### `utils/background_desktop/`（7,720 行／40 檔）

| 檔案 | 行數 | 職責 |
| --- | ---: | --- |
| `__init__.py` | 26 | Background desktops where agents launch, see and drive applications without touching the user's desktop. |
| `_capture.py` | 96 | A picture of one window on a background desktop, through ``PrintWindow``. |
| `_choose.py` | 34 | Which window of a session a caller means: the frontmost titled one, a handle, or text of a title. |
| `_chromium.py` | 210 | Chromium windows of a session driven through DevTools; every other window through window messages. |
| `_clipboard.py` | 253 | What is on the Windows clipboard, taken off whole and put back: every desktop shares it with the user. |
| `_clipboard_turn.py` | 275 | A turn with the clipboard for a program on a background desktop, after which the user has theirs back. |
| `_controls.py` | 197 | The controls of a window on a background desktop, read through UI Automation. |
| `_devtools.py` | 151 | A Chromium browser's DevTools protocol, over the port it reports in its profile's ``DevToolsActivePort``. |
| `_folders.py` | 56 | Temporary folders of background desktops (browser profiles, state pages), and those a killed owner left. |
| `_framehook.py` | 372 | Frames read from inside a program the session launched, when Windows composes no picture of it. |
| `_guardian.py` | 119 | Ends what a Linux background desktop started when the process that opened it dies without closing it. |
| `_inject.py` | 321 | Load a library into a 64-bit or a 32-bit program, from this (64-bit) Python. |
| `_jobs.py` | 82 | The job object that holds a background desktop's programs, under a name other processes can ask about. |
| `_members.py` | 95 | The processes of a background desktop's job: who they are, what they run, and who started them. |
| `_offscreen.py` | 402 | Off-screen mode: a job's windows live on the user's desktop, parked past the screens' edge, out of the way. |
| `_picture.py` | 28 | A window's picture as every platform returns it, and whether it shows anything. |
| `_probes.py` | 204 | What a program probe finds in the programs of a background desktop, for those that publish no state. |
| `_program_controls.py` | 77 | The control pages of a background desktop's programs: one for every launch, written by the session alone. |
| `_screen.py` | 179 | Whether the user's screen is being composed: the display's power state, a locked session, waking it. |
| `_slots.py` | 86 | How many background desktops may be open on this machine at once, counted across processes. |
| `_states.py` | 126 | The state pages of a background desktop's programs: one for every launch, read by the session alone. |
| `_venv.py` | 64 | Start a virtual environment's Python without its launcher. |
| `_vk_layer.py` | 172 | The Vulkan layer a background desktop enables in the programs it launches. |
| `_wait.py` | 114 | Wait for a window of a background desktop, or for text in one of its controls, instead of guessing seconds. |
| `_websocket.py` | 130 | The smallest WebSocket client the DevTools connection needs: text frames over a loopback socket. |
| `_win32.py` | 294 | Win32 calls a background desktop needs, on private ``WinDLL`` handles with their signatures declared. |
| `_windows.py` | 457 | Windows on a background desktop: list them, and post mouse and keyboard input to them. |
| `_worker.py` | 211 | The one thread attached to a background desktop; every call that touches its windows runs there. |
| `_x11_names.py` | 63 | What the Linux background desktop needs that is only data: key names, AT-SPI roles, an Xauthority entry. |
| `_xcontrols.py` | 155 | The controls of a window on a session's Xvfb display, through AT-SPI. |
| `_xcookie.py` | 37 | Connect to a session's own X display with its own cookie, leaving the process's environment alone. |
| `_xinput.py` | 108 | Clicks, text and keys on a session's Xvfb display, through its XTEST extension. |
| `_xvfb.py` | 431 | Linux's background desktop: an Xvfb display of the session's own, which nobody looks at. |
| `batch.py` | 339 | Run one action list for every row of a data list, each row on a background desktop of its own, a few at a time. |
| `commands.py` | 168 | The ``AC_background_desktop_*`` executor commands: JSON arguments in, JSON-friendly results out. |
| `desktop.py` | 749 | A Windows desktop of its own where programs run, are seen and are driven without touching the user's. |
| `errors.py` | 18 | The background desktop's error types. |
| `program_view.py` | 385 | A program as one picture: its windows on a background desktop, composed, driven where they show. |
| `sessions.py` | 298 | Background desktops kept open between calls, by name: what the executor, MCP tools and GUI drive. |
| `window_tools.py` | 138 | The window tools an agent or a managed task is given, bound to one background desktop and its program. |

#### `utils/background_regression/`（1,238 行／8 檔）

| 檔案 | 行數 | 職責 |
| --- | ---: | --- |
| `__init__.py` | 9 | Regression runs on a background desktop: an agent drives the program unseen, filmed, then checked. |
| `checks.py` | 168 | What a finished background regression run is held to: its film, the program's controls, its steps, its pictures. |
| `commands.py` | 16 | The ``AC_background_regression`` executor command: a spec (object or file path) in, the run's report out. |
| `driver.py` | 79 | The agent's hands on a background desktop: the only tools it is given, bound to one desktop and program. |
| `errors.py` | 6 | The background regression's error type. |
| `recorder.py` | 178 | Film one background window while a run drives it: captures paced to real time, written to a video file. |
| `runner.py` | 440 | Run a regression on a background desktop: launch, let the agent drive while the program is filmed, check it all. |
| `spec.py` | 342 | A background regression run described as plain data: what to launch, who drives it, what is checked. |

#### 其他多檔子套件

| 子套件 | 檔案組成 |
| --- | --- |
| `accessibility/` | `accessibility_api.py`（公開 API）、`element.py`（dataclass）、`tree.py`（遞迴樹傾印）、`walker.py`（唯讀走訪的單一常駐執行緒，stop 不再等待）、`recorder.py`（輪詢式事件錄製）、`backends/`：`base.py` 330 行抽象、`windows_backend.py` 801 行（comtypes UIA）、`windows_events.py`（以單一期限及取消 token 等待焦點事件）、`windows_reads.py` 142 行（pattern／文字範圍／表頭／元素屬性的純讀取與 `UIA_READ_ERRORS`）、`windows_query.py` 176 行（UIA 搜尋起點、可中斷走訪、快取請求、NULL COM 指標判定與 `UIA_ERRORS`）、`windows_state.py` 98 行（控制項狀態讀取與密碼欄位判定）、`macos_backend.py` 125 行（pyobjc AX）、`null_backend.py` fallback |
| `agent/` | `agent_loop.py`、`computer_use.py`、`backends/`：`anthropic.py`、`anthropic_computer_use.py`（644 行）、`_computer_toolset.py`（141 行，GA `computer_toolset_20260801` 的批次、依高解析度層級上限縮放截圖、座標換算與 `zoom` 裁切）、`openai.py`、`cli.py`（`CliAgentBackend`：不經 API，改以模型自己的 CLI 非互動模式詢問——`claude -p`（stream-json 訊息附影像區塊、不給工具與 MCP）、`codex exec --image`（唯讀沙箱）、`agy -p`（Antigravity CLI：stream-json 文字訊息、畫面是它以檔案檢視器打開的檔案、plan 模式且禁止指令與寫檔，每回合的對話讀完即刪）；過大的畫面先縮小、回答的 x／y 再換算回來；決定可帶 `note`，之後的提示在步驟旁顯示最新的筆記）、`_shown.py`（給模型看的先前步驟：畫面像素的座標、精簡的控制項清單與筆記，CLI 與 API 後端共用）、`base.py` |
| `ocr/` | `ocr_engine.py`（門面）、`structure.py`（版面）、`tesseract_setup.py`（找執行檔、`TESSDATA_PREFIX`、`ocr_status`／`ocr_languages`；`None` 與 `[]` 分開回報）、`backends/`：`tesseract_backend.py`、`easyocr_backend.py`、`paddleocr_backend.py`、`base.py` |
| `vision/` | `vlm_api.py`、`frame_capture.py`（記憶體邏輯影像與範圍內原點，保留可注入 bytes 接縫）、`backends/`：`anthropic_backend.py`、`openai_backend.py`、`null_backend.py`、`_parse.py`、`base.py` |
| `llm/` | `planner.py`、`backends/`：`anthropic_backend.py`、`null_backend.py`、`base.py` |
| `hotkey/` | `hotkey_daemon.py`、`backends/`：`windows_backend.py`（RegisterHotKey + 訊息幫浦）、`linux_backend.py`（XGrabKey）、`macos_backend.py`（CGEventTap）、`base.py` |
| `observability/` | `metrics.py`（334 行 Prometheus 原語）、`tracing.py`（OTel 相容 + no-op fallback）、`exporter.py`（`/metrics` 伺服器） |
| `triggers/` | `trigger_engine.py`（輪詢引擎）、`webhook_server.py`（HTTP 推送）、`email_trigger.py`（IMAP 輪詢） |
| `chatops/` | `router.py`（傳輸無關指令路由）、`slack_bot.py`（Slack adapter）、`handlers.py`（內建處理器） |
| `redaction/` | `rules.py`（偵測器）、`policies.py`（政策）、`engine.py`（協調器） |
| `failure_hooks/` | `backends.py`（Jira／Linear／GitHub）、`manager.py`（扇出）、`report.py`（資料類別） |
| `test_suite/` | `runner.py`、`result.py`、`reports.py` |
| `semantic_recording/` | `enrich.py`（加錨點）、`replay.py`（換機重播）、`self_healing.py`（自癒重播） |
| `tls_acme/` | `challenge.py`、`keys.py`、`renewal.py` |
| `pytest_plugin/` | `plugin.py`（pytest11 進入點）、`keywords.py`、`bdd_steps.py`（Gherkin） |
| `cv2_utils/` | `screen_grabber.py`、`screenshot.py`、`region_capture.py`、`template_detection.py`、`screen_record.py`、`video_recording.py`、`frame_clock.py`、`locator_frame.py`、`blobs.py`、`optional.py`、`image_file.py` |
| `action_lint/` | `linter.py`、`schema.py`、`__main__.py`（CI 使用） |
| `time_travel/` | `controller.py`、`player.py` |
| `dag/` | `graph.py`、`runner.py`、`task_contract.py`、`managed_tasks.py`、`inspection.py` |
| `run_history/` | `history_store.py`、`context.py`（非擁有式 journal 連結與 worker 擁有者）、`manual.py`／`commands.py`（明確手動 run、正常 loop 訊號與原始結果保留）、`artifact_manager.py`、`run_outcome.py`（一般失敗計數、中止分類與保留硬中止的歷史結算） |
| `self_healing/` | `locator.py`、`requests.py`、`verification.py`、`commands.py`、`source_inspection.py`、`template_*.py`、`heal_log.py`、`evaluation*.py`、`frame_locators.py`；檔案級表見上。 |
| `ab_locator/` | `runner.py`、`store.py` |
| `cost_telemetry/` | `pricing.py`、`store.py` |
| `governance/` | `governance.py`、`credential_broker.py` |
| `profiler/` | `profiler.py`、`resource_profiler.py` |
| `script_vars/` | `interpolate.py`、`scope.py`、`execution.py`、`ref_guard.py`（相交 vault access guard） |
| `humanize/` | `motion.py`（貝茲路徑）、`typing.py`（抖動節奏） |
| `assertion/` | `assertions.py`、`combinators.py` |
| `scheduler/` | `scheduler.py`、`cron.py` |
| `stubs/` | `generator.py`、`__main__.py` |
| `config_bundle/` | `config_bundle.py`、`__main__.py` |
| `diagnostics/` | `diagnostics.py`、`__main__.py`、`capability_commands.py`（AC／MCP 共用唯讀能力序列化）；主動檢查保留明確取消／中斷，普通錯誤仍列報告。 |
| `xml/` | `xml_file/xml_file.py`、`change_xml_structure/change_xml_structure.py` |
| `generate_report/` | `generate_html_report.py`、`generate_json_report.py`、`generate_xml_report.py` |

### 5.5 GUI 層（`gui/`，84 檔／26,367 行）

GUI 是**選用 extra**（`pip install je_auto_control[gui]`，只需要 PySide6），且刻意保持「薄」：
每個分頁只把使用者輸入翻譯成對 `utils/` 無頭核心的呼叫。

#### 骨架

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `gui/__init__.py` | 38 | `start_autocontrol_gui()`：**唯一**會延遲匯入 PySide6 的地方，維持頂層套件 Qt-free。 |
| `main_window.py` | 531 | `QMainWindow`：選單列（File／Actions／View／Tools／…）、把 `FeatureHome` 釘為工作區第一個分頁、`Ctrl+K`（首頁聚焦搜尋，其他頁開指令面板）、`Ctrl+W` 關閉分頁、`Ctrl+O`／最近腳本、`Alt+Home` 回首頁；分頁列右端的執行狀態與執行詳情切換鈕、即時語言切換、字級預設、深色／淺色主題（`theme.py` 的 token）。關窗時記下開啟的分頁，開窗時還原但不建立。`navigation_visible`／`navigation_width` 只原樣保存與同步。 |
| `main_widget.py` | 81 | Configured application workspace preserving the embedded-widget entry point. `AutoControlGUIWidget` 以單一 registry 註冊既有分頁，保留 Remote Desktop factory 與嵌入相容入口。 |
| `tab_registry.py` | 258 | 分頁表：每個分頁一筆 `TabSpec`（鍵、標題鍵、依用途分的七個分類、主要指令鍵 `primary`、模組與類別名），`TabEntry` 在第一次存取 `widget` 時才呼叫 factory。`TabRegistry.open/close` 快取或釋放 factory 面板，保留 metadata 與外部提供的 widget；不匯入 Qt。 |
| `navigation.py` | 438 | Home page of the workspace: where to start, and every registered feature on a card per category. `FeatureHome`：上方是 `home_panels.py` 的面板與搜尋框（以名稱或用途篩選，Enter 開最符合的一項），下方每個分類一張 `CategoryCard`，卡片依寬度排成 1–3 欄（`columns_for`）；只回報被選的鍵，開啟分頁仍由視窗負責。 |
| `home_panels.py` | 203 | The top of the home page: where to start, the scripts used last, and what works in the background. 起點按鈕、最近腳本與引擎開關三個面板。 |
| `feature_search.py` | 27 | How the home page and the command palette decide what a search means. No Qt. `match_rank`：標題命中優先於說明命中。 |
| `command_palette.py` | 156 | Ctrl+K from any page: type a few letters, press Enter, and the command runs or the feature opens. 先列目前頁面的指令，再列所有功能。 |
| `engine_switches.py` | 70 | Start and stop the engines that work in the background: hotkeys, the scheduler, triggers. `EngineSwitches` 由 Tools 選單與首頁共用；停止會 join 引擎執行緒，所以在背景執行。 |
| `theme.py` | 297 | 設計 token（`ThemeTokens`：顏色、狀態色、圓角、間距、字族），深色（石墨）與淺色兩組值、青綠強調色；由 token 產生的樣式表（卡片、頁首、指令列、`role` 屬性）、隨字級縮放的標題字階（`type_scale_rules`）與對應的 `QPalette`；不載入圖檔或字型檔。 |
| `adaptive/__init__.py` | 9 | Adaptive layout building blocks shared by the window and every page. 只匯出 Qt-free 的 `WidthClass`／`classify`。 |
| `adaptive/breakpoints.py` | 46 | Width classes for the adaptive window, with hysteresis so a resize near a boundary does not flicker. compact（<800）／medium／expanded（≥1200），邊界前後 24 px 不反覆切換；不匯入 Qt。 |
| `adaptive/flow_layout.py` | 166 | A layout that places items left to right and wraps them onto the next line when the row is full. 最小寬度只等於最寬的一項。 |
| `adaptive/responsive.py` | 189 | Containers that rearrange by width, and the pass that stops a page's controls from forcing it wide. `ResponsiveBox`（窄時上下堆疊）、`ResponsiveSplitter`（同上但分隔線可拖曳）、`fit_to_width`（下拉選單不再以最長項目定寬、表單窄時標籤移到欄位上方、長標籤換行、表格最後一欄延展填滿），工作區放入每頁時跑一次；`fit_columns` 依內容定欄寬後重新延展最後一欄。 |
| `adaptive/surfaces.py` | 174 | Cards, page headers and empty states: the shared surfaces every page is built from. `Card`、`PageHeader`（標題＋`<title_key>_subtitle` 說明，缺字串時隱藏）、`EmptyState`、`add_page_header`、`retranslate_surfaces`。 |
| `adaptive/command_bar.py` | 177 | A page's commands as a row of buttons above it: the main one filled, the rest quiet. 使用與 Actions 選單相同的 `(label_key, handler)`；放不下的收進 *More*。 |
| `adaptive/page_fields.py` | 190 | What every page's fields get once, when the page is put in the window. 頁面類別的 `FIELD_COMMANDS = {指令鍵: 欄位屬性}` 讓只填一個欄位的指令變成欄內圖示；數字欄位限寬、表頭不截字、結果區說明將顯示什麼。 |
| `adaptive/empty_views.py` | 141 | Empty tables, lists and trees say so instead of showing a blank grid. 工作區替每頁的表格／清單／樹狀清單加上 `EmptyState` 覆蓋層，沒有任何列時顯示、第一列出現即隱藏；略過表頭與下拉選單內的清單。 |
| `adaptive/page_height.py` | 50 | The least height at which a page shows every part of itself, for the width it is given. `PageScrollArea` 用它決定頁面最小高度：直向版面含自動換行文字時，Qt 會把過高的卡片壓到同一高度，欄位因此被壓扁 |
| `adaptive/page_banner.py` | 149 | A banner at the top of a page: the last run's error, or what the active role cannot run. 工作區在頁首下方放一個隱藏的 `PageBanner`；`TabTask` 回報失敗或被 RBAC 拒絕的執行，顯示頁面時以 `refused_commands` 檢查子面板的 `REQUIRED_COMMANDS`；也提供 `page_of`。 |
| `adaptive/style.py` | 117 | Fusion with check boxes and radio buttons drawn from the palette's accent. `AdaptiveStyle`：Fusion 的指示器外框在深色主題下幾乎看不見，改以向量繪製。 |
| `adaptive/glyphs.py` | 127 | Small line icons drawn in code, so the window ships no image files for them and they follow the theme. 搜尋、詳情與上下箭頭圖示，1x／2x／3x。 |
| `adaptive/overlay.py` | 102 | A drawer that slides a panel over part of a host widget, dimming the rest until it is dismissed. `OverlayDrawer`：Escape 或點擊遮罩關閉。 |
| `_arrow_icons.py` | 76 | Chevrons for drop-down lists and spin boxes, drawn in code and handed to the style sheet. 以導覽列的線條圖示畫出、依主題色快取成檔案；寫不進快取時不放置子控制項，保留樣式原生箭頭。 |
| `adaptive_window.py` | 48 | Move the execution details beside the tabs or into a drawer as the window's width class changes. `AdaptiveWindowLayout`：expanded 時詳情停靠在分頁旁，medium／compact 改為右側抽屜；功能清單在首頁卡片上，不需隨寬度重排。 |
| `workspace.py` | 577 | Registry-owned tab workspace with scrollable pages and passive execution details. `WorkspaceShell(registry, parent)` 保留分頁身分、弱關閉觀測、show/hide/close API 與右側詳情；`set_home_page` 把無關閉鈕的首頁釘在所有分頁之前（`show_home` 切回）；每頁放入時加頁首、統一邊距、整理欄位並跑 `fit_to_width`；替目前頁面填指令列、`Ctrl+Enter` 執行主要指令、`stop_running` 停止所有執行中的工作；`open_tab_keys`／`restore_tabs` 供下次開窗還原；`set_details_overlay` 讓詳情在窄視窗改為右側抽屜。 |
| `workspace_tabs.py` | 282 | The workspace's tab bar and the scrollable pages behind it. `PageScrollArea` 放一頁與它上方的指令列；`ScrollableTabs` 以原頁面作答；分頁可用叉號、中鍵或右鍵選單關閉。 |
| `run_status.py` | 240 | What is running, on every page at once, and the one button that stops it. `RunMonitor` 觀察各頁發布的執行詳情與行程內可停止的執行；`RunStatus` 是分頁列尾端的燈、文字與 Stop。 |
| `workspace_session.py` | 109 | What this window remembers between runs: the scripts used last, the tabs left open, the language. 存在 `gui.ini` 的 `local/` 之下，不參與同步；`startup_language` 依序採用上次選的、系統語言、英文。 |
| `workspace_details.py` | 116 | Immutable execution snapshots and a passive, scrollable workspace detail view. Diagnostics 與每個 `TabTask` 都是 publisher；僅訂閱目前頁面，`details_sources()` 通知綁定後才建立的來源。 |
| `_task_details.py` | 116 | Execution details a TabTask publishes for the page it runs on. 由子面板往上找出工作區的分頁、第一次執行時建立來源，發布執行中／停止中／完成／已取消／錯誤與回報的進度。 |
| `_stop_custody.py` | 209 | Stops that failed in the background, kept so they can be retried instead of only logged. StopQueue／stop_each 失敗時保留停止、錯誤與排入時的權限；`snapshot` 不執行任何東西，`retry` 以原權限重試。 |
| `failed_stops_view.py` | 125 | Diagnostics' view of background stops that failed: what is held, and a retry from the Actions menu. |
| `workspace_settings.py` | 36 | 驗證與載入主題、字級，以及只原樣保存的導覽顯示與寬度；QSettings 使用當次帳號家目錄的 `gui.ini`，測試可注入獨立檔案。 |
| `agent_transfer_view.py` | 174 | Explicit transfer requests and consent preparation with revision-bound background observations. |
| `config_sync_worker.py` | 130 | Run explicit workspace requests with immutable inputs, live authority and cooperative cancellation. |
| `config_sync_tab.py` | 432 | Lazy Actions-menu workspace synchronization, causal review and explicit live preference application. |
| `_auto_click_tab.py` | 342 | 獨立自動點擊分頁；快照工作參數，以 TabTask 執行與取消。 |
| `_screenshot_tab.py` | 191 | 獨立延遲建立的截圖／像素分頁；背景讀取、輸入快照與關閉後結果丟棄。 |
| `_image_detect_tab.py` | 180 | 獨立影像偵測分頁，擁有輸入、背景工作與關閉生命週期。 |
| `_script_tab.py` | 187 | 獨立腳本執行分頁；背景載入與執行，關閉取消並釋放控制項。 |
| `_record_tab.py` | 201 | 獨立錄製／回放檢視；背景工作與共享錄製器狀態，關閉檢視不停止錄製器。 |
| `_report_tab.py` | 109 | 報表分頁 mixin。 |
| `_i18n_helpers.py` | 186 | 需要即時語言切換的分頁共用的翻譯註冊 mixin。 |
| `_validators.py` | 29 | `int_validator()`／`double_validator()`：以 C locale 驗證的數字輸入框 validator，接受的正是 `int()`／`float()` 讀得懂的寫法（預設 locale 在法文、德文下只收小數逗號）。所有數字 `QLineEdit` 都用它。 |
| `_screen_geometry.py` | 55 | Qt 邏輯座標與截圖用的原生像素互轉：`native_region()`、`screen_at_native()`、`logical_point()`（每個螢幕的左上角在兩者相同，螢幕內依 device pixel ratio 縮放）。區域選取與主機端標註覆蓋層都用它。 |
| `_daemon_thread.py` | 79 | `DaemonThread`：`QThread` 的替代品，保留遠端桌面 worker 用到的介面（`start`／`run`／`isRunning`／`wait`／`requestInterruption`／`started`／`finished`），但 `run()` 跑在 daemon `threading.Thread` 上，刪除物件或程式結束都不會銷毀執行中的執行緒。 |
| `_worker_thread.py` | 273 | `start_worker()`：在 daemon `threading.Thread` 上執行 `QObject` worker 的 `run()`（沒有 `QThread` 可被銷毀），並經由分頁擁有的中繼物件回報結果（回呼一律在 GUI 執行緒；worker 沒處理的例外也送到 `on_fail`）；worker 留在模組登錄表直到 GUI 執行緒看到它結束，啟動失敗回復登記並保留原失敗；回傳 `WorkerHandle`（`isRunning()`）；程式結束時先呼叫 worker 的 `request_stop()`，最多等 10 秒，仍在跑的隨行程結束。 |
| `_gui_thread_gc.py` | 66 | `GuiThreadCollector`：GUI 開著時關掉自動循環回收，改由 GUI 執行緒上的 `QTimer` 依直譯器門檻回收（第 0 代、每 threshold[1] 次第 1 代、每 threshold[1]×threshold[2] 次完整回收），結束時恢復；讓 worker 執行緒不會收走 PySide6 6.12 會延後刪除的 Qt 物件。 |
| `task_controller.py` | 270 | 共用 owner-bound task／typed outcome-progress；獨立 token、弱回呼、dispatch 身分更新與銷毀後結果隔離。工作綁定獨立 cancellation scope；其餘面板遷移另列進度。 |
| `template_candidate_panel.py` | 279 | 預覽原始／候選縮圖、檢視驗證並明確接受／回復。 |
| `template_candidate_worker.py` | 125 | 背景檔案操作、延後權限檢查與提交前取消；完成寫入不重標為取消。 |
| `journal_candidate_worker.py` | 150 | 背景產碼、差異呈現、審閱匯出／匯入驗證、權限與取消。 |
| `journal_candidate_panel.py` | 231 | 程式、差異、來源與排除項目的審閱；Actions 明確匯入與匯出。 |
| `journal_candidate_dialog.py` | 97 | Recording Editor／Builder 共用模型外審閱視窗，保護編輯基準並隨擁有者關閉。 |
| `journal_browser.py` | 260 | Run History 與 Self-Healing 共用的唯讀日誌檢視：來源連結／路徑／run／step 篩選、有界快照表與明細，舊結果以 request ID 隔離。 |
| `journal_browser_worker.py` | 88 | 背景查閱與逐筆取消；帶入 context 並在開檔前重查 deferred 擁有者，以 queued counts 回報進度。 |
| `manual_run_controls.py` | 72 | 手動執行的 history 勾選與獨立 journal 路徑；以共用無頭 scope 包住既有 GUI 執行，不改結果與變數。 |
| `language_wrapper/` | 9,390 | 四語系字典（英／日／簡中／繁中）+ `multi_language_wrapper` 執行期切換器與監聽註冊表。 |
| `selector/` | 225 | 拖曳選取螢幕區域的半透明全螢幕覆蓋層與樣板裁切工具（互動式，但都有對應的程式化 API）。 |

> **分頁指令一律走 Actions 選單**：分頁本身只放輸入、表格與結果檢視，指令由視窗層選單暴露。
> 核心與功能分頁實作 `menu_actions()`（目前 57 個檔案有此 hook）；Remote Desktop 由 `main_widget.py` 的 `_own_tab_builders` 保留選用相依套件後備檢視。
> `test/unit_test/headless/test_actions_menu_gui.py` 會守住這個契約——沒有動作宣告的新分頁會讓 CI 失敗。

#### 52 個分頁

| 分頁 | 模組 | 行數 | 職責 |
| --- | --- | ---: | --- |
| auto_click | `_auto_click_tab.py` | 342 | 自動點擊：座標、間隔、熱鍵、`write`、捲動。 |
| screenshot | `_screenshot_tab.py` | 191 | 截圖、選區、螢幕尺寸、取像素色。 |
| image_detect | `_image_detect_tab.py` | 180 | 樣板裁切、定位、定位全部、定位並點擊。 |
| record | `_record_tab.py` | 201 | 錄製／停止／回放／存檔／載入。 |
| script_builder | `script_builder/` | 7,166 | **視覺化腳本編輯器**：`command_schema.py`（5,693 行 `AC_*` 參數綱要）、`step_model.py`（步驟模型與 AC JSON 序列化）、`step_list_view.py`（含巢狀 body 的樹狀檢視）、`step_form_view.py`（綱要驅動表單）、`builder_tab.py`（含日誌候選預覽與明確匯入，保留來源）。 |
| flow_editor | `flow_editor/` | 540 | 節點式流程圖檢視：`layout.py`（純 Python 佈局演算法，可單測）、`scene.py`（Qt 場景繪製）、`tab.py`。 |
| script | `_script_tab.py` | 187 | 載入／執行單檔或整個目錄、內建編輯器執行。 |
| recording_editor | `recording_editor_tab.py` | 296 | 裁切、過濾、重新縮放錄製內容；Actions 提供背景日誌候選審閱。 |
| variables | `variables_tab.py` | 170 | 檢視、灌入、清除 executor 執行期作用域。 |
| secrets | `secrets_tab.py` | 244 | 解鎖保險庫並管理 `${secrets.NAME}`。 |
| vlm | `vlm_tab.py` | 151 | 用文字描述 UI 元素，交由模型定位。 |
| self_healing | `self_healing_tab.py`、`healing_evaluation_panel.py`、`healing_evaluation_worker.py`、`template_candidate_panel.py`、`template_candidate_worker.py` | 1,046 | 執行時定位／記錄、固定影像版本比較、原始步驟與候選樣板生命週期；背景工作可取消並丟棄過期結果。 |
| ocr_reader | `ocr_tab.py` | 195 | 傾印區域文字或以 regex 搜尋。 |
| accessibility | `accessibility_tab.py` | 194 | 瀏覽 OS UI 樹並依 role/name 點擊。 |
| live_hud | `live_hud_tab.py` | 156 | 即時 HUD：滑鼠位置、游標下像素色、log tail。 |
| llm_planner | `llm_planner_tab.py` | 195 | 自然語言描述 → 預覽 → 執行。 |
| computer_use | `computer_use_tab.py` | 166 | 從 GUI 啟動 Anthropic 閉環 agent。 |
| agent_tasks | `agent_tasks_tab.py` | 660 | 受管任務輸入、狀態與 Actions menu；服務獨立於視圖生命週期。 |
| background_desktop | `background_desktop_tab.py`、`_background_sessions.py`、`_background_batch_dialog.py` | 771 | 背景桌面：總覽列出這個行程開啟的所有桌面（縮圖輪流更新、狀態、執行中的程式數），指令作用在選取的那個；模式選擇、命令列與 Chromium 勾選、視窗表、可點擊的視窗畫面與可選取的控制項清單（設定文字／觸發）；Actions 選單可對資料檔執行或停止批次、從規格檔執行背景回歸並顯示結果與最後畫面；所有呼叫經 `SlowOp` 離開 GUI 執行緒。 |
| scheduler | `scheduler_tab.py` | 179 | 註冊間隔式 action JSON 執行。 |
| hotkeys | `hotkeys_tab.py` | 172 | 將全域熱鍵綁到 action 檔。 |
| triggers | `triggers_tab.py` | 409 | 影像／視窗／像素／檔案事件監看。 |
| webhooks | `webhooks_tab.py` | 252 | 將 HTTP 請求綁到 action 腳本。 |
| email_triggers | `email_triggers_tab.py` | 263 | 將 IMAP 信箱綁到 action 腳本。 |
| test_suite | `test_suite_tab.py` | 242 | 執行 QA 套件規格並管理易碎隔離區。 |
| assertions | `assertions_tab.py` | 155 | 執行單一畫面狀態斷言並顯示通過／失敗。 |
| data_source | `data_source_tab.py` | 153 | 預覽無頭資料層載入的資料列。 |
| flakiness | `flakiness_tab.py` | 126 | 依執行歷史排序間歇失敗的腳本。 |
| a11y_audit | `a11y_audit_tab.py` | 137 | 從即時樹找出無障礙／i18n 缺陷。 |
| device_matrix | `device_matrix_tab.py` | 136 | 一份 action list 跨多裝置平行執行。 |
| mobile | `mobile_tab.py` | 222 | Android／iOS 裝置工作階段：設定報告、擷取、手勢、輸入與能力矩陣。 |
| media_checks | `media_checks_tab.py` | 133 | 音訊活動與影片動態斷言。 |
| run_history | `run_history_tab.py` + `run_history_timeline.py` + `journal_browser.py` + `journal_browser_worker.py` | 924 | 瀏覽已記錄的執行、時間軸、截圖與非擁有式日誌連結；內嵌背景快照查閱。 |
| profiler | `profiler_tab.py` | 141 | 視覺化逐動作耗時熱點。 |
| window_manager | `window_tab.py` | 154 | 列出、聚焦、關閉視窗。 |
| plugins | `plugins_tab.py` | 120 | 從使用者目錄載入額外 `AC_` 指令。 |
| webrunner | `webrunner_tab.py` | 208 | 從 GUI 驅動 `je_web_runner`。 |
| dag_runner | `dag_tab.py` | 377 | 編輯、驗證、執行跨主機 DAG。 |
| chatops | `chatops_tab.py` | 142 | 在接上 Slack 前先本機測試 slash 指令。 |
| trace_replay | `trace_replay_tab.py` | 248 | 拖曳捲動時光回溯錄製內容。 |
| remote_desktop | `remote_desktop/`（40 檔） | 9,063 | 見下。 |
| presence | `presence_tab.py` | 174 | 多檢視者在場名單。 |
| rest_api | `rest_api_tab.py` | 319 | 啟停 HTTP 前端並顯示 URL、實際驗證模式與可用 token。 |
| admin_console | `admin_console_tab.py` | 384 | 管理多個遠端 AutoControl REST 端點。 |
| audit_log | `audit_log_tab.py` | 264 | 瀏覽並驗證防竄改雜湊鏈。 |
| inspector | `inspector_tab.py` | 153 | WebRTC 檢測器：即時摘要與近期統計取樣。 |
| usb_devices | `usb_devices_tab.py` | 188 | 唯讀列舉 + 熱插拔監看控制。 |
| usb_browser | `usb_browser_tab.py` | 275 | 檢視端 USB 裝置瀏覽器。 |
| usb_share | `usb_passthrough_panel.py` + `usb_passthrough_prompt.py` | 832 | AnyDesk 風格 USB 直通面板與主機端 ACL 授權對話框。 |
| diagnostics | `diagnostics_tab.py` | 285 | Actions 提供被動快照、背景主動診斷與停止；四語進度／重試、關閉後結果隔離；不自動取得授權。 |
| report | `_report_tab.py` | 109 | 產生 HTML／JSON／XML 報表。 |

#### 診斷顯示輔助

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `gui/diagnostics_capabilities.py` | 60 | 只呈現既有不可變能力快照與四語狀態；不探測、不連線，不持有原生物件。 |

#### 遠端桌面 GUI（`gui/remote_desktop/`，41 檔／9,063 行）

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `view_lifetime.py` | 95 | Retirable weak delivery from surviving transports to one Qt view. |
| `view_approvals.py` | 64 | Terminal default-deny approval ownership independent of a Qt page. |
| `view_frames.py` | 25 | Frame conversion and optional recording without retaining a remote view. |
| `view_upload.py` | 53 | Value-only legacy viewer uploads owned by the shared GUI task controller. |
| `folder_sync_controls.py` | 72 | Translate the existing folder toggle into owned start, reconnect handoff and explicit baseline reset. |
| `folder_sync_io.py` | 130 | Bind confirmed folder sends, cancellation and frozen receipts to one captured GUI owner. |
| `webrtc_panel_state.py` | 171 | 主機／檢視端 mixin 的具體 Qt 狀態與 slot 型別契約；不新增執行時預設值。 |
| `webrtc_panel.py` | 503 | WebRTC 子分頁主體。 |
| `webrtc_dialogs.py` | 583 | WebRTC GUI 用的自訂對話框與清單元件（待審檢視者、信任清單、通訊錄、遠端檔案表、稽核記錄、LAN 瀏覽）。 |
| `advanced_group.py` | 99 | 兩個 WebRTC 面板共用的 Advanced STUN／TURN（含選用硬體編碼器）群組，含分離的 STUN／TURN 與選用主機硬體編碼器 Protocol。 |
| `trusted_group.py` | 79 | WebRTC host 面板的信任 viewer 清單群組（移除／清空／匯入／匯出），含它寫回面板的 Protocol。 |
| `connection_screen.py` | 740 | Quick Connect —— AnyDesk 風格單畫面入口。 |
| `viewer_panel.py` | 620 | 「控制另一台機器」子分頁。 |
| `webrtc_known_hosts.py` | 377 | TOFU 釘選庫瀏覽器：`KnownHostsDialog` 與帶外釘選用的小表單。由 `webrtc_dialogs` 再匯出。 |
| `host_panel.py` | 440 | 「分享這台機器」子分頁。 |
| `_host_ops.py` | 68 | Start and stop the machine's remote-desktop host on a worker thread. Host 面板與 Quick Connect 共用的 `replace_host`／`stop_host`／`release_host`。 |
| `frame_display.py` | 263 | 繪製 JPEG 影格並發出遠端輸入事件的元件。 |
| `webrtc_workers.py` | 253 | 訊令流程的背景 worker（`DaemonThread`，長輪詢比面板或程式活得久也不會中止行程）。 |
| `tab.py` | 180 | 外層容器分頁。 |
| `_helpers.py` | 368 | 面板共用輔助：翻譯、Qt→AC 鍵滑鼠對應、TLS context、狀態徽章、指紋與時間格式化。 |
| `remote_screen_window.py` | 140 | 檢視端的彈出視窗。 |
| `tray_icon.py` | 115 | WebRTC 主機的系統匣圖示。 |
| `annotation_overlay.py` | 174 | 主機端標註的透明最上層覆蓋。 |
| `sparkline.py` | 78 | WebRTC 統計面板的迷你走勢圖。 |
| `blanking_overlay.py` | 71 | 遠端連線期間的隱私遮蔽全螢幕覆蓋。 |
| `viewer_screen_window.py` | 50 | 顯示連入檢視端分享畫面的彈出視窗。 |

### 5.6 周邊子專案與資產

| 目錄 | 內容 | 職責 |
| --- | --- | --- |
| `autocontrol-lsp/` | 9 檔／977 行 | **AC_* action JSON 的語言伺服器**：`server.py`（JSON-RPC over stdio）、`handlers.py`（純函式 LSP 處理器，易單測）、`diagnostics.py`（診斷清單）、`documents.py`（記憶體文件庫，UTF-16 欄位換算）、`commands.py`（從 executor 的 `known_commands()` 取得所有指令，含流程指令）、`action_files.py`（只診斷符合 `actionFiles` glob 的動作檔）。 |
| `autocontrol_driver/` | 3 檔 | socket 伺服器 driver：`generate_autocontrol_driver.py` 是入口，`build_driver.py` 以 Nuitka 建成單一無主控台執行檔，`smoke_driver.py` 驗證建好的 driver 需要驗證並能以 `quit_server` 結束；執行檔由 `Driver` workflow 建置並附在 release，不放進 repo。 |
| `AutoControl/executor/` | 3 檔 | 由 `create_project_dir` 產生的專案範本示範（單檔／整個目錄／錯誤檔案三種執行方式）。 |
| `exe/start_autocontrol_gui.py` | 4 行 | 打包成執行檔用的 GUI 啟動器。 |
| `benchmarks/core_latency.py` | 32 行 | 對穩定無頭進入點的可重複煙霧基準測試。 |
| `examples/` | 45 個腳本 | 從截圖點擊、OCR、排程、遠端桌面、agent loop、可觀測性，一路到 computer-use、Wayland、跨主機 DAG、chatops、pytest/BDD、anchor locator、因果 peer 控制。 |
| `browser-extension/` | manifest v3 擴充 | 瀏覽器端配合元件（background／content script／popup）。 |
| `docker/` | Dockerfile ×8 + compose + 9 支驗證／伺服器腳本 | 無頭容器（`Dockerfile`）、帶 XFCE 桌面的容器（`Dockerfile.xfce`),以及四個**驗證用**映像:`Dockerfile.wayland`（sway headless,擷取路徑 + `libei_verify.py` 對真的 libei.so 解析符號）、`Dockerfile.eis`（`eis_server.py` 用 ctypes 綁 libeis 起一個真的 EIS server,`eis_verify.py` 把 libei sender 對著它跑完整握手與發送）、`Dockerfile.portal`（`portal_server.py` 自己佔住 `org.freedesktop.portal.Desktop`,真的 `dbus-daemon` + 真的 liboeffis 跑完 RemoteDesktop 交握）、`Dockerfile.ydotool`（真的 uinput 裝置,`ydotool_verify.py` 直接讀回 `/dev/input/eventN`）、`Dockerfile.seat`（`headless,libinput` + builtin seat,合成器真的吃下 ydotool 裝置,`seat_verify.py` 從 `grim -c` 的像素讀回游標落點）、`Dockerfile.x11`（真的 Xvfb + openbox,`x11_verify.py` 用 `xev` 把注入的事件從真的客戶端讀回（含 `synthetic NO`,這是 XTest 跟 `XSendEvent` 的差別）,另用 ImageMagick `import` 做獨立擷取對照,跑兩種螢幕版面）。全部接在 `.github/workflows/docker.yml`；`ei-lifecycle.yml` 另在 dev 以同一 EIS 映像分別收集半開釋放／拒絕與 live peer 證據。 |
| `k8s/helm/` | Helm chart | Kubernetes 部署。 |
| `ci_templates/.gitlab-ci.yml` | — | 供使用者專案複製的 GitLab CI 範本。 |
| `scripts/ci_native_diagnostics.py` | repo 專用 CI 診斷腳本 | 合併並串流子行程輸出、記錄套件／執行環境版本與退出碼；Linux 經停用使用者初始化／shell 啟動的 batch GDB 保留各執行緒原生堆疊，以安全暫存啟動器 exec JSON argv 避開舊 GDB 空白解析；SIGINT 傳入子行程，失敗退出不轉成功。Linux 先做獨立前置檢查，dev／main 無頭工作一律上傳七天診斷 artifact；不匯入框架或請求裝置權限。 |
| `scripts/dev_release.py` | 只用標準函式庫的發佈輔助腳本 | dev 通道（PyPI 的 `je_auto_control_dev`）的版本與比對：`prepare` 把 `dev.toml` 寫成 `pyproject.toml`，版本取 PyPI 最新一版加一個 patch（`dev.toml` 的版本只是下限，不回寫 repo）；`changed dist` 把建好的 wheel 跟 PyPI 最新一版逐檔比對，內容沒變就不上傳。只給 `dev.yml` 的 `publish-dev` job 與拋棄式的 checkout 用，因為 `prepare` 會蓋掉 `pyproject.toml`。 |
| `docs/` | Sphinx（`API`／`Eng`／`Zh`／`getting_started`） | Read the Docs 文件。 |
| `architecture_diagram/` | drawio + png | 既有的架構圖原始檔。 |
| `test/` | `unit_test/headless`（主要）、`unit_test/flow_control`、`integrated_test`、`gui_test`、`manual_test`、`verify`、`test_source` | 1,187 個 `test_*.py`／11,546 個測試函式。**注意**：`test/unit_test/` 下的 `*_test.py` 是會真的驅動滑鼠鍵盤的手動示範腳本，因此 `pyproject.toml` 把 `python_files` 釘成 `test_*.py`。`unit_test/headless/conftest.py` 有一個 autouse fixture，每個測試結束都沖掉 Qt 排隊中的 `deleteLater()`——不沖會讓殘留的 widget 在後面某個不相干的測試裡被銷毀，曾經整個直譯器 `__fastfail`。`test_doc_counts.py` 守住文件引用的指令／工具／子套件／範例數,`test_doc_line_counts.py` 守住所有行數（`--fix` 可一次重新產生）。 `verify/macos_verify.py` 是在真的 `macos-14` runner 上量測 TCC 到底允許什麼的探針（macOS 是唯一沒有容器可用的支援平台），不被 pytest 收集。 |

---

#### 共用取消與有界 I/O

| 模組 | 行數 | 職責 |
| --- | ---: | --- |
| `je_auto_control/utils/exception/cancellation.py` | 103 | Qt-free token／progress 與 context-local scope；None 僅暫停取消，不改權限。 |
| `je_auto_control/utils/dbus_client/cancellable_io.py` | 84 | 保留總時限的 socket 輪詢、部分寫入 offset 與連線取消。 |
| `je_auto_control/utils/cancellable_process.py` | 112 | 自有 capture helper／process group 的取消、回收與 pipe 清理；保留原控制，不訊號已回收 PID。 |

## 6. 擴充點

| 想加什麼 | 該動哪裡 | 不需要動什麼 |
| --- | --- | --- |
| **新平台後端** | 新增 `je_auto_control/<platform>/` 實作 backend 介面，並在 `wrapper/platform_wrapper.py` 加一個分支 | 所有 wrapper 模組與上層 |
| **新 `AC_*` 指令** | 在 `utils/` 寫無頭實作 → 加進 `Executor.event_dict` → 加進 `gui/script_builder/command_schema.py` | executor 分派邏輯本身 |
| **執行期外掛指令** | `add_command_to_executor({"AC_x": fn})`，或用 `utils/plugin_loader`（掃描目錄）／`utils/plugin_sdk`（entry points） | 核心程式碼 |
| **新 GUI 分頁** | 在 `gui/` 新增 widget（只做 UI 翻譯）→ 在 `gui/tab_registry.py` 的 `TAB_SPECS` 加一筆 `TabSpec`（`primary` 指明主要指令） → 提供 `menu_actions()`，只填欄位的指令另列在 `FIELD_COMMANDS` | 主視窗選單建構邏輯 |
| **新 OCR／VLM／LLM／a11y 後端** | 在對應 `backends/` 實作 base 協定 | 呼叫端 |
| **新報表格式** | 仿 `generate_report/` 既有三者的骨架新增產生器 | 執行紀錄收集 |
| **新 MCP 工具** | 在 `mcp_server/tools/_factories.py` 加工廠、`_handlers.py` 加 adapter（QA 主題加在 `_handlers_qa.py`） | 傳輸層 |

---

## 7. 品質閘門與工程約束

**CI 工作流程**（`.github/workflows/`）：

| 檔案 | 用途 |
| --- | --- |
| `stable.yml` | 每次 push／PR 到 `main` 與每日排程跑 Windows 五版本的示範腳本；合併到 main 後由 `scripts/stable_release.py` 決定版本（`pyproject.toml` 宣告的版本已有 tag 就加一個 patch，還沒有 tag 就照寫的發，minor／major 版就是這樣發的）並上傳 PyPI（使用 `PYPI_API_TOKEN`）。`publish` job 只安裝雜湊鎖定的 `.github/requirements/publish.txt`（`build`、`twine` 與建置後端 `setuptools`，由同目錄的 `publish.in` 用 `uv pip compile` 產生），並以 `python -m build --no-isolation` 建置，所以建置後端也是鎖定的那一版。 |
| `dev.yml` | 每次 push／PR 到 `dev` 跑 headless pytest（四格：Windows 的 3.11 與 3.14、Ubuntu 3.14、macOS 3.11，都是 `quality.yml` 九格裡的格子，不量 coverage）。push 通過後由 `publish-dev` job 用 `dev.toml` 建置並上傳 `je_auto_control_dev`（同一個 `PYPI_API_TOKEN`）；只有這個 commit 仍是 `dev` 的最新一筆、而且 wheel 內容跟 PyPI 最新一版不同時才上傳，版本由 `scripts/dev_release.py` 向 PyPI 查，不回寫 repo。`publish-dev` 跟 `stable.yml` 的 `publish` 一樣只安裝 `.github/requirements/publish.txt` 並以 `python -m build --no-isolation` 建置；`test_publish_tooling_lock.py` 守住這兩個 job 的安裝行、建置指令，以及鎖定版本滿足 `pyproject.toml`／`dev.toml` 的 `build-system.requires`。 |
| `release.yml` | 發佈流程（上傳步驟目前關閉）。 |
| `quality.yml` | ruff、bandit、dependency review、九格矩陣的 headless pytest（含 coverage 地板）與 mypy。 |
| `platform-smoke.yml` | 跨平台煙霧測試。 |
| `docker.yml` | 容器映像建置。 |
| `ei-lifecycle.yml` | 選定 dev 推送的隔離 libei／libeis 驗證；獨立執行有界半開釋放與 live peer，保留版本／原生紀錄十四天；live 子行程先釋放 device refs，缺少完成標記或其他失敗不得算通過，不開啟裝置。 |
| `action-json-lint.yml` | 用 `python -m je_auto_control.utils.action_lint` 檢查 action JSON。 |

**設定基線**（`pyproject.toml`）：

- **pytest**：`testpaths` 限定 `test/unit_test/headless` 與 `test/unit_test/flow_control`；`--strict-markers --strict-config`。
- **coverage**：`fail_under = 81`（棘輪：九格矩陣實測 81.40%（ubuntu-22.04／3.14）到 82.73%（windows-2022／3.12），取最低一格的整數當地板；維護者 2026-08-23 訂的 80 已達成），排除 `gui/` 與 `language_wrapper/`。量法一律是 `coverage run -m pytest`，不是 `pytest --cov`（見 CLAUDE.md）。
- **mypy**：對**整包**把關，尚未過關的模組列在 `test/verify/typing_contract_exempt.txt`（只准變少，目前 **0** 個——整包都已過關）；
  `test/verify/typing_contract_verify.py` 會分別以 `win32`／`linux`／`darwin` 三個目標平台各跑一次並取聯集，
  所以 Windows 與 macOS 後端在 Ubuntu runner 上也被檢查。非基礎相依的第三方模組一律以
  `follow_imports = "skip"` + `follow_imports_for_stubs` 壓成 `Any`，閘門才不會因為裝了哪個 extra 而改變判定。
- **bandit**：排除 `test`／`docs`／`language_wrapper`（翻譯字典會誤觸 B105），只跳過 B101。

**程式碼硬約束**（CLAUDE.md）：循環複雜度 ≤ 10、認知複雜度 ≤ 15、函式 ≤ 75 行、參數 ≤ 7、
巢狀 ≤ 4、檔案 ≤ 750 行、行寬 ≤ 120；禁止裸 `except`、可變預設參數、`eval`/`exec`、
`shell=True`、`pickle` 反序列化外部資料、函式庫程式碼中的 `print` 與 `assert`；
socket 預設綁 `127.0.0.1`；資源一律用 `with`。

**例外設計**（`utils/exception/exceptions.py`）：所有框架錯誤都繼承 `AutoControlException`，
讓 executor、背景輪詢迴圈、請求處理器與 GUI slot 這四種收納邊界能用單一 `except` 攔住整個家族。
**不可**新增直接繼承 `Exception` 的兄弟類別——那會靜默逃出每一道邊界。
框架管不到的第三方例外（`cv2.error`、`sqlite3.Error`、外掛自訂類別）由 executor 的逐動作邊界
包成 `AutoControlForeignException` 再收納（`utils/executor/containment.py`），不必在每個 adapter 加型別。
`ImageSearchInputException` 刻意是 `ImageNotFoundException` 的**兄弟**而非子類別、也不帶內建基底：
範本不存在或讀不出、單色範本、門檻超出 0–1 或 NaN、OpenCV 無法比對的影像都屬於「搜尋沒跑」，
既有把 `ImageNotFoundException` 當成「不在畫面上」的 `except`（`AC_assert_image(present=False)`、`AC_wait_image_gone`、
`AC_if_image_found` 的 else 分支）因此不會再把打錯的範本路徑當成通過；把整個家族當不存在的觸發器、觀察器、
狀態機守衛與 anchor locator 則明確重新拋出。

**「按下 → 放開」之間的失敗必須走 `finally`，不能靠 `except`**（2026-09-09）。
`auto_control_keyboard` 的 `hotkey` 與 `type_keyboard` 原本是「按下，然後放開」而中間
沒有任何保護：任何一步拋例外，已經按下去的鍵就**留在按下狀態**——那是使用者真實的
鍵盤，一個卡住的 `Ctrl` 或 `Alt` 會讓之後每一次點選與按鍵都變成別的意思，而畫面上沒有
任何跡象。`hotkey(["ctrl", "shift", "esc"])` 在第三個鍵上失敗是這個缺陷最貴的形態。

**為什麼是 `finally` 而不是把型別加進 `except`**：這兩支收的是
`(OSError, RuntimeError, AttributeError, TypeError, ValueError)`，而
`press_keyboard_key` / `release_keyboard_key` 丟的是 `AutoControlKeyboardException`
——它屬於 `AutoControlException` 家族，**不在那五個的任何一個底下**（實測確認）。也就是說**最可能發生
的失敗**（鍵名不在對照表裡、平台不支援、後端出錯）根本走不到那個 `except`。這和上面
那條「不可新增直接繼承 `Exception` 的兄弟類別」是同一個問題的另一面：那條防的是例外逃出
家族，這裡是 `except` 只列了內建型別、沒列家族本身，於是漏接了它們**自己**的例外。`finally` 是唯一每條離開路徑都會跑到的地方。

收尾由 `_release_still_held(still_held, is_shift)` 負責：只放開**真的按下去而且還沒放開**
的鍵（按成功才記，所以不會去放開一個從沒按下的鍵——那會取消使用者自己正按著的鍵），
倒著放，而且**絕不往外拋**（清理路徑再丟例外只會把原因蓋掉）。
守門：`test/unit_test/headless/test_keyboard_release_on_failure.py`（11 支，變異驗證 5/5），
其中一支專門釘住「`AutoControlKeyboardException` 不在那五個型別底下」這個**前提**——整個
設計靠它成立，前提哪天變了，這批註解也要跟著改。

滑鼠拖曳是同一個形狀：`utils/tween_drag/tween_drag.py` 的 `_drag_through`（`tween_drag` 與 `mouse_path.drag_path`
共用）在按下之後用 `held` 旗標加 `finally`，任何一步丟例外都會在**游標最後到達的點**放開——不是終點，那等於替一次
沒走完的拖曳完成放置——而收尾的放開失敗只記 log、不蓋掉原本的例外。守門：`test_drag_pacing.py`。

---

## 8. 附錄：各層規模

| 層／子系統 | 檔案數 | 行數 |
| --- | ---: | ---: |
| `gui/` | 184 | 49,870 |
| `utils/mcp_server/` | 65 | 23,092 |
| `utils/remote_desktop/` | 83 | 18,355 |
| `utils/executor/` | 18 | 11,326 |
| `utils/usb/` | 22 | 5,558 |
| `je_auto_control/`（頂層 3 檔） | 5 | 5,352 |
| `utils/accessibility/` | 17 | 3,686 |
| `wrapper/` | 25 | 6,286 |
| `windows/` | 24 | 2,497 |
| `utils/rest_api/` | 9 | 2,313 |
| `utils/agent/` | 15 | 2,853 |
| `linux_with_x11/` | 22 | 1,668 |
| `linux_wayland/` | 25 | 4,520 |
| `utils/triggers/` | 4 | 1,498 |
| `utils/ocr/` | 10 | 1,450 |
| `utils/usbip/` | 6 | 1,121 |
| `utils/assertion/` | 3 | 914 |
| `osx/` | 17 | 1,011 |
| `autocontrol-lsp/` | 9 | 1,046 |
| `utils/hotkey/` | 7 | 925 |
| 其餘模組（約 286 個 `utils/` 子套件 + `android/`／`ios/`／周邊小工具） | 1,144 | 128,634 |
| **總計** | **1,714** | **273,975** |


`gui/agent_observation_view.py` provides the bounded read-only agent element table and DPR-1 image selection preview. `gui/agent_tasks_tab.py` owns only request editing and Actions-menu translation; business validation remains in the headless runtime.

Diagnostics 內嵌 `gui/mcp_discovery_view.py`：僅透過 Actions 搜尋摘要與查閱單一 schema，開啟／翻譯面板不掃描 registry。

Installed wheel and source distributions include the REST Dashboard and Swagger HTML, CSS and
JavaScript resources. The same localhost REST routes and authentication rules apply to an
installed package; serving static pages grants no task or desktop input authority.

The owned memory fixture supports launch-bound `compare_set` with a bounded,
non-evicting receipt ledger. Runtime adapter integration remains in `Progress.md`;
this fixture protocol does not establish native memory acceptance.

`test/fixtures/native_memory/` contains the x64 static-CRT fixture source and a
build-only compiler/import-inventory tool. Its acceptance CLI defaults to static
inventory checks; an explicit execution path assembles the managed smoke roundtrip
and reports independent readback and cleanup separately. The artifact is not
executed by ordinary tests; native behavior and loaded-image trust remain in `Progress.md`.
The C fixture has fixed split, guard, no-access and decommitted diagnostic layouts.
They copy the payload into a separate two-page allocation and expose bootstrap only;
the ordinary static payload and command ledger remain separate.
The acceptance tool can select a read-only page case. A diagnostic provider wrapper
records only existing queries and read boundaries, requiring exact private payload
page metadata on one handle before accepting an expected read or refusal.
`test/fixtures/memory_target_helper.py` serves the owned memory assembly through
the existing semantic worker using injected native calls and buffers. Hidden IPC
tests cover lazy managed startup, semantic completion, typed read failures and
fresh synthetic identity after helper restart; they do not attest a native process.

Native fixture preparation: `test/fixtures/native_memory/build_fixture.py` selects
`fixture.c` for memory or `uia_fixture.c` for owned hidden UI controls. Each uses
an exact static import inventory; compilation never executes either fixture.
