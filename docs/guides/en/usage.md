# Using AutoControl

[README](../../../README.md) · [Documentation](../../README.md)

This guide goes from single clicks to flows that run without you. Every example works after
`python -m pip install je_auto_control`, except where it names something else it needs.

- [Mouse, keyboard and screen](#mouse-keyboard-and-screen)
- [Find things on the screen](#find-things-on-the-screen)
- [Write a flow in JSON](#write-a-flow-in-json)
- [Record what you do](#record-what-you-do)
- [When something goes wrong](#when-something-goes-wrong)
- [Run without you](#run-without-you)
- [Passwords](#passwords)
- [Reports and history](#reports-and-history)
- [The command line](#the-command-line)
- [What else there is](#what-else-there-is)

## Mouse, keyboard and screen

```python
import je_auto_control as ac

ac.set_mouse_position(500, 300)
ac.click_mouse("mouse_left")
ac.mouse_scroll(3)
ac.write("Any text, 也可以是中文")
ac.type_keyboard("enter")
ac.hotkey(["ctrl", "shift", "s"])
ac.screenshot("part.png", screen_region=[0, 0, 800, 600])   # left, top, right, bottom
print(ac.get_pixel(10, 10))
```

These key names work on every platform: `ctrl`, `shift`, `alt`, `enter`, `esc`, `tab`, `space`, `backspace`, the
arrows (`up`, `down`, `left`, `right`), `home`, `end`, `pageup`, `pagedown`, `help`, letters, digits and `f1` to
`f20`. Others belong to one platform, such as `command` on macOS and `win` elsewhere.
`ac.keyboard_keys_table` holds every name the computer you are on accepts.

## Find things on the screen

A position is only right until a window moves. Look for the thing instead, in the first of these ways that works for
your program:

| Way | Use it when | Python | In a JSON file |
|---|---|---|---|
| Name (accessibility) | the program names its controls, as most do | `click_accessibility_element(name="Save")` | `AC_a11y_click` |
| Picture | the thing always looks the same | `locate_and_click("save.png", "mouse_left")` | `AC_locate_and_click` |
| Text (OCR) | only the words are certain | `click_text("Save")` | `AC_click_text` |
| Description (vision model) | nothing else fits | `click_by_description("the Save button")` | `AC_vlm_click` |

Text needs an [OCR engine](setup.md#ocr-vision-and-language-models), descriptions need a vision model.

A picture has to match exactly unless you say otherwise. `detect_threshold=0.9` allows small differences, and
`0.8` is a reasonable lowest value.

Programs take time, so wait for the thing rather than for a number of seconds:

```python
x, y = ac.wait_for_text("Welcome", timeout=15)
```

In a JSON file the same is `AC_wait_text`, `AC_wait_image` and `AC_wait_pixel`.

### When the program changes

`self_heal_click` tries the picture first and asks a vision model when the picture is no longer found. It records what
it did, so you can replace the picture later:

```python
ac.self_heal_click(template_path="save.png", description="the Save button")
```

The [self-healing chapter](../../source/Eng/doc/new_features/healing_evaluation_doc.rst) covers checking the result of
a click and updating the pictures.

## Write a flow in JSON

A flow is a list of steps. Each step is a command and its arguments:

```json
[
  ["AC_write", {"write_string": "Hello ${who}"}],
  ["AC_hotkey", {"key_code_list": ["enter"]}]
]
```

```bash
je_auto_control run hello.json --var who=world
```

There are 934 `AC_*` commands. `je_auto_control list-commands --filter mouse` finds one by name, and the Script
Builder in the window shows the arguments of each. From Python, run a flow with
`ac.execute_action(ac.read_action_json("hello.json"))`.

### Variables

`${who}` is replaced when the step runs. A value comes from `--var who=world`, from `AC_set_var` in the flow, or from
a loop. `AC_set_var` runs when its turn comes and replaces a `--var` of the same name, so leave a name out of the flow
if it is meant to come from the command line. `--var count=10` is a number; anything that is not valid JSON is text.

### Decide, repeat, recover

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

- `AC_for_each_row` reads CSV, JSON, SQLite and Excel. `${person.name}` is the column `name`.
- `AC_loop`, `AC_for_each`, `AC_while_var`, `AC_break` and `AC_continue` repeat; `AC_if_var` compares a variable.
- `AC_parallel` runs branches at the same time, and `AC_define_macro` with `AC_call_macro` reuses steps.

[The executor chapter](../../source/Eng/doc/keyword_and_executor/keyword_and_executor_doc.rst) describes each of them.

### Check a result

`AC_assert_text`, `AC_assert_image` and the other `AC_assert_*` commands fail when the screen, a file or a value is not
as expected. To run several flows as a test suite and get a JUnit report, use `AC_run_suite`.

## Record what you do

```bash
je_auto_control record out.json --duration 10
je_auto_control run out.json
```

Without `--duration`, press Enter in the terminal to stop. A recording holds positions, so replace the clicks that
matter with one of the [four ways above](#find-things-on-the-screen). The window's Recording Editor cuts and slows
down a recording.

## When something goes wrong

Every error of the library is an `AutoControlException`, so one `except` catches them all:

```python
try:
    ac.locate_and_click("save.png", "mouse_left", detect_threshold=0.9)
except ac.ImageNotFoundException:
    print("The button is not on the screen")
except ac.AutoControlException as error:
    print("Something else failed:", error)
```

`ImageNotFoundException` means the search worked and the picture is not there. `ImageSearchInputException` means the
search could not run: the file is missing or damaged, the picture has one colour only, or the threshold is not between
0 and 1. A check for something being absent therefore never passes because of a misspelt file name.

What a failed step does to a flow depends on where it is:

- On its own: its error goes into the result and the flow continues. `je_auto_control run` ends with exit code 1.
- A failed `AC_assert_*`: the flow stops there.
- Inside `AC_retry`: the body starts again, up to `max_attempts` times. If the last attempt fails, so does the step.
- Inside `AC_try`: the rest of the body is skipped, `catch` runs, then `finally`, and the flow continues. This holds for
  a failed `AC_assert_*` as well.

In Python, `execute_action(steps, raise_on_error=True)` stops at the first error.

To send somebody what they need to look into a failure, with secrets removed:

```bash
je_auto_control failure-bundle failure.zip --error "The login timed out"
```

### Stop a flow

Ctrl+4 or **Stop** in the window ends whatever runs. A second press also ends the `finally` steps. From a program or
another flow, use `AC_run_stoppable` and `AC_stop_execution`; see *Stopping a run* in
[the executor chapter](../../source/Eng/doc/keyword_and_executor/keyword_and_executor_doc.rst).

## Run without you

```python
import time
import je_auto_control as ac

ac.default_scheduler.add_job("backup.json", interval_seconds=3600)       # every hour
ac.default_scheduler.add_cron_job("report.json", "0 9 * * 1-5")          # 09:00 on weekdays
ac.default_scheduler.start()

ac.default_hotkey_daemon.bind("ctrl+alt+1", "hello.json")
ac.default_hotkey_daemon.start()

while True:                                                              # they run while this program does
    time.sleep(60)
```

Triggers run a flow when a picture or window appears, a pixel changes or a file is written. Webhooks and incoming mail
can start one too. The window has a page for each, and switches for all of them on Home.

On Windows, and on Linux with Xvfb, a flow can work on a
[background desktop](../../source/Eng/doc/background_desktop/background_desktop_doc.rst) while you use the computer.

## Passwords

Keep passwords out of flow files. The vault encrypts them with a passphrase of your choice:

```python
import je_auto_control as ac

ac.default_secret_manager.initialize("a long passphrase")      # once; later: .unlock("a long passphrase")
ac.default_secret_manager.set("bank", "the password")
```

A flow uses it as `["AC_write_secret", {"secret": "${secrets.bank}"}]`. The value is replaced by `***` in logs,
journals, reports and errors. The vault has to be unlocked in the program that runs the flow, with
`AC_secret_unlock` or from Python.

## Reports and history

- `AC_generate_html_report`, `AC_generate_json_report` and `AC_generate_xml_report` write what the flow did.
- `je_auto_control run flow.json --history` adds the run to the history the window shows under Run History.
- `je_auto_control run flow.json --journal run.jsonl` keeps every step with its result, secrets removed.
  `je_auto_control journal run.jsonl` reads it, and `codegen --from-log` makes Python, pytest or Robot Framework code
  from it; see [journal candidates](../../source/Eng/doc/journal_candidates/journal_candidates_doc.rst).

## The command line

```bash
je_auto_control run flow.json [--var name=value] [--dry-run] [--history] [--journal run.jsonl]
je_auto_control validate flow.json              # also: lint
je_auto_control fmt flow.json [--check]         # tidy the file, or say whether it is tidy
je_auto_control list-commands [--filter mouse] [--json]
je_auto_control record out.json [--duration 5]
je_auto_control journal run.jsonl [--run-id ID] [--limit 100]
je_auto_control codegen flow.json --target pytest -o test_flow.py
je_auto_control failure-bundle failure.zip --error "what happened"
je_auto_control start-server --port 9938        # TCP commands, with a token
je_auto_control start-rest --port 9939          # REST API and dashboard
je_auto_control users --help                    # who may use the servers, and for what
je_auto_control version
```

`--dry-run` lists the steps and does none of them. [The CLI chapter](../../source/Eng/doc/cli/cli_doc.rst) has every
option.

## What else there is

`je_auto_control list-commands` prints all 934 commands. The window has a page for each of these areas, and
[the full manual](../../source/index.rst) has a chapter.

| To | Look at |
|---|---|
| Arrange windows, use the clipboard | `list_windows`, `focus_window`, `get_clipboard`, `set_clipboard` |
| Let a model plan or do the work | `run_from_description`, `run_agent`, [Agents and integrations](integrations.md) |
| Control another computer, share USB devices | `RemoteDesktopHost`, `RemoteDesktopViewer`, [Agents and integrations](integrations.md) |
| Control a phone | [Mobile devices](../../source/Eng/doc/mobile/mobile_doc.rst) |
| Read PDF, Excel, Word and web services | `AC_pdf_to_var`, `AC_read_workbook`, `AC_read_document`, `AC_http_request` |
| Start a flow when mail arrives | the `AC_email_trigger_*` commands |
| Measure and watch | `run_diagnostics`, `default_metric_registry` |
| Share settings between computers | [Causal sync](../../source/Eng/doc/causal_sync/causal_sync_doc.rst) (experimental) |

[architecture_explore.md](../../../architecture_explore.md) lists every module.
