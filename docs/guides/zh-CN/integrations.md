# 代理与集成

[README](../../../README/README_zh-CN.md) · [文档](../../README.md)

如何让 AI 代理、其他程序或另一台电脑使用 AutoControl。

- [连接 AI 代理](#连接-ai-代理)
- [在 Python 中让模型工作](#在-python-中让模型工作)
- [不占用屏幕测试程序](#不占用屏幕测试程序)
- [从其他程序控制 AutoControl](#从其他程序控制-autocontrol)
- [决定谁可以做什么](#决定谁可以做什么)
- [设置更多限制](#设置更多限制)
- [远程桌面](#远程桌面)
- [pytest、BDD 与编辑器](#pytestbdd-与编辑器)

## 连接 AI 代理

`je_auto_control_mcp` 是 [MCP](https://modelcontextprotocol.io) 服务器，提供 843 个工具，用来查看屏幕、查找目标、点击、输入与运行流程。
Claude Desktop、Claude Code、Codex 与其他 MCP 客户端会自己启动它：

```bash
claude mcp add autocontrol -- je_auto_control_mcp       # Claude Code
```

```json
{"mcpServers": {"autocontrol": {"command": "je_auto_control_mcp", "args": ["--read-only"]}}}
```

第二种写法适用于有配置文件的客户端，例如 `claude_desktop_config.json`。建议先加上 `--read-only`，这时代理只能查看；
等到要让它操作时再拿掉。

| 要做的事 | 启动方式 |
|---|---|
| 不提供任何会造成改变的工具 | `--read-only` |
| 一开始只发送少量工具，让代理自己搜索 | `--tool-mode progressive` |
| 只提供固定的列表 | `--tool-mode static --tool-profile ac_screen_size,ac_list_windows` |
| 不提供 `click`、`type` 这类简短名称 | 在环境变量中设置 `JE_AUTOCONTROL_MCP_ALIASES=0` |
| 试用而不动到电脑 | `--fake-backend` |

[AI.md](../../../AI.md) 是写给代理看的：优先用哪种方式查找，以及如何反复运行与检查。
[MCP 章节](../../source/Zh/doc/mcp_server/mcp_server_doc.rst)说明各项工具、HTTP 传输、取消与订阅。

## 在 Python 中让模型工作

```python
import je_auto_control as ac

result = ac.run_computer_use("Open the calculator and compute 12 * 7", max_steps=15, wall_seconds=120)
print(result.succeeded, result.final_message)
```

需要 `pip install anthropic` 与 `ANTHROPIC_API_KEY`，而且会使用真正的鼠标与键盘。`run_agent` 用你选择的后端运行相同的循环；
[`05_agent_loop.py`](../../../examples/05_agent_loop.py) 则使用写好的步骤，不需要模型。

要把部分命令当作工具交给其他框架时，请只导出需要的。供应商会限制工具数量，而且列表越短越安全：

```python
from je_auto_control.utils.tool_use_schema import export_openai_tools

tools = export_openai_tools(only=["AC_screenshot", "AC_click_mouse", "AC_write", "AC_click_text"])
```

需要在重新启动后继续、等待人工处理，或在多台电脑上运行的工作，请使用代理服务，详见[受管理的代理工作](../../AGENT_TASKS.md)。

## 不占用屏幕测试程序

在 Windows，以及装有 Xvfb 的 Linux 上，程序可以在后台桌面运行。它在那里接收点击与按键，也能截图，而你的指针、键盘与屏幕不受影响：

```json
[
  ["AC_background_desktop_open", {"name": "notes-test"}],
  ["AC_background_desktop_launch", {"session": "notes-test", "argv": ["notepad.exe"]}],
  ["AC_background_desktop_type", {"session": "notes-test", "text": "typed unseen"}],
  ["AC_background_desktop_capture", {"session": "notes-test", "file_path": "notes.png"}],
  ["AC_background_desktop_close", {"session": "notes-test"}]
]
```

`AC_background_regression` 依照一个 JSON 文件运行整个测试。代理朝目标操作，所有窗口都会录像，最后以视频、控件与先前运行的图片检查结果：

```json
{
  "name": "editor-typing",
  "launch": {"argv": ["python", "editor.py"]},
  "window": "My Editor",
  "agent": {"goal": "Type hello into the editor and press Enter", "backend": "anthropic", "max_steps": 15},
  "checks": {"controls_contain": ["hello"]}
}
```

| `backend` | 询问的程序 | 需要 |
|---|---|---|
| `anthropic` | `claude -p` | 已登录的 Claude Code |
| `openai` | `codex exec` | 已登录的 Codex |
| `google` | `agy -p` | 已登录的 Antigravity CLI |

`"via": "api"` 会改用 API 密钥。得到满意的运行结果后，可以把它记录下来，之后不需要模型就能重复运行。
[后台桌面章节](../../source/Zh/doc/background_desktop/background_desktop_doc.rst)说明做法，以及哪些程序可以截图。

能修改的程序可以自己说出状态，脚本就等这个状态，不必看画面。在程序里调用 `publish_state({"saved": True})`，
再等待它：

```json
["AC_background_desktop_state", {"session": "notes-test", "expect": {"saved": true}}]
```

同一个程序也可以接受指令。它用 `ControlSpec` 声明哪些字段可以写入、范围是多少，再用 `read_control` 读取符合的指令；
程序的内存不会被改动。每条指令都有一个 `revision`，程序公开自己最后套用的 `revision`，就等于回复了那条指令：

```json
["AC_background_desktop_control", {"session": "notes-test", "fields": {"zoom": 150}}]
```

也可以同时运行好几个程序，每个都是一个受管任务，各自在自己的隐藏桌面上：
见 [Programs on hidden desktops](../../AGENT_TASKS.md#programs-on-hidden-desktops-background_desktop)。
程序会公开状态时，任务可以执行具名步骤，并以程序自己说的状态确认完成：
见 [Steps](../../AGENT_TASKS.md#steps-in-a-program-that-publishes-its-state)。

无法修改的程序，只要知道它把值放在哪里，在 Windows 上仍然读得到：把位置写成一个
[程序探针](../../source/Zh/doc/background_desktop/background_desktop_doc.rst)，再用 `probe` 给出它的名称。

## 从其他程序控制 AutoControl

以下每一种默认都只接受这台电脑的连接，除非你指定其他地址；而且每一种都需要令牌。

### REST

```bash
je_auto_control start-rest --port 9939
```

启动时会显示存放令牌的文件。只有你能读取这个文件，服务器停止后就会删除。

```bash
TOKEN=$(cat ~/.je_auto_control/rest_server_9939.token)
curl -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
     -d '{"actions": [["AC_write", {"write_string": "hello"}]]}' http://127.0.0.1:9939/execute
```

也可以用 `--token` 或 `AC_TOKEN` 自己指定令牌。在浏览器中，`/dashboard` 显示服务器的状态，`/docs` 列出所有端点。

### TCP

```bash
je_auto_control start-server --port 9938
```

```python
import je_auto_control as ac

print(ac.send_socket_command([["AC_screen_size"]], port=9938))
ac.send_socket_command("quit_server", port=9938)
```

`send_socket_command` 会自己读取令牌文件。用其他语言编写的客户端要先发送 `AUTH <token>`，等到 `AUTH_OK` 后，再发送 JSON 流程与换行，
然后逐行读取，直到 `Return_Data_Over_JE` 为止。每个步骤回复一个结果；结果本身含有换行时会占用多行。请看
[Socket 章节](../../source/Zh/doc/socket_driver/socket_driver_doc.rst)。

### 通过 HTTP 的 MCP

```python
import je_auto_control as ac

server = ac.start_mcp_http_server(port=9940, auth_token="a long random token")
```

给无法自己启动程序的代理使用。这个 Python 程序运行期间，服务器才会工作。

## 决定谁可以做什么

只有一个令牌时，拿到它的人什么都能做。可以改为给每个人自己的令牌：

```bash
je_auto_control users --users users.json add alice --role operator
JE_AUTOCONTROL_RBAC_USERS=users.json je_auto_control start-rest
```

| 角色 | 可以 |
|---|---|
| `viewer` | 查看屏幕 |
| `operator` | 另外可以读取数据与操作 |
| `admin` | 另外可以管理用户与服务器、读取审计记录与签名流程 |

新用户的令牌只会显示一次。这适用于 REST、TCP 与通过 HTTP 的 MCP，启用后共用的令牌就不能使用。调度、触发器与宏沿用创建者的权限，
创建者仍具有该权限时才会运行。

## 设置更多限制

| 要做的事 | 使用 |
|---|---|
| 允许流程加载某个 Python 包 | `--allow-package NAME` 或 `JE_AUTOCONTROL_ALLOWED_PACKAGES`；默认全部不允许 |
| 把代理限制在特定文件夹 | `JE_AUTOCONTROL_MCP_PATH_ROOTS` |
| 代理要造成改变前先询问 | `JE_AUTOCONTROL_MCP_CONFIRM_DESTRUCTIVE=1` |
| 记录代理做过的事 | `JE_AUTOCONTROL_MCP_AUDIT=calls.jsonl` |
| 只运行你签名过的流程 | `JE_AUTOCONTROL_REQUIRE_SIGNED_ACTIONS=1`，并提供公钥 |

完整列表请看[设置](setup.md#设置)；报告安全问题的方式请看 [SECURITY.md](../../../SECURITY.md)。

## 远程桌面

一台电脑分享屏幕，另一台查看并控制它：

```python
# 被控制的电脑
import je_auto_control as ac

host = ac.RemoteDesktopHost(token="a long random token", bind="0.0.0.0", port=9950)
host.start()
```

```python
# 另一台电脑
from pathlib import Path
import je_auto_control as ac

viewer = ac.RemoteDesktopViewer(host="192.168.1.20", port=9950, token="a long random token",
                                on_frame=Path("screen.jpg").write_bytes)
viewer.connect()
viewer.send_input({"action": "mouse_move", "x": 100, "y": 200})
viewer.disconnect()
```

`0.0.0.0` 让其他电脑可以连接。令牌本身不会发送，但除非传入 `ssl_context`，画面与输入并未加密。`ip_allowlist` 限制谁可以连接，
`totp_secret` 会另外要求一次性验证码。文件、剪贴板与声音也能分享。

窗口的“远程桌面”页不需要写代码就能做到同样的事。安装 `[webrtc]` 后，也可以跨路由器连接，并分享 USB 设备。

## pytest、BDD 与编辑器

- **pytest** 会自动找到 AutoControl 的插件。`autocontrol` fixture 就是这个库；标记为 `@pytest.mark.autocontrol` 的测试失败时，
  会在 `autocontrol_screenshots` 留下截图。`pytest-bdd` 与 `behave` 的步骤请看
  [`26_pytest_plugin_and_bdd.py`](../../../examples/26_pytest_plugin_and_bdd.py)。
- **编辑器**可以通过[语言服务器](../../../autocontrol-lsp/README.md)补全与检查 JSON 文件中的 `AC_*` 命令。
- **浏览器**：只需要操作网页时，[WebRunner](https://github.com/Jeffrey-Automations/WebRunner) 是更合适的工具。`AC_open_path` 与
  受管理的浏览器都使用它。
