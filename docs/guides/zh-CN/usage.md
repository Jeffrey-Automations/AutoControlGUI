# 使用 AutoControl

[README](../../../README/README_zh-CN.md) · [文档](../../README.md)

这份指南从单次点击开始，一直到能自己运行的流程。除非另外注明需要什么，所有范例在运行
`python -m pip install je_auto_control` 之后就能使用。

- [鼠标、键盘与屏幕](#鼠标键盘与屏幕)
- [查找屏幕上的东西](#查找屏幕上的东西)
- [用 JSON 编写流程](#用-json-编写流程)
- [录下你的操作](#录下你的操作)
- [出错的时候](#出错的时候)
- [自动运行](#自动运行)
- [密码](#密码)
- [报告与记录](#报告与记录)
- [命令行](#命令行)
- [其他功能](#其他功能)

## 鼠标、键盘与屏幕

```python
import je_auto_control as ac

ac.set_mouse_position(500, 300)
ac.click_mouse("mouse_left")
ac.mouse_scroll(3)
ac.write("Any text, 也可以是中文")
ac.type_keyboard("enter")
ac.hotkey(["ctrl", "shift", "s"])
ac.screenshot("part.png", screen_region=[0, 0, 800, 600])   # 左、上、右、下
print(ac.get_pixel(10, 10))
```

以下按键名称在每个平台都能使用：`ctrl`、`shift`、`alt`、`enter`、`esc`、`tab`、`space`、`backspace`、方向键
（`up`、`down`、`left`、`right`）、`home`、`end`、`pageup`、`pagedown`、`help`、英文字母、数字，以及 `f1` 到 `f20`。
其他名称只属于某些平台，例如 macOS 的 `command` 与其他平台的 `win`。`ac.keyboard_keys_table` 有你这台电脑接受的所有名称。

## 查找屏幕上的东西

窗口一移动，坐标就不对了，所以改用查找的方式。请由上往下，选第一个适用于你的程序的方法：

| 方法 | 适用情况 | Python | JSON 文件 |
|---|---|---|---|
| 名称（无障碍功能） | 程序有替控件命名，多数程序都有 | `click_accessibility_element(name="Save")` | `AC_a11y_click` |
| 图片 | 外观固定不变 | `locate_and_click("save.png", "mouse_left")` | `AC_locate_and_click` |
| 文字（OCR） | 只有文字是确定的 | `click_text("Save")` | `AC_click_text` |
| 描述（视觉模型） | 其他方法都不适用 | `click_by_description("the Save button")` | `AC_vlm_click` |

识别文字需要 [OCR 引擎](setup.md#ocr视觉模型与语言模型)，用描述查找需要视觉模型。

除非另外指定，图片必须完全相符。`detect_threshold=0.9` 允许细微差异，最低建议设为 `0.8`。

程序需要时间反应，所以请等待目标出现，不要等固定的秒数：

```python
x, y = ac.wait_for_text("Welcome", timeout=15)
```

在 JSON 文件中，对应的命令是 `AC_wait_text`、`AC_wait_image` 与 `AC_wait_pixel`。

### 程序更新时

`self_heal_click` 先用图片查找，找不到时再询问视觉模型。它会记下做了什么，方便以后更换图片：

```python
ac.self_heal_click(template_path="save.png", description="the Save button")
```

[自我修复章节](../../source/Zh/doc/new_features/healing_evaluation_doc.rst)说明如何检查点击的结果与更新图片。

## 用 JSON 编写流程

流程是一串步骤，每个步骤是一个命令与它的参数：

```json
[
  ["AC_write", {"write_string": "Hello ${who}"}],
  ["AC_hotkey", {"key_code_list": ["enter"]}]
]
```

```bash
je_auto_control run hello.json --var who=world
```

共有 931 个 `AC_*` 命令。`je_auto_control list-commands --filter mouse` 可以用名称查找，窗口的“脚本编辑器”会显示每个命令的参数。
在 Python 中，用 `ac.execute_action(ac.read_action_json("hello.json"))` 运行流程。

### 变量

步骤运行时，`${who}` 会换成实际的值。值可以来自 `--var who=world`、流程中的 `AC_set_var`，或循环。`AC_set_var` 轮到它时才运行，
并会覆盖同名的 `--var`，所以要从命令行给的名称，就不要在流程中设置。`--var count=10` 是数字；不是有效 JSON 的内容则当作文字。

### 判断、重复与恢复

```json
[
  ["AC_retry", {"max_attempts": 3, "body": [
    ["AC_a11y_click", {"name": "Sign in"}],
    ["AC_wait_text", {"target": "Welcome", "timeout": 10}]
  ]}],
  ["AC_if_image_found", {"image": "update.png",
    "then": [["AC_a11y_click", {"name": "Later"}]]}],
  ["AC_for_each_row", {"source": {"kind": "csv", "path": "people.csv"}, "as": "person", "body": [
    ["AC_write", {"write_string": "${person.name}"}],
    ["AC_type_keyboard", {"keycode": "enter"}]
  ]}],
  ["AC_try", {
    "body": [["AC_assert_text", {"text": "Saved"}]],
    "error_var": "why",
    "catch": [["AC_screenshot", {"file_path": "failed.png"}]],
    "finally": [["AC_a11y_click", {"name": "Close"}]]}]
]
```

- `AC_for_each_row` 可以读取 CSV、JSON、SQLite 与 Excel。`${person.name}` 是名为 `name` 的字段。
- `AC_loop`、`AC_for_each`、`AC_while_var`、`AC_break` 与 `AC_continue` 用来重复；`AC_if_var` 用来比较变量。
- `AC_parallel` 同时运行多个分支；`AC_define_macro` 配合 `AC_call_macro` 可以重复使用步骤。

每个命令的说明请看[执行器章节](../../source/Zh/doc/keyword_and_executor/keyword_and_executor_doc.rst)。

### 检查结果

屏幕、文件或值不符合预期时，`AC_assert_text`、`AC_assert_image` 与其他 `AC_assert_*` 命令会失败。要把多个流程当作测试套件运行并取得
JUnit 报告，请用 `AC_run_suite`。

## 录下你的操作

```bash
je_auto_control record out.json --duration 10
je_auto_control run out.json
```

不加 `--duration` 时，在终端按 Enter 停止。录制的内容是坐标，所以重要的点击请换成[上面四种方法](#查找屏幕上的东西)之一。
窗口的“录制编辑器”页可以剪辑录制内容，也能调整速度。

## 出错的时候

这个库的错误都是 `AutoControlException`，用一个 `except` 就能全部接住：

```python
try:
    ac.locate_and_click("save.png", "mouse_left", detect_threshold=0.9)
except ac.ImageNotFoundException:
    print("The button is not on the screen")
except ac.AutoControlException as error:
    print("Something else failed:", error)
```

`ImageNotFoundException` 表示查找过程正常，但屏幕上没有那张图片。`ImageSearchInputException` 表示无法查找：文件不存在或损坏、图片只有一种颜色，
或阈值不在 0 到 1 之间。因此检查“某个东西不存在”时，不会因为文件名打错而误判为通过。

步骤失败时，流程的反应取决于它在哪里：

- 单独的步骤：错误会写进结果，流程继续运行。`je_auto_control run` 最后会以退出码 1 结束。
- `AC_assert_*` 失败：流程在那里停止。
- 在 `AC_retry` 内：从头重新运行内容，最多 `max_attempts` 次。最后一次仍失败时，这个步骤就算失败。
- 在 `AC_try` 内：跳过其余内容，运行 `catch`，再运行 `finally`，然后流程继续。`AC_assert_*` 失败时也是如此。

在 Python 中，`execute_action(steps, raise_on_error=True)` 会在第一个错误停止。

要把调查失败所需的数据交给别人，可以用以下命令，其中的机密会先移除：

```bash
je_auto_control failure-bundle failure.zip --error "The login timed out"
```

### 停止流程

在窗口按 Ctrl+4 或“停止”会结束所有运行中的工作，再按一次连 `finally` 的步骤也会结束。要从程序或另一个流程停止，请用
`AC_run_stoppable` 与 `AC_stop_execution`，详见[执行器章节](../../source/Zh/doc/keyword_and_executor/keyword_and_executor_doc.rst)中停止运行的说明。

## 自动运行

```python
import time
import je_auto_control as ac

ac.default_scheduler.add_job("backup.json", interval_seconds=3600)       # 每小时
ac.default_scheduler.add_cron_job("report.json", "0 9 * * 1-5")          # 工作日 09:00
ac.default_scheduler.start()

ac.default_hotkey_daemon.bind("ctrl+alt+1", "hello.json")
ac.default_hotkey_daemon.start()

while True:                                                              # 这个程序运行时，它们才会工作
    time.sleep(60)
```

触发器可以在图片或窗口出现、像素变化或文件写入时运行流程，Webhook 与收到的邮件也可以。窗口中每一种都有专属页面，首页则有开关。

在 Windows，以及装有 Xvfb 的 Linux 上，流程可以在[后台桌面](../../source/Zh/doc/background_desktop/background_desktop_doc.rst)运行，
你可以同时使用电脑。

## 密码

不要把密码写在流程文件里。保险库会用你选的密码短语加密：

```python
import je_auto_control as ac

ac.default_secret_manager.initialize("a long passphrase")      # 只需一次；之后用 .unlock("a long passphrase")
ac.default_secret_manager.set("bank", "the password")
```

在流程中这样使用：`["AC_write_secret", {"secret": "${secrets.bank}"}]`。在日志、运行日志、报告与错误中，它的值会换成 `***`。
运行流程的程序必须先解锁保险库，可以用 `AC_secret_unlock` 或在 Python 中解锁。

## 报告与记录

- `AC_generate_html_report`、`AC_generate_json_report` 与 `AC_generate_xml_report` 写出流程做了什么。
- `je_auto_control run flow.json --history` 把这次运行加入记录，可在窗口的“执行记录”页查看。
- `je_auto_control run flow.json --journal run.jsonl` 保存每个步骤与结果，并移除机密。`je_auto_control journal run.jsonl` 用来读取；
  `codegen --from-log` 可以把它转成 Python、pytest 或 Robot Framework 代码，请看
  [日志候选代码](../../source/Zh/doc/journal_candidates/journal_candidates_doc.rst)。

## 命令行

```bash
je_auto_control run flow.json [--var name=value] [--dry-run] [--history] [--journal run.jsonl]
je_auto_control validate flow.json              # 也可以写成 lint
je_auto_control fmt flow.json [--check]         # 整理文件格式，或检查是否已整理
je_auto_control list-commands [--filter mouse] [--json]
je_auto_control record out.json [--duration 5]
je_auto_control journal run.jsonl [--run-id ID] [--limit 100]
je_auto_control codegen flow.json --target pytest -o test_flow.py
je_auto_control failure-bundle failure.zip --error "what happened"
je_auto_control start-server --port 9938        # 以 TCP 接收命令，需要令牌
je_auto_control start-rest --port 9939          # REST API 与仪表板
je_auto_control users --help                    # 谁可以使用服务器，以及可以做什么
je_auto_control version
```

`--dry-run` 只列出步骤，不会运行。所有选项请看[命令行章节](../../source/Zh/doc/cli/cli_doc.rst)。

## 其他功能

`je_auto_control list-commands` 会列出全部 931 个命令。下列每个领域在窗口中都有页面，在[完整手册](../../source/index.rst)中都有章节。

| 要做的事 | 请看 |
|---|---|
| 排列窗口、使用剪贴板 | `list_windows`、`focus_window`、`get_clipboard`、`set_clipboard` |
| 让模型规划或运行工作 | `run_from_description`、`run_agent`、[代理与集成](integrations.md) |
| 控制另一台电脑、分享 USB 设备 | `RemoteDesktopHost`、`RemoteDesktopViewer`、[代理与集成](integrations.md) |
| 控制手机 | [移动设备](../../source/Zh/doc/mobile/mobile_doc.rst) |
| 读取 PDF、Excel、Word 与网络服务 | `AC_pdf_to_var`、`AC_read_workbook`、`AC_read_document`、`AC_http_request` |
| 收到邮件时运行流程 | `AC_email_trigger_*` 命令 |
| 测量与监视 | `run_diagnostics`、`default_metric_registry` |
| 在多台电脑间共用设置 | [因果同步](../../source/Zh/doc/causal_sync/causal_sync_doc.rst)（实验性） |

[architecture_explore.md](../../../architecture_explore.md) 列出每个模块。
