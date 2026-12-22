# AutoControl

[English](../README.md) | [繁體中文](README_zh-TW.md) | [简体中文](README_zh-CN.md)

**AutoControl**（`je_auto_control`）是一個跨平台的 Python 桌面應用程式自動化框架。你可以透過 Python、宣告式 JSON 動作檔、桌面 GUI，或經由 MCP 連接 AI Agent，來操作滑鼠與鍵盤、擷取畫面，並使用圖片比對、OCR、無障礙樹或視覺模型定位介面元素。

---

## 快速開始

**系統需求：** Python 3.11 以上版本。

### 1. 安裝核心套件

```bash
python -m pip install je_auto_control
```

先讀取螢幕解析度來確認安裝成功（此範例不會送出任何滑鼠或鍵盤輸入）：

```python
import je_auto_control as ac

print(ac.screen_size())
```

### 2. 執行 JSON 動作檔

將自動化流程存為 `flow.json`：

```json
[
  ["AC_set_var", {"name": "greeting", "value": "Hello AutoControl"}],
  ["AC_click_text", {"text": "Search"}],
  ["AC_write", {"write_string": "${greeting}"}],
  ["AC_hotkey", {"key_code_list": ["enter"]}]
]
```

從命令列執行（或加上 `--dry-run` 先安全預覽步驟）：

```bash
je_auto_control run flow.json --dry-run
je_auto_control run flow.json
```

### 3. 啟動選配桌面 GUI

單純 `import je_auto_control` 完全不會載入 Qt，維持無頭（headless）執行。若需要視覺化操作介面，請安裝 `[gui]` 選配套件：

```bash
python -m pip install "je_auto_control[gui]"
python -c "import je_auto_control; je_auto_control.start_autocontrol_gui()"
```

---

## 核心功能

- **跨平台輸入與視窗控制** — 透過統一 API 操作滑鼠、鍵盤、快捷鍵、剪貼簿與視窗，支援 Windows、macOS、Linux（X11 與 Wayland）、BSD、Android 與 iOS。
- **四種介面元素定位方式** — 結合 OpenCV 影像範本比對、OCR 文字辨識、系統原生無障礙樹（Windows UIA、macOS Accessibility、Linux AT-SPI2）與視覺語言模型（VLM），並支援錨點定位與自我修復（Self-Healing）備援。
- **宣告式 JSON 工作流與 CLI** — 支援變數、迴圈、條件分支、重試、斷言、資料驅動批次執行，以及 HTML／JSON／XML 報告輸出。
- **AI Agent 與 MCP 整合** — 內建 stdio／HTTP MCP 伺服器（`je_auto_control_mcp`）、REST API 與 TCP Socket 伺服器，可直接串接 Claude Desktop、Claude Code、Codex 或自訂工具迴圈。
- **背景桌面與自動化回歸測試** — 在獨立的隱藏桌面或螢幕外區域啟動並測試應用程式（Windows 支援隱藏／螢幕外桌面，Linux 支援獨立 Xvfb），完全不移動你的游標也不搶走焦點；可由 AI CLI Agent（`claude -p`、`codex exec`、`agy -p`）自動操作並錄影，再比對 baseline 產出回歸報告。
- **桌面 GUI 與遠端控制** — 內建 PySide6 工作區：啟動時顯示可即時搜尋的**首頁**分頁、每頁的指令顯示在頁面上方、一個**停止**（`Ctrl+4`）管所有執行中的工作、可搜尋指令與功能（`Ctrl+K`）、按需建立並於下次還原的分頁、右側可收合的**執行詳情**窗格（`Ctrl+Shift+D`），並涵蓋錄製重播、Script Builder、排程與 TCP／WebSocket／WebRTC 遠端桌面。

---

## 平台支援總覽

| 平台 | 輸入與擷取後端 | 錄製 | 視窗管理 | 備註 |
|---|---|:---:|:---:|---|
| **Windows 10 / 11** | Win32（`SendInput`／選配 Interception） | ✅ | ✅ | 完整支援；背景桌面支援 GDI、UIA、Chromium／Electron DevTools 與 GPU 內部擷取（OpenGL／D3D9–12／Vulkan）。詳見 [Windows ARM64 說明](../docs/guides/zh-TW/setup.md#windows-arm64)。 |
| **macOS 10.15+** | pyobjc / Quartz | ✅ | ✅ | 錄製使用 Quartz event tap，需授予「輔助使用（Accessibility）」權限。 |
| **Linux (X11)** | python-Xlib（選配 `uinput`） | ✅ | ✅ | 完整支援，包含 AT-SPI2 無障礙樹與 EWMH 視窗管理。 |
| **Linux (Wayland)** | 經桌面 portal 的 `libei`（獨立 helper）或 `ydotool`／`wtype`；支援 `grim`／`gnome-screenshot`／`spectacle`／portal 截圖 | 選用 `evdev` | ❌ | Wayland 協定本身不允許跨視窗控制。使用者拒絕授權後絕不會靜默切換後端。 |
| **FreeBSD / OpenBSD / NetBSD** | X11 後端（`python-Xlib`） | ✅ | ✅ | 截圖與影像功能需自行從 ports 建置 Pillow／OpenCV。 |
| **Android 與 iOS** | ADB／`uiautomator2`（Android）、WebDriverAgent／`simctl`（iOS） | — | — | 實驗性橋接功能；詳見[行動裝置文件](../docs/source/Zh/doc/mobile/mobile_doc.rst)。 |

各功能的實際 CI 驗證層級與穩定度，請參閱[功能驗證矩陣](../docs/CAPABILITY_MATRIX.md)。

---

## 安全性與維運重點

AutoControl 所有伺服器與自動化介面皆以**最小權限**為預設原則：

- **預設僅監聽本機迴路** — MCP HTTP、REST 與 TCP Socket 伺服器預設綁定 `127.0.0.1`，須明確設定才會對外開放。
- **TCP Socket 伺服器強制驗證** — `je_auto_control start-server`（預設埠 `9938`）要求每條連線先完成 `AUTH <token>` 驗證（依序取用 `--token`、`JE_AUTOCONTROL_SOCKET_TOKEN` 或 `~/.je_auto_control/` 下僅擁有者可讀的 token 檔）。使用 `ac.send_socket_command(...)` 會自動讀取並驗證；僅在受信任的隔離環境下才應使用 `--no-auth`。
- **選配 RBAC、路徑限制與簽章驗證** — 可依需求啟用角色權限控制（`JE_AUTOCONTROL_RBAC_USERS`）、MCP 唯讀模式（`--read-only`）、MCP 檔案根目錄限制（`JE_AUTOCONTROL_MCP_PATH_ROOTS`）與 Ed25519 動作檔簽章驗證（`JE_AUTOCONTROL_REQUIRE_SIGNED_ACTIONS`）。
- **套件載入閘道** — 動態載入套件指令（`AC_add_package_to_executor`）預設拒絕未列入白名單的模組，須透過 `JE_AUTOCONTROL_ALLOWED_PACKAGES` 或 `--allow-package` 明確核准。
- **可中斷執行與密鑰遮罩** — MCP 工具呼叫、GUI 背景工作、Shell 指令、HTTP 請求與影像／OCR／VLM 搜尋皆支援協作取消；`${secrets.*}` 與 `env://` 取得的值會在日誌、journal 與稽核紀錄中自動遮罩。

完整設定方式與環境變數清單請見[AI Agent、MCP 與伺服器整合](../docs/guides/zh-TW/integrations.md)及[安裝、平台支援與設定](../docs/guides/zh-TW/setup.md)。

---

## 重要執行期說明

- **Windows 桌面 GUI 的垃圾回收（PySide6 6.12）：** GUI 視窗開啟期間，程式會暫停自動循環 GC，改由 GUI 主執行緒計時定期回收（關閉時還原），以避免背景執行緒觸發 PySide6 6.12 的延後刪除崩潰問題。純無頭腳本不受影響。
- **影像搜尋的例外區分：** `ImageSearchInputException` 代表輸入本身無法使用（例如範本不存在、純色範本或門檻無效）；`ImageNotFoundException` 僅代表搜尋正常執行但畫面上找不到目標。兩者為 `AutoControlException` 底下的兄弟類別，不會互相攔截。
- **實驗性功能：** 受管 Agent 任務、跨主機證據傳輸、行程記憶體／UIA／服務觀察 fixture 與行動裝置橋接屬於實驗性功能，其原生驗收進度統一追蹤於 [Progress.md](../Progress.md)。

---

## 文件導覽

| 文件 | 內容說明 |
|---|---|
| [安裝、平台支援與設定](../docs/guides/zh-TW/setup.md) | 選配套件、平台前置需求、Wayland 設定、診斷工具與完整環境變數參考表 |
| [Python、JSON 與命令列用法](../docs/guides/zh-TW/usage.md) | 60 秒快速上手、功能對照表、錯誤處理、自我修復、設定同步與 CLI 指令參考 |
| [AI Agent、MCP 與伺服器整合](../docs/guides/zh-TW/integrations.md) | AI Agent、MCP 伺服器、背景回歸測試、REST／TCP 伺服器、RBAC 安全強化與遠端桌面協定 |
| [完成驗證與證據移交](../docs/guides/zh-TW/evidence.md) | 受管任務的完成證據移交、唯讀驗證權限續期與 DAG 續跑驗證契約 |
| [開發與相關資源](../docs/guides/zh-TW/development.md) | 本機開發環境建置、測試套件、型別／Lint／Sphinx 檢查與貢獻規範 |
| [文件總索引](../docs/README.md) | 所有指南、Sphinx 使用手冊、技術契約與架構文件入口 |
| [範例腳本](../examples/README.md) | 可直接執行的獨立範例，涵蓋核心操作、觸發器、MCP、REST 與行動裝置 |
| [功能驗證矩陣](../docs/CAPABILITY_MATRIX.md) | 各平台實測狀態與功能穩定度分級 |
| [API 生命週期](../docs/API_LIFECYCLE.md) | 語意化版本承諾、檔案／傳輸格式版本與相容性說明 |
| [受管 Agent 任務](../docs/AGENT_TASKS.md) | 受管任務執行期、工作流範本、技能錄製、觸發器與崩潰復原完整手冊 |
| [歷史實作紀錄](../docs/guides/zh-TW/implementation-notes.md) | 歷次演進的深度子系統設計與實作備忘 |
| [專案進度](../Progress.md) | 尚未完成的項目與待執行的原生驗收清單 |

---

## 授權條款

[MIT License](../LICENSE) © JE-Chen。隨附與選配第三方元件授權請見 [Third_Party_License.md](../Third_Party_License.md)。
