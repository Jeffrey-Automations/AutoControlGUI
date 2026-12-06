# Python、JSON 与命令行用法

[README](../../../README/README_zh-CN.md) · [文档总索引](../../README.md)

## 为什么选择 AutoControl

- **一套 API 覆盖七大平台：** `wrapper/platform_wrapper.py` 在导入时自动选择后端，同一份脚本可在 Windows、macOS、Linux（X11 / Wayland）、BSD、Android 与 iOS 运行。
- **无需编写 Python 也能自动化：** 927 个 `AC_*` 命令覆盖全部核心能力，一份 JSON 文件即可表达变量、循环、分支、重试、`try/catch`、宏与断言。
- **默认无头且按需懒加载：** `import je_auto_control` 绝不导入 Qt；公开导出在首次访问时才加载对应模块（`__all__` 与 `dir()` 可直接检索而不触发全量导入）；在 X11 上导入阶段不会连接显示器或启动键盘监听，直到真正执行操作或读取 `keyboard_keys_table`。
- **四种元素定位方式自由组合：** 图像模板匹配、OCR、原生无障碍树与视觉语言模型（VLM），支持锚点定位与自愈回退。
- **轻量核心依赖：** REST 服务器、JSON Schema 校验器、JWT、TOTP、WebSocket 帧、ACME 客户端、USB/IP 协议与 Prometheus 指标全部使用 Python 标准库实现。

## 选择合适的自动化层

根据目标界面选择最小巧的工具：

| 使用场景 | 推荐工具 |
|---|---|
| 纯浏览器 DOM 或 Web API 测试 | Playwright / Selenium |
| 简单鼠标与键盘脚本 | PyAutoGUI 或 AutoControl |
| 原生桌面应用自动化（Win32 / Qt / GTK / macOS / Electron） | **AutoControl** |
| 无障碍树、OCR 或视觉模型 GUI 自动化 | **AutoControl** |
| 具备自愈能力的跨平台 UI 定位 | **AutoControl** |
| 让 AI Agent 控制真实桌面 | **AutoControl + MCP** |
| 可移植的声明式 JSON 自动化工作流 | **AutoControl** |

---

## 60 秒快速上手

### 1. Python 库

```python
import je_auto_control as ac

ac.set_mouse_position(500, 300)
ac.click_mouse("mouse_left")
ac.write("Hello World")
ac.hotkey(["ctrl_l", "s"])

x, y = ac.locate_image_center("save_button.png", detect_threshold=0.9)
ac.click_text("Submit")                              # OCR 文字点击
ac.click_accessibility_element(name="OK")            # 无障碍树点击
ac.click_by_description("the green Submit button")   # 视觉模型定位
ac.screenshot("shot.png", screen_region=[0, 0, 800, 600])
```

### 2. JSON 动作文件（`flow.json`）

```json
[
  ["AC_set_var", {"name": "user", "value": "alice"}],
  ["AC_locate_and_click", {"image": "login.png", "mouse_keycode": "mouse_left"}],
  ["AC_write", {"write_string": "${user}"}],
  ["AC_retry", {"max_attempts": 3, "body": [
    ["AC_wait_text", {"target": "Welcome", "timeout": 10}]
  ]}],
  ["AC_assert_text", {"text": "Welcome"}],
  ["AC_generate_html_report", {"html_name": "report"}]
]
```

```bash
je_auto_control run flow.json --var user=bob
je_auto_control run flow.json --dry-run   # 预览步骤但不发送输入
```

### 3. 桌面 GUI

```bash
pip install "je_auto_control[gui]"
python -c "import je_auto_control; je_auto_control.start_autocontrol_gui()"
```

在 GUI 中录制流程并用 **Script Builder** 编辑后，保存的正是 CLI 可直接执行的同一种 JSON 动作文件。*（注：`python -m je_auto_control` 是旧版 CLI 运行器，并非启动 GUI。）*

---

## 功能总览表

所有功能均支持无头运行；在 GUI 中，各标签页操作统一放在窗口的 **Actions** 菜单里。

| 功能领域 | Python API | `AC_*` 命令 | GUI 标签页 |
|---|---|---|---|
| **鼠标控制** | `click_mouse`、`set_mouse_position`、`mouse_scroll`、`tween_drag`、`drag_path` | `AC_click_mouse`、`AC_tween_drag`、`AC_drag_path` | Auto Click |
| **键盘控制** | `write`、`write_secret`、`hotkey`、`type_keyboard`、`keyboard_key_name` | `AC_write`、`AC_write_secret`、`AC_hotkey` | Auto Click |
| **屏幕与像素** | `screenshot`、`screen_size`、`get_pixel` | `AC_screenshot` | Screenshot |
| **图像匹配** | `locate_image_center`、`locate_and_click` | `AC_locate_and_click` | Image Detect |
| **OCR 文字** | `click_text`、`wait_for_text`、`read_text_in_region`、`ocr_status` | `AC_click_text`、`AC_wait_text`、`AC_ocr_status` | OCR Reader |
| **无障碍树** | `find_accessibility_element`、`click_accessibility_element` | `AC_a11y_find`、`AC_a11y_click` | Accessibility |
| **视觉模型定位** | `locate_by_description`、`click_by_description` | `AC_vlm_locate`、`AC_vlm_click` | VLM |
| **锚点定位** | — | `AC_anchor_click`、`AC_anchor_locate` | — |
| **自愈定位器** | `self_heal_run`、`self_heal_locate`、`self_heal_click` | `AC_self_heal_click`、`AC_self_heal_run` | Self-Healing |
| **自然语言规划** | `plan_actions`、`run_from_description` | `AC_llm_plan` | LLM Planner |
| **Computer-Use Agent** | `AgentLoop`、`run_agent` | `AC_run_agent` | Computer Use |
| **后台桌面** | `BackgroundDesktop`、`open_background_desktop`、`background_capture`、`background_click`、`background_type` | `AC_background_desktop_*` | Background Desktop |
| **后台回归测试** | `run_background_regression`、`CliAgentBackend` | `AC_background_regression` | Background Desktop（Actions） |
| **录制与回放** | `record`、`stop_record` | `AC_record`、`AC_stop_record` | Record |
| **JSON 脚本执行** | `execute_action`、`execute_files` | 全部 927 个命令 | Script、Script Builder |
| **变量与流程控制** | `execute_action_with_vars` | `AC_set_var`、`AC_loop`、`AC_for_each`、`AC_try`、`AC_retry` | Variables |
| **数据驱动执行** | — | `AC_for_each_row`（CSV / JSON / SQLite / Excel） | Data Sources |
| **断言验证** | `assert_text`、`assert_image` | `AC_assert_text`（另含 20+ 种） | Assertions |
| **测试套件** | `run_suite` | `AC_run_suite` | Test Suites |
| **调度 / 热键 / 触发器** | `default_scheduler`、`default_hotkey_daemon`、`default_trigger_engine` | `AC_email_trigger_add` 等 | Scheduler、Hotkeys、Triggers、Webhooks、Email |
| **窗口管理** *（Win / macOS / X11）* | `list_windows`、`focus_window` | `AC_focus_window`、`AC_snap_window` | Window Manager |
| **剪贴板（文字与图片）** | `get_clipboard`、`set_clipboard`、`get_clipboard_image`、`set_clipboard_image` | `AC_clipboard_get`、`AC_clipboard_set`、`AC_clipboard_*_image` | — |
| **远程桌面与 USB** | `RemoteDesktopHost`、`RemoteDesktopViewer`、`list_usb_devices`、`enable_usb_passthrough` | `AC_start_remote_host`、`AC_remote_connect`、`AC_usb_*` | Remote Desktop、USB Devices、USB Share |
| **密钥库** | `default_secret_manager` | `AC_secret_set` + `${secrets.NAME}` | Secrets |
| **报告、历史与动作日志** | `generate_html_report`、`HistoryStore`、`manual_history_scope`、`execute_journal_run`、`inspect_journal` | `AC_generate_html_report`、`AC_history_*`、`AC_journal_*` | Report、Run History |
| **可观测性与诊断** | `default_metric_registry`、`render_metrics_text`、`run_diagnostics` | `AC_diagnose` | Diagnostics |
| **测试代码生成** | `generate_code`、`generate_candidate_from_log` | `AC_generate_code`、`AC_generate_candidate_from_log` | Script Builder、Recording Editor |

除上表外，`je_auto_control/utils/` 共包含 **315** 个无头子包，完整模块地图见 [architecture_explore.md](../../../architecture_explore.md)。

---

## 错误处理与安全边界

### 图像搜索：屏幕未找到 vs. 输入不可用
AutoControl 在 `AutoControlException` 下区分两个互不继承的并列异常：
- **`ImageNotFoundException`**：搜索正常执行，但模板不在屏幕上。
- **`ImageSearchInputException`**：输入本身无法匹配（文件缺失或损坏、纯色模板、阈值超出 `0..1` 或 `NaN`、OpenCV 错误）。

因此 `AC_assert_image`（`present: false`）、`AC_wait_image_gone` 与 `AC_if_image_found` 的 `else` 分支遇到拼错的路径时会明确失败，不会误判通过。自愈定位仍会回退到 VLM 并记录失败原因。

### 外部异常收纳
当命令抛出框架外异常（如 `cv2.error`、`sqlite3.Error` 或插件自定义异常）时，执行器会包装为 **`AutoControlForeignException`**（通过 `.original` 与 `__cause__` 保留原异常）。在 `raise_on_error=False` 下仅记为该步失败，交由 `AC_try`、`AC_retry`、`AC_loop` 与 `AC_parallel` 正常处理；断言失败（`AutoControlAssertionException` / `AssertionError`）、`AC_break`/`AC_continue`、停止/取消请求、`KeyboardInterrupt` 与 `SystemExit` 始终直接向上传播。

### 密钥脱敏与具名 Registry 上限
- **自动脱敏：** `${secrets.NAME}` 与 `env://`（`AC_resolve_ref` / `AC_resolve_refs`）获取的值在本次运行期间会自动在日志、journal、MCP 审计、报告、CLI stderr 以及并行/DAG worker 中脱敏为 `***`，同时向调用方返回真实值。`AC_generate_sop` 与 `AC_generate_code` 会原样保留 `${secrets.NAME}` 和未绑定变量。
- **Registry 数量上限（`MAX_REGISTRY_NAMES = 1024`）：** `AC_cas_*`、`AC_dedup_check`、`AC_idempotency_*`、`AC_bulkhead_run`、`AC_sequence_observe` 与 `AC_outbox_*` 背后的内存存储最多容纳 1,024 个名称，超出抛出 `RegistryFullError`。

---

## 自愈定位、动作日志与运行历史

### 自愈定位器与模板候选版本
- **共享截图：** 实时图像 / VLM 自愈共享单次逻辑截图（`screen_region = [left, top, right, bottom]`），点击前检查取消标志，并记录 schema-v2 审计字段（帧哈希、运行/步骤 ID、后端/模型与耗时）。
- **事后验证（`self_heal_run`）：** 默认仅定位；传入 `operation="click"` 并配合 `VerificationRequest(verifier=...)`（Python 回调）或 `VerificationRequest(description=...)`（VLM 条件）可在点击后验证效果（`verified` 为 `True`、`False` 或 `unknown`）。
- **查看原始步骤：** 通过 `inspect_heal_source(path, run_id, step_id)`（`AC_self_heal_source` / **Self-Healing → Actions → Inspect original step**）只读查看触发自愈的原始 journal 快照。
- **模板更新流程：** 使用 `create_template_candidate`、`preview_template_candidate`、`verify_template_candidate`、`accept_template_candidate` 与 `revert_template_candidate` 在固定数据集上验证后再原子替换或回滚模板（见 `python -m examples.template_candidates` 与 [benchmarks/self_healing/README.md](../../../benchmarks/self_healing/README.md)）。

### 结构化动作日志、运行历史与代码候选
- **动作日志（Action Journal）：** 使用 `journal_scope` / `execute_journal_run`（`AC_journal_capture`、CLI `run script.json --journal run.jsonl`）记录每步生命周期快照，并用 `inspect_journal`（`AC_journal_read`、CLI `journal run.jsonl` 或 **Run History** 浏览器）查看脱敏记录。
- **手动运行历史：** 通过 `manual_history_scope`、`AC_history_capture`、CLI `run --history` 或 GUI **Record in Run History** 将手动运行写入历史记录。
- **日志生成代码候选：** 使用 `generate_candidate_from_log`（`codegen --from-log run.jsonl --run-id ID` 或 **Actions → Review journal candidate**）将日志整理为通过静态与 dry-run 检查的 Python / pytest / Robot 候选代码，详见[日志候选指南](../../source/Zh/doc/journal_candidates/journal_candidates_doc.rst)。

---

## 配置同步与远程文件／剪贴板传输

- **持久化配置与因果同步（实验性）：** `ConfigStore` 支持条件式 CAS 写入（`base_revision`、`operation_id`）；`CausalConfigStore`、`SyncOutbox`、`CausalSyncClient`、`SyncWorkspace` 与 `SyncAssetStore` 支持 v3 因果冲突保留、节点控制（`register`/`ack`/`collect`/`retire`/`full_resync`）、分块引用资产及七类原生配置文件导出/加载（`load_sync_profile` 与 **Workspace Sync** 标签页）。详见[因果同步指南](../../source/Zh/doc/causal_sync/causal_sync_doc.rst)与[持久化配置指南](../../source/Zh/doc/config_store/config_store_doc.rst)。
- **远程桌面文件夹同步与剪贴板：**
  - `FolderSyncEngine` 基于 SHA-256 内容比对变更、重启保留离线编辑，使用 `FileReceiveReceipt` 避免回声循环，并支持 `require_commit=True`（GUI 文件夹同步强制开启）确保对端原子落盘后才推进同步状态。
  - 原生接收端在断线或取消时自动丢弃未完成文件；GUI 重连同一主机指纹与目录时可复用内存基线。
  - TCP / WebSocket 剪贴板推送在每次读写前重新校验连接、鉴权与权限，且绝不自动转发收到的剪贴板数据。

---

## 命令行界面（CLI）

每次 `je_auto_control run` 都拥有全新的变量作用域。`--var name=value` 会优先按 JSON 解析（例如 `count=10` 解析为整数），否则保留为字符串；任一动作失败均返回退出码 `1`。

```bash
je_auto_control run script.json [--var name=value] [--dry-run] [--allow-package NAME] [--history] [--journal run.jsonl]
je_auto_control validate script.json          # 别名：lint
je_auto_control fmt script.json [--check]
je_auto_control list-commands [--filter mouse] [--json]
je_auto_control record out.json [--duration 5]
je_auto_control journal run.jsonl [--run-id ID] [--limit 100]
je_auto_control codegen script.json --target pytest -o test_flow.py
je_auto_control failure-bundle failure.zip --error "login timed out"
je_auto_control list-jobs
je_auto_control start-server --port 9938      # 需认证的 TCP Socket 服务器（--token、--token-file、--no-auth）
je_auto_control start-rest   --port 9939      # REST API + Dashboard + Swagger
je_auto_control version
```

在 [TestPioneer](https://github.com/Integration-Automation/TestPioneer) 环境（设置了 `TEST_PIONEER_ARTIFACT_DIR`）下，以相对文件名请求的 HTML / JSON / XML 报告会自动写入该产物目录。
