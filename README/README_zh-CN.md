# AutoControl

[English](../README.md) | [繁體中文](README_zh-TW.md) | [简体中文](README_zh-CN.md)

AutoControl 是用来操作桌面应用程序的 Python 自动化框架。你可以控制鼠标与键盘、截取画面，并通过图片、OCR 或无障碍 API 寻找界面元素。支持 Python、JSON 动作文件、桌面 GUI 与 MCP 客户端。

## 开始使用

需要 Python 3.11 以上版本。

```bash
python -m pip install je_auto_control
```

先读取屏幕尺寸，这个示例不会送出键盘或鼠标输入：

```python
import je_auto_control as ac

print(ac.screen_size())
```

要使用桌面界面，安装 GUI 包后启动：

```bash
python -m pip install "je_auto_control[gui]"
python -c "import je_auto_control; je_auto_control.start_autocontrol_gui()"
```

窗口打开时，程序会关闭自动回收，改由 GUI 线程上的定时器回收 Python 的循环垃圾，退出时再打开。这是为了不让 worker 线程碰到 PySide6 6.12 会延后删除的 Qt 对象；那条路径在 Windows 上曾让进程 abort。只 `import je_auto_control` 的脚本不受影响。

## 可以做什么

- 操作鼠标、键盘与窗口。
- 用图片比对、OCR、无障碍 API 或可选的视觉模型寻找控件。
- 将重复工作保存为 JSON 动作文件。
- 通过 MCP 连接 AI 客户端，或通过 REST 与 Python 整合。
- 在背景桌面上测试应用程序而不碰你的屏幕，并在那里跑回归测试：AI agent（通过 CLI 的 Claude Code、Codex 或 Antigravity）操作程序、同时录下程序的窗口，跑完再按 agent 自己的判定和 baseline 检查。
- 在可选 GUI 中使用录制、调度与远程桌面工具。

TCP socket 服务器（`je_auto_control start-server`，端口 9938）现在需要验证。每条连接先发送 `AUTH <token>`，收到 `AUTH_OK` 后指令才会执行。token 依次取 `--token`、`JE_AUTOCONTROL_SOCKET_TOKEN`，都没有则随机生成，并以仅所有者可读的方式写入 `~/.je_auto_control/socket_server_<port>.token`（`--token-file` 可改），服务器停止时删除。RBAC 下只接受用户的 token：执行动作需要 `drive_input`，`quit_server` 需要 `manage_hosts`。每条连接有 10 秒与 3 次机会，失败按地址限流。`ac.send_socket_command([["AC_screen_size"]])` 会替你读取 token 并完成验证。现有客户端必须先发送 `AUTH` 那一行，或以 `--no-auth` 启动服务器；后者会记录警告：此时任何本机进程都能执行任何指令。详见[整合说明](../docs/guides/zh-CN/integrations.md)。独立的 driver（`autocontrol_driver/`）不再以预先编好的二进制文件放在 repo 里：Driver workflow 用 Nuitka 构建（Windows 上是一个没有控制台窗口的 `AutoControlDriver.exe`，Linux 上是一个 `AutoControlDriver` 二进制文件），确认它会拒绝没有 token 的指令，并附在每个 GitHub release；本机可用 `python autocontrol_driver/build_driver.py` 构建。

图像检测分页在后台执行匹配，并有自己的鼠标按键选择。
Actions 菜单可停止待完成的搜索；关闭分页会丢弃延迟结果，重新打开会重置输入字段。
取消可阻止后续移动与点击步骤，但无法中断已进入的原生调用。

自动点击、录制与脚本执行分页各自持有控件与后台任务；关闭会停止本页任务，重新打开会建立新的输入框。共享录制器不随分页关闭，重新打开后会读取后端状态，不支持查询时显示未知；此状态不代表原生钩子健康检查。Ctrl+4 仍可停止脚本与自动点击。

启动时打开的三个标签页只先创建 Record；Script Builder 与 Remote Desktop 在第一次被选中时才创建，启动时间与内存约减半。

View → 执行详情（Ctrl+Shift+D）可展开右侧详情。诊断分页会提供实际进度、停止、结果与错误状态，其他在后台执行工作的分页（模型请求、USB 列举、广播、DAG 执行、日志读取）也会：执行中、停止中，然后是完成、已取消或错误，工作有回报进度时一并显示。尚未执行过工作的分页会明确显示没有详情。后台停止失败时（页面放开的连接、录制或主机）会被保留而不只记录日志：诊断分页列出每一个及其错误，Actions › 重试失败的停止 会以排入时的权限再次执行。切换或关闭分页会断开其更新。嵌入程序可将 TabRegistry 传入 WorkspaceShell；AutoControlGUIWidget(parent) 仍可使用。

窗口打开时位于**首页**分页：每个功能都是一个按钮，放在所属分类的卡片上（核心、编辑、检测与视觉、自动化引擎、系统）；已打开的功能以强调色外框标示。窗口变窄时，卡片会改排成较少列。在首页的搜索框输入文字，会按标题、键名或分类筛选卡片，按 Return 打开第一个结果；在任何地方按 Ctrl+K 都会回到首页并把光标放进搜索框，Alt+Home（View → Home）则只回到首页。首页不能关闭，关掉其他所有分页后仍会留着。它取代了左侧的导航面板、窄窗口的图标栏与 Ctrl+B 切换；执行详情的切换按钮在任何宽度下都位于分页栏最右端。

每个分页开头都有标题与一行用途说明，控件按用途分组在卡片上；复选框与单选按钮以主题强调色绘制，深色主题下也看得清楚。控件会随窗口缩小，不再撑宽页面：下拉菜单不再以最长项目决定宽度，表单字段放不下时标签移到字段上方，长说明会自动换行。空的表格、列表或树状清单会显示「暂无内容。」，直到第一笔数据出现，不再只显示空白格线。页面标题下方的横幅会说明该页上次执行失败（下次执行时清除），GUI 在 RBAC 范围内执行时也会说明当前角色无法执行该页的哪些指令；横幅附有关闭链接。窗口会依宽度重新排列：1,200 px 以上，导航与执行详情并排在分页两侧；较窄时详情改为覆盖在分页上的抽屉；800 px 以下导航缩成窄图标栏，按其菜单按钮或 Ctrl+K 以抽屉打开功能列表（Escape 或点击旁边即关闭）。因宽度隐藏导航不会改动已保存的偏好。

在 RBAC 范围内，每个分页执行特权指令前都会像 executor 一样检查角色，被拒时在分页中说明原因；未启用 RBAC 时行为不变。远程桌面、Quick Connect、WebRTC 与 REST 页面的 token 与密码栏默认遮蔽，可切换显示。Quick Connect 核准对话框按 Enter 或 Escape 都是拒绝。密码库指令、插件加载、设置导出入、审计记录读取、数据源加载与 Trace Replay 帧都在后台线程进行，Trace Replay 也会拒绝录制文件夹以外的帧文件。DAG、Flow、Script Builder 与录制编辑器、执行记录、测试套件、自我修复、REST 用户面板、USB ACL、管理控制台，以及远程桌面的信任列表、通讯录与已知主机，其文件与存储操作也都在后台执行；分页会显示忙碌状态，错误就地报告。远程桌面画面与结果图片在各视图自己的线程解码（只解最新一帧），TLS 证书在连接或启动的工作线程加载。

WebRTC 统计轮询在后台启动，停止后会丢弃延迟到达的样本。

Windows、macOS、X11 与 Wayland 使用不同后端，实际功能取决于系统权限与可选依赖。Windows ARM64 另有限制，部署前请先阅读安装文件。

Wayland NORMAL 输入通过受管理的子进程执行 libei 与 portal 调用。超时、取消或回复不确定时会退役该进程，不重播输入或自动切换提供者。直接使用 `LibeiBackend` 仍在调用端进程内执行；子进程退役不代表合成器已释放输入，原生验收仍待执行。

受管理的 Agent 任务与跨主机传输包含实验性功能；采用前请查看实现记录与项目进度中的验收状态。

在 Windows，以及装有 Xvfb 的 Linux 上，agent 可以手动测试应用程序而不碰你的屏幕：`BackgroundDesktop`（`AC_background_desktop_*` 命令、`ac_background_desktop_*` MCP 工具与“后台桌面”标签页）会打开一个隐藏桌面、把应用程序启动在那里，再用窗口消息输入文字、点击与按键，你的光标、键盘焦点与前台窗口都保持原样。画面来自 `PrintWindow`，控件通过 UI Automation 读取与设置（`set_text`、`invoke`）。Windows 不合成画面的地方（隐藏桌面、会话锁定期间才创建的窗口），session 启动、以 OpenGL、Direct3D 9 到 12 或 Vulkan 绘制的程序改从程序内部获取画面：AutoControl 自己的小型程序库（`native/ac_frame_hook_<arch>.dll`，在程序执行自己的第一行前加载），Vulkan 则是 session 在它启动的程序里启用的 layer（`native/ac_vk_layer_<arch>.dll`），在程序交出画面时读取，64 位、32 位与 ARM64 程序都支持，HDR 后缓冲区会转成 8 位 sRGB（`AUTOCONTROL_NO_FRAME_HOOK=1` 可关闭）。普通 Direct3D 9 程序在隐藏桌面上会改拿到 9Ex 设备（它自己的设备会被拒绝）。在隐藏桌面上仍然截取为空白的窗口，可用 `mode="offscreen"` 改把它们运行在你的桌面上、停放在所有屏幕边缘之外：以最小化启动并在看不到的地方还原、从不绘制到屏幕上、不出现在任务栏、拿走焦点时立即还回去，session 打开时屏幕也不会自动关闭（屏幕关闭时 Windows 不合成任何东西，只有从程序内部读取的画面获取得到）。Chromium 浏览器以 `chromium=True` 启动，并通过 DevTools 协议操作：使用自己的配置文件、启动时没有窗口、网页在后台窗口打开，点击、文字与按键直接发给网页，所以浏览器从不拿走焦点，在隐藏桌面上也有完整画面；Electron 应用（`electron=True`）也用同样的方式操作。Windows 为 DPI 缩放的程序，画面与点击也和其他程序一样以物理像素计算。`ctrl+s` 之类的组合键把修饰键按在程序自己的键盘状态里，不会动到你的；点击按下时也把鼠标键标在那里（Tk 从那里读）。点在标题栏上会以窗口自己的非客户区点击送出，关闭、最小化与最大化按钮则改送各自代表的系统命令。Qt 弹出菜单的菜单项也点得动：真正的光标不在这个桌面的任何窗口上，Qt 在按下与松开之间会收到“鼠标已离开”，菜单就会忘掉刚按住的项，所以点击会在两者之间先把指针移回那一项上。屏幕外截取空白时会说明是屏幕关闭还是会话锁定，`wake_display=True` 可以把关闭的屏幕打开。关闭 session 会结束在里面启动的程序。请见[后台桌面](../docs/source/Zh/doc/background_desktop/background_desktop_doc.rst)。在 Linux 上，session 是一个只有持随机 cookie 才能连上的专属 Xvfb 显示器：在那里启动的程序（即使在 Wayland 上也被要求使用 X11）由 X 服务器截取画面（包括 OpenGL），通过它的 XTEST 扩展以显示器自己的指针与键盘操作，控件则通过 AT-SPI 读取。

**在背景桌面上跑回归测试。** `run_background_regression`（`AC_background_regression` 命令、`ac_background_regression` MCP 工具，或背景桌面标签页“操作”菜单里的“从规格文件运行回归测试”）按 JSON 规格，在自己开的桌面上跑完一整轮：启动程序、让 agent 操作、把程序的窗口（对话框与菜单合成一张画面，输入送到那一点显示的窗口）录成 `recording.mp4`，再检查结果；程序中途关闭时这一轮照样继续，每一步都保留。agent 默认是通过模型自己的 CLI 非交互模式询问的模型——`claude -p`（Claude Code）、`codex exec` 或 `agy -p`（Google 的 Antigravity CLI），各用各的登录——每一步都看得到程序的画面、以这张画面像素计的控件列表，以及自己在先前步骤写下的笔记，而且只能用绑定在那个桌面上的背景窗口工具；写 `"via": "api"` 改走 Anthropic 或 OpenAI 的 API，写好的 `decisions` 则完全不需要模型。检查项目：agent 说目标已达成（模型停止时要带 `"success": true`）、视频能播放且不是空白、控件含有预期文字、步骤符合 rubric、画面与 baseline 文件夹一致，以及设了 `program_exits` 时程序在结束时已关闭（或仍在运行）。第一次以 `update_baseline` 运行会记下 baseline 与 trajectory，之后用 `"replay"` 无需模型即可把同样的步骤再跑一次。每一轮都留下 `steps.mp4`（每一步附说明，按成败标绿或红）、`trajectory.jsonl`、每一步的画面与 `report.json`。详见[背景桌面 → 回归测试](../docs/source/Zh/doc/background_desktop/background_desktop_doc.rst)。

主机选定的语义 target 支持 `semantic` 完成条件，用新读回核对已记录的目标身份及期望字段。此条件不授予内存访问权，也不启用原生 target。详见[语义完成验证](../docs/process_memory_contract.md#semantic-completion)。

## 文件

- [安装、平台支持与配置](../docs/guides/zh-CN/setup.md)
- [Python、JSON 与命令行用法](../docs/guides/zh-CN/usage.md)
- [AI Agent、MCP 与服务器整合](../docs/guides/zh-CN/integrations.md)
- [完成验证与证据移交](../docs/guides/zh-CN/evidence.md)
- [开发与相关资源](../docs/guides/zh-CN/development.md)
- [实现记录](../docs/guides/zh-CN/implementation-notes.md)
- [文档目录](../docs/README.md)
- [示例](../examples/README.md)
- [项目进度](../Progress.md)

## 许可

[MIT](../LICENSE) © JE-Chen. [第三方许可](../Third_Party_License.md).

关闭 Remote Desktop 会释放页面；重新打开会创建新控件，不自动接回共享连接。Registry 的 TCP／WebSocket 连接仍可供脚本使用；页面拥有的 WebRTC 连接与音频在后台停止。待处理批准会拒绝，延迟回调会丢弃。正在发送的文件传输会在页面关闭、连接被放掉或上传取消时于下一个区块停止，主机会丢弃未完成的文件（TCP、WebSocket 与 WebRTC 皆同）。

远程桌面主机（TCP 与 WebSocket）不再让还在验证的连接占用 `max_clients` 的 viewer 名额。`max_pending_handshakes`（默认 8）限制同时验证中的连接数，超过的在 accept 时就拒绝。`auth_timeout`（默认 10 秒，最多 60）涵盖 TLS、WebSocket 升级与 challenge-response，所以不说话的连接 10 秒后就被断开，不再占着名额最多 60 秒。连接要等身份验证通过才占用 viewer 名额；若在验证途中名额被占满，该 viewer 会收到 `AUTH_FAIL "host full"`。两个设置都可用于 `RemoteDesktopHost`、registry 的 `start_host`／`start_ws_host`、`AC_start_remote_host`、`AC_start_ws_host`、`ac_remote_host_start` 与主机分页的高级区。落后的 H.264 viewer 现在会跳到新的关键帧，不再解码参考帧已丢失的 P-frame；主机会向编码器请求该关键帧，整个主机每秒最多一次。JPEG 串流不变。

WebRTC host/viewer 的 `stop()` 最多等待三秒完成软件清理。`PeerStopPending` 保留同一个尚未完成的操作；显式重试只会继续等待。`PeerStopFailed` 保留清理失败的资源供显式重试，成功前禁止重新启动。Multi-viewer host 保留失败的 session 与共享来源。`FolderSyncEngine.stop_confirmed()` 在原工作线程仍存活时返回 `False`。这些结果不代表原生设备已释放；页面销毁后的恢复仍需持久资源保管与重试整合。

主机文件请求会保留原发送工作，直到工作线程退出，重复停止也不会提前释放所有权。停止会通知取消并等待原工作；无法中断的后端操作仍可能让停止保持待完成。

MCP 只读标记不授予 viewer 访问权限。已审查的实时画面与调用者数据运算使用 `read_screen`；文件、设备数据及未知工具需要 `read_data`。别名共用标准名称的权限，较强的明确设置优先。提供图像来源、从环境变量读取配置字段或规划打开本地文件时需要 `read_data`。Anchor locator 的 accessibility／OCR 允许观察实时画面，图像模板需要 `read_data`，VLM 请求需要 `drive_input`。只读调用拒绝捕获产物及 VLM 分支，目录排除可自选 ADB 可执行文件的工具。MCP CI annotations 只返回格式化文本，不写入 stdout。未经审查的 plugin 与 WebRunner 初始化工具不列入只读目录，等待依赖版本的单独审查。

MCP 的 `tools/call` 以可停止的执行进行，列为 `mcp-…`。`notifications/cancelled` 会停掉它：`ac_execute_actions` 的动作列表在下一个动作前停下，`ac_wait_for_image`／`ac_wait_for_pixel` 在轮询中途醒来；该次调用以 `-32800` 回复。`ac_stop_execution` 与其他停止请求以同样方式结束它，报告为工具错误。已经进入后端的单个指令仍会先执行完；例外的是捕获输出的 shell 指令（`ac_shell`、`AC_shell_to_var`），它的进程树会被结束；HTTP 请求（`AC_http_request`、`ac_http_request` 与其他走共用 HTTP client 的调用），它的 socket 会被关闭；以及一次模板匹配、OCR、VLM 定位请求或只读无障碍树遍历，调用不再等它（原生运算或请求在后台跑完、结果丢弃）；这些调用都随即结束。单个手势内的节奏等待也会醒来：`click_mouse` 连点之间的间隔、补间拖拽的每步与稳定停顿（按键在光标停下的位置松开），以及拟人移动与拟人打字的每步、每键延迟。

图像搜索无法使用输入时抛出 `ImageSearchInputException`：模板不存在或读不出、模板是单一颜色、阈值超出 0–1、是 NaN 或不是数字，或 OpenCV 无法匹配的图像。`ImageNotFoundException` 现在只表示搜索跑过、模板不在画面上。两者是兄弟而非父子，所以 `AC_assert_image` 加 `present: false`、`AC_wait_image_gone` 与 `AC_if_image_found` 的 `else` 分支遇到写错的模板路径会失败，不再通过；使用这种模板的图像触发器会被停用并记录，观察者规则、状态机守卫与 anchor locator 则会抛出异常。原本捕获 `ImageNotFoundException` 来处理错误路径的代码，必须同时捕获 `ImageSearchInputException`。

命令抛出框架家族以外的错误（`cv2.error`、`sqlite3.Error`、插件自定义的异常类）时，不再中止整个动作列表：它被记录为该动作的失败，包装成 `AutoControlForeignException`（原异常是它的 `original` 与 `__cause__`），`AC_try`、`AC_retry`、`AC_loop` 与 `AC_parallel` 都把它当作普通的失败动作。`raise_on_error=True` 时抛出的是这个包装。从不收纳的有：断言失败（`AutoControlAssertionException` 与插件自己的 `AssertionError`）、`AC_break`／`AC_continue`、停止请求、取消、`KeyboardInterrupt` 与 `SystemExit`。

在 MCP 的 HTTP 传输上，`resources/subscribe` 属于发送它的 session（`initialize` 返回的 `Mcp-Session-Id`），`notifications/resources/updated` 经该 session 常驻的 `GET` 流送达；没有流打开时到达的更新会被丢弃。结束 session 会释放它的订阅。没有 session 的请求没有可送达的流，会以 `-32600` 拒绝。stdio 传输不变。

REST 主机数据读取与对应 MCP 权限一致：调度、远程 session、USB passthrough 状态、loopback／remote 设备列表及诊断需要 `read_data`。对应已注册的状态命令、`AC_probe_capabilities` 与 `AC_diagnose` 会在运行提供者之前检查权限。只读标记不授予 viewer 访问权；operator／admin 仍可使用。USB 枚举／事件、保留的 inspector 统计与进程 metrics 也需要 `read_data`；`AC_list_usb_devices`、`AC_usb_recent_events`、`AC_inspector_recent`、`AC_inspector_summary` 同样检查此权限。Dashboard 各面板分别显示缺少的权限并清除旧数据；session 刷新成功后也会清除先前的错误状态。未列入权限表的 executor 命令仍属于另一项审查范围。

语音命令（`AC_voice_register`）与 macro（`AC_define_macro`）保留注册者的权限：触发或调用时，每个步骤必须注册者与当前调用端都有权执行才会执行，因此保存的动作列表不会借用 admin 的权限，也不会在 GUI 或 Python 触发时不经检查就执行。只有 macro 的所有者或受信任的本机代码可以重新定义它。匿名 MCP session 以受限的 operator 身份执行，所以即使 RBAC 关闭也适用；没有 RBAC 且不经 MCP 时行为不变。每个具名 executor registry（`AC_cas_put`、`AC_dedup_check`、`AC_idempotency_begin`、`AC_bulkhead_run`、`AC_sequence_observe`、`AC_outbox_enqueue` 背后的 store、window、bulkhead、tracker 与 outbox）最多保存 1,024 个名称（`MAX_REGISTRY_NAMES`）：已有名称照常运作，新名称会抛出 `RegistryFullError`，名称只在进程结束时释放。`AC_generate_sop` 与 `AC_generate_code` 会替换已知的 `${var}`，但 `${secrets.NAME}` 与尚未绑定的名称（例如循环变量）按原样写出。`AC_resolve_ref`／`AC_resolve_refs` 获取的 `env://` 值仍返回给调用端，但在该次运行剩余的期间，日志、journal 与 MCP 审计中都会遮罩，记录的结果与 Script Builder 结果窗格也会遮罩。

主机只读模式对外部提供的目录及后续注册应用相同限制，接收请求及重新核对身份后的调用都检查混合用途参数。MCP 配置的失败截图需要可写入的工具及重新核对后具输入操作权限的调用者；只读调用与 viewer 不会触发截图。这不表示所有依赖包或诊断读取均无初始化副作用。

内部 Windows 进程内存准备工作新增映像文件测量，通过保留的只读 handle 执行有界哈希并保留失败清理供重试。这只是观察到的文件证据，不是已加载代码或 fixture 的身份证明；原生验收尚未完成，且不提供任意地址内存工具。详见[契约](../docs/process_memory_contract.md)。

主机管理的 fixture profile 通过既有目标管理 API 与 GUI JSON 编辑器，将固定 worker 绑定到已审阅的配置路径和摘要。注册不会取得资源；bootstrap 与 configure 都核对部署绑定。明确调用 probe 时，会由有时限的后台 helper 检查静态产物，报告 `static_artifacts_ready`、`fixture_execution=not_run` 与 `native_evidence=not_recorded`。runtime 关闭时，会保留所有权直到诊断 helper 完成回收。fixture 仅在受管 readiness 中取得。配置与映像检查不证明 Python 源码或 DLL 可信。原生执行仍暂停；私有交付格式与限制记载于同一契约。

WebRTC peer 也会保留媒体构造与清理失败的原始资源，观测即时停用完成，并将延后协商绑定原 peer。媒体 producer 关闭会报告待完成或不确定的清理结果，并保留原始资源。音频与录影不会通过不安全的 close／flush 重播宣称成功；LAN close 可明确重试。应用程序 caretaker 与 GUI 整合仍待完成。详见[清理契约](../docs/media_retirement_contract.md)。

HostBrowser 也会拒绝晚到发布，并保留未完成的线程与关闭所有权；对话框整合仍待完成。

MultiViewerHost 可返回含原始 session 清理对象的 offer，延后清理不会停止替换后的连接或画面来源；GUI 接入仍待完成。

主机选定的语义 adapter 可通过既有观察 API 返回多来源报告。fixture 结合经审阅的内存读取与自有只读 IPC snapshot，并在提交前重新核对两者。报告版本 3 由主机程序固定必要字段，分别保留有效字段与各字段的失败原因。缺失来源、冲突与 best-effort 读取不能授权操作或确认完成。版本 1 与 2 会被拒绝。

独立自有 UI 观察 fixture 可通过 `test/fixtures/native_memory/build_fixture.py --kind uia` 构建，静态 manifest 维持 schema 2。内部 launcher 将启动消息绑定保留进程与窗口所有者。限定范围的 UIA reader 核对该窗口、进程与根节点身份，限制树遍历并保护密码字段。只读受管 adapter 延迟创建 COM，通过共用观察 API 保留部分字段结果。

注入调用与隐藏 Python helper 已覆盖限定范围读取、报告与超时回收。原生部署信任、DOM 整合与桌面验收仍待完成，尚未执行原生 UI fixture，也未证明不干扰桌面。

内部自有 UI target 在 attestation 前保留启动器及两个独立映像租约拥有者；
清理会尝试全部资源并保留失败项目供重试。发布锁防止关闭后存入晚到的来源。
原生 factory 仅建立拥有者；原生部署信任及原生验收仍待完成。

主机管理可注册 `uia_fixture` profile，`allowed_tools`、`roots`、`apps` 都为空，
配置只接受 `config_path`／`config_sha256`。固定隔离 worker 在取得资源前核对部署、profile
与目标 pin，两端都拒绝命令。外部任务只有在没有预排动作时可使用空工具集合；
仍须提供完成条件，空计划不能证明完成，UI partial／best-effort 报告仍只供诊断。
注册与 probe 不取得资源；probe 返回 `not_supported` 与 `native_evidence=not_recorded`。
既有目标 API、CLI 与 GUI JSON 编辑器可传递此 profile。注入及隐藏 helper 测试不代表原生信任成立。

主机选定的进程内服务 adapter 可使用封闭的 `service_state` 完成条件：
`{"kind":"service_state","tool":"AC_service_start","state":"running"}`，或 STOP／stopped。
判定须有对应操作的确认回执，以及同一资源所有者在接受后取得的新 SCM 查询。
通过只表示 SCM 报告该状态，不证明原子完成、健康或桌面无干扰。这些工具名称仅属于
adapter 范围，不是全局 executor 指令。现有任务 API 与 GUI JSON 编辑器可传递此条件。
主机审阅的 `service` profile 固定 `config_path`、`config_sha256` 及 `service_key`。
非 ASCII 的键以 Windows 本身的 NT upcase 表做大小写折叠，不用 Python 的大小写映射，
因此 SCM 视为同一服务的各种写法共用同一把锁。
固定 worker 核对部署的服务与操作上限后才接受任务范围。注册、重载与 probe 不读取部署文件
或访问 SCM；原生验收仍待完成。
所有固定路径（各 profile 的 `config_path` 及部署指定的映像文件）都必须是本机磁盘路径：
UNC 共享、`\\.\pipe\` 名称、`\\?\` 设备路径与 `..` 片段一律拒绝，注册 profile 不能让主机把凭据发送到其他机器。
browser profile 也可声明主机审阅的 `semantic_fields`：最多 64 条 `{name, selector, frame?, property}`，property 为 `text`、`value` 或 `visible`。之后每次浏览器观察都会附上共用 observation report 格式的 `semantic_report`。来源绑定受管浏览器 context，新 session 即为新的目标生命周期；元素不存在报告 `not_found`，SDK 拒绝读回的值（密码、隐藏、文件或 `data-secret` 字段）报告 `protected`，读取期间换页则整个来源为 `inconsistent_snapshot`。捕获编号与时间不列入，页面未变时动作前的指纹保持相同。selector 必须唯一，因为 SDK 遇到不唯一的 selector 会让 session 退休。DOM 读取没有 revision，保持 best-effort；实际浏览器验收仍待完成。
`android` 目标 profile（设置 `serial`、`physical_id`、`package`，可选 `adb_port`、`user`、`idle_seconds`；单一 app；工具 `AC_android_tap`／`AC_android_swipe`／`AC_android_key`）经设备端 helper 操作一台设备，helper 须已安装并运行。真机验收仍待完成。
Wayland portal 拒绝或撤销后，`reset_native_input()`（`AC_reset_native_input`、`ac_reset_native_input`、Diagnostics → Actions）会退休缓存的输入会话，让下一次输入重新请求同意；它本身不请求任何授权。
iOS 模拟器可用 `use_ios_simulator(udid)`（`AC_ios_use_simulator`）把安装、文件、剪贴板与录屏改经 `xcrun simctl`；`list_ios_simulators()` 列出已启动的模拟器。
fixture 映像执行前，租约还会拒绝其他账户能更改的位置：从磁盘根目录往下的每一层都必须是实体目录
（不能是 junction 或 symlink），且只有 SYSTEM、Administrators、TrustedInstaller 与当前用户能改名、删除、
改 ACL 或新增文件；租约文件的最终路径也必须等于配置的路径。请把 fixture 部署在 `%LOCALAPPDATA%` 这类受保护目录；
授予 Authenticated Users 修改权限的磁盘根目录（次要磁盘常见）或共享的 `%TEMP%` 会被拒绝。
fixture 在自己的目录启动，只带最小环境变量：仅含系统目录的 `PATH`，不带主机的任何 token 或密钥。
