# AutoControl

[English](../README.md) | [繁體中文](README_zh-TW.md) | [简体中文](README_zh-CN.md)

**AutoControl**（`je_auto_control`）是一个跨平台的 Python 桌面应用程序自动化框架。你可以通过 Python、声明式 JSON 动作文件、桌面 GUI，或经由 MCP 连接 AI Agent，来控制鼠标和键盘、截取屏幕，并使用图像匹配、OCR、无障碍树或视觉模型定位界面元素。

---

## 快速开始

**环境要求：** Python 3.11 或更高版本。

### 1. 安装核心包

```bash
python -m pip install je_auto_control
```

先读取屏幕分辨率以确认安装成功（该示例不会发送任何鼠标或键盘输入）：

```python
import je_auto_control as ac

print(ac.screen_size())
```

### 2. 运行 JSON 动作文件

将自动化流程保存为 `flow.json`：

```json
[
  ["AC_set_var", {"name": "greeting", "value": "Hello AutoControl"}],
  ["AC_click_text", {"text": "Search"}],
  ["AC_write", {"write_string": "${greeting}"}],
  ["AC_hotkey", {"key_code_list": ["enter"]}]
]
```

从命令行运行（或加上 `--dry-run` 先安全预览步骤）：

```bash
je_auto_control run flow.json --dry-run
je_auto_control run flow.json
```

### 3. 启动可选桌面 GUI

仅 `import je_auto_control` 完全不会加载 Qt，保持无头（headless）运行。需要可视化界面时，请安装 `[gui]` 可选依赖：

```bash
python -m pip install "je_auto_control[gui]"
python -c "import je_auto_control; je_auto_control.start_autocontrol_gui()"
```

---

## 核心功能

- **跨平台输入与窗口控制** — 通过统一 API 控制鼠标、键盘、热键、剪贴板和窗口，支持 Windows、macOS、Linux（X11 与 Wayland）、BSD、Android 与 iOS。
- **四种界面元素定位方式** — 结合 OpenCV 图像模板匹配、OCR 文字识别、系统原生无障碍树（Windows UIA、macOS Accessibility、Linux AT-SPI2）以及视觉语言模型（VLM），并支持锚点定位和自愈（Self-Healing）回退。
- **声明式 JSON 工作流与 CLI** — 支持变量、循环、分支、重试、断言、数据驱动批处理，以及 HTML / JSON / XML 报告输出。
- **AI Agent 与 MCP 集成** — 内置 stdio / HTTP MCP 服务器（`je_auto_control_mcp`）、REST API 和 TCP Socket 服务器，可直接对接 Claude Desktop、Claude Code、Codex 或自定义工具调用循环。
- **后台桌面与自动化回归测试** — 在独立的隐藏桌面或屏外区域启动并测试应用（Windows 支持隐藏／屏外桌面，Linux 支持独立 Xvfb），不移动你的光标也不抢占焦点；可由 AI CLI Agent（`claude -p`、`codex exec`、`agy -p`）驱动并录屏，再结合基线（baseline）生成回归报告。
- **桌面 GUI 与远程控制** — 提供 PySide6 工作区：启动默认进入可搜索的**首页**标签页、每页的命令显示在页面上方、一个**停止**（`Ctrl+4`）管所有正在运行的工作、可搜索命令与功能（`Ctrl+K`）、按需创建并于下次恢复的标签页、右侧可折叠的**执行详情**面板（`Ctrl+Shift+D`），并内置录制回放、Script Builder、调度器和 TCP / WebSocket / WebRTC 远程桌面。

---

## 平台支持总览

| 平台 | 输入与截图后端 | 录制 | 窗口管理 | 说明 |
|---|---|:---:|:---:|---|
| **Windows 10 / 11** | Win32（`SendInput` / 可选 Interception） | ✅ | ✅ | 完整支持；后台桌面支持 GDI、UIA、Chromium / Electron DevTools 及 GPU 内部抓帧（OpenGL / D3D9–12 / Vulkan）。详见 [Windows ARM64 说明](../docs/guides/zh-CN/setup.md#windows-arm64)。 |
| **macOS 10.15+** | pyobjc / Quartz | ✅ | ✅ | 录制基于 Quartz event tap，需要授予“辅助功能（Accessibility）”权限。 |
| **Linux (X11)** | python-Xlib（可选 `uinput`） | ✅ | ✅ | 完整支持，包含 AT-SPI2 无障碍树与 EWMH 窗口管理。 |
| **Linux (Wayland)** | 经桌面 portal 的 `libei`（独立 helper）或 `ydotool` / `wtype`；支持 `grim` / `gnome-screenshot` / `spectacle` / portal 截图 | 可选 `evdev` | ❌ | Wayland 协议本身禁止跨窗口管理。用户拒绝授权后绝不会静默回退到其他后端。 |
| **FreeBSD / OpenBSD / NetBSD** | X11 后端（`python-Xlib`） | ✅ | ✅ | 截图和图像功能需自行通过 ports 构建 Pillow / OpenCV。 |
| **Android 与 iOS** | ADB / `uiautomator2`（Android）、WebDriverAgent / `simctl`（iOS） | — | — | 实验性桥接能力；详见[移动端文档](../docs/source/Zh/doc/mobile/mobile_doc.rst)。 |

各功能的 CI 实测状态与稳定性分级请参阅[能力验证矩阵](../docs/CAPABILITY_MATRIX.md)。

---

## 安全与运维要点

AutoControl 所有服务与自动化入口默认遵循**最小权限**原则：

- **默认仅绑定本地回环** — MCP HTTP、REST 和 TCP Socket 服务器默认监听 `127.0.0.1`，除非显式配置否则不对外暴露。
- **TCP Socket 服务器强制认证** — `je_auto_control start-server`（默认端口 `9938`）要求每个连接先完成 `AUTH <token>` 握手（依次使用 `--token`、`JE_AUTOCONTROL_SOCKET_TOKEN` 或 `~/.je_auto_control/` 下仅所有者可读的令牌文件）。使用 `ac.send_socket_command(...)` 会自动读取令牌并认证；仅在可信隔离环境中使用 `--no-auth`。
- **可选 RBAC、路径限制与签名校验** — 可按需启用基于角色的访问控制（`JE_AUTOCONTROL_RBAC_USERS`）、MCP 只读模式（`--read-only`）、MCP 文件路径根目录约束（`JE_AUTOCONTROL_MCP_PATH_ROOTS`）以及 Ed25519 动作文件签名验证（`JE_AUTOCONTROL_REQUIRE_SIGNED_ACTIONS`）。
- **包加载闸门** — 动态包加载命令（`AC_add_package_to_executor`）默认拒绝未加入白名单的模块，需通过 `JE_AUTOCONTROL_ALLOWED_PACKAGES` 或 `--allow-package` 显式放行。
- **可取消任务与密钥脱敏** — MCP 工具调用、GUI 后台任务、Shell 命令、HTTP 请求及图像 / OCR / VLM 搜索均支持协作取消；`${secrets.*}` 与 `env://` 获取的值会在日志、journal 和审计记录中自动脱敏。

详细配置方法和环境变量表请参阅[AI Agent、MCP 与服务器集成](../docs/guides/zh-CN/integrations.md)和[安装、平台支持与配置](../docs/guides/zh-CN/setup.md)。

---

## 重要运行时说明

- **Windows 桌面 GUI 垃圾回收（PySide6 6.12）：** GUI 窗口打开期间会暂停自动循环 GC，改为由 GUI 主线程定时器周期回收（退出时恢复），避免工作线程触发 PySide6 6.12 的延迟销毁崩溃。纯无头脚本不受影响。
- **图像搜索异常区分：** `ImageSearchInputException` 表示输入本身不可用（如模板缺失、纯色模板或阈值非法）；`ImageNotFoundException` 仅表示搜索已正常执行但屏幕上未找到目标。两者为 `AutoControlException` 下的并列子类，互不捕获。
- **实验性功能：** 受管 Agent 任务、跨主机证据传输、进程内存 / UIA / 服务观测 fixture 以及移动端桥接属于实验性能力，其原生验收状态统一记录在 [Progress.md](../Progress.md)。

---

## 文档导航

| 文档 | 内容简介 |
|---|---|
| [安装、平台支持与配置](../docs/guides/zh-CN/setup.md) | 可选扩展、平台前置依赖、Wayland 配置、诊断工具与完整环境变量参考 |
| [Python、JSON 与命令行用法](../docs/guides/zh-CN/usage.md) | 60 秒快速上手、功能总览表、错误处理、自愈定位、配置同步与 CLI 命令参考 |
| [AI Agent、MCP 与服务器集成](../docs/guides/zh-CN/integrations.md) | AI Agent、MCP 服务器、后台回归测试、REST / TCP 服务器、RBAC 安全加固与远程桌面协议 |
| [完成验证与证据移交](../docs/guides/zh-CN/evidence.md) | 受管任务的完成证据移交、只读验证权限续期与 DAG 续跑验证契约 |
| [开发与相关资源](../docs/guides/zh-CN/development.md) | 本地开发环境配置、测试套件、类型 / Lint / Sphinx 检查与贡献规范 |
| [文档总索引](../docs/README.md) | 全部指南、Sphinx 手册、技术契约与架构文档入口 |
| [示例脚本](../examples/README.md) | 可直接运行的独立脚本，覆盖核心流程、触发器、MCP、REST 与移动端 |
| [能力验证矩阵](../docs/CAPABILITY_MATRIX.md) | 各平台验证状态与功能稳定性分级 |
| [API 生命周期](../docs/API_LIFECYCLE.md) | 语义化版本承诺、文件／通信格式版本与兼容性说明 |
| [受管 Agent 任务](../docs/AGENT_TASKS.md) | 受管任务运行时、工作流模板、技能录制、触发器与崩溃恢复完整手册 |
| [历史实现记录](../docs/guides/zh-CN/implementation-notes.md) | 历次迭代的子系统设计与深度实现备忘 |
| [项目进度](../Progress.md) | 未完成事项与待执行的原生验收清单 |

---

## 许可证

[MIT License](../LICENSE) © JE-Chen。内置与可选第三方组件的许可证请参阅 [Third_Party_License.md](../Third_Party_License.md)。
