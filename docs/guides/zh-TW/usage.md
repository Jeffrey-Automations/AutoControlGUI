# Python、JSON 與命令列用法

[README](../../../README/README_zh-TW.md) · [文件總索引](../../README.md)

## 為什麼選擇 AutoControl

- **一套 API 跨足七大平台：** `wrapper/platform_wrapper.py` 於匯入時自動選擇後端，同一份腳本可在 Windows、macOS、Linux（X11／Wayland）、BSD、Android 與 iOS 執行。
- **不寫 Python 也能自動化：** 927 個 `AC_*` 指令涵蓋完整功能，單一 JSON 檔即可描述變數、迴圈、分支、重試、`try/catch`、巨集與斷言。
- **預設無頭且延遲載入：** `import je_auto_control` 絕不載入 Qt；公開名稱於首次存取時才載入對應模組（`__all__` 與 `dir()` 可直接瀏覽，不觸發全量匯入）；在 X11 上也不會於匯入時開啟顯示器或鍵盤監聽，直到實際操作或讀取 `keyboard_keys_table` 為止。
- **四種定位方式自由組合：** 影像範本比對、OCR、原生無障礙樹與視覺語言模型（VLM），並可透過錨點定位與自我修復備援串聯。
- **極輕量核心依賴：** REST 伺服器、JSON Schema 驗證器、JWT、TOTP、WebSocket 封包、ACME 用戶端、USB/IP 協定與 Prometheus 指標皆以 Python 標準函式庫實作。

## 選擇最適合的工具層

請挑選最貼合目標介面的工具：

| 使用情境 | 建議工具 |
|---|---|
| 純瀏覽器 DOM 或 Web API 測試 | Playwright / Selenium |
| 簡易滑鼠與鍵盤腳本 | PyAutoGUI 或 AutoControl |
| 原生桌面應用程式自動化（Win32／Qt／GTK／macOS／Electron） | **AutoControl** |
| 無障礙樹、OCR 或視覺模型 GUI 自動化 | **AutoControl** |
| 具備自我修復能力的跨平台介面定位 | **AutoControl** |
| 讓 AI Agent 操作真實桌面環境 | **AutoControl + MCP** |
| 可攜式宣告式 JSON 自動化工作流 | **AutoControl** |

---

## 60 秒快速上手

### 1. Python 函式庫

```python
import je_auto_control as ac

ac.set_mouse_position(500, 300)
ac.click_mouse("mouse_left")
ac.write("Hello World")
ac.hotkey(["ctrl_l", "s"])

x, y = ac.locate_image_center("save_button.png", detect_threshold=0.9)
ac.click_text("Submit")                              # OCR 文字點擊
ac.click_accessibility_element(name="OK")            # 無障礙樹點擊
ac.click_by_description("the green Submit button")   # 視覺模型定位
ac.screenshot("shot.png", screen_region=[0, 0, 800, 600])
```

### 2. JSON 動作檔（`flow.json`）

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
je_auto_control run flow.json --dry-run   # 預覽步驟但不操作滑鼠鍵盤
```

### 3. 桌面 GUI

```bash
pip install "je_auto_control[gui]"
python -c "import je_auto_control; je_auto_control.start_autocontrol_gui()"
```

在 GUI 錄製流程並於 **Script Builder** 編輯後，存出的就是 CLI 可直接執行的同一種 JSON 動作檔。*（註：`python -m je_auto_control` 為舊版 CLI 執行入口，並非開啟 GUI。）*

---

## 功能對照總覽

每一列皆可無頭執行；在 GUI 中，各分頁指令統一收錄於視窗的 **Actions** 選單。

| 功能領域 | Python API | `AC_*` 指令 | GUI 分頁 |
|---|---|---|---|
| **滑鼠操作** | `click_mouse`、`set_mouse_position`、`mouse_scroll`、`tween_drag`、`drag_path` | `AC_click_mouse`、`AC_tween_drag`、`AC_drag_path` | Auto Click |
| **鍵盤操作** | `write`、`write_secret`、`hotkey`、`type_keyboard`、`keyboard_key_name` | `AC_write`、`AC_write_secret`、`AC_hotkey` | Auto Click |
| **螢幕與像素** | `screenshot`、`screen_size`、`get_pixel` | `AC_screenshot` | Screenshot |
| **影像比對** | `locate_image_center`、`locate_and_click` | `AC_locate_and_click` | Image Detect |
| **OCR 文字** | `click_text`、`wait_for_text`、`read_text_in_region`、`ocr_status` | `AC_click_text`、`AC_wait_text`、`AC_ocr_status` | OCR Reader |
| **無障礙樹** | `find_accessibility_element`、`click_accessibility_element` | `AC_a11y_find`、`AC_a11y_click` | Accessibility |
| **視覺模型定位** | `locate_by_description`、`click_by_description` | `AC_vlm_locate`、`AC_vlm_click` | VLM |
| **錨點定位** | — | `AC_anchor_click`、`AC_anchor_locate` | — |
| **自我修復定位** | `self_heal_run`、`self_heal_locate`、`self_heal_click` | `AC_self_heal_click`、`AC_self_heal_run` | Self-Healing |
| **自然語言規劃** | `plan_actions`、`run_from_description` | `AC_llm_plan` | LLM Planner |
| **Computer-Use Agent** | `AgentLoop`、`run_agent` | `AC_run_agent` | Computer Use |
| **背景桌面** | `BackgroundDesktop`、`open_background_desktop`、`background_capture`、`background_click`、`background_type` | `AC_background_desktop_*` | Background Desktop |
| **背景回歸測試** | `run_background_regression`、`CliAgentBackend` | `AC_background_regression` | Background Desktop（Actions） |
| **錄製與重播** | `record`、`stop_record` | `AC_record`、`AC_stop_record` | Record |
| **JSON 腳本執行** | `execute_action`、`execute_files` | 全部 927 個指令 | Script、Script Builder |
| **變數與流程控制** | `execute_action_with_vars` | `AC_set_var`、`AC_loop`、`AC_for_each`、`AC_try`、`AC_retry` | Variables |
| **資料驅動執行** | — | `AC_for_each_row`（CSV／JSON／SQLite／Excel） | Data Sources |
| **斷言驗證** | `assert_text`、`assert_image` | `AC_assert_text`（另含 20+ 種） | Assertions |
| **測試套件** | `run_suite` | `AC_run_suite` | Test Suites |
| **排程／熱鍵／觸發器** | `default_scheduler`、`default_hotkey_daemon`、`default_trigger_engine` | `AC_email_trigger_add` 等 | Scheduler、Hotkeys、Triggers、Webhooks、Email |
| **視窗管理** *（Win／macOS／X11）* | `list_windows`、`focus_window` | `AC_focus_window`、`AC_snap_window` | Window Manager |
| **剪貼簿（文字與圖片）** | `get_clipboard`、`set_clipboard`、`get_clipboard_image`、`set_clipboard_image` | `AC_clipboard_get`、`AC_clipboard_set`、`AC_clipboard_*_image` | — |
| **遠端桌面與 USB** | `RemoteDesktopHost`、`RemoteDesktopViewer`、`list_usb_devices`、`enable_usb_passthrough` | `AC_start_remote_host`、`AC_remote_connect`、`AC_usb_*` | Remote Desktop、USB Devices、USB Share |
| **密碼庫** | `default_secret_manager` | `AC_secret_set` + `${secrets.NAME}` | Secrets |
| **報告、執行紀錄與日誌** | `generate_html_report`、`HistoryStore`、`manual_history_scope`、`execute_journal_run`、`inspect_journal` | `AC_generate_html_report`、`AC_history_*`、`AC_journal_*` | Report、Run History |
| **可觀測性與診斷** | `default_metric_registry`、`render_metrics_text`、`run_diagnostics` | `AC_diagnose` | Diagnostics |
| **測試碼生成** | `generate_code`、`generate_candidate_from_log` | `AC_generate_code`、`AC_generate_candidate_from_log` | Script Builder、Recording Editor |

除上表外，`je_auto_control/utils/` 共包含 **315** 個無頭子套件，完整清單位於 [architecture_explore.md](../../../architecture_explore.md)。

---

## 錯誤處理與安全邊界

### 影像搜尋：畫面上找不到 vs. 輸入無效
AutoControl 在 `AutoControlException` 下區分兩個互不繼承的兄弟例外：
- **`ImageNotFoundException`**：搜尋正常執行，但範本不在畫面上。
- **`ImageSearchInputException`**：輸入本身無法比對（檔案缺失或損毀、純色範本、門檻超出 `0..1` 或 `NaN`、OpenCV 錯誤）。

因此像 `AC_assert_image`（`present: false`）、`AC_wait_image_gone` 與 `AC_if_image_found` 的 `else` 分支，遇到打錯路徑時會明確失敗，不再誤判通過。自我修復則仍會改走 VLM 並記錄失敗原因。

### 外部例外收納
當指令拋出框架外例外（如 `cv2.error`、`sqlite3.Error` 或外掛自訂例外）時，執行器會包裝為 **`AutoControlForeignException`**（透過 `.original` 與 `__cause__` 保留原例外）。在 `raise_on_error=False` 下僅記為該步驟失敗，讓 `AC_try`、`AC_retry`、`AC_loop` 與 `AC_parallel` 正常接管；斷言失敗（`AutoControlAssertionException`／`AssertionError`）、`AC_break`/`AC_continue`、停止／取消請求、`KeyboardInterrupt` 與 `SystemExit` 則永遠直接向上傳遞。

### 密鑰遮罩與具名 Registry 上限
- **自動遮罩：** `${secrets.NAME}` 與 `env://`（`AC_resolve_ref`／`AC_resolve_refs`）取得的值在本次執行期間會於日誌、journal、MCP 稽核、報告、CLI stderr 與平行／DAG worker 中自動遮蔽為 `***`，同時將原值回傳給呼叫端。`AC_generate_sop` 與 `AC_generate_code` 會原樣保留 `${secrets.NAME}` 與未綁定變數。
- **Registry 數量上限（`MAX_REGISTRY_NAMES = 1024`）：** `AC_cas_*`、`AC_dedup_check`、`AC_idempotency_*`、`AC_bulkhead_run`、`AC_sequence_observe` 與 `AC_outbox_*` 背後的記憶體儲存最多容納 1,024 個名稱，超過會拋出 `RegistryFullError`。

---

## 自我修復、動作日誌與執行紀錄

### 自我修復與範本候選版本
- **共用擷取畫面：** 影像／VLM 自我修復共用單次邏輯畫面擷取（`screen_region = [left, top, right, bottom]`），點擊前檢查取消狀態，並記錄 schema-v2 稽核資訊（影格雜湊、執行／步驟 ID、後端／模型與耗時）。
- **事後驗證（`self_heal_run`）：** 預設只定位；傳入 `operation="click"` 並搭配 `VerificationRequest(verifier=...)`（Python 回呼）或 `VerificationRequest(description=...)`（VLM 條件）可驗證操作結果（`verified` 為 `True`、`False` 或 `unknown`）。
- **檢視原始步驟：** 使用 `inspect_heal_source(path, run_id, step_id)`（`AC_self_heal_source`／**Self-Healing → Actions → Inspect original step**）唯讀檢視觸發修復的原始 journal 快照。
- **範本更新流程：** 透過 `create_template_candidate`、`preview_template_candidate`、`verify_template_candidate`、`accept_template_candidate` 與 `revert_template_candidate` 在固定資料集上驗證後再原子替換或還原範本（見 `python -m examples.template_candidates` 與 [benchmarks/self_healing/README.md](../../../benchmarks/self_healing/README.md)）。

### 結構化動作日誌、執行紀錄與程式碼候選
- **動作日誌（Action Journal）：** 使用 `journal_scope`／`execute_journal_run`（`AC_journal_capture`、CLI `run script.json --journal run.jsonl`）記錄每個動作的生命週期快照，並以 `inspect_journal`（`AC_journal_read`、CLI `journal run.jsonl` 或 **Run History** 瀏覽器）檢視去敏紀錄。
- **手動執行紀錄：** 透過 `manual_history_scope`、`AC_history_capture`、CLI `run --history` 或 GUI **Record in Run History** 將手動執行寫入執行紀錄。
- **日誌轉程式碼候選：** 使用 `generate_candidate_from_log`（`codegen --from-log run.jsonl --run-id ID` 或 **Actions → Review journal candidate**）將日誌整理為經靜態與 dry-run 驗證的 Python／pytest／Robot 候選碼，詳見[日誌候選指南](../../source/Zh/doc/journal_candidates/journal_candidates_doc.rst)。

---

## 設定同步與遠端檔案／剪貼簿傳輸

- **持久化設定與因果同步（實驗性）：** `ConfigStore` 支援條件式 CAS 寫入（`base_revision`、`operation_id`）；`CausalConfigStore`、`SyncOutbox`、`CausalSyncClient`、`SyncWorkspace` 與 `SyncAssetStore` 支援 v3 因果衝突保留、節點控制（`register`/`ack`/`collect`/`retire`/`full_resync`）、分塊引用資產與七類原生設定檔轉出／載入（`load_sync_profile` 與 **Workspace Sync** 分頁）。詳見[因果同步指南](../../source/Zh/doc/causal_sync/causal_sync_doc.rst)與[持久化設定指南](../../source/Zh/doc/config_store/config_store_doc.rst)。
- **遠端桌面資料夾同步與剪貼簿：**
  - `FolderSyncEngine` 以 SHA-256 內容比對檔案變更、重啟保留待送項目，透過 `FileReceiveReceipt` 避免回送迴圈，並支援 `require_commit=True`（GUI 資料夾同步強制啟用）確保遠端原子落盤後才推進同步狀態。
  - 原生接收端於斷線或取消時自動丟棄未完成檔案；GUI 重連至同一主機指紋與路徑時可續用記憶體基線。
  - TCP／WebSocket 剪貼簿推送於每次讀寫前皆重新核對連線、驗證與權限，且絕不會自動轉播收到的剪貼簿資料。

---

## 命令列介面（CLI）

每次執行 `je_auto_control run` 都會獲得獨立的變數作用域。`--var name=value` 會優先解析為 JSON 型別（例如 `count=10` 轉為整數），其餘保留為字串；只要有任何動作失敗即回傳結束碼 `1`。

```bash
je_auto_control run script.json [--var name=value] [--dry-run] [--allow-package NAME] [--history] [--journal run.jsonl]
je_auto_control validate script.json          # 別名：lint
je_auto_control fmt script.json [--check]
je_auto_control list-commands [--filter mouse] [--json]
je_auto_control record out.json [--duration 5]
je_auto_control journal run.jsonl [--run-id ID] [--limit 100]
je_auto_control codegen script.json --target pytest -o test_flow.py
je_auto_control failure-bundle failure.zip --error "login timed out"
je_auto_control list-jobs
je_auto_control start-server --port 9938      # 需驗證的 TCP Socket 伺服器（--token、--token-file、--no-auth）
je_auto_control start-rest   --port 9939      # REST API + Dashboard + Swagger
je_auto_control version
```

在 [TestPioneer](https://github.com/Integration-Automation/TestPioneer) 環境（設有 `TEST_PIONEER_ARTIFACT_DIR`）下，以相對路徑請求的 HTML／JSON／XML 報告會自動寫入該產物目錄。
