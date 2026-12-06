# AI Agent、MCP 與伺服器整合

[README](../../../README/README_zh-TW.md) · [文件總索引](../../README.md)

## AI Agent 與 Computer Use

**AutoControl** 是一套開源、跨平台的電腦操作（Computer-Use）與 GUI 自動化框架。當 AI Agent 需要操作真實桌面介面——包含原生軟體、瀏覽器視窗、遠端桌面或行動裝置，而不只是單純的網頁 DOM／API——即可使用 AutoControl。

穩健的 Agent 執行迴圈包含六個步驟：

**觀察（observe）→ 定位（identify）→ 操作（act）→ 等待（wait）→ 驗證（verify）→ 復原（recover）**

另請參閱 [AI.md](../../../AI.md)，內含 MCP 用戶端設定範本、工具挑選建議與安全指引。

### 快速啟動 MCP 伺服器

```bash
pip install je_auto_control
je_auto_control_mcp
```

常用啟動模式：

| 模式 | 指令 | 適用情境 |
|---|---|---|
| **標準模式（stdio）** | `je_auto_control_mcp` | Claude Desktop、Claude Code 與本機 MCP 用戶端。包含標準 `ac_*` 工具與簡短別名（`click`、`type`、`screenshot`、`find_text`、`click_text`、`drag`、`focus_window`、`wait_image`）。 |
| **唯讀模式** | `je_auto_control_mcp --read-only` | 僅供檢視的用戶端；移除所有修改／破壞性工具並封鎖截圖存檔與 VLM 分支。 |
| **僅標準名稱** | `JE_AUTOCONTROL_MCP_ALIASES=0 je_auto_control_mcp` | 僅需 `ac_*` 標準名稱、不需別名的用戶端。 |
| **漸進揭露模式** | `je_auto_control_mcp --tool-mode progressive` | 初始僅提供 5 個探索控制工具（`ac_mcp_tool_search`、`ac_mcp_tool_schema`、`ac_mcp_tools_enable/disable/state`），初始清單體積減少約 99%。 |
| **靜態工具組** | `je_auto_control_mcp --tool-mode static --tool-profile ac_screen_size,ac_list_windows` | 供不會重新整理工具清單的用戶端使用固定精簡工具組。 |

整合 **OpenAI Chat Completions** 時，請使用 `export_openai_tools(only=[...])` 僅匯出必要工具白名單，避免超出供應商工具數量限制並落實最小權限。

---

## 背景桌面與自動化回歸測試

Agent 可以在完全不碰你的滑鼠游標、鍵盤焦點與可見螢幕的情況下測試應用程式：

- **互動式背景桌面：** `BackgroundDesktop`（`AC_background_desktop_*`、MCP `ac_background_desktop_*`、GUI **背景桌面**分頁）在 Windows 上開啟隱藏桌面或螢幕外停放區，或在 Linux 上啟動持隨機 cookie 的專屬 Xvfb 顯示器。支援 GDI／UIA 擷取、視窗訊息輸入、Chromium（`chromium=True`）與 Electron（`electron=True`）DevTools 操控，以及 OpenGL／Direct3D 9–12／Vulkan（32／64 位元與 HDR）程式內部擷取。
- **規格驅動回歸測試：** `run_background_regression`（`AC_background_regression`、MCP `ac_background_regression`、GUI **背景桌面 → Actions → 從規格檔執行回歸測試**）可依 JSON 規格完成一整輪回歸測試：
  1. 在獨立桌面啟動待測程式，將其所有視窗（含對話框與彈出選單）合成為單一畫面並錄成 `recording.mp4`。
  2. 讓 Agent 僅使用綁定於該桌面的背景視窗工具操作程式，每步皆附上畫面、對應像素座標的控制項清單與前幾步寫下的 `note`。
  3. 驗證 Agent 明確宣告成功（`{"stop": true, "success": true}`）、影片可正常播放且非空白、控制項包含預期文字、步驟符合 rubric、畫面與 baseline 相符，以及可選的 `program_exits` 檢查。
  4. 產出 `steps.mp4`、`trajectory.jsonl`、逐步截圖、差異圖與 `report.json`。首次搭配 `update_baseline=true` 錄製基準後，日後可用 `"replay"` 不靠模型確定性重播。

### 預設 CLI 模型後端

回歸測試預設透過各模型官方 CLI 的非互動列印模式呼叫（各用其既有登入；設 `"via": "api"` 可改走 Anthropic／OpenAI API，或提供固定 `decisions` 完全不呼叫模型）：

| `backend` | 執行指令 | 畫面傳遞方式 |
|---|---|---|
| `anthropic` *（預設）* | `claude -p`（Claude Code） | 透過 stdin 傳送圖片區塊，不開啟外部工具 |
| `openai` | `codex exec` | 以 `--image` 於唯讀沙盒執行 |
| `google` | `agy -p`（Antigravity CLI） | 以 plan 模式讀取圖片檔，禁止執行命令與寫檔 |

完整模式比較、限制與規格範例請見[背景桌面文件](../../source/Zh/doc/background_desktop/background_desktop_doc.rst)。

---

## 伺服器與生態整合

所有伺服器預設皆綁定 `127.0.0.1`，須明確設定才會對外監聽。

| 介面 | 啟動方式 | 說明 |
|---|---|---|
| **MCP 伺服器** | `je_auto_control_mcp`（stdio）／`AC_start_mcp_http_server` | 提供 836 個工具（`ac_*` 標準名稱與簡短別名），相容交握版 MCP（`2024-11-05`–`2025-11-25`）與無狀態 `2026-07-28`，支援 Bearer／RBAC 驗證、TLS、稽核日誌、限流、取消、外掛熱載入與 CI 假後端。 |
| **REST API** | `je_auto_control start-rest` | Bearer／RBAC 驗證、依 IP 限流與鎖定、SQLite 稽核、`/metrics`、`/openapi.json`、`/docs` Swagger UI 與 `/dashboard`。 |
| **TCP Socket 伺服器** | `je_auto_control start-server` | 預設埠 `9938`，採換行分隔 JSON 動作清單，連線須先完成 `AUTH <token>` 交握。 |
| **pytest 外掛** | 安裝即自動註冊 | 提供測試 fixture 與 `pytest-bdd`／`behave` 的 Gherkin 步驟庫。 |
| **語言伺服器（LSP）** | `python -m autocontrol_lsp.server` | 依即時指令表為動作 JSON 提供 `AC_*` 自動補全、懸停說明與診斷。 |
| **遠端桌面** | `RemoteDesktopHost`／GUI | 支援 TCP、WebSocket、WebRTC，以及 TOTP、信任清單、TURN 與檔案／剪貼簿／音訊同步。 |

### TCP Socket 伺服器驗證機制

連線至 `je_auto_control start-server` 時，第一行必須送出 `AUTH <token>` 並收到 `AUTH_OK` 後才可執行指令（包含 `quit_server`）：

- **伺服器 Token（關閉 RBAC）：** 依序採用 `--token`、`JE_AUTOCONTROL_SOCKET_TOKEN`，否則自動產生隨機 `secrets.token_urlsafe(32)` 並以僅擁有者可讀權限寫入 `~/.je_auto_control/socket_server_<port>.token`（`--token-file` 可覆寫，關機時刪除）。
- **啟用 RBAC（`JE_AUTOCONTROL_RBAC_USERS`）：** 僅接受使用者個人 Token；執行動作須具備 `drive_input`，`quit_server` 須具備 `manage_hosts`。
- **防暴力破解：** 驗證逾時 10 秒、每條連線最多嘗試 3 次、每來源位址每分鐘失敗 8 次即限流（合法 Token 永不被鎖定）。
- **停用驗證：** `--no-auth`／`require_auth=False` 會記錄警告並回復無驗證模式。

在 Python 中使用 `send_socket_command(...)` 會自動讀取 Token 並完成驗證：

```python
import je_auto_control as ac

print(ac.send_socket_command([["AC_screen_size"]], port=9938))
ac.send_socket_command("quit_server", port=9938, token="<admin-token>")
```

*（獨立 driver 執行檔不再預先提交於 repo；CI 會以 Nuitka 建置並附於 GitHub Release，本機亦可用 `python autocontrol_driver/build_driver.py` 建置。）*

### MCP HTTP 行為重點

- **可取消的工具呼叫：** 每次 `tools/call` 皆以 `mcp-…` 可停止執行運作。收到 `notifications/cancelled`（回傳 `-32800`）或 `ac_stop_execution` 時，會中止後續動作清單、喚醒輪詢與手勢延遲、終止 `ac_shell` 行程樹、關閉進行中的 HTTP socket，並停止等待耗時的影像／OCR／VLM／無障礙樹掃描。
- **HTTP 資源訂閱：** `resources/subscribe` 綁定發起端的 `Mcp-Session-Id`，透過該 session 的常駐 `GET` SSE 串流推送 `notifications/resources/updated`（無串流開啟時丟棄，未帶 session 回傳 `-32600`）。無狀態 `2026-07-28` 用戶端改用 `subscriptions/listen`。
- **視窗狀態工具：** `ac_window_minimize`、`ac_window_maximize` 與 `ac_window_restore` 成功時回傳視窗控制代碼，後端拒絕時回傳 `isError: true`。

---

## 安全與權限強化

| 機制 | 啟用方式 | 保護內容 |
|---|---|---|
| **套件載入閘道** | 預設開啟；透過 `JE_AUTOCONTROL_ALLOWED_PACKAGES`、`--allow-package` 或 `executor.allow_packages(...)` 核准 | 阻擋 `AC_add_package_to_executor`／`AC_add_package_to_callback_executor` 任意匯入未核准套件。 |
| **RBAC 角色控制** | `JE_AUTOCONTROL_RBAC_USERS=<store.json>` | 於 REST、MCP HTTP 與 TCP Socket 以個人 Token 區分 `viewer`／`operator`／`admin`。`viewer` 僅具 `read_screen`；檔案、排程、診斷、USB、剪貼簿、歷史與 VLM 需 `read_data` 或 `drive_input`。 |
| **路徑與環境變數限制** | `JE_AUTOCONTROL_MCP_PATH_ROOTS`、`JE_AUTOCONTROL_MCP_PATH_ROOTS_FROM_CLIENT=1`、`JE_AUTOCONTROL_MCP_ENV_REF_ALLOW` | 將 MCP 檔案路徑參數限制於核准目錄內，並限制 `ac_resolve_ref` 可讀取的 `env://` 變數名稱。 |
| **動作檔簽章驗證** | `JE_AUTOCONTROL_REQUIRE_SIGNED_ACTIONS=1` + `JE_AUTOCONTROL_ACTION_SIGNING_PUBLIC_KEY` | 執行動作檔前驗證 Ed25519 簽章側檔（私鑰僅保留於簽章端）。 |
| **儲存動作雙重授權** | RBAC／MCP 下自動生效 | 排程、觸發器、Webhook、語音指令（`AC_voice_register`）與巨集（`AC_define_macro`）皆保留註冊者身分；執行時每步必須**註冊者與呼叫端同時具備權限**，且僅擁有者可重定義巨集。 |
| **遠端下載目錄限制** | 預設開啟（`JE_AUTOCONTROL_REMOTE_DOWNLOAD_DIR`） | 將遠端桌面主機推送的檔案限制儲存於 `~/Downloads/AutoControl`。 |

---

## 遠端桌面傳輸協定

預設 TCP 傳輸採長度前綴封包、零額外依賴：

1. **驗證：** 以 **HMAC-SHA256 挑戰／回應**交握開始，並支援 CIDR／IP 白名單。驗證中連線獨立受限（`max_pending_handshakes=8`、`auth_timeout=10 s`），不會占用 `max_clients` 檢視端名額。
2. **影像串流：** JPEG 影格（或 H.264，落後檢視端每秒最多要求一次新關鍵影格以跳過遺失參考幀）經由共用「最新影格槽」派送，慢速用戶端只會跳格而不拖慢其他連線。
3. **輸入白名單：** 檢視端 JSON 輸入經嚴格動作白名單驗證後才送入輸入包裝層。

```python
# 主機端（被控端）
from je_auto_control import RemoteDesktopHost

host = RemoteDesktopHost(
    token="hunter2",
    bind="127.0.0.1",
    port=0,
    fps=10,
    quality=70,
    ip_allowlist=["10.0.0.0/8", "192.168.1.100"],
)
host.start()
print("監聽埠：", host.port, "連線檢視端：", host.connected_clients)
```

```python
# 檢視端（控制端）
from je_auto_control import RemoteDesktopViewer

viewer = RemoteDesktopViewer(
    host="10.0.0.5",
    port=51234,
    token="hunter2",
    on_frame=lambda jpeg: ...,
)
viewer.connect()
viewer.send_input({"action": "mouse_move", "x": 100, "y": 200})
viewer.disconnect()
```

---

## 專案識別資訊

- **專案名稱：** AutoControl
- **程式碼庫：** `Integration-Automation/AutoControlGUI`
- **Python 套件 / PyPI：** `je_auto_control`
- **MCP 指令：** `je_auto_control_mcp`
