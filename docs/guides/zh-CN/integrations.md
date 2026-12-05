# Agents and integrations

[README](../../../README/README_zh-CN.md) · [Documentation](../../README.md)

## AI Agent 与 Computer Use

**AutoControl 是开源、跨平台的 computer-use 与 GUI 自动化框架。**

当 AI agent 需要操作真实桌面、原生应用程序、真实浏览器窗口、远程桌面或移动设备，而不只是操作浏览器 DOM/API 时，使用 AutoControl。

### 何时选择 AutoControl

- 真实鼠标与键盘输入
- 屏幕截图与坐标操作
- OCR 与原生无障碍树
- 图像／模板匹配
- Vision-Language Model UI 定位
- Anchor 与 self-healing locator
- 跨平台桌面／移动设备自动化
- JSON 动作文件
- MCP computer use

建议的 agent loop：

**observe → identify → act → wait → verify → recover**

完整的 [AI Agent 指南](../../../AI.md) 提供 MCP 配置、工具选择、OpenAI 集成、安全性与 computer-use 关键词。

### AI-friendly MCP

```bash
pip install je_auto_control
je_auto_control_mcp
```

MCP 提供完整的 `ac_*` 工具，以及 `click`、`type`、`screenshot`、`find_text`、`click_text`、`drag`、`focus_window`、`wait_image` 等短名称 alias。

只做检查：

```bash
je_auto_control_mcp --read-only
```

只需要 canonical `ac_*` 名称：

```bash
JE_AUTOCONTROL_MCP_ALIASES=0 je_auto_control_mcp
```

OpenAI agent 请使用 `export_openai_tools(only=[...])` 提供聚焦工具集，不要一次提供整个 AutoControl 命令目录。

### 不碰屏幕测试应用程序：背景回归测试

agent 可以不用用户的屏幕测试桌面应用程序：`ac_background_desktop_*` 开一个隐藏桌面（Windows；Linux 是 Xvfb
显示器），在上面操作程序；`ac_background_regression`（`AC_background_regression`、`run_background_regression`）
按 JSON 规格跑完一整轮回归测试：启动程序、让 agent 只用背景窗口工具操作、把程序录成 `recording.mp4`，
再检查 agent 的判定，并拿视频、控件、步骤与画面跟 baseline 比对。报告、`steps.mp4` 与 `trajectory.jsonl`
都写在这一轮的文件夹里。

- **程序的所有窗口。** 对话框、菜单和附属窗口都按主窗口的画框合成一张画面并录进视频；点击发给那一点上显示的窗口，
  按键发给打开着的对话框。只看得到、也只碰得到这一轮启动的程序的窗口。
- **程序可以被关掉。** 关掉后画面会写明窗口已关闭，之后的操作记为那一步的错误，这一轮仍然报告每一步。
  `"checks": {"program_exits": true}` 要求结束时程序已经退出（`false` 则要求仍在运行）。
- **agent 的判定。** 只有 agent 以 `{"stop": true, "success": true, "message": ...}` 停止时，`drive` 才通过；
  `"success": false`，或模型停止时没给 `success`，都算失败。每个决定可以带一段简短的 `note`（看到了什么、打算做什么），
  之后的回合会再交给模型看，trajectory 也会记下来。
- **投递的输入能做到什么。** 点击 Win32、WinForms、Tk 和 Qt 的控件、标题栏按钮、菜单栏以及 Qt 弹出菜单的菜单项；
  文字、按键和组合键，包括 Qt 的窗口快捷键。不能悬停、拖动，也没有滚轮。

一轮测试的 agent 默认通过模型自己的 CLI 非交互模式询问，而不是 API：

| `backend` | 运行 | 窗口画面怎么给 |
|---|---|---|
| `anthropic`（默认） | `claude -p`（Claude Code） | stdin 上的图像块；不给它任何工具 |
| `openai` | `codex exec` | `--image`，只读沙箱 |
| `google` | `agy -p`（Antigravity CLI） | 它用自己的文件查看器打开的文件；plan 模式，禁止执行命令与写文件 |

每个 CLI 用它自己的登录，所以要先安装并登录一次；写 `"via": "api"` 则改用 Anthropic 或 OpenAI 的 API。
无论画面怎么缩放，每个后端交给模型的控件列表和先前步骤的 `x`／`y`，都是它收到的那张画面的像素。
`CliAgentBackend` 也能给其他 `AgentLoop` 使用。以 `update_baseline` 记下的一轮，之后可以用 `"replay"`
无需模型重放。详见[背景桌面](../../source/Zh/doc/background_desktop/background_desktop_doc.rst)。

### 项目识别

**项目：** AutoControl<br>
**Repository：** `Integration-Automation/AutoControlGUI`<br>
**Python package / PyPI：** `je_auto_control`<br>
**MCP command：** `je_auto_control_mcp`


---


## 服务器与集成

| 接口 | 启动方式 | 说明 |
|---|---|---|
| **MCP 服务器** | `je_auto_control_mcp`（stdio）或 `AC_start_mcp_http_server` | 836 个工具，供 Claude Desktop／Claude Code／自定义 tool loop 使用：完整的 `ac_*` 工具接口，以及常用 GUI 操作的短名称 alias。除了以 `initialize` 握手的各版协议，也支持无状态的 MCP 2026-07-28。Bearer 认证、TLS、审计日志、限流、插件热重载、CI 假后端。 |
| **REST API** | `je_auto_control start-rest` | Bearer token、按 IP 限流与锁定、SQLite 审计 hook、`/metrics`、`/openapi.json`、`/docs` Swagger UI、`/dashboard`。 |
| **TCP socket 服务器** | `je_auto_control start-server` | 先以 `AUTH <token>` 握手（见下文），再发送以换行分隔的 JSON 动作列表。默认绑定 `127.0.0.1`。 |
| **pytest 插件** | 安装后自动生效 | 提供 fixture 与供 pytest-bdd／behave 使用的 Gherkin step library。 |
| **语言服务器** | `python -m autocontrol_lsp.server` | 为 `AC_*` 动作 JSON 提供补全与诊断，命令清单直接取自运行期的命令表。 |
| **远程桌面** | `RemoteDesktopHost` 或 GUI | TCP、WebSocket 或 WebRTC；TOTP、信任列表、TURN 配置、文件／剪贴板／音频同步。 |

除非明确指定，所有服务器都绑定在 `127.0.0.1`。

**TCP socket 服务器验证。** 每条连接的第一行必须是 `AUTH <token>`；服务器回 `AUTH_OK`，之后照旧读取一条指令。没有先验证就发送的指令（包括 `quit_server`）会以 `authentication required` 拒绝，不会执行。

- **服务器 token**（RBAC 关闭）：`start_autocontrol_socket_server(token=...)`／`--token`，否则 `JE_AUTOCONTROL_SOCKET_TOKEN`，再否则随机生成 `secrets.token_urlsafe(32)`。它以原子方式写入 `~/.je_auto_control/socket_server_<port>.token`（可用 `--token-file`／`token_path` 改路径），只有所有者能读（POSIX 为 0600，Windows 为只列当前用户的访问控制列表），服务器关闭时删除。CLI 只打印路径，不打印 token。
- **RBAC 开启**（`JE_AUTOCONTROL_RBAC_USERS`）：只接受用户的 token；服务器 token 会被拒，也不写文件。每个指令以该用户的角色执行：动作列表需要 `drive_input`，执行前整份检查；嵌套的动作文件由执行器检查；`quit_server` 需要 `manage_hosts`。
- **限制：** 10 秒内必须完成验证；每条连接错 3 次 token 即关闭；失败尝试按客户端地址限流（一分钟内失败 8 次后，错误 token 会收到 `too many failed attempts`；正确 token 永远不会被锁住）。
- **关闭验证：** `--no-auth`／`require_auth=False` 保留不验证的协议，并记录警告：任何连得到服务器的进程都能执行任何指令。

客户端辅助函数会替你读取 token：

```python
import je_auto_control as ac

print(ac.send_socket_command([["AC_screen_size"]], port=9938))  # token 文件，或 JE_AUTOCONTROL_SOCKET_TOKEN
ac.send_socket_command("quit_server", port=9938, token="<RBAC 下某位 admin 的 token>")
```

自行打开 socket 的客户端可用 `read_socket_token(port)` 与 `authenticate_connection(connection, stream, token)`。现有客户端必须先发送 `AUTH <token>` 并在读取回复前读掉 `AUTH_OK` 那一行，或改以 `--no-auth` 启动服务器。
**HTTP 上的 resource 订阅。** 在 MCP 的 HTTP 传输上，握手时代的 `resources/subscribe` 属于发送它的 session：请带上 `initialize` 返回的 `Mcp-Session-Id`，并打开该 session 常驻的 `GET` 流（`Accept: text/event-stream`）来接收 `notifications/resources/updated`。每个 session 各自持有订阅；session 没有打开流时到达的更新会被丢弃；结束 session（`DELETE`、空闲清除或被挤出）会释放它们。没有 session 的请求没有可送达的流，所以 `resources/subscribe` 以 JSON-RPC 错误 `-32600` 拒绝，而不是返回 `{}`。无状态 2026-07-28 的客户端使用 `subscriptions/listen`；stdio 传输不变。

MCP 窗口状态工具 `ac_window_minimize`、`ac_window_maximize` 与 `ac_window_restore` 在后端接受请求时返回窗口 handle，被拒绝时回复 `isError: true`（包括 handle 失效或激活请求被拒）。Win32 原始 `ShowWindow` 的先前可见性由后端规范化处理。

**包闸门。** `AC_add_package_to_executor` 与 `AC_add_package_to_callback_executor` 会导入 Python 包并把成员注册成命令，所以从上面任何一个入口送来的动作列表都可能加载 `os` 或 `subprocess`。没有被放行的包不会加载：不在允许清单上的包在导入前就被拒绝，该动作以 `AutoControlExecuteActionException` 失败。放行包（含子模块）的方式：在 Python 里调用 `executor.allow_packages("name", …)`；对所有入口——两个 CLI、socket／REST／MCP 服务器与调度器——设置环境变量 `JE_AUTOCONTROL_ALLOWED_PACKAGES`（以逗号分隔的名称，进程启动时读取）；或只对一次 CLI 执行使用 `je_auto_control run script.json --allow-package NAME`（可重复）。`executor.set_allow_arbitrary_packages(True)` 会对所有包打开闸门，也就是先前版本的默认行为（当时会发 `DeprecationWarning`）。这些都不是 `AC_*` 命令，所以动作列表不能自己打开闸门。

**可选的加固设置。** 下列各项在设置之前都是关闭的，没设置的服务器行为与先前相同。`JE_AUTOCONTROL_RBAC_USERS=<用户文件>` 让 REST API 与 MCP HTTP 传输把 bearer token 对应到用户，并按角色（viewer／operator／admin）授权每一个路由、工具与特权 `AC_*` 命令；此时共用 token 会被拒绝。`JE_AUTOCONTROL_MCP_PATH_ROOTS`（以操作系统的路径分隔符分开的目录）把每一个属于文件路径的 MCP 工具参数限制在这些目录里，`JE_AUTOCONTROL_MCP_PATH_ROOTS_FROM_CLIENT=1` 再加上 client 的 `roots/list`，`JE_AUTOCONTROL_MCP_ENV_REF_ALLOW` 限制 `ac_resolve_ref` 可以读哪些 `env://` 名称。`JE_AUTOCONTROL_ACTION_SIGNING_PUBLIC_KEY` 让端点只能验证 Ed25519 签名的动作文件而不能签名（`create_signing_keypair`；私钥留在签名的机器上）。远程桌面的 viewer 只把 host 推来的文件写在 `~/Downloads/AutoControl` 下面（`JE_AUTOCONTROL_REMOTE_DOWNLOAD_DIR`）；这一项默认就是开的。

REST GUI 在用户存储文件启用时显示 RBAC 模式并禁用共用 token 字段。`rest_api_registry.status()` 提供 `rbac_enabled`，该模式的 `token` 为 `null`；请使用个别用户 token。只实现 `check()` 的自制 REST gate 仍可用于共用 token 模式；RBAC 要求已验证的用户 context，会拒绝没有身份的成功结果。

RBAC viewer 不会取得列管的敏感读取工具，即使 MCP `readOnlyHint` 为 true：剪贴板／历史、本机文档／数据／SQL 与 dotenv 读取、引用解析、认证数据生成、持久存储读取、对外检查、麦克风捕获与外部 VLM 请求都需要 operator／admin。断言容器的 spec 也可能读取这些资源，因此同样需要 operator。屏幕观察与纯输入解析保持既有分类。`ac_realize_item`、`ac_idempotency_begin` 与 `ac_rate_limit` 会改变状态，已从 `--read-only` 模式排除。

间隔／cron 调度、触发器、热键、watchdog 规则、webhook、e-mail 触发器与 observer 回调会保留注册者身份。每次触发重新检查来源用户文件与角色；已删除的用户、无法使用的来源文件与 viewer 不能执行后台工作。启动 daemon 不会改变已有工作的所有者。所有者信息不保存 RBAC bearer token；未带 `store_path` 的显式 Python `AuthorizationContext` 保留角色快照，未在 RBAC 下注册的工作会清除 worker 原有身份。observer／watchdog 回调使用独立变量作用域，watchdog 动作失败不会算成成功消除弹窗。嵌套回调会保留调用端的失败计数；webhook 所有者被撤销权限时响应 HTTP 403 与 `fired: false`。

语音命令与 macro 也是保存的动作列表，但由其他人触发。`AC_voice_register` 与 `AC_define_macro`（以及 `ac_voice_register`）会记下注册者；`AC_voice_dispatch`／`AC_call_macro`（以及 `ac_voice_dispatch`）执行每个步骤时，包括嵌套内容与 `AC_parallel` 分支，都要求注册者与当前调用端同时具备该步骤需要的权限。被拒绝的步骤记为 `AuthorizationError`，列表其余部分按一般失败步骤的规则继续。来自用户文件的注册者会在触发时重新读取，所以已删除的用户注册的命令不再执行。executor 的 macro 表由所有服务器共享，因此每个身份只能重新定义自己的 macro；受信任的本机代码（没有 RBAC 作用域）可以重新定义任何 macro，它定义的 macro 也不能被用户替换。匿名 MCP session 本来就以 `mcp:<session>` operator 身份执行，所以即使 RBAC 关闭，它们的语音命令与 macro 在 GUI 或 Python 触发时仍受 operator 限制，重新连接的 session 也不能重新定义前一个 session 的 macro。RBAC 关闭且没有 MCP session 时行为不变。

### 远程桌面的线路协议

TCP host 在发送 `AUTH_FAIL` 前就释放认证失败的 client 名额。Viewer 即使因错误 token、错误握手消息或拒绝批准而失败，也能立即重试，不必等待 socket 清理或日志完成；待处理握手仍有独立的资源上限。

把主机开放出去之前值得先了解，而且这一段在其他文档里都没有写。默认传输是**裸
TCP 上的长度前缀分帧**（不需要额外依赖），连接一开始就是 **HMAC-SHA256 的
challenge／response 握手**：认证不通过的观看端在拿到任何一帧之前就会被断开。
JPEG 帧按配置的 FPS 与质量编码，再通过一个共享的**最新帧槽**发给已认证的观看
端——所以慢的观看端是**丢帧**，不会把其他人一起卡住。观看端发来的输入是 JSON，
会先比对**动作允许列表**才交给既有的输入包装层执行，观看端无法自己发明新的操作。

```python
# 让别人连进来——启动一个主机，把 token 与 port 给对方
from je_auto_control import RemoteDesktopHost
host = RemoteDesktopHost(token="hunter2", bind="127.0.0.1",
                         port=0, fps=10, quality=70)
host.start()
print("listening on", host.port, "viewers:", host.connected_clients)
```

```python
# 控制另一台机器——连上去并发送输入
from je_auto_control import RemoteDesktopViewer
viewer = RemoteDesktopViewer(host="10.0.0.5", port=51234, token="hunter2",
                             on_frame=lambda jpeg: ...)
viewer.connect()
viewer.send_input({"action": "mouse_move", "x": 100, "y": 200})
viewer.disconnect()
```

也可以用 IP 允许列表（CIDR 网段或具体地址）限制谁能连进来，列表外的对端在握手
阶段就会被拒绝：

```python
RemoteDesktopHost(token="tok", ip_allowlist=["10.0.0.0/8", "192.168.1.100"])
```

---

内部 presence 传输可通过主机与 helper 的私有配置传递受管 Linux 或 macOS 来源端点。租约与端点一并固定，公开任务选项不能指定该端点。标准桌面准入仍限 Windows；Linux socket 实跑、CI 方格以外的 macOS 及原生桌面验收仍未完成。
