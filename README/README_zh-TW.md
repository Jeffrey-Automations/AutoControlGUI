# AutoControl

[English](../README.md) | [繁體中文](README_zh-TW.md) | [简体中文](README_zh-CN.md)

AutoControl（`je_auto_control`）用人的方式操作電腦：移動滑鼠、打字、看畫面，並找到該點的東西。你可以用 Python、
不需要寫程式的 JSON 檔、桌面視窗，或透過 AI 代理程式來操作它。它可以在 Windows、macOS、Linux 與 BSD 上執行，也能控制
Android 與 iOS 裝置。

## 可以做什麼

- **自動操作沒有 API 的程式。** 點擊、打字、拖曳、使用快捷鍵與剪貼簿，以及排列視窗。
- **用四種方式找到畫面上的東西：** 圖片、顯示的文字（OCR）、程式替按鈕取的名稱（無障礙功能），或「綠色的送出按鈕」這樣的描述（視覺模型）。
- **流程寫一次，到處執行。** 同一個 JSON 檔可以從命令列、視窗、排程、快捷鍵、觸發條件或伺服器執行，並能使用變數、迴圈、重試、檢查與報告。
- **在背景工作。** 在 Windows，以及裝有 Xvfb 的 Linux 上，程式可以在專屬的桌面執行，不會搶走你的滑鼠或鍵盤。
- **讓 AI 代理程式使用電腦**，透過內建的 MCP 伺服器。
- **使用另一台電腦**，透過可傳檔案的遠端桌面。

如果要自動化的全是網頁，Playwright 或 Selenium 這類瀏覽器工具更適合。

## 安裝

需要 Python 3.11 或更新版本。

```bash
python -m pip install je_auto_control            # 除了視窗以外的全部功能
python -m pip install "je_auto_control[gui]"     # 包含視窗
```

在 Linux 上請先安裝建置工具：`sudo apt-get install cmake libssl-dev`。macOS 第一次使用時會要求你允許「輔助使用」與「螢幕錄製」。
[安裝與設定](../docs/guides/zh-TW/setup.md)說明每個平台與其他選用功能。

確認可以使用。以下指令只會讀取螢幕大小：

```bash
python -c "import je_auto_control as ac; print(ac.screen_size())"
```

## 第一個程式

```python
import je_auto_control as ac

ac.set_mouse_position(500, 300)
ac.click_mouse("mouse_left")
ac.write("Hello from AutoControl")
ac.hotkey(["ctrl", "s"])               # macOS 請用 ["command", "s"]
ac.screenshot("after.png")
```

視窗一移動，固定的座標就會失效，所以改用尋找的方式：

```python
ac.locate_and_click("save.png", "mouse_left", detect_threshold=0.9)   # 按鈕的圖片
ac.click_accessibility_element(name="Save")                           # 按鈕本身的名稱
ac.click_text("Save")                                                 # 按鈕上的文字（需要 OCR 引擎）
ac.click_by_description("the blue Save button")                       # 描述（需要視覺模型）
```

## 第一個不寫 Python 的流程

存成 `hello.json`：

```json
[
  ["AC_sleep", {"seconds": 3}],
  ["AC_write", {"write_string": "Hello ${who}"}],
  ["AC_hotkey", {"key_code_list": ["enter"]}]
]
```

先檢查、看它會做什麼，再執行。執行後你有三秒可以點進文字編輯器：

```bash
je_auto_control validate hello.json
je_auto_control run hello.json --var who=world --dry-run
je_auto_control run hello.json --var who=world
```

`je_auto_control list-commands` 列出檔案可用的所有指令；`je_auto_control record out.json` 把你的操作錄成檔案。
接下來請看[使用 AutoControl](../docs/guides/zh-TW/usage.md)。

## 視窗

```bash
python -c "import je_auto_control; je_auto_control.start_autocontrol_gui()"
```

可以錄下你的操作、在腳本編輯器裡修改步驟，再執行或排程。首頁說明從哪裡開始，並依用途列出所有功能。按 Ctrl+K 可找到任何功能或指令，
按 Ctrl+4 可停止執行中的工作。視窗支援英文、繁體中文、簡體中文與日文。其餘說明請看[桌面視窗](../docs/source/Zh/doc/gui/gui_doc.rst)。

## AI 代理程式

`je_auto_control_mcp` 是 MCP 伺服器，可用於 Claude Code、Claude Desktop、Codex 與其他 MCP 用戶端。把它加進用戶端的設定：

```json
{"mcpServers": {"autocontrol": {"command": "je_auto_control_mcp", "args": ["--read-only"]}}}
```

加上 `--read-only` 時，代理程式可以尋找並讀取畫面上的東西，但不能點擊、打字或截圖。要讓它實際操作時再拿掉。
[MCP 伺服器手冊](../docs/source/Zh/doc/mcp_server/mcp_server_doc.rst)有各用戶端的設定步驟，
[AutoControl for AI agents](../AI.md)（英文）說明代理程式該如何使用它，
[代理程式與整合](../docs/guides/zh-TW/integrations.md)則介紹 REST 與 socket 伺服器及遠端桌面。

## 平台

| 平台 | 輸入與畫面 | 錄製 | 視窗管理 | 注意事項 |
|---|:---:|:---:|:---:|---|
| Windows 10、11（x64、ARM64） | 可 | 可 | 可 | 背景桌面也能顯示用 GPU 繪圖的程式。 |
| macOS 10.15 或更新版本 | 可 | 可 | 可 | 需要「輔助使用」與「螢幕錄製」權限。 |
| Linux，X11 | 可 | 可 | 可 | 無障礙功能經由 AT-SPI2。 |
| Linux，Wayland | 可 | 需另外啟用 | 否 | Wayland 會先詢問才允許輸入，也不讓程式管理彼此的視窗。 |
| FreeBSD、OpenBSD、NetBSD | 可 | 可 | 可 | 圖片與 OCR 需要從 ports 安裝 Pillow 與 OpenCV。 |
| Android、iOS | 可 | 否 | 否 | 實驗性功能，經由 ADB 與 WebDriverAgent。 |

[功能支援表](../docs/CAPABILITY_MATRIX.md)（英文）列出每項功能在各平台是否測試過，以及測試方式。

## 預設安全

- 伺服器只接受本機連線（`127.0.0.1`），除非你指定其他位址。
- Socket 伺服器會要求權杖。角色、唯讀模式、允許的資料夾與動作檔簽章都可以另外啟用。
- 從密碼庫取出的值會在紀錄、報告與錯誤訊息中隱藏。
- 動作檔就是程式。執行別人給的檔案前，請先讀過內容。

[安裝與設定](../docs/guides/zh-TW/setup.md)列出所有設定。

## 文件

| 閱讀 | 內容 |
|---|---|
| [安裝與設定](../docs/guides/zh-TW/setup.md) | 在各平台安裝、加入選用功能、變更設定 |
| [使用 AutoControl](../docs/guides/zh-TW/usage.md) | 尋找畫面上的東西、撰寫流程、處理錯誤、使用命令列 |
| [代理程式與整合](../docs/guides/zh-TW/integrations.md) | 連接 AI 代理程式、伺服器與遠端桌面 |
| [範例](../examples/README.md)（英文） | 從可以執行的程式開始 |
| [所有文件](../docs/README.md)（英文） | 完整手冊、API 參考與各項約定 |
| [變更紀錄](../CHANGELOG.md)（英文） | 各版本之間的差異 |

線上手冊：[autocontrol.readthedocs.io](https://autocontrol.readthedocs.io/en/latest/)。

## 參與開發

[開發](../docs/guides/zh-TW/development.md)說明如何設定專案與執行檢查，[architecture_explore.md](../architecture_explore.md)
說明每個模組的用途，未完成的工作在 [Progress.md](../Progress.md)。

原始碼在 [GitHub](https://github.com/Jeffrey-Automations/AutoControlGUI)，套件在
[PyPI](https://pypi.org/project/je_auto_control/)。

## 授權

[MIT](../LICENSE) © JE-Chen。[Third_Party_License.md](../Third_Party_License.md) 列出所使用元件的授權。
