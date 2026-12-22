# AutoControl

[English](../README.md) | [繁體中文](README_zh-TW.md) | [简体中文](README_zh-CN.md)

AutoControl（`je_auto_control`）用人的方式操作电脑：移动鼠标、打字、看屏幕，并找到该点的东西。你可以用 Python、
不需要写程序的 JSON 文件、桌面窗口，或通过 AI 代理来操作它。它可以在 Windows、macOS、Linux 与 BSD 上运行，也能控制
Android 与 iOS 设备。

## 可以做什么

- **自动操作没有 API 的程序。** 点击、打字、拖动、使用快捷键与剪贴板，以及排列窗口。
- **用四种方式找到屏幕上的东西：** 图片、显示的文字（OCR）、程序给按钮取的名称（无障碍功能），或“绿色的提交按钮”这样的描述（视觉模型）。
- **流程写一次，到处运行。** 同一个 JSON 文件可以从命令行、窗口、定时任务、快捷键、触发条件或服务器运行，并能使用变量、循环、重试、检查与报告。
- **在后台工作。** 在 Windows，以及装有 Xvfb 的 Linux 上，程序可以在专属的桌面运行，不会抢走你的鼠标或键盘。
- **让 AI 代理使用电脑**，通过内置的 MCP 服务器。
- **使用另一台电脑**，通过可传文件的远程桌面。

如果要自动化的全是网页，Playwright 或 Selenium 这类浏览器工具更合适。

## 安装

需要 Python 3.11 或更新版本。

```bash
python -m pip install je_auto_control            # 除窗口以外的全部功能
python -m pip install "je_auto_control[gui]"     # 包含窗口
```

在 Linux 上请先安装构建工具：`sudo apt-get install cmake libssl-dev`。macOS 第一次使用时会要求你允许“辅助功能”与“屏幕录制”。
[安装与配置](../docs/guides/zh-CN/setup.md)说明每个平台与其他可选功能。

确认可以使用。以下命令只会读取屏幕大小：

```bash
python -c "import je_auto_control as ac; print(ac.screen_size())"
```

## 第一个程序

```python
import je_auto_control as ac

ac.set_mouse_position(500, 300)
ac.click_mouse("mouse_left")
ac.write("Hello from AutoControl")
ac.hotkey(["ctrl", "s"])               # macOS 请用 ["command", "s"]
ac.screenshot("after.png")
```

窗口一移动，固定的坐标就会失效，所以改用查找的方式：

```python
ac.locate_and_click("save.png", "mouse_left", detect_threshold=0.9)   # 按钮的图片
ac.click_accessibility_element(name="Save")                           # 按钮本身的名称
ac.click_text("Save")                                                 # 按钮上的文字（需要 OCR 引擎）
ac.click_by_description("the blue Save button")                       # 描述（需要视觉模型）
```

## 第一个不写 Python 的流程

存成 `hello.json`：

```json
[
  ["AC_sleep", {"seconds": 3}],
  ["AC_write", {"write_string": "Hello ${who}"}],
  ["AC_hotkey", {"key_code_list": ["enter"]}]
]
```

先检查、看它会做什么，再运行。运行后你有三秒可以点进文本编辑器：

```bash
je_auto_control validate hello.json
je_auto_control run hello.json --var who=world --dry-run
je_auto_control run hello.json --var who=world
```

`je_auto_control list-commands` 列出文件可用的所有命令；`je_auto_control record out.json` 把你的操作录成文件。
接下来请看[使用 AutoControl](../docs/guides/zh-CN/usage.md)。

## 窗口

```bash
python -c "import je_auto_control; je_auto_control.start_autocontrol_gui()"
```

可以录下你的操作、在脚本编辑器里修改步骤，再运行或定时运行。首页说明从哪里开始，并按用途列出所有功能。按 Ctrl+K 可找到任何功能或命令，
按 Ctrl+4 可停止正在运行的工作。窗口支持英文、繁体中文、简体中文与日文。其余说明请看[桌面窗口](../docs/source/Zh/doc/gui/gui_doc.rst)（繁体中文）。

## AI 代理

`je_auto_control_mcp` 是 MCP 服务器，可用于 Claude Code、Claude Desktop、Codex 与其他 MCP 客户端。把它加进客户端的配置：

```json
{"mcpServers": {"autocontrol": {"command": "je_auto_control_mcp", "args": ["--read-only"]}}}
```

加上 `--read-only` 时，代理可以查找并读取屏幕上的东西，但不能点击、打字或截图。要让它实际操作时再去掉。
[MCP 服务器手册](../docs/source/Zh/doc/mcp_server/mcp_server_doc.rst)（繁体中文）有各客户端的配置步骤，
[AutoControl for AI agents](../AI.md)（英文）说明代理该如何使用它，
[代理与集成](../docs/guides/zh-CN/integrations.md)则介绍 REST 与 socket 服务器及远程桌面。

## 平台

| 平台 | 输入与屏幕 | 录制 | 窗口管理 | 注意事项 |
|---|:---:|:---:|:---:|---|
| Windows 10、11（x64、ARM64） | 可 | 可 | 可 | 后台桌面也能显示用 GPU 绘图的程序。 |
| macOS 10.15 或更新版本 | 可 | 可 | 可 | 需要“辅助功能”与“屏幕录制”权限。 |
| Linux，X11 | 可 | 可 | 可 | 无障碍功能经由 AT-SPI2。 |
| Linux，Wayland | 可 | 需另外启用 | 否 | Wayland 会先询问才允许输入，也不让程序管理彼此的窗口。 |
| FreeBSD、OpenBSD、NetBSD | 可 | 可 | 可 | 图片与 OCR 需要从 ports 安装 Pillow 与 OpenCV。 |
| Android、iOS | 可 | 否 | 否 | 实验性功能，经由 ADB 与 WebDriverAgent。 |

[功能支持表](../docs/CAPABILITY_MATRIX.md)（英文）列出每项功能在各平台是否测试过，以及测试方式。

## 默认安全

- 服务器只接受本机连接（`127.0.0.1`），除非你指定其他地址。
- Socket 服务器会要求令牌。角色、只读模式、允许的文件夹与动作文件签名都可以另外启用。
- 从密码库取出的值会在日志、报告与错误信息中隐藏。
- 动作文件就是程序。运行别人给的文件前，请先读过内容。

[安装与配置](../docs/guides/zh-CN/setup.md)列出所有设置。

## 文档

| 阅读 | 内容 |
|---|---|
| [安装与配置](../docs/guides/zh-CN/setup.md) | 在各平台安装、加入可选功能、更改设置 |
| [使用 AutoControl](../docs/guides/zh-CN/usage.md) | 查找屏幕上的东西、编写流程、处理错误、使用命令行 |
| [代理与集成](../docs/guides/zh-CN/integrations.md) | 连接 AI 代理、服务器与远程桌面 |
| [示例](../examples/README.md)（英文） | 从可以运行的程序开始 |
| [所有文档](../docs/README.md)（英文） | 完整手册、API 参考与各项约定 |
| [变更日志](../CHANGELOG.md)（英文） | 各版本之间的差异 |

在线手册：[autocontrol.readthedocs.io](https://autocontrol.readthedocs.io/en/latest/)。

## 参与开发

[开发](../docs/guides/zh-CN/development.md)说明如何设置项目与运行检查，[architecture_explore.md](../architecture_explore.md)
说明每个模块的用途，未完成的工作在 [Progress.md](../Progress.md)。

源代码在 [GitHub](https://github.com/Jeffrey-Automations/AutoControlGUI)，软件包在
[PyPI](https://pypi.org/project/je_auto_control/)。

## 许可

[MIT](../LICENSE) © JE-Chen。[Third_Party_License.md](../Third_Party_License.md) 列出所使用组件的许可。
