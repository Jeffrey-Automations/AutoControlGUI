# 安裝與設定

[README](../../../README/README_zh-TW.md) · [文件](../../README.md)

- [安裝](#安裝)
- [各平台說明](#各平台說明)
- [選用功能](#選用功能)
- [OCR、視覺模型與語言模型](#ocr視覺模型與語言模型)
- [檢查哪些功能可用](#檢查哪些功能可用)
- [紀錄檔](#紀錄檔)
- [設定](#設定)

## 安裝

需要 Python 3.11 或更新版本。

```bash
python -m pip install je_auto_control            # 除了視窗以外的全部功能
python -m pip install "je_auto_control[gui]"     # 包含視窗
```

匯入套件時不會載入視窗的函式庫，所以腳本與伺服器不需要 `[gui]`。

## 各平台說明

### Windows

Windows 10 與 11 不需要安裝其他東西。以系統管理員身分執行的程式，只接受同樣以系統管理員身分執行的腳本輸入。

ARM64 版的 Windows 安裝的內容與 x64 相同。`webrtc` 選用功能也能使用，只是校驗碼計算較慢。`pip` 會自動選擇合適的
OpenCV（5.1.0.95 或更新版本）與 cryptography（51.0.0 或更新版本）。

少數程式（大多是遊戲）會忽略模擬輸入。安裝 [Interception](https://github.com/oblitum/Interception) 驅動程式後，把
`JE_AUTOCONTROL_WIN32_BACKEND` 設為 `interception`。

### macOS

需要 macOS 10.15 或更新版本。請在「系統設定 → 隱私權與安全性」中，允許執行 Python 的程式（終端機或編輯器）使用「**輔助使用**」
（輸入與錄製）與「**螢幕錄製**」（擷取畫面），然後重新開啟該程式。

### Linux，X11

```bash
sudo apt-get install cmake libssl-dev            # 在 Debian 與 Ubuntu 上，請於 pip install 之前執行
```

遇到會忽略模擬輸入的程式時，把 `JE_AUTOCONTROL_LINUX_BACKEND` 設為 `uinput`。你的帳號需要 `/dev/uinput` 的寫入權限。

### Linux，Wayland

Wayland 會限制程式能做的事，所以有些地方和 X11 不同：

- **輸入**經由桌面入口（`libei`），桌面會詢問你一次。如果拒絕，輸入就會停止，也不會改用其他方式送出。改變主意後，呼叫
  `ac.reset_native_input()` 就會再詢問一次。
- **沒有 `libei` 時**，AutoControl 使用 `ydotool` 1.0 或更新版本與 `wtype`。請關閉 `ydotool` 的指標加速，否則指標會落在目標旁邊。
  在 sway 中的設定是 `input type:pointer accel_profile flat; pointer_accel 0`。
- **擷取畫面**需要 `grim`（sway、Hyprland、river）、`gnome-screenshot`（GNOME）或 `spectacle`（KDE）。沒有這些程式時會使用
  桌面入口，可能每次都會詢問。
- **錄製**預設關閉。`JE_AUTOCONTROL_WAYLAND_RECORD_DEVICES` 指定允許讀取的裝置。
- **其他程式的視窗**無法列出或移動：`list_windows()` 會傳回空的清單。

如果要操作的程式可以在 XWayland 下執行，`JE_AUTOCONTROL_LINUX_DISPLAY_SERVER=x11` 會把它當作 X11 處理。

### FreeBSD、OpenBSD 與 NetBSD

輸入、錄製與視窗管理經由 X11 運作。圖片、OCR 與加密功能需要從 ports 安裝 Pillow、OpenCV 與 cryptography，因為這些系統沒有現成的套件。

### Android 與 iOS

從電腦經由 ADB 與 WebDriverAgent 控制，請看[行動裝置](../../source/Zh/doc/mobile/mobile_doc.rst)。

## 選用功能

`python -m pip install "je_auto_control[gui,webrtc]"` 可以一次加入多項。

| 名稱 | 加入的功能 |
|---|---|
| `gui` | 以 PySide6 製作的[桌面視窗](../../source/Zh/doc/gui/gui_doc.rst)（52 個分頁） |
| `webrtc` | 經由 WebRTC 的遠端桌面與 USB 分享（aiortc、av） |
| `signaling` | 為 WebRTC 雙方建立連線並同步設定的伺服器（fastapi、uvicorn） |
| `discovery` | 在區域網路上尋找遠端桌面主機（zeroconf） |
| `pdf`、`office` | 讀取 PDF、Excel、Word 與 PowerPoint 檔案 |
| `fuzzy`、`locale` | 近似文字比對，以及其他語言的日期與數字 |
| `s3`、`audio` | 把結果存到 S3，以及控制系統音量 |
| `accessibility` | 在 Windows 上更快讀取控制項名稱（comtypes） |

## OCR、視覺模型與語言模型

這些功能在第一次使用時才會選擇，所以只要安裝你需要的：

| 用途 | 安裝 | 接著 |
|---|---|---|
| 辨識畫面文字 | `pytesseract` 與 Tesseract 程式、`easyocr` 或 `paddleocr` | 不需設定，會使用第一個能用的 |
| 用描述尋找 | `anthropic` 或 `openai` | 設定 `ANTHROPIC_API_KEY` 或 `OPENAI_API_KEY` |
| 用語言模型規劃步驟 | `anthropic` | 設定 `ANTHROPIC_API_KEY` |

EasyOCR 與 PaddleOCR 會在第一次使用時下載模型。Windows 版的 Tesseract 安裝程式不會把自己加入 `PATH`，可以讓 AutoControl 尋找它：

```python
import je_auto_control as ac

print(ac.ocr_status())                      # 缺少什麼
command = ac.find_tesseract_cmd()
if command:
    ac.set_tesseract_cmd(command)
print(ac.ocr_languages())                   # 已安裝的語言
```

辨識中文、日文或韓文時要指定語言，例如 `click_text("登入", lang="chi_tra")`，並安裝該語言的資料。語言代碼請看
[OCR 後端](../../source/Zh/doc/ocr_backends/ocr_backends_doc.rst)。

## 檢查哪些功能可用

```bash
python -m examples.capabilities             # 在原始碼資料夾中執行
```

`probe_capabilities` 只查看平台、程式與權限，不會要求權限，也不會擷取畫面，並說明每項功能可以使用（`available`）或缺少什麼。
`run_diagnostics()` 會進一步實際測試。視窗的「診斷」頁兩者都有。

## 紀錄檔

`~/.je_auto_control/logs/AutoControlGUI.log`。有內容要寫入時才會建立，超過 10 MB 會換新檔。`JE_AUTOCONTROL_LOG_FILE`
可以指定其他檔案；設為 `/dev/null`（Windows 為 `NUL`）則不寫入。

## 設定

以下都是環境變數，不設定也能使用。每個變數接受的值請看[設定章節](../../source/Zh/doc/configuration/configuration_doc.rst)。

### 輸入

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
| `JE_AUTOCONTROL_MCP_DISCLOSURE` | `full` | 用戶端一開始能看到多少工具：`full`、`progressive` 或 `static`。 |
| `JE_AUTOCONTROL_MCP_ALIASES` | `1` | `0`：停用簡短別名（`click`、`screenshot` 等），僅保留標準 `ac_*` 名稱。 |
| `JE_AUTOCONTROL_MCP_TOKEN` | 未設定 | MCP HTTP 共用 Bearer Token（啟用 RBAC 後不接受此值）。 |
| `JE_AUTOCONTROL_MCP_ALLOWED_ORIGINS` | 僅限本機迴路 | 額外允許的瀏覽器 Origin（精確匹配，逗號分隔）。 |
| `JE_AUTOCONTROL_MCP_CONFIRM_DESTRUCTIVE` | 未設定 | `1`：執行破壞性工具前透過 MCP elicitation 請求確認。 |
| `JE_AUTOCONTROL_MCP_PATH_ROOTS` | 未設定 | 限制所有 MCP 檔案路徑參數的允許根目錄（依作業系統路徑分隔字元分隔）。 |
| `JE_AUTOCONTROL_MCP_PATH_ROOTS_FROM_CLIENT` | 未設定 | `1`：同時採納用戶端經 `roots/list` 回報的根目錄。 |
| `JE_AUTOCONTROL_MCP_ENV_REF_ALLOW` | 未設定 | 允許 `ac_resolve_ref` 讀取的環境變數名稱或 `fnmatch` 樣式（逗號分隔）。 |
| `JE_AUTOCONTROL_MCP_AUDIT` | 未設定 | 每次 `tools/call` 寫入的 JSONL 稽核檔路徑。 |
| `JE_AUTOCONTROL_MCP_ERROR_SHOTS` | 未設定 | 可寫入工具失敗時自動儲存錯誤截圖的目錄。 |
| `JE_AUTOCONTROL_FAKE_BACKEND` | 未設定 | `1`：**MCP 伺服器**只把滑鼠、鍵盤與剪貼簿呼叫記錄在記憶體中，供沒有顯示器的 CI 使用。用其他方式執行的流程仍然會真的操作電腦。 |

### OCR、視覺模型與語言模型的變數

| 變數 | 預設值 | 說明 |
|---|---|---|
| `AUTOCONTROL_OCR_BACKEND` | 第一個能用的 | `tesseract`、`easyocr` 或 `paddleocr`。 |
| `TESSERACT_CMD` | 未設定 | `find_tesseract_cmd()` 最先查看的 Tesseract 程式位置。 |
| `AUTOCONTROL_VLM_BACKEND` | 有 API 金鑰的那一個 | 用描述尋找時使用 `anthropic` 或 `openai`。 |
| `AUTOCONTROL_VLM_MODEL` | 後端的預設模型 | 用描述尋找時的模型名稱。 |
| `AUTOCONTROL_LLM_BACKEND` | `anthropic` | 規劃步驟的後端，目前只有 `anthropic`。 |
| `AUTOCONTROL_LLM_MODEL` | 後端的預設模型 | 規劃步驟時的模型名稱。 |

### 伺服器、角色與聊天

| 變數 | 預設值 | 說明 |
|---|---|---|
| `JE_AUTOCONTROL_RBAC_USERS` | 未設定 | RBAC 使用者儲存檔路徑；設定後對 REST、MCP HTTP 與 TCP Socket 啟用角色驗證。 |
| `JE_AUTOCONTROL_SOCKET_TOKEN` | 隨機產生 | TCP Socket 伺服器的用戶端必須送出的權杖。 |
| `AC_TOKEN` | 隨機產生 | REST 伺服器的用戶端必須送出的權杖。 |
| `JE_AUTOCONTROL_CHATOPS_SCRIPT_ROOT` | 未設定（拒絕 `run`） | Chat-Ops `run` 指令唯一允許載入動作檔的目錄。 |

### 執行流程

| 變數 | 預設值 | 說明 |
|---|---|---|
| `AUTOCONTROL_ALLOWED_PATH_ROOTS` | 未設定 | 除了目前、家目錄與暫存資料夾以外，`python -m je_auto_control...` 工具還可以讀寫的資料夾。 |
| `JE_AUTOCONTROL_ALLOWED_PACKAGES` | 未設定（全拒絕） | 允許 `AC_add_package_to_executor` 載入的 Python 套件清單（逗號分隔，啟動時讀取）。 |
| `JE_AUTOCONTROL_REQUIRE_SIGNED_ACTIONS` | 未設定 | `1`：拒絕未附帶有效簽章側檔的動作檔。 |
| `JE_AUTOCONTROL_ACTION_SIGNING_PRIVATE_KEY` | 未設定 | Ed25519 私鑰 PEM 路徑（僅設於簽章端機器）。 |
| `JE_AUTOCONTROL_ACTION_SIGNING_PUBLIC_KEY` | 未設定 | 對應的 Ed25519 公鑰 PEM 路徑（設於執行端機器）。 |
| `JE_AUTOCONTROL_ACTION_SIGNING_PASSPHRASE` | 未設定 | 加密私鑰的保護密碼。 |
| `JE_AUTOCONTROL_ACCEPT_LEGACY_ACTION_SIGNATURES` | 未設定 | `1`：過渡期相容開關，允許舊版 HMAC 側檔與公鑰並存。 |

### 背景桌面

| 變數 | 預設值 | 說明 |
|---|---|---|
| `AUTOCONTROL_NO_FRAME_HOOK` | 未設定 | `1`：不從使用 GPU 繪圖的程式內部讀取畫面。 |
| `JE_AUTOCONTROL_BACKGROUND_DESKTOPS` | `16` | 這台電腦同時最多開幾個背景桌面（`1`–`64`）。 |
| `JE_AUTOCONTROL_PROGRAM_PROBES` | `~/.je_auto_control/program_probes` | `AC_background_desktop_state` 可以使用的程式探針所在的資料夾（Windows）。 |
| `JE_AUTOCONTROL_AGENT_WORKERS` | `4` | 受管任務服務同時執行幾個任務（`1`–`32`）。 |

### 多台電腦共用的設定

| 變數 | 預設值 | 說明 |
|---|---|---|
| `AUTOCONTROL_CONFIG_STORE` | `~/.autocontrol/config-sync.sqlite3` | 設定的儲存位置。 |
| `AUTOCONTROL_SYNC_OUTBOX` | `~/.autocontrol/config-outbox.sqlite3` | 尚未送出的變更。 |
| `AUTOCONTROL_SYNC_ASSET_STORE` | `~/.autocontrol/sync-assets.sqlite3` | 設定所用到的檔案。 |
| `AUTOCONTROL_SYNC_ADAPTER_STATE` | `~/.autocontrol/sync-adapters.sqlite3` | 上次在這台電腦上套用的內容。 |

### 遠端桌面、紀錄檔與測試

| 變數 | 預設值 | 說明 |
|---|---|---|
| `JE_AUTOCONTROL_REMOTE_DOWNLOAD_DIR` | `~/Downloads/AutoControl` | 遠端桌面檢視端接收檔案的限制目錄。 |
| `JE_AUTOCONTROL_USB_PASSTHROUGH` | 未設定 | `1`：啟用遠端桌面頻道的 USB 透傳操作碼。 |
| `AC_SIGNALING_SECRET` | 未設定 | 信令／設定同步伺服器的共用密鑰（`X-Signaling-Secret`）。 |
| `JE_AUTOCONTROL_LOG_FILE` | `~/.je_auto_control/logs/AutoControlGUI.log` | 日誌輸出路徑（設為 `/dev/null` 或 `NUL` 關閉）。 |
| `JE_AUTOCONTROL_ENV` | `default` | 資產儲存庫的作用中環境名稱（`active_environment()`）。 |
| `JE_AUTOCONTROL_REDACTION` | `off` | 預設截圖遮蔽層級：`off`、`moderate` 或 `strict`。 |
| `JE_AUTOCONTROL_PYTEST_ARTIFACTS` | `./autocontrol_screenshots` | pytest 外掛儲存失敗截圖的預設目錄。 |
