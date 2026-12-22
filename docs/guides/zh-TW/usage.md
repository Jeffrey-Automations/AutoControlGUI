# 使用 AutoControl

[README](../../../README/README_zh-TW.md) · [文件](../../README.md)

這份指南從單次點擊開始，一直到能自己執行的流程。除非另外註明需要什麼，所有範例在執行
`python -m pip install je_auto_control` 之後就能使用。

- [滑鼠、鍵盤與畫面](#滑鼠鍵盤與畫面)
- [尋找畫面上的東西](#尋找畫面上的東西)
- [用 JSON 撰寫流程](#用-json-撰寫流程)
- [錄下你的操作](#錄下你的操作)
- [出錯的時候](#出錯的時候)
- [自動執行](#自動執行)
- [密碼](#密碼)
- [報告與紀錄](#報告與紀錄)
- [命令列](#命令列)
- [其他功能](#其他功能)

## 滑鼠、鍵盤與畫面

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

以下按鍵名稱在每個平台都能使用：`ctrl`、`shift`、`alt`、`enter`、`esc`、`tab`、`space`、`backspace`、方向鍵
（`up`、`down`、`left`、`right`）、`home`、`end`、`pageup`、`pagedown`、`help`、英文字母、數字，以及 `f1` 到 `f20`。
其他名稱只屬於某些平台，例如 macOS 的 `command` 與其他平台的 `win`。`ac.keyboard_keys_table` 有你這台電腦接受的所有名稱。

## 尋找畫面上的東西

視窗一移動，座標就不對了，所以改用尋找的方式。請由上往下，選第一個適用於你的程式的方法：

| 方法 | 適用情況 | Python | JSON 檔 |
|---|---|---|---|
| 名稱（無障礙功能） | 程式有替控制項命名，多數程式都有 | `click_accessibility_element(name="Save")` | `AC_a11y_click` |
| 圖片 | 外觀固定不變 | `locate_and_click("save.png", "mouse_left")` | `AC_locate_and_click` |
| 文字（OCR） | 只有文字是確定的 | `click_text("Save")` | `AC_click_text` |
| 描述（視覺模型） | 其他方法都不適用 | `click_by_description("the Save button")` | `AC_vlm_click` |

辨識文字需要 [OCR 引擎](setup.md#ocr視覺模型與語言模型)，用描述尋找需要視覺模型。

除非另外指定，圖片必須完全相符。`detect_threshold=0.9` 允許些微差異，最低建議設為 `0.8`。

程式需要時間反應，所以請等待目標出現，不要等固定的秒數：

```python
x, y = ac.wait_for_text("Welcome", timeout=15)
```

在 JSON 檔中，對應的指令是 `AC_wait_text`、`AC_wait_image` 與 `AC_wait_pixel`。

### 程式改版時

`self_heal_click` 先用圖片尋找，找不到時再詢問視覺模型。它會記下做了什麼，讓你之後可以更換圖片：

```python
ac.self_heal_click(template_path="save.png", description="the Save button")
```

[自我修復章節](../../source/Zh/doc/new_features/healing_evaluation_doc.rst)說明如何檢查點擊的結果與更新圖片。

## 用 JSON 撰寫流程

流程是一串步驟，每個步驟是一個指令與它的參數：

```json
[
  ["AC_write", {"write_string": "Hello ${who}"}],
  ["AC_hotkey", {"key_code_list": ["enter"]}]
]
```

```bash
je_auto_control run hello.json --var who=world
```

共有 928 個 `AC_*` 指令。`je_auto_control list-commands --filter mouse` 可以用名稱尋找，視窗的「腳本編輯器」會顯示每個指令的參數。
在 Python 中，用 `ac.execute_action(ac.read_action_json("hello.json"))` 執行流程。

### 變數

步驟執行時，`${who}` 會換成實際的值。值可以來自 `--var who=world`、流程中的 `AC_set_var`，或迴圈。`AC_set_var` 輪到它時才執行，
並會蓋掉同名的 `--var`，所以要從命令列給的名稱，就不要在流程中設定。`--var count=10` 是數字；不是有效 JSON 的內容則當作文字。

### 判斷、重複與復原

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

- `AC_for_each_row` 可以讀取 CSV、JSON、SQLite 與 Excel。`${person.name}` 是名為 `name` 的欄位。
- `AC_loop`、`AC_for_each`、`AC_while_var`、`AC_break` 與 `AC_continue` 用來重複；`AC_if_var` 用來比較變數。
- `AC_parallel` 同時執行多個分支；`AC_define_macro` 搭配 `AC_call_macro` 可以重複使用步驟。

每個指令的說明請看[執行器章節](../../source/Zh/doc/keyword_and_executor/keyword_and_executor_doc.rst)。

### 檢查結果

畫面、檔案或值不符合預期時，`AC_assert_text`、`AC_assert_image` 與其他 `AC_assert_*` 指令會失敗。要把多個流程當作測試套件執行並取得
JUnit 報告，請用 `AC_run_suite`。

## 錄下你的操作

```bash
je_auto_control record out.json --duration 10
je_auto_control run out.json
```

不加 `--duration` 時，在終端機按 Enter 停止。錄製的內容是座標，所以重要的點擊請換成[上面四種方法](#尋找畫面上的東西)之一。
視窗的「錄製後製」頁可以剪輯錄製內容，也能調整速度。

## 出錯的時候

這個函式庫的錯誤都是 `AutoControlException`，用一個 `except` 就能全部接住：

```python
try:
    ac.locate_and_click("save.png", "mouse_left", detect_threshold=0.9)
except ac.ImageNotFoundException:
    print("The button is not on the screen")
except ac.AutoControlException as error:
    print("Something else failed:", error)
```

`ImageNotFoundException` 表示尋找過程正常，但畫面上沒有那張圖片。`ImageSearchInputException` 表示無法尋找：檔案不存在或損壞、圖片只有一種顏色，
或門檻不在 0 到 1 之間。因此檢查「某個東西不存在」時，不會因為檔名打錯而誤判為通過。

步驟失敗時，流程的反應取決於它在哪裡：

- 單獨的步驟：錯誤會寫進結果，流程繼續執行。`je_auto_control run` 最後會以結束碼 1 結束。
- `AC_assert_*` 失敗：流程在那裡停止。
- 在 `AC_retry` 內：從頭重新執行內容，最多 `max_attempts` 次。最後一次仍失敗時，這個步驟就算失敗。
- 在 `AC_try` 內：略過其餘內容，執行 `catch`，再執行 `finally`，然後流程繼續。`AC_assert_*` 失敗時也是如此。

在 Python 中，`execute_action(steps, raise_on_error=True)` 會在第一個錯誤停止。

要把調查失敗所需的資料交給別人，可以用以下指令，其中的機密會先移除：

```bash
je_auto_control failure-bundle failure.zip --error "The login timed out"
```

### 停止流程

在視窗按 Ctrl+4 或「停止」會結束所有執行中的工作，再按一次連 `finally` 的步驟也會結束。要從程式或另一個流程停止，請用
`AC_run_stoppable` 與 `AC_stop_execution`，詳見[執行器章節](../../source/Zh/doc/keyword_and_executor/keyword_and_executor_doc.rst)中停止執行的說明。

## 自動執行

```python
import time
import je_auto_control as ac

ac.default_scheduler.add_job("backup.json", interval_seconds=3600)       # 每小時
ac.default_scheduler.add_cron_job("report.json", "0 9 * * 1-5")          # 平日 09:00
ac.default_scheduler.start()

ac.default_hotkey_daemon.bind("ctrl+alt+1", "hello.json")
ac.default_hotkey_daemon.start()

while True:                                                              # 這個程式執行時，它們才會運作
    time.sleep(60)
```

觸發條件可以在圖片或視窗出現、像素改變或檔案寫入時執行流程，Webhook 與收到的郵件也可以。視窗中每一種都有專屬頁面，首頁則有開關。

在 Windows，以及裝有 Xvfb 的 Linux 上，流程可以在[背景桌面](../../source/Zh/doc/background_desktop/background_desktop_doc.rst)執行，
你可以同時使用電腦。

## 密碼

不要把密碼寫在流程檔裡。密碼庫會用你選的通關密語加密：

```python
import je_auto_control as ac

ac.default_secret_manager.initialize("a long passphrase")      # 只需一次；之後用 .unlock("a long passphrase")
ac.default_secret_manager.set("bank", "the password")
```

在流程中這樣使用：`["AC_write_secret", {"secret": "${secrets.bank}"}]`。在紀錄、日誌、報告與錯誤中，它的值會換成 `***`。
執行流程的程式必須先解鎖密碼庫，可以用 `AC_secret_unlock` 或在 Python 中解鎖。

## 報告與紀錄

- `AC_generate_html_report`、`AC_generate_json_report` 與 `AC_generate_xml_report` 寫出流程做了什麼。
- `je_auto_control run flow.json --history` 把這次執行加入紀錄，可在視窗的「執行紀錄」頁查看。
- `je_auto_control run flow.json --journal run.jsonl` 保存每個步驟與結果，並移除機密。`je_auto_control journal run.jsonl` 用來讀取；
  `codegen --from-log` 可以把它轉成 Python、pytest 或 Robot Framework 程式碼，請看
  [日誌候選程式碼](../../source/Zh/doc/journal_candidates/journal_candidates_doc.rst)。

## 命令列

```bash
je_auto_control run flow.json [--var name=value] [--dry-run] [--history] [--journal run.jsonl]
je_auto_control validate flow.json              # 也可以寫成 lint
je_auto_control fmt flow.json [--check]         # 整理檔案格式，或檢查是否已整理
je_auto_control list-commands [--filter mouse] [--json]
je_auto_control record out.json [--duration 5]
je_auto_control journal run.jsonl [--run-id ID] [--limit 100]
je_auto_control codegen flow.json --target pytest -o test_flow.py
je_auto_control failure-bundle failure.zip --error "what happened"
je_auto_control start-server --port 9938        # 以 TCP 接收指令，需要權杖
je_auto_control start-rest --port 9939          # REST API 與儀表板
je_auto_control users --help                    # 誰可以使用伺服器，以及可以做什麼
je_auto_control version
```

`--dry-run` 只列出步驟，不會執行。所有選項請看[命令列章節](../../source/Zh/doc/cli/cli_doc.rst)。

## 其他功能

`je_auto_control list-commands` 會列出全部 928 個指令。下列每個領域在視窗中都有頁面，在[完整手冊](../../source/index.rst)中都有章節。

| 要做的事 | 請看 |
|---|---|
| 排列視窗、使用剪貼簿 | `list_windows`、`focus_window`、`get_clipboard`、`set_clipboard` |
| 讓模型規劃或執行工作 | `run_from_description`、`run_agent`、[代理程式與整合](integrations.md) |
| 控制另一台電腦、分享 USB 裝置 | `RemoteDesktopHost`、`RemoteDesktopViewer`、[代理程式與整合](integrations.md) |
| 控制手機 | [行動裝置](../../source/Zh/doc/mobile/mobile_doc.rst) |
| 讀取 PDF、Excel、Word 與網路服務 | `AC_pdf_to_var`、`AC_read_workbook`、`AC_read_document`、`AC_http_request` |
| 收到郵件時執行流程 | `AC_email_trigger_*` 指令 |
| 量測與監看 | `run_diagnostics`、`default_metric_registry` |
| 在多台電腦間共用設定 | [因果同步](../../source/Zh/doc/causal_sync/causal_sync_doc.rst)（實驗性） |

[architecture_explore.md](../../../architecture_explore.md) 列出每個模組。
