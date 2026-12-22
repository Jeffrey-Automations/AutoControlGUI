# 安装、平台支持与配置

[README](../../../README/README_zh-CN.md) · [文档总索引](../../README.md)

## 安装

**环境要求：** Python 3.11 或更高版本。

```bash
pip install je_auto_control          # 核心无头库
pip install "je_auto_control[gui]"   # 核心 + PySide6 桌面应用
```

在 Linux 上请先安装编译前置依赖：

```bash
sudo apt-get install cmake libssl-dev
```

### 可选扩展包

仅在需要对应能力时安装：

| 扩展名 | 启用功能 |
|---|---|
| `gui` | PySide6 桌面应用（52 个标签页）：启动进入可搜索的**首页**标签页，有常用起点、最近的脚本、后台引擎开关与各分类卡片；每页的命令显示在页面上方，正在运行的工作有指示灯与**停止**（`Ctrl+4`）；在任何页面都能搜索命令与功能（`Ctrl+K`）；标签页在第一次打开时才创建，下次启动会恢复打开的标签页、主题、字号与语言；支持 **View → Theme** 深浅主题与右侧可折叠**执行详情**（`Ctrl+Shift+D`），关闭时自动将偏好保存到 `~/.je_auto_control/gui.ini`。直接使用原生 Qt 样式，无需 `qt-material`。 |
| `webrtc` | WebRTC 远程桌面与 USB 透传（`aiortc`、`av`）。 |
| `signaling` | 独立的信令与配置同步服务器（`fastapi`、`uvicorn`）。 |
| `discovery` | mDNS / Zeroconf 局域网主机发现。 |
| `pdf` / `office` | PDF、Excel、Word 与 PowerPoint 文档读取。 |
| `fuzzy` / `locale` | `rapidfuzz` 模糊匹配与 `babel` 本地化格式解析。 |
| `s3` / `audio` | S3 产物存储与系统音量控制。 |
| `accessibility` | 原生 Windows UI Automation（`comtypes`，仅 Windows）。 |

OCR、VLM 与 LLM 后端（`pytesseract`、`easyocr`、`paddleocr`、`anthropic`、`openai`）均按需加载，只需安装你实际使用的后端。使用 Tesseract 时可调用：

- `find_tesseract_cmd()`：依次查找 `$TESSERACT_CMD`、`PATH` 与默认安装目录。
- `set_tessdata_dir()`：指定语言数据目录。
- `ocr_status()` 与 `ocr_languages()`：在首次 OCR 调用前检查缺失项。

### 日志文件位置

日志在写入第一条记录时才创建于 `~/.je_auto_control/logs/AutoControlGUI.log`（仅 `import je_auto_control` 不写盘），超过 10 MB 自动轮转为 `.1`，每行均带有进程 ID。设置 `JE_AUTOCONTROL_LOG_FILE` 可修改路径，设为 `/dev/null`（Windows 为 `NUL`）可关闭文件日志。

---

## 平台支持

| 平台 | 后端 | 输入 | 截屏 | 录制 | 窗口管理 |
|---|---|:---:|:---:|:---:|:---:|
| **Windows 10 / 11** | Win32 ctypes（+ 可选 Interception 驱动） | ✅ | ✅ | ✅ | ✅ |
| **macOS 10.15+** | pyobjc / Quartz | ✅ | ✅ | ✅¹ | ✅ |
| **Linux (X11)** | python-Xlib（+ 可选 `uinput`） | ✅ | ✅ | ✅ | ✅ |
| **Linux (Wayland)** | 经桌面 portal 的 `libei`，或 `ydotool` / `wtype` + 截图工具 | ✅ | ✅ | ❌² | ❌³ |
| **FreeBSD / OpenBSD / NetBSD** | python-Xlib（与 Linux 相同的 X11 后端） | ✅⁴ | ⚠️⁴ | ✅⁴ | ✅⁴ |
| **Android** | `adb` + `uiautomator2` | ✅ | ✅ | — | — |
| **iOS** | WebDriverAgent / `facebook-wda` + `xcrun simctl` | ✅ | ✅ | — | — |

1. **macOS 录制**基于只读 Quartz `CGEventTap`，需要在“系统设置 → 隐私与安全性 → 辅助功能”中授权；未授权时会明确抛出权限错误。
2. **Wayland 录制：** Wayland 协议禁止非特权进程安装全局输入钩子。需要录制请在 X11 / XWayland 会话下设置 `JE_AUTOCONTROL_LINUX_DISPLAY_SERVER=x11`，或通过 `JE_AUTOCONTROL_WAYLAND_RECORD_DEVICES` 显式启用物理设备录制。
3. **Wayland 窗口管理：** Wayland 按设计隐藏其他应用的窗口。`list_windows()` 返回空列表，窗口操作抛出 `AutoControlUnsupportedOperationException`。
4. **BSD 系统：** 输入、录制与窗口管理可通过 `python-Xlib` 开箱即用（FreeBSD 14 CI 已实测）。截图、图像匹配、OCR 与加密功能需自行从 ports 构建 `pillow`、`opencv-python` 和 `cryptography`。

### Windows ARM64

Windows ARM64 安装的必需依赖与 x64 相同：鼠标、键盘、屏幕尺寸、图像匹配、窗口管理、UIA、动作执行器、MCP / REST / TCP 服务器、桌面 GUI，以及加密相关能力（密钥库、动作文件加密、Ed25519 签名、ACME/TLS 与加密录屏）。 `webrtc` 附加组件也能安装，只是其中的 CRC32C 以纯 Python 执行，速度较慢。

所需的 wheel 是 `opencv-python` 5.1.0.95+ 与 `cryptography` 51.0.0+，`pip` 会自动选用。

### Linux Wayland 配置

#### 输入后端（`libei` 与 `ydotool`）
- **默认（`auto`）：** 优先通过独立 helper 进程调用 XDG 桌面 portal 与 `libei`；仅在原生库缺失时回退至 `ydotool`。
- **拒绝授权后绝不静默切换：** 一旦发起 portal 请求，遇拒绝、超时、设备暂停或撤销权限会直接停止输入，绝不悄悄改用 `ydotool`。重新授权后请调用 `reset_native_input()`（`AC_reset_native_input` / `ac_reset_native_input` / **诊断 → Actions**）释放缓存会话，让下一次输入重新弹窗确认。
- **手动选择后端：** 设置 `JE_AUTOCONTROL_WAYLAND_INPUT_BACKEND=libei` 强制原生输入，或 `=cli` 直接使用 `ydotool`。
- **`ydotool` 要求：** 需要 **ydotool 1.0+**（0.1.x 会静默忽略参数并被拒绝）。因 `ydotool mousemove --absolute` 通过相对移动模拟绝对坐标，会受合成器指针加速影响，请为 `ydotoold` 关闭指针加速（如 sway：`input type:pointer accel_profile flat; pointer_accel 0`），或安装 `liboeffis` 使用协议级绝对坐标。可通过 `JE_AUTOCONTROL_WAYLAND_POINTER_ACCEL` 控制行为（`warn`、`flat`、`strict`）。
- **越界坐标：** 在 `libei` 下，超出已授权 EIS 区域的坐标会抛出 `LibeiUnavailable`，不发送移动事件也不回退 CLI。

#### 屏幕截图
请安装对应合成器的截图工具：`grim`（sway / Hyprland / river）、`gnome-screenshot`（GNOME）或 `spectacle`（KDE）。若均未安装，则通过 D-Bus 尝试 `xdg-desktop-portal`（首次可能请求授权）。也可自定义命令：

```bash
export JE_AUTOCONTROL_WAYLAND_CAPTURE_COMMAND="mycapture --png {output}"
```

> **软件光标提示：** 在没有硬件光标层（或设置了 `WLR_NO_HARDWARE_CURSORS=1`）的 wlroots 合成器上，截图可能包含鼠标指针，截图或模板匹配前请将光标移开目标区域。

#### 驱动级输入选项
若目标应用忽略普通合成输入，可选用 `JE_AUTOCONTROL_WIN32_BACKEND=interception`（Windows）或 `JE_AUTOCONTROL_LINUX_BACKEND=uinput`（Linux）；驱动不可用时会记录警告并退回标准后端。

---

## 诊断、能力探测与 GUI 生命周期

### 被动能力探测 vs. 主动诊断
- **被动探测（不弹窗、不截图）：** 调用 `probe_capabilities(BackendContext.current()).to_dict()`、`AC_probe_capabilities`、`ac_probe_capabilities`，或在 GUI 选择 **诊断 → Actions → 检查输入与截图能力**。仅读取环境、PATH 与缓存状态，返回 `available`、`unverified`、`needs_permission`、`needs_dependency`、`unsupported`、`paused`、`revoked` 或 `failed`。可运行 `python -m examples.capabilities` 体验。
- **主动诊断（可取消）：** 调用 `run_diagnostics()`、`AC_diagnose`、`ac_diagnose`，或在 GUI 选择 **诊断 → Actions → 运行诊断**（仅打开诊断标签页不会触发检查）。配合 `with cancellation_scope(token):` 可协作取消；中止 Wayland portal 请求时会在 0.25 秒预算内发送 `Request.Close`。可运行 `python -m examples.cancellable_diagnostics` 体验。

### GUI 标签页与后台任务
- **关闭 vs. 隐藏标签页：** 点击关闭按钮会释放该页控件、定时器与订阅，重新打开会创建全新面板；**View → Tabs**（或 `hide_tab`）仅隐藏并保留状态。
- **后台执行与执行详情：** 诊断、截图、报告、图像检测、自动点击、录制、脚本执行等标签页均通过 `TaskController` 在后台线程运行，并在 **View → 执行详情**（`Ctrl+Shift+D`）实时更新状态。关闭标签页会取消本页工作并丢弃晚到结果；共享录制器与 Registry TCP / WebSocket 会话仍独立运行。
- **自适应布局与 RBAC 横幅：** 窗口按宽度断点自动排布、默认遮蔽密钥输入框，并在运行失败或当前 RBAC 角色缺少权限时在页首显示横幅提示。

---

## 环境变量参考表

所有环境变量均为可选项。默认情况下，AutoControl 自动选择平台后端、将所有服务器绑定到 `127.0.0.1`，且保持可选安全开关关闭。完整取值说明请参阅[配置参考文档](../../source/Zh/doc/configuration/configuration_doc.rst)。

### 平台后端与驱动

| 变量 | 默认值 | 作用 |
|---|---|---|
| `JE_AUTOCONTROL_WIN32_BACKEND` | `sendinput` | 设为 `interception` 启用 Windows Interception 驱动（缺失时警告并回退 `SendInput`）。 |
| `JE_AUTOCONTROL_LINUX_BACKEND` | `x11` | 设为 `uinput` 写入内核输入事件（`/dev/uinput` 不可写时回退 XTest）。 |
| `JE_AUTOCONTROL_LINUX_DISPLAY_SERVER` | `auto` | `auto`、`wayland` 或 `x11`（在 Wayland 会话中强制 `x11` 仅作用于 XWayland 窗口）。 |
| `JE_AUTOCONTROL_INTERCEPTION_DLL` | `PATH` / 包目录 | `interception.dll` 的完整路径。 |
| `JE_AUTOCONTROL_INTERCEPTION_KEYBOARD` | `1` | Interception 键盘设备 ID（`1`–`10`）。 |
| `JE_AUTOCONTROL_INTERCEPTION_MOUSE` | `11` | Interception 鼠标设备 ID（`11`–`20`）。 |

### Wayland

| 变量 | 默认值 | 作用 |
|---|---|---|
| `JE_AUTOCONTROL_WAYLAND_INPUT_BACKEND` | `auto` | `auto`、`libei`（强制原生 portal）或 `cli`（直接使用 `ydotool`，不请求 portal）。 |
| `JE_AUTOCONTROL_WAYLAND_POINTER_ACCEL` | `warn` | `ydotool` 绝对移动行为：`warn`（警告一次并移动）、`flat`（静默移动）或 `strict`（拒绝移动）。 |
| `JE_AUTOCONTROL_WAYLAND_CAPTURE_COMMAND` | 未设置 | 自定义截图命令，使用 `{output}` 占位临时 PNG 路径。 |
| `JE_AUTOCONTROL_WAYLAND_RECORD_DEVICES` | 未设置 | 允许 `PhysicalRecorder` 读取的 `/dev/input/event*` 设备列表（逗号分隔）。 |

### MCP 服务器

| 变量 | 默认值 | 作用 |
|---|---|---|
| `JE_AUTOCONTROL_MCP_READONLY` | 未设置 | `1`：仅暴露并允许调用只读工具。 |
| `JE_AUTOCONTROL_MCP_TOOL_PROFILE` | 未设置 | `static` 模式的工具名与 `category:<名称>` 列表（逗号分隔）。 |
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

### REST、RBAC 与 Chat-Ops

| 变量 | 默认值 | 作用 |
|---|---|---|
| `JE_AUTOCONTROL_RBAC_USERS` | 未设置 | RBAC 用户存储文件路径；设置后为 REST、MCP HTTP 与 TCP Socket 开启角色鉴权。 |
| `JE_AUTOCONTROL_CHATOPS_SCRIPT_ROOT` | 未设置（拒绝 `run`） | Chat-Ops `run` 命令唯一允许加载动作文件的目录。 |

### 动作执行与签名验证

| 变量 | 默认值 | 作用 |
|---|---|---|
| `JE_AUTOCONTROL_ALLOWED_PACKAGES` | 未设置（全部拒绝） | 允许 `AC_add_package_to_executor` 加载的 Python 包白名单（逗号分隔，启动时读取）。 |
| `JE_AUTOCONTROL_REQUIRE_SIGNED_ACTIONS` | 未设置 | `1`：拒绝未附带有效签名侧文件的动作文件。 |
| `JE_AUTOCONTROL_ACTION_SIGNING_PRIVATE_KEY` | 未设置 | Ed25519 私钥 PEM 路径（仅设置在签名机）。 |
| `JE_AUTOCONTROL_ACTION_SIGNING_PUBLIC_KEY` | 未设置 | 对应 Ed25519 公钥 PEM 路径（设置在执行机）。 |
| `JE_AUTOCONTROL_ACTION_SIGNING_PASSPHRASE` | 未设置 | 加密私钥的口令。 |
| `JE_AUTOCONTROL_ACCEPT_LEGACY_ACTION_SIGNATURES` | 未设置 | `1`：迁移过渡开关，允许旧版 HMAC 侧文件与公钥并存。 |

### 远程桌面、日志与测试

| 变量 | 默认值 | 作用 |
|---|---|---|
| `JE_AUTOCONTROL_REMOTE_DOWNLOAD_DIR` | `~/Downloads/AutoControl` | 远程桌面查看端接收文件的限制目录。 |
| `JE_AUTOCONTROL_USB_PASSTHROUGH` | 未设置 | `1`：启用远程桌面通道的 USB 透传操作码。 |
| `AC_SIGNALING_SECRET` | 未设置 | 信令 / 配置同步服务器的共享密钥（`X-Signaling-Secret`）。 |
| `JE_AUTOCONTROL_LOG_FILE` | `~/.je_auto_control/logs/AutoControlGUI.log` | 日志输出路径（设为 `/dev/null` 或 `NUL` 关闭）。 |
| `JE_AUTOCONTROL_ENV` | `default` | 资产存储的当前环境名（`active_environment()`）。 |
| `JE_AUTOCONTROL_REDACTION` | `off` | 默认截图脱敏级别：`off`、`moderate` 或 `strict`。 |
| `JE_AUTOCONTROL_PYTEST_ARTIFACTS` | `./autocontrol_screenshots` | pytest 插件保存失败截图的默认目录。 |
