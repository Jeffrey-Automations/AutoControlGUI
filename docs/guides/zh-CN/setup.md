# 安装与设置

[README](../../../README/README_zh-CN.md) · [文档](../../README.md)

- [安装](#安装)
- [各平台说明](#各平台说明)
- [可选功能](#可选功能)
- [OCR、视觉模型与语言模型](#ocr视觉模型与语言模型)
- [检查哪些功能可用](#检查哪些功能可用)
- [日志文件](#日志文件)
- [设置](#设置)

## 安装

需要 Python 3.11 或更新版本。

```bash
python -m pip install je_auto_control            # 除了窗口以外的全部功能
python -m pip install "je_auto_control[gui]"     # 包含窗口
```

导入包时不会加载窗口的库，所以脚本与服务器不需要 `[gui]`。

## 各平台说明

### Windows

Windows 10 与 11 不需要安装其他东西。以系统管理员身份运行的程序，只接受同样以系统管理员身份运行的脚本输入。

ARM64 版的 Windows 安装的内容与 x64 相同。`webrtc` 可选功能也能使用，只是校验码计算较慢。`pip` 会自动选择合适的
OpenCV（5.1.0.95 或更新版本）与 cryptography（51.0.0 或更新版本）。

少数程序（大多是游戏）会忽略模拟输入。安装 [Interception](https://github.com/oblitum/Interception) 驱动程序后，把
`JE_AUTOCONTROL_WIN32_BACKEND` 设为 `interception`。

### macOS

需要 macOS 10.15 或更新版本。请在“系统设置 → 隐私与安全性”中，允许运行 Python 的程序（终端或编辑器）使用“**辅助功能**”
（输入与录制）与“**屏幕录制**”（截取屏幕），然后重新打开该程序。

### Linux，X11

```bash
sudo apt-get install cmake libssl-dev            # 在 Debian 与 Ubuntu 上，请于 pip install 之前运行
```

遇到会忽略模拟输入的程序时，把 `JE_AUTOCONTROL_LINUX_BACKEND` 设为 `uinput`。你的账号需要 `/dev/uinput` 的写入权限。

### Linux，Wayland

Wayland 会限制程序能做的事，所以有些地方和 X11 不同：

- **输入**通过桌面门户（`libei`），桌面会询问你一次。如果拒绝，输入就会停止，也不会改用其他方式发送。改变主意后，调用
  `ac.reset_native_input()` 就会再询问一次。
- **没有 `libei` 时**，AutoControl 使用 `ydotool` 1.0 或更新版本与 `wtype`。请关闭 `ydotool` 的指针加速，否则指针会落在目标旁边。
  在 sway 中的设置是 `input type:pointer accel_profile flat; pointer_accel 0`。
- **截屏**需要 `grim`（sway、Hyprland、river）、`gnome-screenshot`（GNOME）或 `spectacle`（KDE）。没有这些程序时会使用
  桌面门户，可能每次都会询问。
- **录制**默认关闭。`JE_AUTOCONTROL_WAYLAND_RECORD_DEVICES` 指定允许读取的设备。
- **其他程序的窗口**无法列出或移动：`list_windows()` 会返回空的列表。

如果要操作的程序可以在 XWayland 下运行，`JE_AUTOCONTROL_LINUX_DISPLAY_SERVER=x11` 会把它当作 X11 处理。

### FreeBSD、OpenBSD 与 NetBSD

输入、录制与窗口管理通过 X11 工作。图片、OCR 与加密功能需要从 ports 安装 Pillow、OpenCV 与 cryptography，因为这些系统没有现成的安装包。

### Android 与 iOS

从电脑通过 ADB 与 WebDriverAgent 控制，请看[移动设备](../../source/Zh/doc/mobile/mobile_doc.rst)。

## 可选功能

`python -m pip install "je_auto_control[gui,webrtc]"` 可以一次加入多项。

| 名称 | 加入的功能 |
|---|---|
| `gui` | PySide6 桌面应用（52 个标签页）：启动进入可搜索的**首页**标签页，有常用起点、最近的脚本、后台引擎开关与各分类卡片；每页的命令显示在页面上方，正在运行的工作有指示灯与**停止**（`Ctrl+4`）；在任何页面都能搜索命令与功能（`Ctrl+K`）；标签页在第一次打开时才创建，下次启动会恢复打开的标签页、主题、字号与语言；支持 **View → Theme** 深浅主题与右侧可折叠**执行详情**（`Ctrl+Shift+D`），关闭时自动将偏好保存到 `~/.je_auto_control/gui.ini`。直接使用原生 Qt 样式，无需 `qt-material`。 |
| `webrtc` | WebRTC 远程桌面与 USB 透传（`aiortc`、`av`）。 |
| `signaling` | 独立的信令与配置同步服务器（`fastapi`、`uvicorn`）。 |
| `discovery` | mDNS / Zeroconf 局域网主机发现。 |
| `pdf` / `office` | PDF、Excel、Word 与 PowerPoint 文档读取。 |
| `fuzzy` / `locale` | `rapidfuzz` 模糊匹配与 `babel` 本地化格式解析。 |
| `s3` / `audio` | S3 产物存储与系统音量控制。 |
| `accessibility` | 原生 Windows UI Automation（`comtypes`，仅 Windows）。 |

## OCR、视觉模型与语言模型

这些功能在第一次使用时才会选择，所以只要安装你需要的：

| 用途 | 安装 | 接着 |
|---|---|---|
| 识别屏幕文字 | `pytesseract` 与 Tesseract 程序、`easyocr` 或 `paddleocr` | 不需设置，会使用第一个能用的 |
| 用描述查找 | `anthropic` 或 `openai` | 设置 `ANTHROPIC_API_KEY` 或 `OPENAI_API_KEY` |
| 用语言模型规划步骤 | `anthropic` | 设置 `ANTHROPIC_API_KEY` |

EasyOCR 与 PaddleOCR 会在第一次使用时下载模型。Windows 版的 Tesseract 安装程序不会把自己加入 `PATH`，可以让 AutoControl 查找它：

```python
import je_auto_control as ac

print(ac.ocr_status())                      # 缺少什么
command = ac.find_tesseract_cmd()
if command:
    ac.set_tesseract_cmd(command)
print(ac.ocr_languages())                   # 已安装的语言
```

识别中文、日文或韩文时要指定语言，例如 `click_text("登录", lang="chi_sim")`，并安装该语言的数据。语言代码请看
[OCR 后端](../../source/Zh/doc/ocr_backends/ocr_backends_doc.rst)。

## 检查哪些功能可用

```bash
python -m examples.capabilities             # 在源代码文件夹中运行
```

`probe_capabilities` 只查看平台、程序与权限，不会要求权限，也不会截取屏幕，并说明每项功能可以使用（`available`）或缺少什么。
`run_diagnostics()` 会进一步实际测试。窗口的“诊断”页两者都有。

## 日志文件

`~/.je_auto_control/logs/AutoControlGUI.log`。有内容要写入时才会创建，超过 10 MB 会换新文件。`JE_AUTOCONTROL_LOG_FILE`
可以指定其他文件；设为 `/dev/null`（Windows 为 `NUL`）则不写入。

## 设置

以下都是环境变量，不设置也能使用。每个变量接受的值请看[设置章节](../../source/Zh/doc/configuration/configuration_doc.rst)。

### 输入

| 变量 | 默认值 | 说明 |
|---|---|---|
| `JE_AUTOCONTROL_WIN32_BACKEND` | `sendinput` | 设为 `interception` 启用 Windows Interception 驱动（缺失时警告并回退 `SendInput`）。 |
| `JE_AUTOCONTROL_LINUX_BACKEND` | `x11` | 设为 `uinput` 写入内核输入事件（`/dev/uinput` 不可写时回退 XTest）。 |
| `JE_AUTOCONTROL_LINUX_DISPLAY_SERVER` | `auto` | `auto`、`wayland` 或 `x11`（在 Wayland 会话中强制 `x11` 仅作用于 XWayland 窗口）。 |
| `JE_AUTOCONTROL_INTERCEPTION_DLL` | `PATH` / 包目录 | `interception.dll` 的完整路径。 |
| `JE_AUTOCONTROL_INTERCEPTION_KEYBOARD` | `1` | Interception 键盘设备 ID（`1`–`10`）。 |
| `JE_AUTOCONTROL_INTERCEPTION_MOUSE` | `11` | Interception 鼠标设备 ID（`11`–`20`）。 |

### Wayland

| 变量 | 默认值 | 说明 |
|---|---|---|
| `JE_AUTOCONTROL_WAYLAND_INPUT_BACKEND` | `auto` | `auto`、`libei`（强制原生 portal）或 `cli`（直接使用 `ydotool`，不请求 portal）。 |
| `JE_AUTOCONTROL_WAYLAND_POINTER_ACCEL` | `warn` | `ydotool` 绝对移动行为：`warn`（警告一次并移动）、`flat`（静默移动）或 `strict`（拒绝移动）。 |
| `JE_AUTOCONTROL_WAYLAND_CAPTURE_COMMAND` | 未设置 | 自定义截图命令，使用 `{output}` 占位临时 PNG 路径。 |
| `JE_AUTOCONTROL_WAYLAND_RECORD_DEVICES` | 未设置 | 允许 `PhysicalRecorder` 读取的 `/dev/input/event*` 设备列表（逗号分隔）。 |

### MCP 服务器

| 变量 | 默认值 | 说明 |
|---|---|---|
| `JE_AUTOCONTROL_MCP_READONLY` | 未设置 | `1`：仅暴露并允许调用只读工具。 |
| `JE_AUTOCONTROL_MCP_TOOL_PROFILE` | 未设置 | `static` 模式的工具名与 `category:<名称>` 列表（逗号分隔）。 |
| `JE_AUTOCONTROL_MCP_DISCLOSURE` | `full` | 客户端一开始能看到多少工具：`full`、`progressive` 或 `static`。 |
| `JE_AUTOCONTROL_MCP_ALIASES` | `1` | `0`：关闭短别名（`click`、`screenshot` 等），仅保留规范 `ac_*` 名称。 |
| `JE_AUTOCONTROL_MCP_TOKEN` | 未设置 | MCP HTTP 共享 Bearer Token（开启 RBAC 后不接受）。 |
| `JE_AUTOCONTROL_MCP_ALLOWED_ORIGINS` | 仅限本地回环 | 额外允许的浏览器 Origin（精确匹配，逗号分隔）。 |
| `JE_AUTOCONTROL_MCP_CONFIRM_DESTRUCTIVE` | 未设置 | `1`：执行破坏性工具前通过 MCP elicitation 请求客户端确认。 |
| `JE_AUTOCONTROL_MCP_PATH_ROOTS` | 未设置 | 约束所有 MCP 文件路径参数的允许根目录（按系统路径分隔符分隔）。 |
| `JE_AUTOCONTROL_MCP_PATH_ROOTS_FROM_CLIENT` | 未设置 | `1`：同时采纳客户端经 `roots/list` 上报的根目录。 |
| `JE_AUTOCONTROL_MCP_ENV_REF_ALLOW` | 未设置 | 允许 `ac_resolve_ref` 读取的环境变量名或 `fnmatch` 模式（逗号分隔）。 |
| `JE_AUTOCONTROL_MCP_AUDIT` | 未设置 | 每次 `tools/call` 写入的 JSONL 审计日志路径。 |
| `JE_AUTOCONTROL_MCP_ERROR_SHOTS` | 未设置 | 可写工具失败时自动保存错误截图的目录。 |
| `JE_AUTOCONTROL_FAKE_BACKEND` | 未设置 | `1`：将鼠标、键盘与剪贴板调用记录在内存中，用于无显示器 CI。 |

### OCR、视觉模型与语言模型的变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `AUTOCONTROL_OCR_BACKEND` | 第一个能用的 | `tesseract`、`easyocr` 或 `paddleocr`。 |
| `TESSERACT_CMD` | 未设置 | `find_tesseract_cmd()` 最先查看的 Tesseract 程序位置。 |
| `AUTOCONTROL_VLM_BACKEND` | 有 API 密钥的那一个 | 用描述查找时使用 `anthropic` 或 `openai`。 |
| `AUTOCONTROL_VLM_MODEL` | 后端的默认模型 | 用描述查找时的模型名称。 |
| `AUTOCONTROL_LLM_BACKEND` | `anthropic` | 规划步骤的后端，目前只有 `anthropic`。 |
| `AUTOCONTROL_LLM_MODEL` | 后端的默认模型 | 规划步骤时的模型名称。 |

### 服务器、角色与聊天

| 变量 | 默认值 | 说明 |
|---|---|---|
| `JE_AUTOCONTROL_RBAC_USERS` | 未设置 | RBAC 用户存储文件路径；设置后为 REST、MCP HTTP 与 TCP Socket 开启角色鉴权。 |
| `JE_AUTOCONTROL_SOCKET_TOKEN` | 随机生成 | TCP Socket 服务器的客户端必须发送的令牌。 |
| `AC_TOKEN` | 随机生成 | `python -m je_auto_control.utils.rest_api.rest_server` 的令牌，容器镜像以这种方式启动。 |
| `JE_AUTOCONTROL_CHATOPS_SCRIPT_ROOT` | 未设置（拒绝 `run`） | Chat-Ops `run` 命令唯一允许加载动作文件的目录。 |

### 运行流程

| 变量 | 默认值 | 说明 |
|---|---|---|
| `AUTOCONTROL_ALLOWED_PATH_ROOTS` | 未设置 | 除了目前、主目录与临时文件夹以外，`python -m je_auto_control...` 工具还可以读写的文件夹。 |
| `JE_AUTOCONTROL_ALLOWED_PACKAGES` | 未设置（全部拒绝） | 允许 `AC_add_package_to_executor` 加载的 Python 包白名单（逗号分隔，启动时读取）。 |
| `JE_AUTOCONTROL_REQUIRE_SIGNED_ACTIONS` | 未设置 | `1`：拒绝未附带有效签名侧文件的动作文件。 |
| `JE_AUTOCONTROL_ACTION_SIGNING_PRIVATE_KEY` | 未设置 | Ed25519 私钥 PEM 路径（仅设置在签名机）。 |
| `JE_AUTOCONTROL_ACTION_SIGNING_PUBLIC_KEY` | 未设置 | 对应 Ed25519 公钥 PEM 路径（设置在执行机）。 |
| `JE_AUTOCONTROL_ACTION_SIGNING_PASSPHRASE` | 未设置 | 加密私钥的口令。 |
| `JE_AUTOCONTROL_ACCEPT_LEGACY_ACTION_SIGNATURES` | 未设置 | `1`：迁移过渡开关，允许旧版 HMAC 侧文件与公钥并存。 |

### 后台桌面

| 变量 | 默认值 | 说明 |
|---|---|---|
| `AUTOCONTROL_NO_FRAME_HOOK` | 未设置 | `1`：不从使用 GPU 绘图的程序内部读取画面。 |

### 多台电脑共用的设置

| 变量 | 默认值 | 说明 |
|---|---|---|
| `AUTOCONTROL_CONFIG_STORE` | `~/.autocontrol/config-sync.sqlite3` | 设置的保存位置。 |
| `AUTOCONTROL_SYNC_OUTBOX` | `~/.autocontrol/config-outbox.sqlite3` | 尚未发送的变更。 |
| `AUTOCONTROL_SYNC_ASSET_STORE` | `~/.autocontrol/sync-assets.sqlite3` | 设置所用到的文件。 |
| `AUTOCONTROL_SYNC_ADAPTER_STATE` | `~/.autocontrol/sync-adapters.sqlite3` | 上次在这台电脑上应用的内容。 |

### 远程桌面、日志文件与测试

| 变量 | 默认值 | 说明 |
|---|---|---|
| `JE_AUTOCONTROL_REMOTE_DOWNLOAD_DIR` | `~/Downloads/AutoControl` | 远程桌面查看端接收文件的限制目录。 |
| `JE_AUTOCONTROL_USB_PASSTHROUGH` | 未设置 | `1`：启用远程桌面通道的 USB 透传操作码。 |
| `AC_SIGNALING_SECRET` | 未设置 | 信令 / 配置同步服务器的共享密钥（`X-Signaling-Secret`）。 |
| `JE_AUTOCONTROL_LOG_FILE` | `~/.je_auto_control/logs/AutoControlGUI.log` | 日志输出路径（设为 `/dev/null` 或 `NUL` 关闭）。 |
| `JE_AUTOCONTROL_ENV` | `default` | 资产存储的当前环境名（`active_environment()`）。 |
| `JE_AUTOCONTROL_REDACTION` | `off` | 默认截图脱敏级别：`off`、`moderate` 或 `strict`。 |
| `JE_AUTOCONTROL_PYTEST_ARTIFACTS` | `./autocontrol_screenshots` | pytest 插件保存失败截图的默认目录。 |
