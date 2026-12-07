# 開發與相關資源

[README](../../../README/README_zh-TW.md) · [文件總索引](../../README.md)

## 專案核心資源

| 資源 | 內容說明 |
|---|---|
| [`examples/`](../../../examples) | 45 個自足腳本：截圖點擊、OCR、排程、遠端桌面、Agent 迴圈、可觀測性、錄製、變數、熱鍵、觸發器、報告、MCP、REST、密碼庫、外掛、Computer Use、Wayland、跨主機 DAG、Chat-Ops、pytest／BDD、錨點定位、動作日誌與設定同步。 |
| [Read the Docs](https://autocontrol.readthedocs.io/en/latest/) | 完整使用手冊與 API 參考（English 與中文）。 |
| [architecture_explore.md](../../../architecture_explore.md) | 逐層逐模組的完整架構地圖。 |
| [docs/CAPABILITY_MATRIX.md](../../CAPABILITY_MATRIX.md) | 功能穩定度分級與各平台 CI 實測矩陣。 |
| [docs/API_LIFECYCLE.md](../../API_LIFECYCLE.md) | 語意化版本政策、格式版本與棄用規範。 |
| [docs/AGENT_TASKS.md](../../AGENT_TASKS.md) | 受管 Agent 任務、工作流、技能與復原完整規格。 |
| [docs/updates/](../../updates/README.md) | 按月歸檔的完成項目與技術決策日誌。 |
| [CHANGELOG.md](../../../CHANGELOG.md) | 版本相容性變更紀錄。 |
| [SECURITY.md](../../../SECURITY.md) | 安全性政策與漏洞通報方式。 |

---

## 本機開發環境建置

```bash
git clone https://github.com/Integration-Automation/AutoControlGUI.git
cd AutoControlGUI
pip install -r dev_requirements.txt
pip install -e ".[gui,webrtc,signaling]"
# 或使用鎖定版本檔重現環境：
uv sync
```

## 測試與品質閘道

```bash
# 測試套件
python -m pytest test/unit_test/headless                  # 無頭單元測試
python -m pytest test/integrated_test/                    # 跨模組整合測試
python -m coverage run -m pytest                          # 覆蓋率量測（切勿使用 `pytest --cov`）
python -m coverage report                                 # 檢查 pyproject.toml 的 fail_under 下限

# 靜態分析與安全掃描
ruff check je_auto_control/
pylint je_auto_control/
bandit -c pyproject.toml -r je_auto_control/

# 型別與文件建置檢查
python test/verify/typing_contract_verify.py              # 三平台嚴格 mypy 檢查
python test/verify/typing_contract_verify.py --extras     # 搭配真實 PySide6 / aiortc 型別檢查
python -m sphinx -b html -W docs/source docs/_build/html  # Sphinx 文件建置（警告視為錯誤）
```

> **為何一律使用 `coverage run -m pytest`？** 本套件註冊了 `pytest11` 進入點；直接執行 `coverage run` 可避免外掛載入順序干擾量測結果，並與 CI 保持一致。量測時請安裝 `[webrtc]` 擴充套件以涵蓋 WebRTC 模組。

### 原生崩潰診斷與 Wayland EI 生命週期 CI

- **原生診斷（`native-<os>-<python>` 產物，保留 7 天）：** 無頭 CI 會保留合併輸出、版本資訊、結束狀態與 Python `faulthandler`（Linux 另透過批次 GDB 收集全執行緒回溯）。本機重現指令：
  ```bash
  python scripts/ci_native_diagnostics.py --artifact-dir test-artifacts -- python -m pytest -v --tb=short --timeout=120
  ```
  *（已安裝 GDB 的 Linux 環境可在 `--` 前加上 `--native`。）*
- **Wayland EI 生命週期（`.github/workflows/ei-lifecycle.yml`，保留 14 天）：** 於獨立 `libei`／`libeis` 容器中驗證半開／連線中回收與越界座標拒絕（不回退 CLI）。實體合成器同意與多螢幕驗收仍追蹤於 [Progress.md](../../../Progress.md)。

---

## 貢獻規範

歡迎提出 PR 與回報問題，請先閱讀 [CONTRIBUTING.md](../../../CONTRIBUTING.md) 與 [CODE_OF_CONDUCT.md](../../../CODE_OF_CONDUCT.md)。CI 強制把關的核心規範包含：

1. **頂層匯入絕不載入 Qt：** `import je_auto_control` 不可匯入 `PySide6`。
2. **所有功能同時具備無頭 API 與 GUI：** 核心邏輯放在無 Qt 依賴的 `utils/` 或 `wrapper/`，匯出至門面與 `AC_*` 指令，GUI 分頁保持薄包裝並將操作放進 **Actions** 選單。
3. **程式碼與文件同步更新：** 同步更新 `architecture_explore.md`（使用 `python test/unit_test/headless/test_doc_line_counts.py --fix` 重算行數）、三語 README 與 `docs/`。
4. **瀏覽器自動化統一委派 WebRunner（`je_web_runner`）：** 開啟 URL（`open_path`／`AC_open_path`）與受管瀏覽器 profile 一律交由 `je_web_runner` 處理，不靜默回退系統瀏覽器。

---

## 相關連結與授權

- **首頁：** <https://github.com/Integration-Automation/AutoControlGUI>
- **PyPI：** <https://pypi.org/project/je_auto_control/>
- **線上文件：** <https://autocontrol.readthedocs.io/en/latest/>
- **授權：** [MIT License](../../../LICENSE) © JE-Chen。第三方元件授權請見 [Third_Party_License.md](../../../Third_Party_License.md)。
