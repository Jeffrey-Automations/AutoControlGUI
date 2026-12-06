# AI Agent、MCP 与服务器集成

[README](../../../README/README_zh-CN.md) · [文档总索引](../../README.md)

## AI Agent 与 Computer Use

**AutoControl** 是一套开源、跨平台的电脑操作（Computer-Use）与 GUI 自动化框架。当 AI Agent 需要操作真实桌面界面——包括原生软件、浏览器窗口、远程桌面或移动设备，而不仅仅是网页 DOM / API 时——即可选用 AutoControl。

稳健的 Agent 执行循环包含六个步骤：

**观察（observe）→ 定位（identify）→ 操作（act）→ 等待（wait）→ 验证（verify）→ 恢复（recover）**

另请参阅 [AI.md](../../../AI.md)，其中包含 MCP 客户端配置示例、工具挑选建议与安全指南。

### 快速启动 MCP 服务器

```bash
pip install je_auto_control
je_auto_control_mcp
```

常用启动模式：

| 模式 | 命令 | 适用场景 |
|---|---|---|
| **标准模式（stdio）** | `je_auto_control_mcp` | Claude Desktop、Claude Code 与本地 MCP 客户端。包含规范 `ac_*` 工具与短别名（`click`、`type`、`screenshot`、`find_text`、`click_text`、`drag`、`focus_window`、`wait_image`）。 |
| **只读模式** | `je_auto_control_mcp --read-only` | 仅检查类客户端；移除所有修改/破坏性工具并禁止截图落盘与 VLM 分支。 |
| **仅规范名称** | `JE_AUTOCONTROL_MCP_ALIASES=0 je_auto_control_mcp` | 仅需 `ac_*` 规范名称、不需要别名的客户端。 |
| **渐进披露模式** | `je_auto_control_mcp --tool-mode progressive` | 初始仅暴露 5 个发现控制工具（`ac_mcp_tool_search`、`ac_mcp_tool_schema`、`ac_mcp_tools_enable/disable/state`），初始列表体积减少约 99%。 |
| **静态工具集** | `je_auto_control_mcp --tool-mode static --tool-profile ac_screen_size,ac_list_windows` | 供不刷新工具列表的客户端使用固定精简工具集。 |

集成 **OpenAI Chat Completions** 时，请使用 `export_openai_tools(only=[...])` 仅导出所需工具白名单，既满足接口数量限制又遵循最小权限原则。

---

## 后台桌面与自动化回归测试

Agent 可以在完全不碰你的光标、键盘焦点和可见屏幕的前提下测试桌面应用：

- **交互式后台桌面：** `BackgroundDesktop`（`AC_background_desktop_*`、MCP `ac_background_desktop_*`、GUI **后台桌面**标签页）在 Windows 上创建隐藏桌面或屏外停放区，或在 Linux 上启动带随机 cookie 的独立 Xvfb 显示器。支持 GDI / UIA 抓图、窗口消息输入、Chromium（`chromium=True`）与 Electron（`electron=True`）DevTools 控制，以及 OpenGL / Direct3D 9–12 / Vulkan（32/64 位与 HDR）程序内部抓帧。
- **规格驱动回归测试：** `run_background_regression`（`AC_background_regression`、MCP `ac_background_regression`、GUI **后台桌面 → Actions → 从规格文件运行回归测试**）按 JSON 规格完成整轮回归测试：
  1. 在独立桌面启动待测程序，将其全部窗口（含对话框与弹出菜单）合成单张画面并录制为 `recording.mp4`。
  2. 让 Agent 仅使用绑定该桌面的后台窗口工具操作应用，每步提供画面、像素对齐的控件列表以及前几步记录的 `note`。
  3. 校验 Agent 显式判定成功（`{"stop": true, "success": true}`）、视频可播放且非空白、控件包含预期文本、步骤符合 rubric、画面与 baseline 匹配，以及可选的 `program_exits` 检查。
  4. 输出 `steps.mp4`、`trajectory.jsonl`、逐步截图、差异图与 `report.json`。首次配合 `update_baseline=true` 录下基线后，后续可用 `"replay"` 不依赖模型确定性回放。

### 默认 CLI 模型后端

回归测试默认调用已安装的模型 CLI 非交互打印模式（各自使用自身登录态；设置 `"via": "api"` 可改走 Anthropic / OpenAI API，或提供固定 `decisions` 实现无模型运行）：

| `backend` | 调用命令 | 画面传递方式 |
|---|---|---|
| `anthropic` *（默认）* | `claude -p`（Claude Code） | 通过 stdin 发送图片块，无外部工具 |
| `openai` | `codex exec` | 以 `--image` 在只读沙箱中运行 |
| `google` | `agy -p`（Antigravity CLI） | 在 plan 模式读取图片文件，禁止命令与写文件 |

详细模式对比、限制与规格示例见[后台桌面文档](../../source/Zh/doc/background_desktop/background_desktop_doc.rst)。

---

## 服务器与生态集成

所有服务器默认绑定 `127.0.0.1`，除非显式配置否则不对外监听。

| 接口 | 启动方式 | 说明 |
|---|---|---|
| **MCP 服务器** | `je_auto_control_mcp`（stdio）/ `AC_start_mcp_http_server` | 提供 836 个工具（`ac_*` 规范名与短别名），兼容握手版 MCP（`2024-11-05`–`2025-11-25`）与无状态 `2026-07-28`，支持 Bearer / RBAC 鉴权、TLS、审计日志、限流、取消、插件热加载与 CI 假后端。 |
| **REST API** | `je_auto_control start-rest` | Bearer / RBAC 鉴权、按 IP 限流与锁定、SQLite 审计、`/metrics`、`/openapi.json`、`/docs` Swagger UI 与 `/dashboard`。 |
| **TCP Socket 服务器** | `je_auto_control start-server` | 默认端口 `9938`，按行分隔 JSON 动作列表，连接须先完成 `AUTH <token>` 握手。 |
| **pytest 插件** | 安装自动注册 | 提供测试 fixture 与 `pytest-bdd` / `behave` 的 Gherkin 步骤库。 |
| **语言服务器（LSP）** | `python -m autocontrol_lsp.server` | 基于实时命令表为动作 JSON 提供 `AC_*` 补全、悬停文档与诊断。 |
| **远程桌面** | `RemoteDesktopHost` / GUI | 支持 TCP、WebSocket、WebRTC，以及 TOTP、信任列表、TURN 与文件/剪贴板/音频同步。 |

### TCP Socket 服务器认证机制

连接 `je_auto_control start-server` 时，第一行必须发送 `AUTH <token>` 并等待 `AUTH_OK` 后才能执行命令（包括 `quit_server`）：

- **服务器令牌（未开 RBAC）：** 依次读取 `--token`、`JE_AUTOCONTROL_SOCKET_TOKEN`，否则生成随机 `secrets.token_urlsafe(32)` 并以仅所有者可读权限写入 `~/.je_auto_control/socket_server_<port>.token`（可用 `--token-file` 覆盖，停止时自动删除）。
- **开启 RBAC（`JE_AUTOCONTROL_RBAC_USERS`）：** 仅接受用户个人令牌；执行动作需 `drive_input`，`quit_server` 需 `manage_hosts`。
- **防暴力破解：** 认证超时 10 秒、每连接最多尝试 3 次、按来源地址每分钟失败 8 次触发限流（有效令牌永不锁定）。
- **关闭认证：** `--no-auth` / `require_auth=False` 会记录警告并恢复无认证协议。

在 Python 中调用 `send_socket_command(...)` 会自动读取令牌并完成认证：

```python
import je_auto_control as ac

print(ac.send_socket_command([["AC_screen_size"]], port=9938))
ac.send_socket_command("quit_server", port=9938, token="<admin-token>")
```

*（独立 driver 二进制不再提交到仓库；CI 通过 Nuitka 构建并随 GitHub Release 发布，本地可用 `python autocontrol_driver/build_driver.py` 构建。）*

### MCP HTTP 关键行为

- **可取消的工具调用：** 每次 `tools/call` 均作为可停止的 `mcp-…` 运行。收到 `notifications/cancelled`（返回 `-32800`）或 `ac_stop_execution` 时，会中止后续动作列表、唤醒轮询与手势延迟、终止 `ac_shell` 进程树、关闭在途 HTTP socket，并停止等待耗时的图像 / OCR / VLM / 无障碍树扫描。
- **HTTP 资源订阅：** `resources/subscribe` 绑定发起方的 `Mcp-Session-Id`，通过该会话常驻的 `GET` SSE 流推送 `notifications/resources/updated`（无流打开时丢弃，无会话返回 `-32600`）。无状态 `2026-07-28` 客户端改用 `subscriptions/listen`。
- **窗口状态工具：** `ac_window_minimize`、`ac_window_maximize` 与 `ac_window_restore` 接受时返回窗口句柄，后端拒绝时返回 `isError: true`。

---

## 安全与权限加固

| 机制 | 启用方式 | 保护范围 |
|---|---|---|
| **包加载闸门** | 默认开启；通过 `JE_AUTOCONTROL_ALLOWED_PACKAGES`、`--allow-package` 或 `executor.allow_packages(...)` 放行 | 禁止 `AC_add_package_to_executor` / `AC_add_package_to_callback_executor` 导入未批准的 Python 包。 |
| **RBAC 角色控制** | `JE_AUTOCONTROL_RBAC_USERS=<store.json>` | 在 REST、MCP HTTP 与 TCP Socket 用个人令牌区分 `viewer` / `operator` / `admin`。`viewer` 仅具 `read_screen`；文件、任务、诊断、USB、剪贴板、历史与 VLM 需 `read_data` 或 `drive_input`。 |
| **路径与环境变量约束** | `JE_AUTOCONTROL_MCP_PATH_ROOTS`、`JE_AUTOCONTROL_MCP_PATH_ROOTS_FROM_CLIENT=1`、`JE_AUTOCONTROL_MCP_ENV_REF_ALLOW` | 将 MCP 文件路径参数限制在批准目录内，并限制 `ac_resolve_ref` 可读的 `env://` 变量名。 |
| **动作文件签名验证** | `JE_AUTOCONTROL_REQUIRE_SIGNED_ACTIONS=1` + `JE_AUTOCONTROL_ACTION_SIGNING_PUBLIC_KEY` | 执行动作文件前验证 Ed25519 签名侧文件（私钥仅留在签名机）。 |
| **存储动作双重鉴权** | RBAC / MCP 下自动生效 | 调度任务、触发器、Webhook、语音命令（`AC_voice_register`）与宏（`AC_define_macro`）保留注册者身份；执行时每步必须**注册者与调用方同时有权限**，且仅所有者可重定义宏。 |
| **远程下载目录约束** | 默认开启（`JE_AUTOCONTROL_REMOTE_DOWNLOAD_DIR`） | 将远程桌面主机推送的文件限制保存到 `~/Downloads/AutoControl`。 |

---

## 远程桌面传输协议

默认 TCP 传输使用长度前缀帧、零额外依赖：

1. **认证：** 以 **HMAC-SHA256 挑战/响应**握手开场，支持 CIDR / IP 白名单。握手中的连接单独限额（`max_pending_handshakes=8`、`auth_timeout=10 s`），不占用 `max_clients` 查看端名额。
2. **视频流：** JPEG 帧（或 H.264，落后查看端每秒最多请求一次关键帧以跳过丢失的参考帧）经共享“最新帧槽”分发，慢客户端仅丢帧而不拖慢其他连接。
3. **输入白名单：** 查看端 JSON 输入经严格动作白名单校验后才送入输入层。

```python
# 主机端（被控端）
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
print("监听端口：", host.port, "已连接查看端：", host.connected_clients)
```

```python
# 查看端（控制端）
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

## 项目标识信息

- **项目名称：** AutoControl
- **代码仓库：** `Integration-Automation/AutoControlGUI`
- **Python 包 / PyPI：** `je_auto_control`
- **MCP 命令：** `je_auto_control_mcp`
