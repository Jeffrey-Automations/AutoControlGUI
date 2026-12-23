# 代理程式與整合

[README](../../../README/README_zh-TW.md) · [文件](../../README.md)

如何讓 AI 代理程式、其他程式或另一台電腦使用 AutoControl。

- [連接 AI 代理程式](#連接-ai-代理程式)
- [在 Python 中讓模型工作](#在-python-中讓模型工作)
- [不占用螢幕測試程式](#不占用螢幕測試程式)
- [從其他程式控制 AutoControl](#從其他程式控制-autocontrol)
- [決定誰可以做什麼](#決定誰可以做什麼)
- [設定更多限制](#設定更多限制)
- [遠端桌面](#遠端桌面)
- [pytest、BDD 與編輯器](#pytestbdd-與編輯器)

## 連接 AI 代理程式

`je_auto_control_mcp` 是 [MCP](https://modelcontextprotocol.io) 伺服器，提供 843 個工具，用來查看畫面、尋找目標、點擊、輸入與執行流程。
Claude Desktop、Claude Code、Codex 與其他 MCP 用戶端會自己啟動它：

```bash
claude mcp add autocontrol -- je_auto_control_mcp       # Claude Code
```

```json
{"mcpServers": {"autocontrol": {"command": "je_auto_control_mcp", "args": ["--read-only"]}}}
```

第二種寫法適用於有設定檔的用戶端，例如 `claude_desktop_config.json`。建議先加上 `--read-only`，這時代理程式只能查看；
等到要讓它操作時再拿掉。

| 要做的事 | 啟動方式 |
|---|---|
| 不提供任何會造成改變的工具 | `--read-only` |
| 一開始只送出少量工具，讓代理程式自己搜尋 | `--tool-mode progressive` |
| 只提供固定的清單 | `--tool-mode static --tool-profile ac_screen_size,ac_list_windows` |
| 不提供 `click`、`type` 這類簡短名稱 | 在環境變數中設定 `JE_AUTOCONTROL_MCP_ALIASES=0` |
| 試用而不動到電腦 | `--fake-backend` |

[AI.md](../../../AI.md) 是寫給代理程式看的：優先用哪種方式尋找，以及如何反覆執行與檢查。
[MCP 章節](../../source/Zh/doc/mcp_server/mcp_server_doc.rst)說明各項工具、HTTP 傳輸、取消與訂閱。

## 在 Python 中讓模型工作

```python
import je_auto_control as ac

result = ac.run_computer_use("Open the calculator and compute 12 * 7", max_steps=15, wall_seconds=120)
print(result.succeeded, result.final_message)
```

需要 `pip install anthropic` 與 `ANTHROPIC_API_KEY`，而且會使用真正的滑鼠與鍵盤。`run_agent` 用你選擇的後端執行相同的迴圈；
[`05_agent_loop.py`](../../../examples/05_agent_loop.py) 則使用寫好的步驟，不需要模型。

要把部分指令當作工具交給其他框架時，請只匯出需要的。供應商會限制工具數量，而且清單越短越安全：

```python
from je_auto_control.utils.tool_use_schema import export_openai_tools

tools = export_openai_tools(only=["AC_screenshot", "AC_click_mouse", "AC_write", "AC_click_text"])
```

需要在重新啟動後繼續、等待真人處理，或在多台電腦上執行的工作，請使用代理服務，詳見[受管理的代理工作](../../AGENT_TASKS.md)。

## 不占用螢幕測試程式

在 Windows，以及裝有 Xvfb 的 Linux 上，程式可以在背景桌面執行。它在那裡接收點擊與按鍵，也能擷取畫面，而你的指標、鍵盤與螢幕不受影響：

```json
[
  ["AC_background_desktop_open", {"name": "notes-test"}],
  ["AC_background_desktop_launch", {"session": "notes-test", "argv": ["notepad.exe"]}],
  ["AC_background_desktop_type", {"session": "notes-test", "text": "typed unseen"}],
  ["AC_background_desktop_capture", {"session": "notes-test", "file_path": "notes.png"}],
  ["AC_background_desktop_close", {"session": "notes-test"}]
]
```

`AC_background_regression` 依照一個 JSON 檔執行整個測試。代理程式朝目標操作，所有視窗都會錄影，最後以影片、控制項與先前執行的圖片檢查結果：

```json
{
  "name": "editor-typing",
  "launch": {"argv": ["python", "editor.py"]},
  "window": "My Editor",
  "agent": {"goal": "Type hello into the editor and press Enter", "backend": "anthropic", "max_steps": 15},
  "checks": {"controls_contain": ["hello"]}
}
```

| `backend` | 詢問的程式 | 需要 |
|---|---|---|
| `anthropic` | `claude -p` | 已登入的 Claude Code |
| `openai` | `codex exec` | 已登入的 Codex |
| `google` | `agy -p` | 已登入的 Antigravity CLI |

`"via": "api"` 會改用 API 金鑰。得到滿意的執行結果後，可以把它記錄下來，之後不需要模型就能重複執行。
[背景桌面章節](../../source/Zh/doc/background_desktop/background_desktop_doc.rst)說明做法，以及哪些程式可以擷取畫面。

能修改的程式可以自己說出狀態，腳本就等這個狀態，不必看畫面。在程式裡呼叫 `publish_state({"saved": True})`，
再等待它：

```json
["AC_background_desktop_state", {"session": "notes-test", "expect": {"saved": true}}]
```

同一個程式也可以接受指令。它用 `ControlSpec` 宣告哪些欄位可以寫入、範圍是多少，再用 `read_control` 讀取符合的指令；
程式的記憶體不會被改動。每筆指令都有一個 `revision`，程式公開自己最後套用的 `revision`，就等於回覆了那筆指令：

```json
["AC_background_desktop_control", {"session": "notes-test", "fields": {"zoom": 150}}]
```

也可以同時執行好幾個程式，每個都是一個受管任務，各自在自己的隱藏桌面上：
見 [Programs on hidden desktops](../../AGENT_TASKS.md#programs-on-hidden-desktops-background_desktop)。
程式會公開狀態時，任務可以執行具名步驟，並以程式自己說的狀態確認完成：
見 [Steps](../../AGENT_TASKS.md#steps-in-a-program-that-publishes-its-state)。

無法修改的程式，只要知道它把值放在哪裡，在 Windows 上仍然讀得到：把位置寫成一個
[程式探針](../../source/Zh/doc/background_desktop/background_desktop_doc.rst)，再用 `probe` 給出它的名稱。

## 從其他程式控制 AutoControl

以下每一種預設都只接受這台電腦的連線，除非你指定其他位址；而且每一種都需要權杖。

### REST

```bash
je_auto_control start-rest --port 9939
```

啟動時會顯示存放權杖的檔案。只有你能讀取這個檔案，伺服器停止後就會刪除。

```bash
TOKEN=$(cat ~/.je_auto_control/rest_server_9939.token)
curl -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
     -d '{"actions": [["AC_write", {"write_string": "hello"}]]}' http://127.0.0.1:9939/execute
```

也可以用 `--token` 或 `AC_TOKEN` 自己指定權杖。在瀏覽器中，`/dashboard` 顯示伺服器的狀態，`/docs` 列出所有端點。

### TCP

```bash
je_auto_control start-server --port 9938
```

```python
import je_auto_control as ac

print(ac.send_socket_command([["AC_screen_size"]], port=9938))
ac.send_socket_command("quit_server", port=9938)
```

`send_socket_command` 會自己讀取權杖檔。用其他語言撰寫的用戶端要先送出 `AUTH <token>`，等到 `AUTH_OK` 後，再送出 JSON 流程與換行，
然後逐行讀取，直到 `Return_Data_Over_JE` 為止。每個步驟回覆一個結果；結果本身含有換行時會占用多行。請看
[Socket 章節](../../source/Zh/doc/socket_driver/socket_driver_doc.rst)。

### 經由 HTTP 的 MCP

```python
import je_auto_control as ac

server = ac.start_mcp_http_server(port=9940, auth_token="a long random token")
```

給無法自己啟動程式的代理程式使用。這個 Python 程式執行期間，伺服器才會運作。

## 決定誰可以做什麼

只有一個權杖時，拿到它的人什麼都能做。可以改為給每個人自己的權杖：

```bash
je_auto_control users --users users.json add alice --role operator
JE_AUTOCONTROL_RBAC_USERS=users.json je_auto_control start-rest
```

| 角色 | 可以 |
|---|---|
| `viewer` | 查看畫面 |
| `operator` | 另外可以讀取資料與操作 |
| `admin` | 另外可以管理使用者與伺服器、讀取稽核紀錄與簽署流程 |

新使用者的權杖只會顯示一次。這適用於 REST、TCP 與經由 HTTP 的 MCP，啟用後共用的權杖就不能使用。排程、觸發條件與巨集沿用建立者的權限，
建立者仍具有該權限時才會執行。

## 設定更多限制

| 要做的事 | 使用 |
|---|---|
| 允許流程載入某個 Python 套件 | `--allow-package NAME` 或 `JE_AUTOCONTROL_ALLOWED_PACKAGES`；預設全部不允許 |
| 把代理程式限制在特定資料夾 | `JE_AUTOCONTROL_MCP_PATH_ROOTS` |
| 代理程式要造成改變前先詢問 | `JE_AUTOCONTROL_MCP_CONFIRM_DESTRUCTIVE=1` |
| 記錄代理程式做過的事 | `JE_AUTOCONTROL_MCP_AUDIT=calls.jsonl` |
| 只執行你簽署過的流程 | `JE_AUTOCONTROL_REQUIRE_SIGNED_ACTIONS=1`，並提供公開金鑰 |

完整清單請看[設定](setup.md#設定)；回報安全問題的方式請看 [SECURITY.md](../../../SECURITY.md)。

## 遠端桌面

一台電腦分享畫面，另一台查看並控制它：

```python
# 被控制的電腦
import je_auto_control as ac

host = ac.RemoteDesktopHost(token="a long random token", bind="0.0.0.0", port=9950)
host.start()
```

```python
# 另一台電腦
from pathlib import Path
import je_auto_control as ac

viewer = ac.RemoteDesktopViewer(host="192.168.1.20", port=9950, token="a long random token",
                                on_frame=Path("screen.jpg").write_bytes)
viewer.connect()
viewer.send_input({"action": "mouse_move", "x": 100, "y": 200})
viewer.disconnect()
```

`0.0.0.0` 讓其他電腦可以連線。權杖本身不會送出，但除非傳入 `ssl_context`，畫面與輸入並未加密。`ip_allowlist` 限制誰可以連線，
`totp_secret` 會另外要求一次性驗證碼。檔案、剪貼簿與聲音也能分享。

視窗的「遠端桌面」頁不需要寫程式就能做到同樣的事。安裝 `[webrtc]` 後，也可以跨路由器連線，並分享 USB 裝置。

## pytest、BDD 與編輯器

- **pytest** 會自動找到 AutoControl 的外掛。`autocontrol` fixture 就是這個函式庫；標記為 `@pytest.mark.autocontrol` 的測試失敗時，
  會在 `autocontrol_screenshots` 留下畫面。`pytest-bdd` 與 `behave` 的步驟請看
  [`26_pytest_plugin_and_bdd.py`](../../../examples/26_pytest_plugin_and_bdd.py)。
- **編輯器**可以透過[語言伺服器](../../../autocontrol-lsp/README.md)補全與檢查 JSON 檔中的 `AC_*` 指令。
- **瀏覽器**：只需要操作網頁時，[WebRunner](https://github.com/Jeffrey-Automations/WebRunner) 是更合適的工具。`AC_open_path` 與
  受管理的瀏覽器都使用它。
