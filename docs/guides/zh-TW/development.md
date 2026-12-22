# 開發

[README](../../../README/README_zh-TW.md) · [文件](../../README.md)

- [準備環境](#準備環境)
- [測試與檢查](#測試與檢查)
- [修改時的規則](#修改時的規則)
- [認識專案](#認識專案)
- [Python 本身在 CI 中當掉時](#python-本身在-ci-中當掉時)

## 準備環境

```bash
git clone https://github.com/Jeffrey-Automations/AutoControlGUI.git
cd AutoControlGUI
pip install -r dev_requirements.txt
pip install -e ".[gui,webrtc,signaling]"
```

`uv sync` 則會安裝鎖定檔中的確切版本。

## 測試與檢查

```bash
python -m pytest test/unit_test/headless/test_cli.py       # 與你的修改相關的測試
python -m pytest test/unit_test/headless                   # 所有不需要螢幕的測試
python -m pytest test/integrated_test                      # 多個部分一起測試

ruff check je_auto_control/
pylint je_auto_control/
bandit -c pyproject.toml -r je_auto_control/
python test/verify/typing_contract_verify.py               # Windows、macOS 與 Linux 的型別
python -m sphinx -b html -W docs/source docs/_build/html   # 手冊；警告視為錯誤
```

名稱為 `*_test.py` 的檔案不是測試，而是手動試用的腳本，一載入就會移動真正的滑鼠與鍵盤。

量測涵蓋率時，請先安裝 `[webrtc]`，執行 `python -m coverage run -m pytest`，再執行 `python -m coverage report`。
`pytest --cov` 可能在模組載入後才開始，量到的數字會偏低。

`test_doc_examples.py` 會拿指南與手冊裡的範例和程式比對：指令、參數、匯入、函式簽名與連結。修改文件後，請執行它以及
`test_doc_counts.py` 與 `test_actions_menu_gui.py`。

## 修改時的規則

完整流程請看 [CONTRIBUTING.md](../../../CONTRIBUTING.md)。以下規則大多由 CI 檢查：

1. `import je_auto_control` 絕不匯入 PySide6。
2. 新功能不需要視窗也能使用。邏輯放在 `utils/` 或 `wrapper/`，並在 `je_auto_control/__init__.py` 匯出名稱、提供 `AC_*` 指令，
   視窗中的頁面只呼叫這些邏輯，頁面的命令放在「操作」選單。
3. 三份 README、指南與手冊要和程式在同一個提交中更新，[architecture_explore.md](../../../architecture_explore.md) 也是：
   `python test/unit_test/headless/test_doc_line_counts.py --fix` 會更新其中的行數。
4. 函式的循環複雜度不超過 10，檔案不超過 750 行，每行不超過 120 個字元。

## 認識專案

| 位置 | 內容 |
|---|---|
| [`examples/`](../../../examples/README.md) | 45 個自足腳本，每個功能一個 |
| [architecture.md](../../../architecture.md) | 分層、主要流程，以及其他專案依賴的部分 |
| [architecture_explore.md](../../../architecture_explore.md) | 每個模組與它的用途 |
| [Read the Docs](https://autocontrol.readthedocs.io/en/latest/) | 手冊與 API 參考，有英文與中文 |
| [CAPABILITY_MATRIX.md](../../CAPABILITY_MATRIX.md) | 每個部分的穩定程度，以及 CI 在哪裡測試它 |
| [API_LIFECYCLE.md](../../API_LIFECYCLE.md) | 版本之間可能改變什麼 |
| [Progress.md](../../../Progress.md) | 還沒完成的工作 |
| [docs/updates](../../updates/README.md)、[CHANGELOG.md](../../../CHANGELOG.md) | 做過什麼與原因，以及對使用者的改變 |

## Python 本身在 CI 中當掉時

原生函式庫當掉時，Python 會直接結束，沒有一般的錯誤訊息。因此無螢幕測試會保留名為 `native-<system>-<python>` 的檔案七天，
內含輸出、版本、結束狀態與每個執行緒的堆疊。在自己的電腦上可以這樣取得：

```bash
python scripts/ci_native_diagnostics.py --artifact-dir test-artifacts -- python -m pytest -v --timeout=120
```

在裝有 GDB 的 Linux 上，於 `--` 前加上 `--native` 可以取得原生堆疊。Wayland 輸入測試在自己的容器中執行
（`.github/workflows/ei-lifecycle.yml`）。
