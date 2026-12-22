# 安裝、平台支援與設定

[README](../../../README/README_zh-TW.md) · [文件總索引](../../README.md)

## 安裝

**系統需求：** Python 3.11 以上版本。

```bash
pip install je_auto_control          # 核心無頭函式庫
pip install "je_auto_control[gui]"   # 核心 + PySide6 桌面應用程式
```

在 Linux 上請先安裝編譯前置套件：

```bash
sudo apt-get install cmake libssl-dev
```

### 選配擴充套件

僅在需要對應功能時安裝：

| 擴充名稱 | 啟用功能 |
|---|---|
| `gui` | PySide6 桌面應用程式（52 個分頁）：啟動時進入可搜尋的**首頁**分頁，有常用的起點、最近的腳本、背景引擎開關與各分類卡片；每頁的指令顯示在頁面上方，執行中的工作有燈號與**停止**（`Ctrl+4`）；在任何頁面都能搜尋指令與功能（`Ctrl+K`）；分頁在第一次打開時才建立，下次啟動會還原開啟的分頁、主題、字級與語言；支援 **View → Theme** 深淺主題與右側可收合**執行詳情**（`Ctrl+Shift+D`），偏好設定於關閉時儲存至 `~/.je_auto_control/gui.ini`。直接使用原生 Qt 樣式，不需安裝 `qt-material`。 |
| `webrtc` | WebRTC 遠端桌面與 USB 透傳（`aiortc`、`av`）。 |
| `signaling` | 獨立的信令與設定同步伺服器（`fastapi`、`uvicorn`）。 |
| `discovery` | mDNS / Zeroconf 區網主機探索。 |
| `pdf` / `office` | PDF、Excel、Word 與 PowerPoint 文件讀取。 |
| `fuzzy` / `locale` | `rapidfuzz` 模糊比對與 `babel` 地區格式解析。 |
| `s3` / `audio` | S3 產物儲存與系統音量控制。 |
| `accessibility` | 原生 Windows UI Automation（`comtypes`，僅 Windows）。 |

OCR、VLM 與 LLM 後端（`pytesseract`、`easyocr`、`paddleocr`、`anthropic`、`openai`）皆採按需載入，只安裝你實際會用到的後端即可。使用 Tesseract 時可搭配：

- `find_tesseract_cmd()`：依序搜尋 `$TESSERACT_CMD`、`PATH` 與預設安裝目錄。
- `set_tessdata_dir()`：指定語系資料夾。
- `ocr_status()` 與 `ocr_languages()`：在第一次呼叫 OCR 前預先檢查缺少的項目。

### 日誌檔案位置

日誌預設於寫入第一筆紀錄時建立於 `~/.je_auto_control/logs/AutoControlGUI.log`（僅 `import je_auto_control` 不會建立任何檔案），超過 10 MB 自動輪替為 `.1`，每行皆標註程序 ID。可透過 `JE_AUTOCONTROL_LOG_FILE` 更改路徑，或設為 `/dev/null`（Windows 為 `NUL`）關閉寫檔。

---

## 平台支援

| 平台 | 後端 | 輸入 | 畫面擷取 | 錄製 | 視窗管理 |
|---|---|:---:|:---:|:---:|:---:|
| **Windows 10 / 11** | Win32 ctypes（+ 選配 Interception 驅動） | ✅ | ✅ | ✅ | ✅ |
| **macOS 10.15+** | pyobjc / Quartz | ✅ | ✅ | ✅¹ | ✅ |
| **Linux (X11)** | python-Xlib（+ 選配 `uinput`） | ✅ | ✅ | ✅ | ✅ |
| **Linux (Wayland)** | 經桌面 portal 的 `libei`，或 `ydotool` / `wtype` + 截圖工具 | ✅ | ✅ | ❌² | ❌³ |
| **FreeBSD / OpenBSD / NetBSD** | python-Xlib（與 Linux 相同的 X11 後端） | ✅⁴ | ⚠️⁴ | ✅⁴ | ✅⁴ |
| **Android** | `adb` + `uiautomator2` | ✅ | ✅ | — | — |
| **iOS** | WebDriverAgent / `facebook-wda` + `xcrun simctl` | ✅ | ✅ | — | — |

1. **macOS 錄製**採用唯讀的 Quartz `CGEventTap`，需在「系統設定 → 隱私權與安全性 → 輔助使用」授予權限；未授權時會明確拋出權限錯誤。
2. **Wayland 錄製：** Wayland 協定禁止非特權程式掛載全域輸入監聽。需要錄製時請在 X11 / XWayland 工作階段設定 `JE_AUTOCONTROL_LINUX_DISPLAY_SERVER=x11`，或透過 `JE_AUTOCONTROL_WAYLAND_RECORD_DEVICES` 明確啟用實體裝置錄製。
3. **Wayland 視窗管理：** Wayland 刻意隱藏其他程式的視窗。`list_windows()` 會回傳空清單，視窗操作指令會拋出 `AutoControlUnsupportedOperationException`。
4. **BSD 系統：** 輸入、錄製與視窗管理可直接使用 `python-Xlib`（已於 FreeBSD 14 CI 實測）。截圖、影像比對、OCR 與加密功能需自行從 ports 建置 `pillow`、`opencv-python` 與 `cryptography`。

### Windows ARM64

Windows ARM64 安裝的必要相依套件與 x64 相同：滑鼠、鍵盤、螢幕資訊、影像比對、視窗管理、UIA、動作執行器、MCP／REST／TCP 伺服器、桌面 GUI，以及加密相關功能（密碼庫、動作檔加密、Ed25519 簽章、ACME/TLS 與加密錄影）。 `webrtc` extra 也能安裝，只是其中的 CRC32C 以純 Python 執行，速度較慢。

需要的 wheel 是 `opencv-python` 5.1.0.95 以上與 `cryptography` 51.0.0 以上，`pip` 會自動選用。

### Linux Wayland 設定

#### 輸入後端（`libei` 與 `ydotool`）
- **預設（`auto`）：** 優先透過獨立 helper 程序呼叫 XDG 桌面 portal 與 `libei`；僅在系統未安裝原生函式庫時才改用 `ydotool`。
- **拒絕授權後絕不靜默切換：** 一旦啟動 portal 請求，若遇拒絕、逾時、裝置暫停或撤銷授權，輸入會直接停止而不會悄悄改走 `ydotool`。重新授權後，請呼叫 `reset_native_input()`（`AC_reset_native_input`／`ac_reset_native_input`／**診斷 → Actions**）釋放快取工作階段，讓下次輸入重新請求同意。
- **手動指定後端：** 設 `JE_AUTOCONTROL_WAYLAND_INPUT_BACKEND=libei` 強制原生輸入，或設為 `cli` 直接走 `ydotool`。
- **`ydotool` 需求：** 必須安裝 **ydotool 1.0 以上**（0.1.x 會靜默忽略參數而被拒絕）。由於 `ydotool mousemove --absolute` 以相對移動模擬絕對座標，容易受合成器指標加速影響，建議停用 `ydotoold` 裝置的指標加速（例如 sway：`input type:pointer accel_profile flat; pointer_accel 0`），或安裝 `liboeffis` 使用協定層原生絕對座標。可透過 `JE_AUTOCONTROL_WAYLAND_POINTER_ACCEL` 調整處理方式（`warn`、`flat`、`strict`）。
- **超出授權區域：** 使用 `libei` 時，落在已授權 EIS 區域外的座標會拋出 `LibeiUnavailable`，不會送出移動事件也不會回退 CLI。

#### 畫面擷取
依合成器安裝對應工具：`grim`（sway／Hyprland／river）、`gnome-screenshot`（GNOME）或 `spectacle`（KDE）。若皆未安裝，會透過 D-Bus 嘗試 `xdg-desktop-portal`（首次可能彈出同意視窗）。也可以指定自訂截圖指令：

```bash
export JE_AUTOCONTROL_WAYLAND_CAPTURE_COMMAND="mycapture --png {output}"
```

> **軟體游標提醒：** 在沒有硬體游標層（或設了 `WLR_NO_HARDWARE_CURSORS=1`）的 wlroots 合成器上，截圖可能包含滑鼠游標，截圖或影像比對前請將游標移開目標區域。

#### 驅動層輸入選項
若目標程式忽略一般合成輸入，可選用 `JE_AUTOCONTROL_WIN32_BACKEND=interception`（Windows）或 `JE_AUTOCONTROL_LINUX_BACKEND=uinput`（Linux）；驅動缺失時皆會發出警告並退回標準後端。

---

## 診斷、能力探測與 GUI 生命週期

### 被動能力檢查 vs. 主動診斷
- **被動探測（不彈窗、不截圖）：** 呼叫 `probe_capabilities(BackendContext.current()).to_dict()`、`AC_probe_capabilities`、`ac_probe_capabilities`，或於 GUI 點選 **診斷 → Actions → 檢查輸入與擷取能力**。僅讀取環境、PATH 與快取狀態，回報 `available`、`unverified`、`needs_permission`、`needs_dependency`、`unsupported`、`paused`、`revoked` 或 `failed`。可執行 `python -m examples.capabilities` 試用。
- **主動診斷（支援取消）：** 呼叫 `run_diagnostics()`、`AC_diagnose`、`ac_diagnose`，或於 GUI 點選 **診斷 → Actions → 執行診斷**（單純開啟診斷分頁不會自動執行檢查）。可透過 `with cancellation_scope(token):` 協作中斷；中止 Wayland portal 呼叫時會以 0.25 秒預算送出 `Request.Close`。可執行 `python -m examples.cancellable_diagnostics` 試用。

### GUI 分頁與背景任務
- **關閉 vs. 隱藏分頁：** 按分頁關閉鈕會釋放該分頁的控制項、計時器與訂閱，重開時建立全新狀態；**View → Tabs**（或 `hide_tab`）僅隱藏並保留狀態。
- **背景執行與執行詳情：** 診斷、截圖、報告、影像偵測、自動點擊、錄製、腳本執行等分頁皆透過 `TaskController` 在背景執行，並將即時進度與錯誤顯示於 **View → 執行詳情**（`Ctrl+Shift+D`）。關閉分頁會取消本頁工作並丟棄晚到結果；共用錄製器與 Registry TCP／WebSocket 連線則會持續獨立運作。
- **自適應版面與 RBAC 提示：** 視窗會依寬度自動調整排版、預設遮蔽密鑰欄位，並在執行失敗或 RBAC 角色無權執行該頁指令時於頁面頂部顯示橫幅提示。

---

## 環境變數參考表

所有環境變數皆為選配。未設定時，AutoControl 會自動偵測平台後端、將所有伺服器綁定於 `127.0.0.1`，並維持選配安全機制關閉。完整有效值請見[設定參考文件](../../source/Zh/doc/configuration/configuration_doc.rst)。

### 平台後端與驅動

| 變數 | 預設值 | 說明 |
|---|---|---|
| `JE_AUTOCONTROL_WIN32_BACKEND` | `sendinput` | 設為 `interception` 改用 Windows Interception 驅動（缺失時警告並回退 `SendInput`）。 |
| `JE_AUTOCONTROL_LINUX_BACKEND` | `x11` | 設為 `uinput` 寫入核心輸入事件（`/dev/uinput` 不可寫時回退 XTest）。 |
| `JE_AUTOCONTROL_LINUX_DISPLAY_SERVER` | `auto` | `auto`、`wayland` 或 `x11`（在 Wayland 工作階段強制 `x11` 僅能控制 XWayland 視窗）。 |
| `JE_AUTOCONTROL_INTERCEPTION_DLL` | `PATH`／套件目錄 | `interception.dll` 的完整路徑。 |
| `JE_AUTOCONTROL_INTERCEPTION_KEYBOARD` | `1` | Interception 鍵盤裝置 ID（`1`–`10`）。 |
| `JE_AUTOCONTROL_INTERCEPTION_MOUSE` | `11` | Interception 滑鼠裝置 ID（`11`–`20`）。 |

### Wayland

| 變數 | 預設值 | 說明 |
|---|---|---|
| `JE_AUTOCONTROL_WAYLAND_INPUT_BACKEND` | `auto` | `auto`、`libei`（強制原生 portal）或 `cli`（直接使用 `ydotool` 不觸發 portal）。 |
| `JE_AUTOCONTROL_WAYLAND_POINTER_ACCEL` | `warn` | `ydotool` 絕對移動處理：`warn`（警告一次並移動）、`flat`（靜默移動）或 `strict`（拒絕移動）。 |
| `JE_AUTOCONTROL_WAYLAND_CAPTURE_COMMAND` | 未設定 | 自訂截圖指令，以 `{output}` 代表暫存 PNG 路徑。 |
| `JE_AUTOCONTROL_WAYLAND_RECORD_DEVICES` | 未設定 | 允許 `PhysicalRecorder` 讀取的 `/dev/input/event*` 裝置清單（逗號分隔）。 |

### MCP 伺服器

| 變數 | 預設值 | 說明 |
|---|---|---|
| `JE_AUTOCONTROL_MCP_READONLY` | 未設定 | `1`：僅公開並允許呼叫唯讀工具。 |
| `JE_AUTOCONTROL_MCP_TOOL_PROFILE` | 未設定 | `static` 模式的工具名稱與 `category:<名稱>` 清單（逗號分隔）。 |
| `JE_AUTOCONTROL_MCP_ALIASES` | `1` | `0`：停用簡短別名（`click`、`screenshot` 等），僅保留標準 `ac_*` 名稱。 |
| `JE_AUTOCONTROL_MCP_TOKEN` | 未設定 | MCP HTTP 共用 Bearer Token（啟用 RBAC 後不接受此值）。 |
| `JE_AUTOCONTROL_MCP_ALLOWED_ORIGINS` | 僅限本機迴路 | 額外允許的瀏覽器 Origin（精確匹配，逗號分隔）。 |
| `JE_AUTOCONTROL_MCP_CONFIRM_DESTRUCTIVE` | 未設定 | `1`：執行破壞性工具前透過 MCP elicitation 請求確認。 |
| `JE_AUTOCONTROL_MCP_PATH_ROOTS` | 未設定 | 限制所有 MCP 檔案路徑參數的允許根目錄（依作業系統路徑分隔字元分隔）。 |
| `JE_AUTOCONTROL_MCP_PATH_ROOTS_FROM_CLIENT` | 未設定 | `1`：同時採納用戶端經 `roots/list` 回報的根目錄。 |
| `JE_AUTOCONTROL_MCP_ENV_REF_ALLOW` | 未設定 | 允許 `ac_resolve_ref` 讀取的環境變數名稱或 `fnmatch` 樣式（逗號分隔）。 |
| `JE_AUTOCONTROL_MCP_AUDIT` | 未設定 | 每次 `tools/call` 寫入的 JSONL 稽核檔路徑。 |
| `JE_AUTOCONTROL_MCP_ERROR_SHOTS` | 未設定 | 可寫入工具失敗時自動儲存錯誤截圖的目錄。 |
| `JE_AUTOCONTROL_FAKE_BACKEND` | 未設定 | `1`：將滑鼠、鍵盤與剪貼簿呼叫記錄於記憶體中，供無顯示器 CI 使用。 |

### REST、RBAC 與 Chat-Ops

| 變數 | 預設值 | 說明 |
|---|---|---|
| `JE_AUTOCONTROL_RBAC_USERS` | 未設定 | RBAC 使用者儲存檔路徑；設定後對 REST、MCP HTTP 與 TCP Socket 啟用角色驗證。 |
| `JE_AUTOCONTROL_CHATOPS_SCRIPT_ROOT` | 未設定（拒絕 `run`） | Chat-Ops `run` 指令唯一允許載入動作檔的目錄。 |

### 動作執行與簽章驗證

| 變數 | 預設值 | 說明 |
|---|---|---|
| `JE_AUTOCONTROL_ALLOWED_PACKAGES` | 未設定（全拒絕） | 允許 `AC_add_package_to_executor` 載入的 Python 套件清單（逗號分隔，啟動時讀取）。 |
| `JE_AUTOCONTROL_REQUIRE_SIGNED_ACTIONS` | 未設定 | `1`：拒絕未附帶有效簽章側檔的動作檔。 |
| `JE_AUTOCONTROL_ACTION_SIGNING_PRIVATE_KEY` | 未設定 | Ed25519 私鑰 PEM 路徑（僅設於簽章端機器）。 |
| `JE_AUTOCONTROL_ACTION_SIGNING_PUBLIC_KEY` | 未設定 | 對應的 Ed25519 公鑰 PEM 路徑（設於執行端機器）。 |
| `JE_AUTOCONTROL_ACTION_SIGNING_PASSPHRASE` | 未設定 | 加密私鑰的保護密碼。 |
| `JE_AUTOCONTROL_ACCEPT_LEGACY_ACTION_SIGNATURES` | 未設定 | `1`：過渡期相容開關，允許舊版 HMAC 側檔與公鑰並存。 |

### 遠端桌面、日誌與測試

| 變數 | 預設值 | 說明 |
|---|---|---|
| `JE_AUTOCONTROL_REMOTE_DOWNLOAD_DIR` | `~/Downloads/AutoControl` | 遠端桌面檢視端接收檔案的限制目錄。 |
| `JE_AUTOCONTROL_USB_PASSTHROUGH` | 未設定 | `1`：啟用遠端桌面頻道的 USB 透傳操作碼。 |
| `AC_SIGNALING_SECRET` | 未設定 | 信令／設定同步伺服器的共用密鑰（`X-Signaling-Secret`）。 |
| `JE_AUTOCONTROL_LOG_FILE` | `~/.je_auto_control/logs/AutoControlGUI.log` | 日誌輸出路徑（設為 `/dev/null` 或 `NUL` 關閉）。 |
| `JE_AUTOCONTROL_ENV` | `default` | 資產儲存庫的作用中環境名稱（`active_environment()`）。 |
| `JE_AUTOCONTROL_REDACTION` | `off` | 預設截圖遮蔽層級：`off`、`moderate` 或 `strict`。 |
| `JE_AUTOCONTROL_PYTEST_ARTIFACTS` | `./autocontrol_screenshots` | pytest 外掛儲存失敗截圖的預設目錄。 |
