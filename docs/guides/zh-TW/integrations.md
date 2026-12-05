# Agents and integrations

[README](../../../README/README_zh-TW.md) · [Documentation](../../README.md)

## AI Agent 與 Computer Use

**AutoControl 是開源、跨平台的 computer-use 與 GUI 自動化框架。**

當 AI agent 需要操作真實桌面、原生應用程式、真正的瀏覽器視窗、遠端桌面或行動裝置，而不只是操作瀏覽器 DOM/API 時，使用 AutoControl。

### 何時選擇 AutoControl

- 真實滑鼠與鍵盤輸入
- 螢幕擷取與座標操作
- OCR 與原生無障礙樹
- 影像／樣板比對
- Vision-Language Model UI 定位
- Anchor 與 self-healing locator
- 跨平台桌面／行動裝置自動化
- JSON 動作檔
- MCP computer use

建議的 agent loop：

**observe → identify → act → wait → verify → recover**

完整的 [AI Agent 指南](../../../AI.md) 提供 MCP 設定、工具選擇、OpenAI 整合、安全性與 computer-use 關鍵字。

### AI-friendly MCP

```bash
pip install je_auto_control
je_auto_control_mcp
```

MCP 提供完整的 `ac_*` 工具，以及 `click`、`type`、`screenshot`、`find_text`、`click_text`、`drag`、`focus_window`、`wait_image` 等短名稱 alias。

只做檢查：

```bash
je_auto_control_mcp --read-only
```

只需要 canonical `ac_*` 名稱：

```bash
JE_AUTOCONTROL_MCP_ALIASES=0 je_auto_control_mcp
```

OpenAI agent 請使用 `export_openai_tools(only=[...])` 提供聚焦工具集，不要一次提供整個 AutoControl 命令目錄。

### 不碰畫面測試應用程式：背景回歸測試

agent 可以不用使用者的畫面測試桌面應用程式：`ac_background_desktop_*` 開一個隱藏桌面（Windows；Linux 是 Xvfb
顯示器），在上面操作程式；`ac_background_regression`（`AC_background_regression`、`run_background_regression`）
依 JSON 規格跑完一整輪回歸測試：啟動程式、讓 agent 只用背景視窗工具操作、把程式錄成 `recording.mp4`，
再檢查 agent 的判定，並拿影片、控制項、步驟與畫面跟 baseline 比對。報告、`steps.mp4` 與 `trajectory.jsonl`
都寫在這一輪的資料夾裡。

- **程式的所有視窗。** 對話框、選單與附屬視窗都依主視窗的畫框合成一張畫面並錄進影片；點擊送到那一點上顯示的視窗，
  按鍵送到開著的對話框。只看得到、也只碰得到這一輪啟動的程式的視窗。
- **程式可以被關掉。** 關掉後畫面會寫明視窗已關閉，之後的動作記成那一步的錯誤，這一輪仍然報告每一步。
  `"checks": {"program_exits": true}` 要求結束時程式已經關閉（`false` 則要求仍在執行）。
- **agent 的判定。** 只有 agent 以 `{"stop": true, "success": true, "message": ...}` 停止時，`drive` 才通過；
  `"success": false`，或模型停止時沒給 `success`，都算失敗。每個決定可以附一段簡短的 `note`（看到什麼、打算做什麼），
  之後的回合會再拿給模型看，trajectory 也會記下來。
- **投遞的輸入做得到什麼。** 點擊 Win32、WinForms、Tk 與 Qt 的控制項、標題列按鈕、選單列與 Qt 彈出選單的項目；
  文字、按鍵與組合鍵，包括 Qt 的視窗快捷鍵。不能懸停、拖曳，也沒有滾輪。

一輪測試的 agent 預設透過模型自己的 CLI 非互動模式詢問，而不是 API：

| `backend` | 執行 | 視窗畫面怎麼給 |
|---|---|---|
| `anthropic`（預設） | `claude -p`（Claude Code） | stdin 上的影像區塊；不給它任何工具 |
| `openai` | `codex exec` | `--image`，唯讀沙箱 |
| `google` | `agy -p`（Antigravity CLI） | 它用自己的檔案檢視器打開的檔案；plan 模式，禁止執行指令與寫檔 |

每個 CLI 用它自己的登入，所以要先安裝並登入一次；寫 `"via": "api"` 則改用 Anthropic 或 OpenAI 的 API。
不論畫面怎麼縮放，每個後端給模型的控制項清單與先前步驟的 `x`／`y`，都是它收到的那張畫面的像素。
`CliAgentBackend` 也能給其他 `AgentLoop` 使用。以 `update_baseline` 記下的一輪，之後可以用 `"replay"`
不靠模型重播。詳見[背景桌面](../../source/Zh/doc/background_desktop/background_desktop_doc.rst)。

### 專案識別

**專案：** AutoControl<br>
**Repository：** `Integration-Automation/AutoControlGUI`<br>
**Python package / PyPI：** `je_auto_control`<br>
**MCP command：** `je_auto_control_mcp`


---


## 伺服器與整合

| 介面 | 啟動方式 | 說明 |
|---|---|---|
| **MCP 伺服器** | `je_auto_control_mcp`（stdio）或 `AC_start_mcp_http_server` | 836 個工具，供 Claude Desktop／Claude Code／自訂 tool loop 使用：完整的 `ac_*` 工具介面，以及常用 GUI 操作的短名稱 alias。除了以 `initialize` 握手的各版協定，也支援無狀態的 MCP 2026-07-28。Bearer 驗證、TLS、稽核記錄、限流、外掛熱重載、CI 假後端。 |
| **REST API** | `je_auto_control start-rest` | Bearer token、逐 IP 限流與鎖定、SQLite 稽核 hook、`/metrics`、`/openapi.json`、`/docs` Swagger UI、`/dashboard`。 |
| **TCP socket 伺服器** | `je_auto_control start-server` | 先以 `AUTH <token>` 握手（見下文），再送以換行分隔的 JSON 動作清單。預設綁 `127.0.0.1`。 |
| **pytest 外掛** | 安裝後自動生效 | 提供 fixture 與供 pytest-bdd／behave 使用的 Gherkin step library。 |
| **語言伺服器** | `python -m autocontrol_lsp.server` | 為 `AC_*` 動作 JSON 提供補全與診斷，指令清單直接取自執行期的指令表。 |
| **遠端桌面** | `RemoteDesktopHost` 或 GUI | TCP、WebSocket 或 WebRTC；TOTP、信任清單、TURN 設定、檔案／剪貼簿／音訊同步。 |

除非明確指定，所有伺服器都綁在 `127.0.0.1`。

**TCP socket 伺服器驗證。** 每條連線的第一行必須是 `AUTH <token>`；伺服器回 `AUTH_OK`，之後照舊讀一條指令。沒有先驗證就送出的指令（包括 `quit_server`）會以 `authentication required` 拒絕，不會執行。

- **伺服器 token**（RBAC 關閉）：`start_autocontrol_socket_server(token=...)`／`--token`，否則 `JE_AUTOCONTROL_SOCKET_TOKEN`，再否則隨機產生 `secrets.token_urlsafe(32)`。它以原子方式寫入 `~/.je_auto_control/socket_server_<port>.token`（可用 `--token-file`／`token_path` 改路徑），只有擁有者能讀（POSIX 為 0600，Windows 為只列目前使用者的存取清單），伺服器關閉時刪除。CLI 只印路徑，不印 token。
- **RBAC 開啟**（`JE_AUTOCONTROL_RBAC_USERS`）：只接受使用者的 token；伺服器 token 會被拒，也不寫檔。每個指令以該使用者的角色執行：動作清單需要 `drive_input`，執行前整份檢查；巢狀動作檔由執行器檢查；`quit_server` 需要 `manage_hosts`。
- **限制：** 10 秒內必須完成驗證；每條連線錯 3 次 token 即關閉；失敗嘗試依客戶端位址限流（一分鐘內失敗 8 次後，錯誤 token 會收到 `too many failed attempts`；正確 token 永遠不會被鎖住）。
- **關閉驗證：** `--no-auth`／`require_auth=False` 保留不驗證的協定，並記錄警告：任何連得到伺服器的程序都能執行任何指令。

客戶端輔助函式會替你讀 token：

```python
import je_auto_control as ac

print(ac.send_socket_command([["AC_screen_size"]], port=9938))  # token 檔，或 JE_AUTOCONTROL_SOCKET_TOKEN
ac.send_socket_command("quit_server", port=9938, token="<RBAC 下某位 admin 的 token>")
```

自行開 socket 的客戶端可用 `read_socket_token(port)` 與 `authenticate_connection(connection, stream, token)`。既有客戶端必須先送 `AUTH <token>` 並在讀回覆前讀掉 `AUTH_OK` 那一行，或改以 `--no-auth` 啟動伺服器。
**HTTP 上的 resource 訂閱。** 在 MCP 的 HTTP 傳輸上，握手時代的 `resources/subscribe` 屬於送出它的 session：請帶上 `initialize` 回傳的 `Mcp-Session-Id`，並開啟該 session 常駐的 `GET` 串流（`Accept: text/event-stream`）來接收 `notifications/resources/updated`。每個 session 各自持有訂閱；session 沒有開著串流時到達的更新會被丟棄；結束 session（`DELETE`、閒置清除或被擠出）會釋放它們。沒有 session 的請求沒有可送達的串流，所以 `resources/subscribe` 以 JSON-RPC 錯誤 `-32600` 拒絕，而不是回 `{}`。無狀態 2026-07-28 的用戶端使用 `subscriptions/listen`；stdio 傳輸不變。

MCP 視窗狀態工具 `ac_window_minimize`、`ac_window_maximize` 與 `ac_window_restore` 在後端接受要求時回傳視窗 handle，遭拒時回覆 `isError: true`（包括 handle 失效或啟用請求被拒）。Win32 原始 `ShowWindow` 的先前可見性由後端正規化處理。

**套件閘門。** `AC_add_package_to_executor` 與 `AC_add_package_to_callback_executor` 會匯入 Python 套件並把成員註冊成命令，所以從上面任何一個入口送來的動作清單都可能載入 `os` 或 `subprocess`。沒有被放行的套件不會載入：不在允許清單上的套件在匯入前就被拒絕，該動作以 `AutoControlExecuteActionException` 失敗。放行套件（含子模組）的方式：在 Python 裡呼叫 `executor.allow_packages("name", …)`；對所有入口——兩個 CLI、socket／REST／MCP 伺服器與排程器——設定環境變數 `JE_AUTOCONTROL_ALLOWED_PACKAGES`（以逗號分隔的名稱，行程啟動時讀取）；或只對一次 CLI 執行使用 `je_auto_control run script.json --allow-package NAME`（可重複）。`executor.set_allow_arbitrary_packages(True)` 會對所有套件打開閘門，也就是先前版本的預設行為（當時會發 `DeprecationWarning`）。這些都不是 `AC_*` 命令，所以動作清單不能自己打開閘門。

**選用的強化設定。** 下列各項在設定之前都是關閉的，沒設定的伺服器行為與先前相同。`JE_AUTOCONTROL_RBAC_USERS=<使用者檔>` 讓 REST API 與 MCP HTTP 傳輸把 bearer token 對到使用者，並依角色（viewer／operator／admin）授權每一個路由、工具與特權 `AC_*` 命令；此時共用 token 會被拒絕。`JE_AUTOCONTROL_MCP_PATH_ROOTS`（以作業系統的路徑分隔字元分開的目錄）把每一個屬於檔案路徑的 MCP 工具參數限制在這些目錄裡，`JE_AUTOCONTROL_MCP_PATH_ROOTS_FROM_CLIENT=1` 再加上 client 的 `roots/list`，`JE_AUTOCONTROL_MCP_ENV_REF_ALLOW` 限制 `ac_resolve_ref` 可以讀哪些 `env://` 名稱。`JE_AUTOCONTROL_ACTION_SIGNING_PUBLIC_KEY` 讓端點只能驗證 Ed25519 簽章的動作檔而不能簽章（`create_signing_keypair`；私鑰留在簽章的機器上）。遠端桌面的 viewer 只把 host 推來的檔案寫在 `~/Downloads/AutoControl` 底下（`JE_AUTOCONTROL_REMOTE_DOWNLOAD_DIR`）；這一項預設就是開的。

REST GUI 在使用者存放檔啟用時顯示 RBAC 模式並停用共用 token 欄位。`rest_api_registry.status()` 提供 `rbac_enabled`，該模式的 `token` 為 `null`；請使用個別使用者 token。只實作 `check()` 的自製 REST gate 仍可用於共用 token 模式；RBAC 要求已驗證的使用者 context，會拒絕沒有身分的成功結果。

RBAC viewer 不會取得列管的敏感讀取工具，即使 MCP `readOnlyHint` 為 true：剪貼簿／歷史、本機文件／資料／SQL 與 dotenv 讀取、參照解析、認證資料產生、持久存放區讀取、對外檢查、麥克風擷取與外部 VLM 請求都需要 operator／admin。斷言容器的 spec 也可能讀取這些資源，因此同樣需要 operator。螢幕觀察與純輸入解析維持既有分類。`ac_realize_item`、`ac_idempotency_begin` 與 `ac_rate_limit` 會改變狀態，已從 `--read-only` 模式排除。

間隔／cron 排程、觸發器、熱鍵、watchdog 規則、webhook、e-mail 觸發器與 observer 回呼會保留註冊者身分。每次觸發重新檢查來源使用者檔與角色；已刪除的使用者、無法使用的來源檔與 viewer 不能執行背景工作。啟動 daemon 不會改變既有工作的擁有者。擁有者資訊不保存 RBAC bearer token；未帶 `store_path` 的明確 Python `AuthorizationContext` 保留角色快照，未在 RBAC 下註冊的工作會清除 worker 原有身分。observer／watchdog 回呼使用獨立變數範圍，watchdog 動作失敗不會算成成功排除彈窗。巢狀回呼會保留呼叫端的失敗計數；webhook 擁有者被撤銷權限時回應 HTTP 403 與 `fired: false`。

語音指令與 macro 也是存下的動作清單，但由其他人觸發。`AC_voice_register` 與 `AC_define_macro`（以及 `ac_voice_register`）會記下註冊者；`AC_voice_dispatch`／`AC_call_macro`（以及 `ac_voice_dispatch`）執行每個步驟時，包含巢狀內容與 `AC_parallel` 分支，都要求註冊者與目前呼叫端同時具備該步驟需要的權限。被拒絕的步驟記為 `AuthorizationError`，清單其餘部分照一般失敗步驟的規則繼續。來自使用者檔的註冊者會在觸發時重新讀取，所以已刪除的使用者註冊的指令不再執行。executor 的 macro 表由所有伺服器共用，因此每個身分只能重新定義自己的 macro；受信任的本機程式碼（沒有 RBAC 範圍）可以重新定義任何 macro，它定義的 macro 也不能被使用者取代。匿名 MCP session 本來就以 `mcp:<session>` operator 身分執行，所以即使 RBAC 關閉，它們的語音指令與 macro 在 GUI 或 Python 觸發時仍受 operator 限制，重新連線的 session 也不能重新定義前一個 session 的 macro。RBAC 關閉且沒有 MCP session 時行為不變。

### 遠端桌面的線路協定

TCP host 在送出 `AUTH_FAIL` 前就釋放認證失敗的 client 名額。Viewer 即使因錯誤 token、錯誤握手訊息或拒絕核准而失敗，也能立即重試，不必等 socket 清理或日誌完成；待處理握手仍有獨立的資源上限。

把主機開出去之前值得先知道，而且這段在其他文件裡都沒有寫。預設傳輸是**裸 TCP
上的長度前綴分幀**（不需要額外相依），連線一開始就是 **HMAC-SHA256 的
challenge／response 握手**：驗證沒過的觀看端在拿到任何一張畫面之前就會被斷掉。
JPEG 影格依設定的 FPS 與品質編碼，再透過一個共用的**最新影格槽**發給已驗證的
觀看端——所以慢的觀看端是**掉影格**，不會把其他人一起卡住。觀看端送來的輸入是
JSON，會先比對**動作允許清單**才交給既有的輸入包裝層執行，觀看端無法自己發明
新的操作。

```python
# 讓別人連進來——開一個主機，把 token 與 port 給對方
from je_auto_control import RemoteDesktopHost
host = RemoteDesktopHost(token="hunter2", bind="127.0.0.1",
                         port=0, fps=10, quality=70)
host.start()
print("listening on", host.port, "viewers:", host.connected_clients)
```

```python
# 控制另一台機器——連上去並送輸入
from je_auto_control import RemoteDesktopViewer
viewer = RemoteDesktopViewer(host="10.0.0.5", port=51234, token="hunter2",
                             on_frame=lambda jpeg: ...)
viewer.connect()
viewer.send_input({"action": "mouse_move", "x": 100, "y": 200})
viewer.disconnect()
```

也可以用 IP 允許清單（CIDR 網段或個別位址）限制誰連得進來，清單外的對端在握手
階段就會被拒絕：

```python
RemoteDesktopHost(token="tok", ip_allowlist=["10.0.0.0/8", "192.168.1.100"])
```

---

內部 presence 傳輸可透過主機與 helper 的私有設定傳遞受管 Linux 或 macOS 來源端點。租約與端點一併固定，公開任務選項不能指定該端點。標準桌面准入仍限 Windows；Linux socket 實跑、CI 方格以外的 macOS 及原生桌面驗收仍未完成。
